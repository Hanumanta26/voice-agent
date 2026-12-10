import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.db import utcnow
from app.core.security import generate_api_key, hash_password, verify_password
from app.models.tenancy import ApiKey, AuditLog, AuthEvent, Membership, Organization, Role, User
from app.schemas.tenancy import ApiKeyCreate, MemberCreate, OrgCreate, OrgUpdate

logger = logging.getLogger(__name__)

# Roles that may change the member list, and which roles each of them may hand out.
ASSIGNABLE_ROLES: dict[Role, set[Role]] = {
    Role.OWNER: set(Role),
    Role.ADMIN: set(Role) - {Role.OWNER},
}


def audit(
    session: AsyncSession,
    *,
    action: str,
    actor: User | None,
    org_id: uuid.UUID | None = None,
    target: str = "",
    details: dict[str, Any] | None = None,
    reason: str = "",
    ip: str | None = None,
) -> None:
    session.add(
        AuditLog(
            org_id=org_id,
            actor_user_id=actor.id if actor else None,
            action=action,
            target=target,
            details=details or {},
            reason=reason[:500],
            ip=ip,
        )
    )


def normalize_email(email: str) -> str:
    return email.strip().lower()


# --- users --------------------------------------------------------------------------------------------


# The login rate limit (10/min per IP and email) slows guessing; this lock stops slow or spread-out guessing.
MAX_FAILED_LOGINS = 20
LOCK_MINUTES = 15


async def sign_in(
    session: AsyncSession, email: str, password: str, *, ip: str | None, user_agent: str, commit_success: bool = True
) -> User:
    """Check a password, keep the sign-in log, and lock the account for a while after repeated failures."""
    email = normalize_email(email)
    user = await session.scalar(select(User).where(User.email == email).with_for_update())
    now = utcnow()
    failure = ""
    if user is None:
        failure = "unknown_email"
    elif user.locked_until is not None and _aware(user.locked_until) > now:
        failure = "locked"
    elif user.password_hash is None:
        failure = "google_only"
    elif not verify_password(password, user.password_hash):
        failure = "wrong_password"
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            audit(session, action="user.locked", actor=None, target=user.email, ip=ip)
    elif not user.is_active:
        failure = "disabled"
    session.add(
        AuthEvent(
            user_id=user.id if user else None,
            email=email[:320],
            ok=not failure,
            failure=failure,
            ip=ip,
            user_agent=user_agent[:300],
        )
    )
    if failure:
        await session.commit()
        if failure == "locked":
            raise HTTPException(
                status.HTTP_423_LOCKED,
                "This account is locked after too many failed sign-ins. Try again later or ask an admin to unlock it.",
            )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    assert user is not None
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if commit_success:
        await session.commit()
    return user


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def change_password(session: AsyncSession, user: User, current: str, new: str) -> User:
    if user.password_hash is None:
        raise HTTPException(400, "This account signs in with Google.")
    if not verify_password(current, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is wrong")
    if current == new:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password different from the current one")
    user.password_hash = hash_password(new)
    user.must_change_password = False
    # Sign out other devices; the caller gets fresh tokens with the new version.
    user.token_version += 1
    audit(session, action="user.password_changed", actor=user, target=user.email)
    await session.commit()
    return user


async def set_first_password(session: AsyncSession, user: User, new: str) -> User:
    if user.password_hash is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This account already has a password. Change it instead.")
    user.password_hash = hash_password(new)
    # Sign out other devices; the caller gets fresh tokens with the new version.
    user.token_version += 1
    audit(session, action="user.password_set", actor=user, target=user.email)
    await session.commit()
    return user


async def load_user_with_memberships(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.scalar(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.memberships).selectinload(Membership.organization))
    )
    assert user is not None
    return user


async def get_or_create_user(
    session: AsyncSession, *, email: str, full_name: str, password: str | None, temporary: bool = False
) -> User:
    email = normalize_email(email)
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None:
        return user
    if not password:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{email} has no account yet; give an initial password (min 8 characters)",
        )
    user = User(email=email, full_name=full_name, password_hash=hash_password(password), must_change_password=temporary)
    session.add(user)
    await session.flush()
    return user


async def create_platform_admin(session: AsyncSession, *, email: str, password: str, full_name: str) -> User:
    """Create a platform admin, or promote an existing user. Safe to run again: an existing admin is left as is."""
    user = await get_or_create_user(session, email=email, full_name=full_name, password=password)
    if not user.is_platform_admin:
        if not user.password_hash:
            raise HTTPException(409, "Platform administrators need a password account.")
        user.token_version += 1
        user.is_platform_admin = True
        audit(session, action="platform_admin.granted", actor=None, target=user.email)
    await session.commit()
    return user


async def bootstrap_platform_admin(session: AsyncSession) -> User | None:
    """At startup: make sure SUPER_ADMIN_EMAIL is a platform admin (created with SUPER_ADMIN_PASSWORD if new)."""
    settings = get_settings()
    if not settings.super_admin_email:
        return None
    exists = await session.scalar(select(User).where(User.email == normalize_email(settings.super_admin_email)))
    if exists is None and len(settings.super_admin_password) < 12:
        logger.warning("SUPER_ADMIN_EMAIL is set but SUPER_ADMIN_PASSWORD is missing or under 12 characters; skipped")
        return None
    return await create_platform_admin(
        session, email=settings.super_admin_email, password=settings.super_admin_password, full_name="Platform Admin"
    )


# --- organizations ------------------------------------------------------------------------------------


