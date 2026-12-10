"""Public demo admission and platform-admin trial operations."""

import hmac
import uuid
from datetime import datetime, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from app.api.deps import PlatformAdmin, SessionDep
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import utcnow
from app.models.agent import Agent
from app.models.call import Call
from app.models.tenancy import (
    AuditLog,
    Membership,
    Organization,
    OrgStatus,
    Plan,
    Role,
    TrialControls,
    User,
    UserIdentity,
)
from app.prompts.agent_templates import TEMPLATES
from app.schemas.agent import AgentCreate, TestCallOut
from app.services.agents import stage_agent
from app.services.calls import LIVE_STATUSES, cancel_call, start_test_call
from app.services.entitlements import day_seconds, denied
from app.services.tenancy import _aware, audit

router = APIRouter(tags=["trials"])
DEMO_ID = uuid.UUID("1dcd59eb-974e-47f7-9907-c663e5cf7bbc")
DEMO_AGENTS = {uuid.uuid5(DEMO_ID, item.id): item for item in TEMPLATES[:3]}


class DemoAgent(BaseModel):
    id: uuid.UUID
    name: str


class PublicOptions(BaseModel):
    signup: bool
    demo: bool
    site_key: str
    agents: list[DemoAgent]
    # Both are public (they appear in Google's sign-in URL); empty while Google is not fully configured.
    google_client_id: str = ""
    google_redirect_url: str = ""
    # Free call minutes each new Google sign-up receives.
    trial_minutes: int = 0


@router.get("/public/options")
async def public_options(session: SessionDep) -> PublicOptions:
    controls = await session.get(TrialControls, 1)
    enabled = bool(controls and controls.demo_open and controls.calls_enabled)
    s = get_settings()
    google = bool(s.google_client_id and s.google_client_secret and s.google_redirect_url)
    return PublicOptions(
        signup=bool(controls and controls.signup_open),
        demo=enabled,
        site_key=get_settings().turnstile_site_key if enabled else "",
        agents=[DemoAgent(id=k, name=v.name) for k, v in DEMO_AGENTS.items()],
        google_client_id=s.google_client_id if google else "",
        google_redirect_url=s.google_redirect_url if google else "",
        trial_minutes=(controls.free_seconds if controls else s.trial_seconds) // 60,
    )


class DemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: uuid.UUID
    turnstile_token: str = Field(min_length=1, max_length=2048)


async def verify_challenge(token: str, ip: str) -> None:
    secret = get_settings().turnstile_secret_key
    if not secret:
        raise HTTPException(503, "Demo verification is unavailable.")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            result = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={"secret": secret, "response": token, "remoteip": ip},
            )
            result.raise_for_status()
            verified = result.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Demo verification is unavailable.") from exc
    if not isinstance(verified, dict) or verified.get("success") is not True:
        raise HTTPException(403, "Complete the verification and try again.")


async def demo_agent(session: SessionDep, agent_id: uuid.UUID) -> Agent:
    # The caller holds the control row lock. First use seeds all three immutable demo identities atomically.
    org = await session.get(Organization, DEMO_ID)
    if org is None:
        org = Organization(id=DEMO_ID, name="Public demo", slug=f"demo-{DEMO_ID.hex}", plan=Plan.DEMO, retention_days=1)
        session.add(org)
        await session.flush()
        for key, template in DEMO_AGENTS.items():
            await stage_agent(
                session,
                org,
                AgentCreate(name=template.name, use_case=template.id, config=template.config),
                None,
                agent_id=key,
            )
    agent = await session.get(Agent, agent_id)
    if not agent or agent.org_id != DEMO_ID or org.plan != Plan.DEMO:
        raise HTTPException(503, "Demo agent unavailable.")
    return agent


