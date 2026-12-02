import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.core import ratelimit
from app.core.deps import (
    ApiKeyContext,
    CurrentUser,
    OrgContext,
    PlatformAdmin,
    SessionDep,
    require_api_key,
    require_org_role,
)
from app.core.security import create_token, decode_token
from app.modules.tenancy import service
from app.modules.tenancy.models import Membership, Organization, Role, User
from app.modules.tenancy.schemas import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyIdentity,
    ApiKeyOut,
    AuditLogOut,
    LoginRequest,
    MemberCreate,
    MemberOut,
    MembershipOut,
    MemberUpdate,
    MeOut,
    OrgCreate,
    OrgOut,
    OrgRef,
    OrgUpdate,
    RefreshRequest,
    RetentionUpdate,
    TokenPair,
)

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
MemberManager = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN))]
KeyManager = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.DEVELOPER))]

# --- auth ---------------------------------------------------------------------------------------------

auth_router = APIRouter(prefix="/v1/auth", tags=["auth"])


def _tokens(user: User) -> TokenPair:
    return TokenPair(access_token=create_token(user.id, "access"), refresh_token=create_token(user.id, "refresh"))


@auth_router.post("/login", response_model=TokenPair)
async def login(body: LoginRequest, request: Request, session: SessionDep) -> TokenPair:
    ip = ratelimit.client_ip(request)
    ratelimit.check(f"login-ip:{ip}", limit=60, window_s=60)
    ratelimit.check(f"login:{ip}:{body.email.lower()}", limit=10, window_s=60)
    user = await service.authenticate(session, body.email, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    return _tokens(user)


@auth_router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, session: SessionDep) -> TokenPair:
    user_id = decode_token(body.refresh_token, "refresh")
    user = await session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
    return _tokens(user)


@auth_router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    full = await service.load_user_with_memberships(session, user.id)
    return MeOut(
        id=full.id,
        email=full.email,
        full_name=full.full_name,
        is_platform_admin=full.is_platform_admin,
        memberships=[MembershipOut(org=OrgRef.model_validate(m.organization), role=m.role) for m in full.memberships],
    )


# --- organizations ------------------------------------------------------------------------------------

orgs_router = APIRouter(prefix="/v1/orgs", tags=["organizations"])


@orgs_router.post("", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create_org(body: OrgCreate, session: SessionDep, admin: PlatformAdmin) -> OrgOut:
    return OrgOut.model_validate(await service.create_org(session, body, admin))


@orgs_router.get("", response_model=list[OrgOut])
async def list_orgs(session: SessionDep, user: CurrentUser) -> list[OrgOut]:
    return [OrgOut.model_validate(o) for o in await service.list_orgs_for(session, user)]


@orgs_router.get("/{org_id}", response_model=OrgOut)
async def get_org(ctx: AnyMember) -> OrgOut:
    return OrgOut.model_validate(ctx.org)


@orgs_router.patch("/{org_id}", response_model=OrgOut)
async def update_org(org_id: uuid.UUID, body: OrgUpdate, session: SessionDep, admin: PlatformAdmin) -> OrgOut:
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return OrgOut.model_validate(await service.update_org(session, org, body, admin))


@orgs_router.put("/{org_id}/retention", response_model=OrgOut)
async def set_retention(body: RetentionUpdate, ctx: MemberManager, session: SessionDep) -> OrgOut:
    """How long call content is kept. After this many days transcripts, recordings and full numbers are erased."""
    return OrgOut.model_validate(
        await service.update_org(session, ctx.org, OrgUpdate(retention_days=body.retention_days), ctx.user)
    )


# --- members ------------------------------------------------------------------------------------------


def _member_out(m: Membership) -> MemberOut:
    return MemberOut(
        user_id=m.user_id, email=m.user.email, full_name=m.user.full_name, role=m.role, joined_at=m.created_at
    )


@orgs_router.get("/{org_id}/members", response_model=list[MemberOut], tags=["members"])
async def list_members(ctx: AnyMember, session: SessionDep) -> list[MemberOut]:
    return [_member_out(m) for m in await service.list_members(session, ctx.org.id)]


@orgs_router.post("/{org_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED, tags=["members"])
async def add_member(body: MemberCreate, ctx: MemberManager, session: SessionDep) -> MemberOut:
    return _member_out(await service.add_member(session, ctx.org, body, ctx.user, ctx.role))


@orgs_router.patch("/{org_id}/members/{user_id}", response_model=MemberOut, tags=["members"])
async def change_member_role(
    user_id: uuid.UUID, body: MemberUpdate, ctx: MemberManager, session: SessionDep
) -> MemberOut:
    m = await service.change_member_role(session, ctx.org, user_id, body.role, ctx.user, ctx.role)
    return _member_out(m)


@orgs_router.delete("/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["members"])
async def remove_member(user_id: uuid.UUID, ctx: MemberManager, session: SessionDep) -> None:
    await service.remove_member(session, ctx.org, user_id, ctx.user, ctx.role)


# --- api keys -----------------------------------------------------------------------------------------


@orgs_router.get("/{org_id}/api-keys", response_model=list[ApiKeyOut], tags=["api keys"])
async def list_api_keys(ctx: KeyManager, session: SessionDep) -> list[ApiKeyOut]:
    return [ApiKeyOut.model_validate(k) for k in await service.list_api_keys(session, ctx.org.id)]


@orgs_router.post(
    "/{org_id}/api-keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED, tags=["api keys"]
)
async def create_api_key(body: ApiKeyCreate, ctx: KeyManager, session: SessionDep) -> ApiKeyCreated:
    key, full_key = await service.create_api_key(session, ctx.org, body, ctx.user)
    return ApiKeyCreated(**ApiKeyOut.model_validate(key).model_dump(), key=full_key)


@orgs_router.delete("/{org_id}/api-keys/{key_id}", response_model=ApiKeyOut, tags=["api keys"])
async def revoke_api_key(key_id: uuid.UUID, ctx: KeyManager, session: SessionDep) -> ApiKeyOut:
    return ApiKeyOut.model_validate(await service.revoke_api_key(session, ctx.org, key_id, ctx.user))


# --- audit --------------------------------------------------------------------------------------------


@orgs_router.get("/{org_id}/audit-logs", response_model=list[AuditLogOut], tags=["audit"])
async def list_audit_logs(
    ctx: MemberManager, session: SessionDep, limit: Annotated[int, Query(ge=1, le=500)] = 100
) -> list[AuditLogOut]:
    return [AuditLogOut.model_validate(a) for a in await service.list_audit_logs(session, ctx.org.id, limit)]


# --- public API (customer systems, X-API-Key) ---------------------------------------------------------

public_router = APIRouter(prefix="/v1", tags=["public api"])


@public_router.get("/whoami", response_model=ApiKeyIdentity)
async def whoami(ctx: Annotated[ApiKeyContext, Depends(require_api_key)]) -> ApiKeyIdentity:
    """Check an API key. Customer developers call this first to confirm their key works."""
    return ApiKeyIdentity(org_id=ctx.org.id, key_id=ctx.key.id, scopes=ctx.key.scopes)
