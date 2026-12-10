"""Exchange an authorization code and bind a verified Google subject to a platform account."""

import asyncio
import secrets
import uuid
from datetime import timedelta
from functools import lru_cache
from typing import Any

import httpx
import jwt
from fastapi import HTTPException
from pydantic import BaseModel, EmailStr, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import utcnow
from app.models.tenancy import AuthEvent, Membership, Organization, Plan, Role, TrialControls, User, UserIdentity
from app.prompts.agent_templates import TEMPLATES
from app.schemas.agent import AgentCreate
from app.services.agents import stage_agent
from app.services.entitlements import denied
from app.services.tenancy import audit, normalize_email, sign_in


class GoogleCode(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    verifier: str = Field(min_length=43, max_length=128, pattern=r"^[A-Za-z0-9._~-]+$")
    nonce: str = Field(min_length=16, max_length=256)


class GoogleProfile(BaseModel):
    sub: str = Field(min_length=1, max_length=255)
    email: EmailStr
    name: str = ""
    given_name: str = ""
    picture: str = ""

    def apply_to(self, user: User) -> None:
        """Fill details the person has not set themselves; refresh the photo on every sign-in."""
        if not user.full_name and self.name:
            user.full_name = self.name[:200]
        if self.picture.startswith("https://") and len(self.picture) <= 500:
            user.avatar_url = self.picture

    def workspace_name(self) -> str:
        first = (self.given_name or self.name.split(" ")[0] or self.email.split("@")[0]).strip()
        return f"{first[:80]}'s workspace"


class GoogleLink(BaseModel):
    link_token: str = Field(max_length=4096)
    password: str = Field(min_length=1, max_length=1024)


@lru_cache
def google_keys() -> jwt.PyJWKClient:
    return jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=5)


def verify_id(token: str, nonce: str) -> GoogleProfile:
    client_id = get_settings().google_client_id
    key = google_keys().get_signing_key_from_jwt(token).key
    data = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        audience=client_id,
        issuer=["https://accounts.google.com", "accounts.google.com"],
        options={"require": ["sub", "exp", "iat", "iss", "aud", "nonce", "email", "email_verified"]},
    )
    if (
        data["email_verified"] is not True
        or data.get("azp", client_id) != client_id
        or not secrets.compare_digest(str(data["nonce"]).encode(), nonce.encode())
    ):
        raise jwt.InvalidTokenError("Google identity check failed")
    return GoogleProfile.model_validate(data)


async def exchange(body: GoogleCode) -> GoogleProfile:
    s = get_settings()
    if not (s.google_client_id and s.google_client_secret and s.google_redirect_url):
        raise denied("GOOGLE_UNAVAILABLE", "Google sign-in is unavailable.", 503)
    async with httpx.AsyncClient(timeout=8) as client:
        try:
            response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": s.google_client_id,
                    "client_secret": s.google_client_secret,
                    "redirect_uri": s.google_redirect_url,
                    "grant_type": "authorization_code",
                    "code": body.code,
                    "code_verifier": body.verifier,
                },
            )
            response.raise_for_status()
            return await asyncio.to_thread(verify_id, response.json()["id_token"], body.nonce)
        except (httpx.HTTPError, jwt.PyJWTError, ValueError, KeyError, ValidationError, TypeError) as exc:
            raise denied(
                "GOOGLE_INVALID", "Google sign-in expired or could not be verified. Please try again.", 401
            ) from exc


def check_account(user: User) -> None:
    if user.is_platform_admin:
        raise denied("ADMIN_PASSWORD", "Platform administrators must sign in with their password.")
    if not user.is_active:
        raise denied("DISABLED", "This account is disabled.")
    if user.must_change_password:
        raise denied("CHANGE_PASSWORD", "Sign in with your password and change it before using Google.")