@router.post("/public/demo-calls", response_model=TestCallOut, status_code=201)
async def demo_call(body: DemoRequest, request: Request, response: Response, session: SessionDep) -> TestCallOut:
    if body.agent_id not in DEMO_AGENTS:
        raise HTTPException(404, "Unknown demo agent")
    controls = await session.get(TrialControls, 1)
    if not controls or not controls.demo_open or not controls.calls_enabled:
        raise denied("DEMO_CLOSED", "Demo calls are currently closed.")
    ip = ratelimit.client_ip(request)
    await ratelimit.check(f"demo-attempt:{ip}", limit=30, window_s=60, shared=True)
    await verify_challenge(body.turnstile_token, ip)
    visitor = request.cookies.get("vap_demo") or uuid.uuid4().hex
    await session.refresh(controls, with_for_update=True)
    if not controls.demo_open or not controls.calls_enabled:
        raise denied("DEMO_CLOSED", "Demo calls are currently closed.")
    # The shared admission lock serializes these counts with the call insert. Failed starts use no daily allowance.
    secret = get_settings().jwt_secret.encode()
    quota = {
        key: hmac.digest(secret, value.encode(), "sha256").hex() for key, value in (("visitor", visitor), ("ip", ip))
    }
    active = (
        select(Call.id)
        .where(
            Call.org_id == DEMO_ID,
            Call.status.in_(LIVE_STATUSES),
            Call.metadata_["visitor"].as_string() == quota["visitor"],
        )
        .limit(1)
    )
    if await session.scalar(active):
        raise denied("CALL_ALREADY_RUNNING", "Finish your current demo call before starting another.", 409)
    for key, limit in (("visitor", 2), ("ip", 10)):
        recent = await session.scalar(
            select(func.count(Call.id)).where(
                Call.org_id == DEMO_ID,
                Call.created_at >= utcnow() - timedelta(days=1),
                Call.metadata_[key].as_string() == quota[key],
            )
        )
        if (recent or 0) >= limit:
            raise denied("DEMO_LIMIT", "The daily demo call allowance has been used.", 429)
    result = await start_test_call(session, await demo_agent(session, body.agent_id), None, demo_quota=quota)
    response.set_cookie(
        "vap_demo",
        visitor,
        max_age=86400,
        httponly=True,
        secure=get_settings().environment == "prod",
        samesite="lax",
        path="/",
    )
    return result


class TrialRow(BaseModel):
    id: uuid.UUID
    user: str
    name: str = ""
    workspace: str = ""
    google: bool = False
    last_login: datetime | None = None
    calls: int = 0
    created_at: datetime
    trial_ends_at: datetime | None
    seconds_used: int
    seconds_limit: int
    last_call: datetime | None
    status: OrgStatus
    # What the owner told us in the workspace form; empty until they fill it in.
    onboarded: bool = True
    use_case: str = ""
    company_size: str = ""
    business_description: str = ""
    website: str = ""
    job_title: str = ""
    phone: str = ""


class TrialsOverview(BaseModel):
    trials: list[TrialRow]
    signup: bool
    demo: bool
    calls_enabled: bool
    today_seconds: int
    cap_seconds: int
    demo_calls: int
    signups: int
    first_calls: int
    approvals: int
    free_minutes: int
    free_days: int


@router.get("/admin/trials")
async def overview(admin: PlatformAdmin, session: SessionDep) -> TrialsOverview:
    controls = await session.get(TrialControls, 1)
    last = (
        select(func.max(Call.created_at))
        .where(Call.org_id == Organization.id)
        .correlate(Organization)
        .scalar_subquery()
    )
    calls = (
        select(func.count(Call.id))
        .where(Call.org_id == Organization.id, Call.started_at.is_not(None))
        .correlate(Organization)
        .scalar_subquery()
    )
    google = (
        select(func.count(UserIdentity.id))
        .where(UserIdentity.user_id == User.id, UserIdentity.provider == "google")
        .correlate(User)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(Organization, User, last, calls, google)
        .join(Membership, Membership.org_id == Organization.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.role == Role.OWNER, Organization.plan == Plan.TRIAL, Organization.deleted_at.is_(None))
        .order_by(Organization.created_at.desc())
    )
    return TrialsOverview(
        trials=[
            TrialRow(
                id=o.id,
                user=u.email,
                name=u.full_name,
                workspace=o.name,
                google=bool(linked),
                last_login=u.last_login_at,
                calls=count or 0,
                created_at=o.created_at,
                trial_ends_at=o.trial_ends_at,
                seconds_used=o.trial_seconds_used,
                seconds_limit=o.trial_seconds_limit,
                last_call=at,
                status=o.status,
                onboarded=not o.needs_onboarding,
                use_case=o.use_case,
                company_size=o.company_size,
                business_description=o.business_description,
                website=o.website,
                job_title=u.job_title,
                phone=u.phone,
            )
            for o, u, at, count, linked in rows
        ],
        signup=bool(controls and controls.signup_open),
        demo=bool(controls and controls.demo_open),
        calls_enabled=bool(controls and controls.calls_enabled),
        today_seconds=await day_seconds(session),
        cap_seconds=get_settings().trial_daily_minutes_cap * 60,
        demo_calls=await session.scalar(select(func.count(Call.id)).where(Call.org_id == DEMO_ID)) or 0,
        signups=await session.scalar(
            select(func.count(UserIdentity.id)).where(UserIdentity.trial_started_at.is_not(None))
        )
        or 0,
        first_calls=await session.scalar(
            select(func.count(func.distinct(Call.org_id))).where(
                Call.reserved_s > 0, Call.org_id != DEMO_ID, Call.started_at.is_not(None)
            )
        )
        or 0,
        approvals=await session.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "trial.approve")) or 0,
        free_minutes=(controls.free_seconds if controls else get_settings().trial_seconds) // 60,
        free_days=controls.free_days if controls else get_settings().trial_days,
    )


