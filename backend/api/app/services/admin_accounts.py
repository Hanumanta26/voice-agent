"""Platform admin: organizations, users, the audit log and campaigns across every organization."""

import uuid
from collections import defaultdict
from datetime import timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import utcnow
from app.core.security import generate_temp_password, hash_password
from app.models.agent import Agent
from app.models.call import FINAL_STATUSES, Call, CallDirection, CallMetrics, CallStatus
from app.models.campaign import Campaign, CampaignStatus, Contact, ContactStatus
from app.models.phone_number import PhoneNumber
from app.models.tenancy import ApiKey, AuditLog, AuthEvent, Membership, Organization, OrgStatus, User
from app.models.usage import UsageRecord
from app.models.webhook import DeliveryStatus, Webhook, WebhookDelivery
from app.schemas.admin import (
    AdminCampaign,
    AdminOrgDetail,
    AdminOrgRow,
    AdminUserCreate,
    AdminUserDetail,
    AdminUserRow,
    AuditPage,
    AuditRow,
    AuthEventPage,
    AuthEventRow,
    OrgAgentRow,
    OrgCampaignRow,
    OrgMemberRow,
    OrgNumberRow,
    TempPassword,
    UsageDay,
    UserOrgRef,
    UserPage,
)
from app.services.admin_monitoring import aware
from app.services.campaigns import change_state
from app.services.tenancy import audit, normalize_email
from app.utils.stats import percentile

PURGE_AFTER_DAYS = 30


def _counts(rows: Any) -> dict[Any, Any]:
    return {k: v for k, v in rows}


# --- organizations ------------------------------------------------------------------------------------


async def _org_rows(session: AsyncSession, orgs: list[Organization]) -> list[AdminOrgRow]:
    if not orgs:
        return []
    ids = [o.id for o in orgs]
    now = utcnow()
    month = now - timedelta(days=30)
    week = now - timedelta(days=7)

    def grouped(col: Any, *where: Any) -> Any:
        return select(col, func.count()).where(col.in_(ids), *where).group_by(col)

    members = _counts(await session.execute(grouped(Membership.org_id)))
    agents = _counts(await session.execute(grouped(Agent.org_id)))
    numbers = _counts(await session.execute(grouped(PhoneNumber.org_id)))
    live = _counts(await session.execute(grouped(Call.org_id, Call.status.notin_(FINAL_STATUSES))))
    calls_30d = _counts(
        await session.execute(grouped(Call.org_id, Call.created_at >= month, Call.direction != CallDirection.WEB))
    )
    finished_7d = _counts(
        await session.execute(
            grouped(
                Call.org_id,
                Call.created_at >= week,
                Call.status.in_(FINAL_STATUSES),
                Call.direction != CallDirection.WEB,
            )
        )
    )
    failed_7d = _counts(
        await session.execute(
            grouped(
                Call.org_id,
                Call.created_at >= week,
                Call.status == CallStatus.FAILED,
                Call.direction != CallDirection.WEB,
            )
        )
    )
    last_call = {
        k: v
        for k, v in await session.execute(
            select(Call.org_id, func.max(Call.created_at)).where(Call.org_id.in_(ids)).group_by(Call.org_id)
        )
    }
    usage = {
        k: (float(m or 0), float(c or 0))
        for k, m, c in await session.execute(
            select(
                UsageRecord.org_id,
                func.sum(UsageRecord.minutes),
                func.sum(
                    UsageRecord.stt_cost + UsageRecord.llm_cost + UsageRecord.tts_cost + UsageRecord.telephony_cost
                ),
            )
            .where(UsageRecord.org_id.in_(ids), UsageRecord.created_at >= month)
            .group_by(UsageRecord.org_id)
        )
    }
    out = []
    for o in orgs:
        finished = finished_7d.get(o.id, 0)
        out.append(
            AdminOrgRow(
                id=o.id,
                name=o.name,
                slug=o.slug,
                status=o.status,
                concurrency_limit=o.concurrency_limit,
                retention_days=o.retention_days,
                created_at=o.created_at,
                deleted_at=o.deleted_at,
                members=members.get(o.id, 0),
                agents=agents.get(o.id, 0),
                numbers=numbers.get(o.id, 0),
                live_calls=live.get(o.id, 0),
                calls_30d=calls_30d.get(o.id, 0),
                minutes_30d=round(usage.get(o.id, (0.0, 0.0))[0], 1),
                cost_30d=round(usage.get(o.id, (0.0, 0.0))[1], 2),
                failure_rate_7d=round(failed_7d.get(o.id, 0) / finished, 4) if finished else None,
                last_call_at=last_call.get(o.id),
            )
        )
    return out


