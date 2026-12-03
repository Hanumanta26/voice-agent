"""Platform admin console: monitoring and control across every organization. Platform admins only."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from app.api.deps import PlatformAdmin, SessionDep
from app.core import ratelimit
from app.models.call import CallDirection, CallStatus
from app.models.campaign import CampaignStatus
from app.models.tenancy import OrgStatus
from app.schemas.admin import (
    AdminCall,
    AdminCampaign,
    AdminOrgDetail,
    AdminOrgRow,
    AdminUserCreate,
    AdminUserDetail,
    AdminUserRow,
    AuditPage,
    AuthEventPage,
    CallPage,
    HealthOut,
    LiveCallsOut,
    OrgDelete,
    OverviewOut,
    PlatformAdminChange,
    QualityOut,
    Reason,
    TempPassword,
    UserPage,
)
from app.schemas.tenancy import OrgOut
from app.services import admin_accounts as accounts
from app.services import admin_monitoring as monitoring
from app.services.calls import cancel_call, get_call_any_org
from app.services.tenancy import audit

router = APIRouter(prefix="/admin", tags=["platform admin"])


def _ip(request: Request) -> str:
    return ratelimit.client_ip(request)


# --- monitoring ---------------------------------------------------------------------------------------


@router.get("/overview", response_model=OverviewOut)
async def overview(session: SessionDep, admin: PlatformAdmin) -> OverviewOut:
    """Command center: live calls, the last 24 hours against the 24 before, busiest organizations, what needs a look."""
    return await monitoring.overview(session)


@router.get("/health", response_model=HealthOut)
async def health(session: SessionDep, admin: PlatformAdmin) -> HealthOut:
    """Checks every dependency the calling service needs, with response times."""
    return await monitoring.health(session)


@router.get("/live-calls", response_model=LiveCallsOut)
async def live_calls(session: SessionDep, admin: PlatformAdmin) -> LiveCallsOut:
    """Every call not yet finished, across all organizations, with each organization's line usage."""
    return await monitoring.live_calls(session)