class Switches(BaseModel):
    signup_enabled: bool | None = None
    demo_enabled: bool | None = None
    calls_enabled: bool | None = None
    # Free credit for future sign-ups. Workspaces that already exist keep what they were given.
    signup_seconds: int | None = Field(default=None, ge=0, le=86400)
    signup_days: int | None = Field(default=None, ge=1, le=365)
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


@router.patch("/admin/trials/controls", status_code=204)
async def switches(body: Switches, admin: PlatformAdmin, session: SessionDep, request: Request) -> None:
    controls = await session.get(TrialControls, 1, with_for_update=True)
    if not controls:
        raise HTTPException(503, "Trial control migration required.")
    changes = body.model_dump(exclude_none=True, exclude={"reason"})
    for key, value in changes.items():
        setattr(controls, key, value)
    audit(
        session,
        action="trial.controls",
        actor=admin,
        reason=body.reason,
        details=changes,
        ip=ratelimit.client_ip(request),
    )
    await session.commit()
    if body.calls_enabled is False:
        live = list(await session.scalars(select(Call).where(Call.reserved_s > 0, Call.status.in_(LIVE_STATUSES))))
        for call in live:
            try:
                await cancel_call(session, call, "trial_paused")
            except HTTPException:
                # The switch already blocks admission. The watchdog retries closing this room.
                await session.commit()


class TrialAction(BaseModel):
    """credit: add (or with a negative number take back) call seconds and/or days.
    block/unblock: stop or restore the workspace. approve: make it a customer with every feature."""

    action: Literal["credit", "extend", "block", "unblock", "approve"]
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")
    days: int = Field(default=0, ge=0, le=365)
    seconds: int = Field(default=0, ge=-86400, le=86400)

    @model_validator(mode="after")
    def something_to_add(self) -> "TrialAction":
        if self.action == "extend":  # Older name for credit.
            self.action = "credit"
        if self.action == "credit" and not (self.days or self.seconds):
            raise ValueError("Add minutes, days or both.")
        return self


@router.post("/admin/trials/{org_id}", status_code=204)
async def trial_action(
    org_id: uuid.UUID, body: TrialAction, request: Request, admin: PlatformAdmin, session: SessionDep
) -> None:
    org = await session.get(Organization, org_id, with_for_update=True)
    if not org or org.plan != Plan.TRIAL or org.deleted_at:
        raise HTTPException(404, "Trial not found")
    details: dict[str, object] = {}
    if body.action == "credit":
        if body.seconds < 0 and org.trial_seconds_limit + body.seconds < org.trial_seconds_used:
            raise HTTPException(400, "Credit cannot go below the minutes already used.")
        org.trial_seconds_limit += body.seconds
        if body.days:
            now = utcnow()
            org.trial_ends_at = max(now, _aware(org.trial_ends_at) if org.trial_ends_at else now) + timedelta(
                days=body.days
            )
        details = {"seconds": body.seconds, "days": body.days, "credit_s": org.trial_seconds_limit}
    elif body.action == "block":
        org.status = OrgStatus.SUSPENDED
    elif body.action == "unblock":
        org.status = OrgStatus.ACTIVE
    else:
        org.plan = Plan.CUSTOMER
        org.status = OrgStatus.ACTIVE
        org.trial_ends_at = None
    audit(
        session,
        action=f"trial.{body.action}",
        actor=admin,
        org_id=org.id,
        reason=body.reason,
        details=details,
        ip=ratelimit.client_ip(request),
    )
    await session.commit()
    if body.action == "block":
        live = list(await session.scalars(select(Call).where(Call.org_id == org.id, Call.status.in_(LIVE_STATUSES))))
        for call in live:
            try:
                await cancel_call(session, call, "trial_blocked")
            except HTTPException:
                await session.commit()


class CreditEvent(BaseModel):
    at: datetime
    action: str
    by: str
    reason: str
    seconds: int = 0
    days: int = 0


@router.get("/admin/trials/{org_id}/history")
async def trial_history(org_id: uuid.UUID, admin: PlatformAdmin, session: SessionDep) -> list[CreditEvent]:
    rows = await session.execute(
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.org_id == org_id, AuditLog.action.like("trial.%"))
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    )
    return [
        CreditEvent(
            at=a.created_at,
            action=a.action.removeprefix("trial."),
            by=email or "",
            reason=a.reason,
            seconds=int((a.details or {}).get("seconds") or 0),
            days=int((a.details or {}).get("days") or 0),
        )
        for a, email in rows
    ]