async def list_orgs(
    session: AsyncSession, *, q: str | None, status_: OrgStatus | None, deleted: bool
) -> list[AdminOrgRow]:
    query = select(Organization).order_by(Organization.created_at.desc())
    query = query.where(Organization.deleted_at.isnot(None) if deleted else Organization.deleted_at.is_(None))
    if status_:
        query = query.where(Organization.status == status_)
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(Organization.name).like(like), func.lower(Organization.slug).like(like)))
    return await _org_rows(session, list(await session.scalars(query.limit(1000))))


async def get_org(session: AsyncSession, org_id: uuid.UUID) -> Organization:
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return org


async def org_detail(session: AsyncSession, org_id: uuid.UUID) -> AdminOrgDetail:
    org = await get_org(session, org_id)
    (row,) = await _org_rows(session, [org])
    now = utcnow()
    month = now - timedelta(days=30)

    # Usage per day: calls from the calls table, minutes and cost from usage records.
    by_day: dict[str, UsageDay] = {}
    for created, started in await session.execute(
        select(Call.created_at, Call.started_at).where(
            Call.org_id == org_id, Call.created_at >= month, Call.direction != CallDirection.WEB
        )
    ):
        day = aware(created).date().isoformat()
        d = by_day.setdefault(day, UsageDay(day=day, calls=0, connected=0, minutes=0, cost_usd=0))
        d.calls += 1
        d.connected += int(started is not None)
    for created, minutes, cost in await session.execute(
        select(
            UsageRecord.created_at,
            UsageRecord.minutes,
            UsageRecord.stt_cost + UsageRecord.llm_cost + UsageRecord.tts_cost + UsageRecord.telephony_cost,
        ).where(UsageRecord.org_id == org_id, UsageRecord.created_at >= month)
    ):
        day = aware(created).date().isoformat()
        d = by_day.setdefault(day, UsageDay(day=day, calls=0, connected=0, minutes=0, cost_usd=0))
        d.minutes = round(d.minutes + minutes, 2)
        d.cost_usd = round(d.cost_usd + cost, 4)

    memberships = list(
        await session.scalars(
            select(Membership)
            .where(Membership.org_id == org_id)
            .options(selectinload(Membership.user))
            .order_by(Membership.created_at)
        )
    )
    agents = list(await session.scalars(select(Agent).where(Agent.org_id == org_id).order_by(Agent.created_at)))
    agent_calls: dict[uuid.UUID, list[CallStatus]] = defaultdict(list)
    for agent_id, st in await session.execute(
        select(Call.agent_id, Call.status).where(Call.org_id == org_id, Call.created_at >= month)
    ):
        if agent_id:
            agent_calls[agent_id].append(st)
    turns: dict[uuid.UUID, list[float]] = defaultdict(list)
    all_turns: list[float] = []
    for agent_id, samples in await session.execute(
        select(CallMetrics.agent_id, CallMetrics.reply_samples).where(
            CallMetrics.org_id == org_id, CallMetrics.created_at >= month
        )
    ):
        all_turns.extend(samples or [])
        if agent_id:
            turns[agent_id].extend(samples or [])

    def agent_failure(statuses: list[CallStatus]) -> float | None:
        finished = [s for s in statuses if s in FINAL_STATUSES]
        return round(sum(1 for s in finished if s == CallStatus.FAILED) / len(finished), 4) if finished else None

    numbers = list(await session.scalars(select(PhoneNumber).where(PhoneNumber.org_id == org_id)))
    agent_name = {a.id: a.name for a in agents}
    campaigns = list(
        await session.scalars(
            select(Campaign).where(Campaign.org_id == org_id).order_by(Campaign.created_at.desc()).limit(20)
        )
    )
    hooks = await session.scalar(select(func.count()).select_from(Webhook).where(Webhook.org_id == org_id)) or 0
    hook_failures = (
        await session.scalar(
            select(func.count())
            .select_from(WebhookDelivery)
            .where(
                WebhookDelivery.org_id == org_id,
                WebhookDelivery.status == DeliveryStatus.FAILED,
                WebhookDelivery.created_at >= now - timedelta(days=7),
            )
        )
        or 0
    )
    keys = (
        await session.scalar(
            select(func.count()).select_from(ApiKey).where(ApiKey.org_id == org_id, ApiKey.revoked_at.is_(None))
        )
        or 0
    )
    audit_page = await audit_logs(session, org_id=org_id, actor_id=None, action=None, days=365, limit=20, offset=0)
    return AdminOrgDetail(
        **row.model_dump(),
        notes=org.notes,
        webhook_count=hooks,
        webhook_failures_7d=hook_failures,
        api_keys_active=keys,
        p95_reply_ms_30d=percentile(all_turns, 0.95),
        usage=sorted(by_day.values(), key=lambda d: d.day),
        members_list=[
            OrgMemberRow(
                user_id=m.user_id,
                email=m.user.email,
                full_name=m.user.full_name,
                role=m.role,
                is_active=m.user.is_active,
                last_login_at=m.user.last_login_at,
            )
            for m in memberships
        ],
        agents_list=[
            OrgAgentRow(
                id=a.id,
                name=a.name,
                calls_30d=len(agent_calls.get(a.id, [])),
                p95_reply_ms=percentile(turns.get(a.id, []), 0.95),
                failure_rate=agent_failure(agent_calls.get(a.id, [])),
            )
            for a in agents
        ],
        numbers_list=[
            OrgNumberRow(
                id=n.id, e164=n.e164, agent_name=agent_name.get(n.inbound_agent_id) if n.inbound_agent_id else None
            )
            for n in numbers
        ],
        campaigns_list=[OrgCampaignRow(id=c.id, name=c.name, status=c.status) for c in campaigns],
        recent_audit=audit_page.items,
    )


