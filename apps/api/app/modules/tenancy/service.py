import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import utcnow
from app.core.security import generate_api_key, hash_password, verify_password
from app.modules.tenancy.models import ApiKey, AuditLog, Membership, Organization, Role, User
from app.modules.tenancy.schemas import ApiKeyCreate, MemberCreate, OrgCreate, OrgUpdate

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
) -> None:
    session.add(
        AuditLog(
            org_id=org_id,
            actor_user_id=actor.id if actor else None,
            action=action,
            target=target,
            details=details or {},
        )
    )


def normalize_email(email: str) -> str:
    return email.strip().lower()


# --- users --------------------------------------------------------------------------------------------


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    user = await session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        return None
    return user


async def load_user_with_memberships(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.scalar(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.memberships).selectinload(Membership.organization))
    )
    assert user is not None
    return user


async def get_or_create_user(session: AsyncSession, *, email: str, full_name: str, password: str | None) -> User:
    email = normalize_email(email)
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None:
        return user
    if not password:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{email} has no account yet; give an initial password (min 8 characters)",
        )
    user = User(email=email, full_name=full_name, password_hash=hash_password(password))
    session.add(user)
    await session.flush()
    return user


async def create_platform_admin(session: AsyncSession, *, email: str, password: str, full_name: str) -> User:
    user = await get_or_create_user(session, email=email, full_name=full_name, password=password)
    user.is_platform_admin = True
    audit(session, action="platform_admin.granted", actor=None, target=user.email)
    await session.commit()
    return user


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
    query = select(Organization).order_by(Organization.created_at.desc())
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
    user = await get_or_create_user(session, email=data.email, full_name=data.full_name, password=data.password)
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
