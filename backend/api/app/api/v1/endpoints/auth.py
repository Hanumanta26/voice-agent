"""Login, token refresh, password change and the current user."""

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
    PasswordChange,
    PasswordSet,
    RefreshRequest,
    TokenPair,
)
from app.services import google_auth
from app.services import tenancy as service

router = APIRouter(prefix="/auth", tags=["auth"])


def _tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_token(user.id, "access", user.token_version),
        refresh_token=create_token(user.id, "refresh", user.token_version),
    )


@router.post("/login", response_model=TokenPair)
async def login(body: LoginRequest, request: Request, session: SessionDep) -> TokenPair:
    ip = ratelimit.client_ip(request)
    await ratelimit.check(f"login-ip:{ip}", limit=60, window_s=60)
    await ratelimit.check(f"login:{ip}:{body.email.lower()}", limit=10, window_s=60)
    user = await service.sign_in(
        session, body.email, body.password, ip=ip, user_agent=request.headers.get("user-agent", "")
    )
    return _tokens(user)


@router.post("/google", response_model=TokenPair)
async def google(body: google_auth.GoogleCode, request: Request, session: SessionDep) -> TokenPair:
    return _tokens(
        await google_auth.authenticate(
            session, body, ratelimit.client_ip(request), request.headers.get("user-agent", "")
        )
    )


@router.post("/google/link", response_model=TokenPair)
async def link_google(body: google_auth.GoogleLink, request: Request, session: SessionDep) -> TokenPair:
    return _tokens(
        await google_auth.link(session, body, ratelimit.client_ip(request), request.headers.get("user-agent", ""))
    )


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, session: SessionDep) -> TokenPair:
    claims = decode_token(body.refresh_token, "refresh")
    user = await session.get(User, claims.user_id) if claims else None
    if user is None or claims is None or not user.is_active or claims.version != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
    return _tokens(user)


@router.post("/change-password", response_model=TokenPair)
async def change_password(body: PasswordChange, user: CurrentUser, session: SessionDep) -> TokenPair:
    """Set a new password. Other devices are signed out; the response holds fresh tokens for this one."""
    return _tokens(await service.change_password(session, user, body.current_password, body.new_password))


@router.post("/set-password", response_model=TokenPair)
async def set_password(body: PasswordSet, user: CurrentUser, session: SessionDep) -> TokenPair:
    """Add a password to an account that signs in with Google only, so it can also sign in by email."""
    return _tokens(await service.set_first_password(session, user, body.new_password))


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    full = await service.load_user_with_memberships(session, user.id)
    return MeOut(
        id=full.id,
        email=full.email,
        full_name=full.full_name,
        avatar_url=full.avatar_url,
        is_platform_admin=full.is_platform_admin,
        must_change_password=full.must_change_password,
        has_password=full.password_hash is not None,
        verified_phone=full.verified_phone,
        memberships=[
            MembershipOut(org=OrgRef.model_validate(m.organization), role=m.role)
            for m in full.memberships
            if m.organization.deleted_at is None
        ],
    )