async def resolve(session: AsyncSession, profile: GoogleProfile, ip: str) -> User:
    # Signup control is also the transaction lock for competing callbacks and live switch changes.
    controls = await session.get(TrialControls, 1, with_for_update=True, populate_existing=True)
    identity = await session.scalar(
        select(UserIdentity).where(UserIdentity.provider == "google", UserIdentity.subject == profile.sub)
    )
    email = normalize_email(profile.email)
    if identity:
        user = await session.get(User, identity.user_id, with_for_update=True)
        assert user is not None
        check_account(user)
        identity.email = email
        profile.apply_to(user)
        return user
    existing = await session.scalar(select(User).where(User.email == email).with_for_update())
    if existing:
        check_account(existing)
        s = get_settings()
        token = jwt.encode(
            {
                "type": "google_link",
                "sub": str(existing.id),
                "google_sub": profile.sub,
                "email": email,
                "tv": existing.token_version,
                "exp": utcnow() + timedelta(minutes=10),
            },
            s.jwt_secret,
            algorithm=s.jwt_algorithm,
        )
        raise HTTPException(
            409, {"code": "LINK_REQUIRED", "message": "Confirm your password to link Google.", "link_token": token}
        )
    if not controls or not controls.signup_open:
        raise denied("SIGNUP_CLOSED", "Sign-up is not open yet.")
    await ratelimit.check(f"trial-signup:{ip}", limit=10, window_s=86400, shared=True)
    now = utcnow()
    user = User(email=email, password_hash=None)
    profile.apply_to(user)
    seconds, days = controls.free_seconds, controls.free_days
    org = Organization(
        name=profile.workspace_name(),
        slug=f"trial-{uuid.uuid4().hex}",
        plan=Plan.TRIAL,
        trial_ends_at=now + timedelta(days=days),
        trial_seconds_limit=seconds,
        needs_onboarding=True,
    )
    session.add_all([org, user])
    await session.flush()
    session.add_all(
        [
            Membership(org_id=org.id, user_id=user.id, role=Role.OWNER),
            UserIdentity(user_id=user.id, provider="google", subject=profile.sub, email=email, trial_started_at=now),
        ]
    )
    first = TEMPLATES[0]
    await stage_agent(session, org, AgentCreate(name=first.name, use_case=first.use_case, config=first.config), user)
    audit(
        session,
        action="trial.started",
        org_id=org.id,
        actor=user,
        target=email,
        details={"seconds": seconds, "days": days, "provider": "google"},
        ip=ip,
    )
    return user


async def record_refusal(session: AsyncSession, email: str, ip: str, ua: str, code: str) -> None:
    await session.rollback()
    session.add(AuthEvent(email=email, ok=False, failure=code, ip=ip, user_agent=ua[:300]))
    await session.commit()


async def authenticate(session: AsyncSession, body: GoogleCode, ip: str, ua: str) -> User:
    email = ""
    try:
        await ratelimit.check(f"google:{ip}", limit=30, window_s=60)
        profile = await exchange(body)
        await ratelimit.check(f"google-flow:{body.nonce}", limit=1, window_s=600, shared=True)
        email = normalize_email(profile.email)
        user = await resolve(session, profile, ip)
    except HTTPException as exc:
        failure = (
            exc.detail["code"]
            if isinstance(exc.detail, dict)
            else "rate_limited"
            if exc.status_code == 429
            else "unavailable"
        )
        await record_refusal(session, email, ip, ua, failure)
        raise
    user.last_login_at = utcnow()
    session.add(AuthEvent(user_id=user.id, email=email, ok=True, failure="", ip=ip, user_agent=ua[:300]))
    await session.commit()
    return user


async def link(session: AsyncSession, body: GoogleLink, ip: str, ua: str) -> User:
    s = get_settings()
    email = ""
    try:
        await ratelimit.check(f"login-ip:{ip}", limit=60, window_s=60)
        claims: dict[str, Any] = jwt.decode(
            body.link_token,
            s.jwt_secret,
            algorithms=[s.jwt_algorithm],
            options={"require": ["exp", "google_sub", "email", "sub", "tv"]},
        )
        if claims.get("type") != "google_link":
            raise jwt.InvalidTokenError()
        email = claims["email"]
        await ratelimit.check(f"login:{ip}:{email}", limit=10, window_s=60)
    except jwt.PyJWTError as exc:
        await record_refusal(session, email, ip, ua, "LINK_EXPIRED")
        raise denied("LINK_EXPIRED", "Start Google sign-in again.", 401) from exc
    except HTTPException:
        await record_refusal(session, email, ip, ua, "rate_limited")
        raise

    # sign_in records bad passwords immediately. Its successful sign-in event commits with the identity link.
    user = await sign_in(session, email, body.password, ip=ip, user_agent=ua, commit_success=False)
    try:
        check_account(user)
        if str(user.id) != claims["sub"] or user.token_version != claims["tv"]:
            raise denied("LINK_EXPIRED", "Start Google sign-in again.", 401)
        session.add(UserIdentity(user_id=user.id, email=email, provider="google", subject=claims["google_sub"]))
        user.token_version += 1
        audit(session, action="user.google_linked", actor=user, target=email, ip=ip)
        await session.commit()
    except HTTPException as exc:
        failure = exc.detail["code"] if isinstance(exc.detail, dict) else "LINK_DENIED"
        await record_refusal(session, email, ip, ua, failure)
        raise
    except IntegrityError as exc:
        await record_refusal(session, email, ip, ua, "LINK_CONFLICT")
        raise denied("LINK_CONFLICT", "An identity is already linked. Start sign-in again.", 409) from exc
    return user