@router.get("/calls", response_model=CallPage)
async def call_log(
    session: SessionDep,
    admin: PlatformAdmin,
    org_id: uuid.UUID | None = None,
    call_status: Annotated[CallStatus | None, Query(alias="status")] = None,
    direction: CallDirection | None = None,
    days: Annotated[int, Query(ge=1, le=365)] = 7,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CallPage:
    """Calls across all organizations. Phone numbers are masked to their last 4 digits."""
    return await monitoring.call_log(
        session, org_id=org_id, status=call_status, direction=direction, days=days, limit=limit, offset=offset
    )


@router.post("/calls/{call_id}/hangup", response_model=AdminCall)
async def hangup(
    call_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminCall:
    """Force a call to end (removes everyone from its room). The reason is kept in the audit log."""
    call = await get_call_any_org(session, call_id)
    audit(
        session,
        action="admin.call_hangup",
        actor=admin,
        org_id=call.org_id,
        target=str(call.id),
        reason=body.reason,
        ip=_ip(request),
        details={"status_before": call.status.value},
    )
    call = await cancel_call(session, call, end_reason="admin_hangup")
    return await monitoring.one_call(session, call)


@router.get("/quality", response_model=QualityOut)
async def quality(
    session: SessionDep,
    admin: PlatformAdmin,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    org_id: uuid.UUID | None = None,
    include_web: bool = False,
) -> QualityOut:
    """How the calls sound: reply latency per turn, outcomes, failure reasons, agent join time, worst agents."""
    return await monitoring.quality(session, days=days, org_id=org_id, include_web=include_web)


# --- organizations ------------------------------------------------------------------------------------


@router.get("/orgs", response_model=list[AdminOrgRow])
async def list_orgs(
    session: SessionDep,
    admin: PlatformAdmin,
    q: str | None = None,
    org_status: Annotated[OrgStatus | None, Query(alias="status")] = None,
    deleted: bool = False,
) -> list[AdminOrgRow]:
    """Every organization with its size, activity, spend and health."""
    return await accounts.list_orgs(session, q=q, status_=org_status, deleted=deleted)


@router.get("/orgs/{org_id}", response_model=AdminOrgDetail)
async def org_detail(org_id: uuid.UUID, session: SessionDep, admin: PlatformAdmin) -> AdminOrgDetail:
    """Org 360: everything about one customer on one page."""
    return await accounts.org_detail(session, org_id)


@router.delete("/orgs/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_org(
    org_id: uuid.UUID, body: OrgDelete, request: Request, session: SessionDep, admin: PlatformAdmin
) -> None:
    """Soft delete: hidden and suspended at once, erased for good after 30 days unless restored."""
    await accounts.soft_delete_org(session, org_id, body.confirm_slug, body.reason, admin, _ip(request))


@router.post("/orgs/{org_id}/restore", response_model=OrgOut)
async def restore_org(org_id: uuid.UUID, request: Request, session: SessionDep, admin: PlatformAdmin) -> OrgOut:
    """Bring back a deleted organization (it stays suspended until activated)."""
    return OrgOut.model_validate(await accounts.restore_org(session, org_id, admin, _ip(request)))


# --- users --------------------------------------------------------------------------------------------


@router.get("/users", response_model=UserPage)
async def list_users(
    session: SessionDep,
    admin: PlatformAdmin,
    q: str | None = None,
    filter: Annotated[str | None, Query(pattern="^(admins|disabled|locked|must_change)$")] = None,  # noqa: A002
    org_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserPage:
    """Every user across all organizations."""
    return await accounts.list_users(session, q=q, filter_=filter, org_id=org_id, limit=limit, offset=offset)


@router.post("/users", response_model=TempPassword, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminUserCreate, request: Request, session: SessionDep, admin: PlatformAdmin
) -> TempPassword:
    """Create a user with a one-time password (shown once). They must choose their own at the first sign-in."""
    return await accounts.create_user(session, body, admin, _ip(request))


@router.get("/users/{user_id}", response_model=AdminUserDetail)
async def user_detail(user_id: uuid.UUID, session: SessionDep, admin: PlatformAdmin) -> AdminUserDetail:
    return await accounts.user_detail(session, user_id)


async def _user_action(
    user_id: uuid.UUID, action: str, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow | TempPassword:
    return await accounts.user_action(session, user_id, action, admin, body.reason, _ip(request))


@router.post("/users/{user_id}/disable", response_model=AdminUserRow)
async def disable_user(
    user_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow | TempPassword:
    """Block sign-in and end every session of this user."""
    return await _user_action(user_id, "disable", body, request, session, admin)


@router.post("/users/{user_id}/enable", response_model=AdminUserRow)
async def enable_user(
    user_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow | TempPassword:
    return await _user_action(user_id, "enable", body, request, session, admin)


@router.post("/users/{user_id}/unlock", response_model=AdminUserRow)
async def unlock_user(
    user_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow | TempPassword:
    """Clear a lock set after too many failed sign-ins."""
    return await _user_action(user_id, "unlock", body, request, session, admin)


@router.post("/users/{user_id}/sign-out", response_model=AdminUserRow)
async def sign_out_user(
    user_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow | TempPassword:
    """End every session of this user on every device."""
    return await _user_action(user_id, "sign_out", body, request, session, admin)


@router.post("/users/{user_id}/reset-password", response_model=TempPassword)
async def reset_password(
    user_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow | TempPassword:
    """Set a one-time password (shown once) and end every session. The user must choose a new one at sign-in."""
    return await _user_action(user_id, "reset_password", body, request, session, admin)


@router.put("/users/{user_id}/platform-admin", response_model=AdminUserRow)
async def set_platform_admin(
    user_id: uuid.UUID, body: PlatformAdminChange, request: Request, session: SessionDep, admin: PlatformAdmin
) -> AdminUserRow:
    """Grant or remove platform admin access. The last active admin cannot be removed."""
    return await accounts.set_platform_admin(session, user_id, body.is_platform_admin, admin, body.reason, _ip(request))


# --- audit --------------------------------------------------------------------------------------------


@router.get("/audit-logs", response_model=AuditPage)
async def audit_logs(
    session: SessionDep,
    admin: PlatformAdmin,
    org_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    action: str | None = None,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditPage:
    """Who changed what, across the platform. `action` matches a prefix, e.g. "user." or "org."."""
    return await accounts.audit_logs(
        session, org_id=org_id, actor_id=actor_id, action=action, days=days, limit=limit, offset=offset
    )


@router.get("/auth-events", response_model=AuthEventPage)
async def auth_events(
    session: SessionDep,
    admin: PlatformAdmin,
    email: str | None = None,
    ok: bool | None = None,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuthEventPage:
    """Sign-in attempts: who, from where, and why a failure failed."""
    return await accounts.auth_events(session, email=email, ok=ok, days=days, limit=limit, offset=offset)


# --- campaigns ----------------------------------------------------------------------------------------


@router.get("/campaigns", response_model=list[AdminCampaign])
async def list_campaigns(
    session: SessionDep,
    admin: PlatformAdmin,
    campaign_status: Annotated[CampaignStatus | None, Query(alias="status")] = None,
) -> list[AdminCampaign]:
    """Campaigns across all organizations with their progress."""
    return await accounts.list_campaigns(session, status_=campaign_status)


@router.post("/campaigns/{campaign_id}/pause", status_code=status.HTTP_204_NO_CONTENT)
async def pause_campaign(
    campaign_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> None:
    """Emergency brake: stop dialling (calls already running finish)."""
    await accounts.campaign_action(session, campaign_id, "pause", admin, body.reason, _ip(request))


@router.post("/campaigns/{campaign_id}/resume", status_code=status.HTTP_204_NO_CONTENT)
async def resume_campaign(
    campaign_id: uuid.UUID, body: Reason, request: Request, session: SessionDep, admin: PlatformAdmin
) -> None:
    await accounts.campaign_action(session, campaign_id, "resume", admin, body.reason, _ip(request))