async def soft_delete_org(
    session: AsyncSession, org_id: uuid.UUID, confirm_slug: str, reason: str, actor: User, ip: str | None
) -> None:
    org = await get_org(session, org_id)
    if org.deleted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization is already deleted")
    if confirm_slug != org.slug:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Type the organization's slug to confirm")
    org.deleted_at = utcnow()
    org.status = OrgStatus.SUSPENDED
    # Stop anything still dialling.
    for c in await session.scalars(
        select(Campaign).where(Campaign.org_id == org.id, Campaign.status == CampaignStatus.RUNNING)
    ):
        c.status = CampaignStatus.PAUSED
    audit(
        session,
        action="org.deleted",
        actor=actor,
        org_id=org.id,
        target=org.slug,
        reason=reason,
        ip=ip,
        details={"purge_after_days": PURGE_AFTER_DAYS},
    )
    await session.commit()


async def restore_org(session: AsyncSession, org_id: uuid.UUID, actor: User, ip: str | None) -> Organization:
    org = await get_org(session, org_id)
    if org.deleted_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization is not deleted")
    org.deleted_at = None
    # Stays suspended: an admin activates it on purpose once it is back.
    audit(session, action="org.restored", actor=actor, org_id=org.id, target=org.slug, ip=ip)
    await session.commit()
    await session.refresh(org)
    return org


