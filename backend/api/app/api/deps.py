import secrets
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session, utcnow
from app.core.security import decode_token, hash_api_key, parse_api_key_lookup
from app.models.tenancy import ApiKey, Membership, Organization, OrgStatus, Role, User
from app.services.entitlements import customer_only

SessionDep = Annotated[AsyncSession, Depends(get_session)]

_bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


async def get_current_user(
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None:
        raise _unauthorized()
    claims = decode_token(creds.credentials, "access")
    if claims is None:
        raise _unauthorized("Invalid or expired token")
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise _unauthorized("User not found or disabled")
    if claims.version != user.token_version:
        raise _unauthorized("Signed out. Please sign in again")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_platform_admin(user: CurrentUser) -> User:
    if not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform admin only")
    return user


PlatformAdmin = Annotated[User, Depends(require_platform_admin)]


@dataclass
class OrgContext:
    org: Organization
    user: User
    # Platform admins act as OWNER in every org.
    role: Role


def require_org_role(*allowed: Role) -> Callable[..., Coroutine[Any, Any, OrgContext]]:
    """Dependency for /orgs/{org_id}/... routes: the user must belong to the org with one of `allowed` roles.

    No roles given = any member may access.
    """

    async def dependency(org_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> OrgContext:
        org = await session.get(Organization, org_id)
        if org is None or (org.deleted_at is not None and not user.is_platform_admin):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
        if user.is_platform_admin:
            return OrgContext(org=org, user=user, role=Role.OWNER)
        membership = await session.scalar(
            select(Membership).where(Membership.org_id == org_id, Membership.user_id == user.id)
        )
        if membership is None:
            # Same answer as a missing org so outsiders cannot probe which orgs exist.
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
        if org.status != OrgStatus.ACTIVE:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Organization is suspended")
        if allowed and membership.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this")
        return OrgContext(org=org, user=user, role=membership.role)

    return dependency


async def require_customer(ctx: Annotated[OrgContext, Depends(require_org_role())]) -> None:
    customer_only(ctx.org)


@dataclass
class ApiKeyContext:
    org: Organization
    key: ApiKey


async def require_api_key(
    session: SessionDep,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> ApiKeyContext:
    """Auth for the public API used by customer systems."""
    if not x_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing X-API-Key header")
    lookup = parse_api_key_lookup(x_api_key)
    key = await session.scalar(select(ApiKey).where(ApiKey.lookup == lookup)) if lookup else None
    if key is None or key.revoked_at is not None or key.key_hash != hash_api_key(x_api_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    org = await session.get(Organization, key.org_id)
    if org is None or org.status != OrgStatus.ACTIVE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Organization is suspended")
    customer_only(org)
    key.last_used_at = utcnow()
    await session.commit()
    return ApiKeyContext(org=org, key=key)


async def require_agent_secret(x_agent_secret: Annotated[str | None, Header(alias="X-Agent-Secret")] = None) -> None:
    expected = get_settings().agent_secret
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "AGENT_SECRET is not configured")
    if not x_agent_secret or not secrets.compare_digest(x_agent_secret, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid agent secret")
