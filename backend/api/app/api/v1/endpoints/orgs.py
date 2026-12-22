"""Organizations, their members, API keys and audit log."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import (
    CurrentUser,
    OrgContext,
    PlatformAdmin,
    SessionDep,
    require_customer,
    require_org_role,
)
from app.models.tenancy import Membership, Organization, Role
from app.schemas.tenancy import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyOut,
    AuditLogOut,
    MemberCreate,
    MemberOut,
    MemberUpdate,
    OnboardingIn,
    OnboardingOut,
    OrgCreate,
    OrgOut,
    OrgUpdate,
    RecordingUpdate,
    RetentionUpdate,
)
from app.services import onboarding
from app.services import tenancy as service

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
MemberManager = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN))]
KeyManager = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.DEVELOPER))]
Owner = Annotated[OrgContext, Depends(require_org_role(Role.OWNER))]


# --- organizations ------------------------------------------------------------------------------------

router = APIRouter(prefix="/orgs", tags=["organizations"])


@router.post("", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create_org(body: OrgCreate, session: SessionDep, admin: PlatformAdmin) -> OrgOut:
    return OrgOut.model_validate(await service.create_org(session, body, admin))


@router.get("", response_model=list[OrgOut])
async def list_orgs(session: SessionDep, user: CurrentUser) -> list[OrgOut]:
    return [OrgOut.model_validate(o) for o in await service.list_orgs_for(session, user)]


@router.get("/{org_id}", response_model=OrgOut)
async def get_org(ctx: AnyMember) -> OrgOut:
    return OrgOut.model_validate(ctx.org)


@router.post("/{org_id}/onboarding", response_model=OnboardingOut)
async def complete_onboarding(body: OnboardingIn, ctx: Owner, session: SessionDep) -> OnboardingOut:
    """The owner's one-time workspace form after sign-up. Returns the starter agent, ready for the playground."""
    if ctx.user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the workspace owner fills in this form.")
    agent = await onboarding.complete(session, ctx.org, ctx.user, body)
    return OnboardingOut(org=OrgOut.model_validate(ctx.org), agent_id=agent.id)


@router.patch("/{org_id}", response_model=OrgOut)
async def update_org(org_id: uuid.UUID, body: OrgUpdate, session: SessionDep, admin: PlatformAdmin) -> OrgOut:
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return OrgOut.model_validate(await service.update_org(session, org, body, admin))


@router.put("/{org_id}/retention", response_model=OrgOut)
async def set_retention(body: RetentionUpdate, ctx: MemberManager, session: SessionDep) -> OrgOut:
    """How long call content is kept. After this many days transcripts, recordings and full numbers are erased."""
    return OrgOut.model_validate(
        await service.update_org(session, ctx.org, OrgUpdate(retention_days=body.retention_days), ctx.user)
    )


@router.put("/{org_id}/recording", response_model=OrgOut)
async def set_recording(body: RecordingUpdate, ctx: MemberManager, session: SessionDep) -> OrgOut:
    """Turn call recording on or off for the whole workspace. Applies to calls that start afterwards."""
    return OrgOut.model_validate(
        await service.update_org(session, ctx.org, OrgUpdate(record_calls=body.record_calls), ctx.user)
    )


# --- members ------------------------------------------------------------------------------------------


def _member_out(m: Membership) -> MemberOut:
    return MemberOut(
        user_id=m.user_id, email=m.user.email, full_name=m.user.full_name, role=m.role, joined_at=m.created_at
    )


@router.get(
    "/{org_id}/members", response_model=list[MemberOut], tags=["members"], dependencies=[Depends(require_customer)]
)
async def list_members(ctx: AnyMember, session: SessionDep) -> list[MemberOut]:
    return [_member_out(m) for m in await service.list_members(session, ctx.org.id)]


@router.post(
    "/{org_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
    tags=["members"],
    dependencies=[Depends(require_customer)],
)
async def add_member(body: MemberCreate, ctx: MemberManager, session: SessionDep) -> MemberOut:
    return _member_out(await service.add_member(session, ctx.org, body, ctx.user, ctx.role))


@router.patch(
    "/{org_id}/members/{user_id}", response_model=MemberOut, tags=["members"], dependencies=[Depends(require_customer)]
)
async def change_member_role(
    user_id: uuid.UUID, body: MemberUpdate, ctx: MemberManager, session: SessionDep
) -> MemberOut:
    m = await service.change_member_role(session, ctx.org, user_id, body.role, ctx.user, ctx.role)
    return _member_out(m)


@router.delete(
    "/{org_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["members"],
    dependencies=[Depends(require_customer)],
)
async def remove_member(user_id: uuid.UUID, ctx: MemberManager, session: SessionDep) -> None:
    await service.remove_member(session, ctx.org, user_id, ctx.user, ctx.role)


# --- api keys -----------------------------------------------------------------------------------------


@router.get(
    "/{org_id}/api-keys", response_model=list[ApiKeyOut], tags=["api keys"], dependencies=[Depends(require_customer)]
)
async def list_api_keys(ctx: KeyManager, session: SessionDep) -> list[ApiKeyOut]:
    return [ApiKeyOut.model_validate(k) for k in await service.list_api_keys(session, ctx.org.id)]


@router.post(
    "/{org_id}/api-keys",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
    tags=["api keys"],
    dependencies=[Depends(require_customer)],
)
async def create_api_key(body: ApiKeyCreate, ctx: KeyManager, session: SessionDep) -> ApiKeyCreated:
    key, full_key = await service.create_api_key(session, ctx.org, body, ctx.user)
    return ApiKeyCreated(**ApiKeyOut.model_validate(key).model_dump(), key=full_key)


@router.delete(
    "/{org_id}/api-keys/{key_id}", response_model=ApiKeyOut, tags=["api keys"], dependencies=[Depends(require_customer)]
)
async def revoke_api_key(key_id: uuid.UUID, ctx: KeyManager, session: SessionDep) -> ApiKeyOut:
    return ApiKeyOut.model_validate(await service.revoke_api_key(session, ctx.org, key_id, ctx.user))


# --- audit --------------------------------------------------------------------------------------------


@router.get("/{org_id}/audit-logs", response_model=list[AuditLogOut], tags=["audit"])
async def list_audit_logs(
    ctx: MemberManager, session: SessionDep, limit: Annotated[int, Query(ge=1, le=500)] = 100
) -> list[AuditLogOut]:
    return [AuditLogOut.model_validate(a) for a in await service.list_audit_logs(session, ctx.org.id, limit)]