async def purge_deleted_orgs(session: AsyncSession) -> int:
    """Erase organizations deleted more than PURGE_AFTER_DAYS ago, with everything they own (FK cascades)."""
    from app.models.tenancy import Plan

    cutoff = utcnow() - timedelta(days=PURGE_AFTER_DAYS)
    expired = await session.scalars(
        select(Organization)
        .where(Organization.plan == Plan.TRIAL, Organization.deleted_at.is_(None), Organization.trial_ends_at < cutoff)
        .with_for_update(skip_locked=True)
    )
    for org in expired:
        org.deleted_at = utcnow()
        org.status = OrgStatus.SUSPENDED
        audit(session, action="trial.expired_deleted", actor=None, org_id=org.id)
    await session.commit()
    orgs = list(await session.scalars(select(Organization).where(Organization.deleted_at < cutoff).limit(20)))
    for org in orgs:
        audit(session, action="org.purged", actor=None, target=org.slug, details={"org_id": str(org.id)})
        await session.execute(delete(Organization).where(Organization.id == org.id))
    if orgs:
        await session.commit()
    return len(orgs)


# --- users --------------------------------------------------------------------------------------------


def _user_row(u: User) -> AdminUserRow:
    now = utcnow()
    return AdminUserRow(
        id=u.id,
        email=u.email,
        sign_in_method=("Google and password" if u.identities else "Password") if u.password_hash else "Google",
        full_name=u.full_name,
        is_platform_admin=u.is_platform_admin,
        is_active=u.is_active,
        locked=u.locked_until is not None and aware(u.locked_until) > now,
        must_change_password=u.must_change_password,
        last_login_at=u.last_login_at,
        created_at=u.created_at,
        orgs=[
            UserOrgRef(id=m.organization.id, name=m.organization.name, role=m.role)
            for m in u.memberships
            if m.organization.deleted_at is None
        ],
    )


def _with_orgs() -> Any:
    return selectinload(User.memberships).selectinload(Membership.organization)