async def create_org(session: AsyncSession, data: OrgCreate, actor: User) -> Organization:
    if await session.scalar(select(Organization).where(Organization.slug == data.slug)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Slug '{data.slug}' is taken")
    org = Organization(name=data.name, slug=data.slug, concurrency_limit=data.concurrency_limit)
    session.add(org)
    await session.flush()
    owner = await get_or_create_user(
        session, email=data.owner_email, full_name=data.owner_full_name, password=data.owner_password
    )
    session.add(Membership(user_id=owner.id, org_id=org.id, role=Role.OWNER))
    audit(session, action="org.created", actor=actor, org_id=org.id, target=org.slug)
    await session.commit()
    await session.refresh(org)
    return org


async def list_orgs_for(session: AsyncSession, user: User) -> list[Organization]:
    query = select(Organization).where(Organization.deleted_at.is_(None)).order_by(Organization.created_at.desc())
    if not user.is_platform_admin:
        query = query.join(Membership).where(Membership.user_id == user.id)
    return list(await session.scalars(query))


async def update_org(session: AsyncSession, org: Organization, data: OrgUpdate, actor: User) -> Organization:
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(org, field, value)
    audit(session, action="org.updated", actor=actor, org_id=org.id, target=org.slug, details=changes)
    await session.commit()
    await session.refresh(org)
    return org


# --- members ------------------------------------------------------------------------------------------


async def list_members(session: AsyncSession, org_id: uuid.UUID) -> list[Membership]:
    rows = await session.scalars(
        select(Membership)
        .where(Membership.org_id == org_id)
        .options(selectinload(Membership.user))
        .order_by(Membership.created_at)
    )
    return list(rows)


def _check_can_assign(actor_role: Role, role: Role) -> None:
    if role not in ASSIGNABLE_ROLES.get(actor_role, set()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{actor_role} cannot assign the {role} role")


async def _owner_count(session: AsyncSession, org_id: uuid.UUID) -> int:
    return (
        await session.scalar(select(func.count()).where(Membership.org_id == org_id, Membership.role == Role.OWNER))
        or 0
    )


async def add_member(
    session: AsyncSession, org: Organization, data: MemberCreate, actor: User, actor_role: Role
) -> Membership:
    _check_can_assign(actor_role, data.role)
    user = await get_or_create_user(
        session, email=data.email, full_name=data.full_name, password=data.password, temporary=True
    )
    existing = await session.scalar(
        select(Membership).where(Membership.org_id == org.id, Membership.user_id == user.id)
    )
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{user.email} is already a member")
    membership = Membership(user_id=user.id, org_id=org.id, role=data.role)
    session.add(membership)
    audit(
        session,
        action="member.added",
        actor=actor,
        org_id=org.id,
        target=user.email,
        details={"role": data.role},
    )
    await session.commit()
    await session.refresh(membership, ["user"])
    return membership


async def _get_membership(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    membership = await session.scalar(
        select(Membership)
        .where(Membership.org_id == org_id, Membership.user_id == user_id)
        .options(selectinload(Membership.user))
    )
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    return membership


async def change_member_role(
    session: AsyncSession, org: Organization, user_id: uuid.UUID, role: Role, actor: User, actor_role: Role
) -> Membership:
    membership = await _get_membership(session, org.id, user_id)
    _check_can_assign(actor_role, membership.role)  # may the actor touch this member at all?
    _check_can_assign(actor_role, role)
    if membership.role == Role.OWNER and role != Role.OWNER and await _owner_count(session, org.id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "An organization needs at least one owner")
    old = membership.role
    membership.role = role
    audit(
        session,
        action="member.role_changed",
        actor=actor,
        org_id=org.id,
        target=membership.user.email,
        details={"from": old, "to": role},
    )
    await session.commit()
    return membership


async def remove_member(
    session: AsyncSession, org: Organization, user_id: uuid.UUID, actor: User, actor_role: Role
) -> None:
    membership = await _get_membership(session, org.id, user_id)
    _check_can_assign(actor_role, membership.role)
    if membership.role == Role.OWNER and await _owner_count(session, org.id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "An organization needs at least one owner")
    email = membership.user.email
    await session.delete(membership)
    audit(session, action="member.removed", actor=actor, org_id=org.id, target=email)
    await session.commit()


# --- api keys -----------------------------------------------------------------------------------------


async def create_api_key(
    session: AsyncSession, org: Organization, data: ApiKeyCreate, actor: User
) -> tuple[ApiKey, str]:
    full_key, lookup, key_hash = generate_api_key()
    key = ApiKey(
        org_id=org.id,
        name=data.name,
        lookup=lookup,
        key_hash=key_hash,
        scopes=data.scopes,
        created_by=actor.id,
    )
    session.add(key)
    audit(session, action="api_key.created", actor=actor, org_id=org.id, target=f"{data.name} ({lookup})")
    await session.commit()
    await session.refresh(key)
    return key, full_key


async def list_api_keys(session: AsyncSession, org_id: uuid.UUID) -> list[ApiKey]:
    rows = await session.scalars(select(ApiKey).where(ApiKey.org_id == org_id).order_by(ApiKey.created_at.desc()))
    return list(rows)


async def revoke_api_key(session: AsyncSession, org: Organization, key_id: uuid.UUID, actor: User) -> ApiKey:
    key = await session.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.org_id == org.id))
    if key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        audit(session, action="api_key.revoked", actor=actor, org_id=org.id, target=f"{key.name} ({key.lookup})")
        await session.commit()
        await session.refresh(key)
    return key


async def list_audit_logs(session: AsyncSession, org_id: uuid.UUID, limit: int) -> list[AuditLog]:
    rows = await session.scalars(
        select(AuditLog).where(AuditLog.org_id == org_id).order_by(AuditLog.created_at.desc()).limit(limit)
    )
    return list(rows)
