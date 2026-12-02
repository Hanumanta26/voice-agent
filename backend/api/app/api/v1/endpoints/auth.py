"""Login, token refresh and the current user."""

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import (
    CurrentUser,
    SessionDep,
)
from app.core import ratelimit
from app.core.security import create_token, decode_token
from app.models.tenancy import User
from app.schemas.tenancy import (
    LoginRequest,
    MembershipOut,
    MeOut,
    OrgRef,
    RefreshRequest,
    TokenPair,
)
from app.services import tenancy as service

router = APIRouter(prefix="/auth", tags=["auth"])


def _tokens(user: User) -> TokenPair:
    return TokenPair(access_token=create_token(user.id, "access"), refresh_token=create_token(user.id, "refresh"))


@router.post("/login", response_model=TokenPair)
async def login(body: LoginRequest, request: Request, session: SessionDep) -> TokenPair:
    ip = ratelimit.client_ip(request)
    ratelimit.check(f"login-ip:{ip}", limit=60, window_s=60)
    ratelimit.check(f"login:{ip}:{body.email.lower()}", limit=10, window_s=60)
    user = await service.authenticate(session, body.email, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    return _tokens(user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, session: SessionDep) -> TokenPair:
    user_id = decode_token(body.refresh_token, "refresh")
    user = await session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
    return _tokens(user)


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    full = await service.load_user_with_memberships(session, user.id)
    return MeOut(
        id=full.id,
        email=full.email,
        full_name=full.full_name,
        is_platform_admin=full.is_platform_admin,
        memberships=[MembershipOut(org=OrgRef.model_validate(m.organization), role=m.role) for m in full.memberships],
    )