async def list_users(
    session: AsyncSession, *, q: str | None, filter_: str | None, org_id: uuid.UUID | None, limit: int, offset: int
) -> UserPage:
    where: list[Any] = []
    if q:
        like = f"%{q.strip().lower()}%"
        where.append(or_(func.lower(User.email).like(like), func.lower(User.full_name).like(like)))
    if filter_ == "admins":
        where.append(User.is_platform_admin.is_(True))
    elif filter_ == "disabled":
        where.append(User.is_active.is_(False))
    elif filter_ == "locked":
        where.append(User.locked_until > utcnow())
    elif filter_ == "must_change":
        where.append(User.must_change_password.is_(True))
    if org_id:
        where.append(User.id.in_(select(Membership.user_id).where(Membership.org_id == org_id)))
    total = await session.scalar(select(func.count()).select_from(User).where(*where)) or 0
    users = await session.scalars(
        select(User)
        .where(*where)
        .options(_with_orgs(), selectinload(User.identities))
        .order_by(User.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return UserPage(items=[_user_row(u) for u in users], total=total)


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.scalar(
        select(User).where(User.id == user_id).options(_with_orgs(), selectinload(User.identities))
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user


async def user_detail(session: AsyncSession, user_id: uuid.UUID) -> AdminUserDetail:
    user = await get_user(session, user_id)
    sign_ins = await session.scalars(
        select(AuthEvent).where(AuthEvent.user_id == user.id).order_by(AuthEvent.created_at.desc()).limit(20)
    )
    actions = await audit_logs(session, org_id=None, actor_id=user.id, action=None, days=365, limit=20, offset=0)
    return AdminUserDetail(
        **_user_row(user).model_dump(),
        failed_logins=user.failed_logins,
        locked_until=user.locked_until,
        sign_ins=[AuthEventRow.model_validate(e, from_attributes=True) for e in sign_ins],
        actions=actions.items,
    )


async def _admin_count(session: AsyncSession) -> int:
    return (
        await session.scalar(
            select(func.count()).select_from(User).where(User.is_platform_admin.is_(True), User.is_active.is_(True))
        )
        or 0
    )


async def create_user(session: AsyncSession, body: AdminUserCreate, actor: User, ip: str | None) -> TempPassword:
    email = normalize_email(body.email)
    if await session.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{email} already has an account")
    if bool(body.org_id) != bool(body.role):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give both an organization and a role, or neither")
    if not body.is_platform_admin and not body.org_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A user needs an organization unless they are a platform admin"
        )
    temp = generate_temp_password()
    user = User(
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(temp),
        is_platform_admin=body.is_platform_admin,
        must_change_password=True,
    )
    session.add(user)
    await session.flush()
    if body.org_id and body.role:
        org = await get_org(session, body.org_id)
        session.add(Membership(user_id=user.id, org_id=org.id, role=body.role))
    audit(
        session,
        action="user.created",
        actor=actor,
        org_id=body.org_id,
        target=email,
        ip=ip,
        details={"platform_admin": body.is_platform_admin, "role": body.role},
    )
    await session.commit()
    return TempPassword(user=_user_row(await get_user(session, user.id)), temp_password=temp)


async def user_action(
    session: AsyncSession, user_id: uuid.UUID, action: str, actor: User, reason: str, ip: str | None
) -> AdminUserRow | TempPassword:
    """disable | enable | unlock | sign_out | reset_password."""
    user = await get_user(session, user_id)
    if user.id == actor.id and action in ("disable", "reset_password"):
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot do this to your own account")
    temp: str | None = None
    if action == "disable":
        if user.is_platform_admin and user.is_active and await _admin_count(session) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "This is the last active platform admin")
        user.is_active = False
        user.token_version += 1
    elif action == "enable":
        user.is_active = True
    elif action == "unlock":
        user.locked_until = None
        user.failed_logins = 0
    elif action == "sign_out":
        user.token_version += 1
    elif action == "reset_password":
        if user.password_hash is None:
            raise HTTPException(409, "This account signs in with Google.")
        temp = generate_temp_password()
        user.password_hash = hash_password(temp)
        user.must_change_password = True
        user.locked_until = None
        user.failed_logins = 0
        user.token_version += 1
    else:  # pragma: no cover - the router only passes known actions
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown action {action}")
    audit(session, action=f"user.{action}", actor=actor, target=user.email, reason=reason, ip=ip)
    await session.commit()
    row = _user_row(await get_user(session, user.id))
    return TempPassword(user=row, temp_password=temp) if temp else row


async def set_platform_admin(
    session: AsyncSession, user_id: uuid.UUID, value: bool, actor: User, reason: str, ip: str | None
) -> AdminUserRow:
    user = await get_user(session, user_id)
    if value and not user.password_hash:
        raise HTTPException(409, "Platform administrators need a password account.")
    if user.is_platform_admin == value:
        return _user_row(user)
    if not value:
        if user.id == actor.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "You cannot remove your own platform admin access")
        if await _admin_count(session) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "This is the last active platform admin")
    user.is_platform_admin = value
    # Tokens issued with admin rights stop working at once.
    user.token_version += 1
    audit(
        session,
        action="platform_admin.granted" if value else "platform_admin.revoked",
        actor=actor,
        target=user.email,
        reason=reason,
        ip=ip,
    )
    await session.commit()
    return _user_row(await get_user(session, user.id))


# --- audit --------------------------------------------------------------------------------------------


async def audit_logs(
    session: AsyncSession,
    *,
    org_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    action: str | None,
    days: int,
    limit: int,
    offset: int,
) -> AuditPage:
    where: list[Any] = [AuditLog.created_at >= utcnow() - timedelta(days=days)]
    if org_id:
        where.append(AuditLog.org_id == org_id)
    if actor_id:
        where.append(AuditLog.actor_user_id == actor_id)
    if action:
        where.append(AuditLog.action.like(f"{action}%"))
    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*where)) or 0
    rows = (
        await session.execute(
            select(AuditLog, User.email, Organization.name)
            .outerjoin(User, User.id == AuditLog.actor_user_id)
            .outerjoin(Organization, Organization.id == AuditLog.org_id)
            .where(*where)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    actions = sorted(set(await session.scalars(select(AuditLog.action).distinct().limit(200))))
    return AuditPage(
        items=[
            AuditRow(
                id=a.id,
                org_id=a.org_id,
                org_name=org_name,
                actor_user_id=a.actor_user_id,
                actor_email=email,
                action=a.action,
                target=a.target,
                details=a.details or {},
                reason=a.reason or "",
                ip=a.ip,
                created_at=a.created_at,
            )
            for a, email, org_name in rows
        ],
        total=total,
        actions=actions,
    )


async def auth_events(
    session: AsyncSession, *, email: str | None, ok: bool | None, days: int, limit: int, offset: int
) -> AuthEventPage:
    now = utcnow()
    where: list[Any] = [AuthEvent.created_at >= now - timedelta(days=days)]
    if email:
        where.append(AuthEvent.email.like(f"%{email.strip().lower()}%"))
    if ok is not None:
        where.append(AuthEvent.ok.is_(ok))
    total = await session.scalar(select(func.count()).select_from(AuthEvent).where(*where)) or 0
    rows = await session.scalars(
        select(AuthEvent).where(*where).order_by(AuthEvent.created_at.desc()).limit(limit).offset(offset)
    )
    failed_24h = await session.scalar(
        select(func.count())
        .select_from(AuthEvent)
        .where(AuthEvent.ok.is_(False), AuthEvent.created_at >= now - timedelta(hours=24))
    )
    locked = await session.scalar(select(func.count()).select_from(User).where(User.locked_until > now))
    return AuthEventPage(
        items=[AuthEventRow.model_validate(e, from_attributes=True) for e in rows],
        total=total,
        failed_24h=failed_24h or 0,
        locked_now=locked or 0,
    )


# --- campaigns ----------------------------------------------------------------------------------------


async def list_campaigns(session: AsyncSession, *, status_: CampaignStatus | None) -> list[AdminCampaign]:
    query = (
        select(Campaign, Organization.name, Agent.name)
        .join(Organization, Organization.id == Campaign.org_id)
        .outerjoin(Agent, Agent.id == Campaign.agent_id)
        .order_by(Campaign.created_at.desc())
        .limit(300)
    )
    if status_:
        query = query.where(Campaign.status == status_)
    rows = (await session.execute(query)).all()
    ids = [c.id for c, _, _ in rows]
    progress: dict[uuid.UUID, dict[ContactStatus, int]] = defaultdict(dict)
    if ids:
        for cid, st, n in await session.execute(
            select(Contact.campaign_id, Contact.status, func.count())
            .where(Contact.campaign_id.in_(ids))
            .group_by(Contact.campaign_id, Contact.status)
        ):
            progress[cid][ContactStatus(st)] = n
    out = []
    for c, org_name, agent_name in rows:
        p = progress.get(c.id, {})
        out.append(
            AdminCampaign(
                id=c.id,
                org_id=c.org_id,
                org_name=org_name,
                name=c.name,
                status=c.status,
                agent_name=agent_name,
                total=sum(p.values()),
                pending=p.get(ContactStatus.PENDING, 0) + p.get(ContactStatus.CALLING, 0),
                done=sum(n for s, n in p.items() if s not in (ContactStatus.PENDING, ContactStatus.CALLING)),
                created_at=c.created_at,
                started_at=c.started_at,
            )
        )
    return out


async def campaign_action(
    session: AsyncSession, campaign_id: uuid.UUID, action: str, actor: User, reason: str, ip: str | None
) -> None:
    campaign = await session.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")
    audit(
        session,
        action=f"admin.campaign_{action}",
        actor=actor,
        org_id=campaign.org_id,
        target=campaign.name,
        reason=reason,
        ip=ip,
    )
    await change_state(session, campaign, "start" if action == "resume" else action, actor)
