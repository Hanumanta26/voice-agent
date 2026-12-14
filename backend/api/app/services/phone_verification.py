"""Prove a phone number belongs to the user: we call it and read out a code, the user types the code in.

Trial agents may call only a number proved this way, so nobody can point our calling line at a stranger. We have
no SMS provider; the call goes out on our own SIP trunk, like any outbound call.
"""

import logging
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import telephony
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import utcnow
from app.models.agent import Agent
from app.models.call import Call, CallDirection, CallStatus
from app.models.tenancy import Organization, PhoneVerification, Plan, TrialControls, User
from app.services import trunks
from app.services.agents import current_version
from app.services.entitlements import denied
from app.services.tenancy import audit

logger = logging.getLogger(__name__)

PURPOSE = "phone_verification"
CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5
CALL_SECONDS = 45
# Indian mobile numbers only: the trunk is Indian, and so are the numbers we can vouch for.
INDIAN_MOBILE = re.compile(r"^\+91[6-9]\d{9}$")


def is_verification(call: Call) -> bool:
    return (call.metadata_ or {}).get("purpose") == PURPOSE


def indian_mobile(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    number = "+" + digits
    if not INDIAN_MOBILE.match(number):
        raise denied("PHONE_INVALID", "Enter an Indian mobile number, like +91 98765 43210.", 422)
    return number


def spoken(code: str) -> str:
    """'482193' -> '4, 8, 2, 1, 9, 3': read digit by digit, with a pause between each."""
    return ", ".join(code)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def start(session: AsyncSession, org: Organization, user: User, raw_phone: str, ip: str) -> PhoneVerification:
    phone = indian_mobile(raw_phone)
    settings = get_settings()
    if not settings.phone_calls_configured:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Phone calls are not set up on this platform yet.")
    # Each code is a real call: keep it to a few a day per person, per number and per address.
    await ratelimit.check(f"phone-verify:user:{user.id}", limit=3, window_s=86400, shared=True)
    await ratelimit.check(f"phone-verify:number:{phone}", limit=3, window_s=86400, shared=True)
    await ratelimit.check(f"phone-verify:ip:{ip}", limit=5, window_s=86400, shared=True)
    if org.plan != Plan.CUSTOMER:
        controls = await session.get(TrialControls, 1)
        if not controls or not controls.calls_enabled:
            raise denied("TRIAL_BUSY", "Trial calls are currently paused.", 429)
    # The runtime needs an agent version to start; it speaks only the code, not the agent's prompt.
    agent = await session.scalar(select(Agent).where(Agent.org_id == org.id).order_by(Agent.created_at).limit(1))
    version = await current_version(session, agent) if agent else None
    if agent is None or version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Create an agent first.")

    # Only the newest code works: a new call cancels any earlier one.
    for earlier in await session.scalars(
        select(PhoneVerification).where(
            PhoneVerification.user_id == user.id, PhoneVerification.verified_at.is_(None), PhoneVerification.code != ""
        )
    ):
        earlier.code = ""
    # A verification call is ours to pay for: it always uses our line and our shared caller ID.
    trunk = await trunks.platform_trunk(session)
    call_id = uuid.uuid4()
    verification = PhoneVerification(
        user_id=user.id,
        phone=phone,
        code=f"{secrets.randbelow(10**6):06d}",
        expires_at=utcnow() + CODE_TTL,
        call_id=call_id,
    )
    call = Call(
        id=call_id,
        org_id=org.id,
        agent_id=agent.id,
        agent_version_id=version.id,
        direction=CallDirection.OUTBOUND,
        status=CallStatus.QUEUED,
        room_name=telephony.phone_channel(call_id),
        trunk_id=trunk.id,
        from_number=settings.platform_caller_number,
        to_number=phone,
        started_by=user.id,
        max_duration_s=CALL_SECONDS,
        metadata_={"purpose": PURPOSE},
    )
    session.add_all([verification, call])
    audit(session, action="user.phone_verification_started", actor=user, org_id=org.id, target=phone)
    await session.commit()
    try:
        await telephony.place_call(call, trunk)
    except Exception as exc:
        logger.exception("verification call %s: could not ring the number", call.id)
        call.status = CallStatus.FAILED
        call.end_reason = "dispatch_failed"
        call.ended_at = utcnow()
        verification.code = ""
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not place the call. Try again shortly.") from exc
    return verification


async def confirm(session: AsyncSession, user: User, code: str) -> User:
    verification = await session.scalar(
        select(PhoneVerification)
        .where(PhoneVerification.user_id == user.id, PhoneVerification.verified_at.is_(None))
        .order_by(PhoneVerification.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if verification is None or not verification.code or _aware(verification.expires_at) <= utcnow():
        raise denied("CODE_EXPIRED", "This code has expired. Ask for a new call.", 410)
    verification.attempts += 1
    if verification.attempts > MAX_ATTEMPTS:
        verification.code = ""
        await session.commit()
        raise denied("CODE_EXPIRED", "Too many wrong codes. Ask for a new call.", 410)
    if not secrets.compare_digest(verification.code, code.strip()):
        await session.commit()
        raise denied("CODE_WRONG", "That code is not right. Check it and try again.", 400)
    now = utcnow()
    verification.verified_at = now
    verification.code = ""
    user.verified_phone = verification.phone
    user.phone_verified_at = now
    audit(session, action="user.phone_verified", actor=user, target=verification.phone)
    await session.commit()
    return user


async def code_for_call(session: AsyncSession, call: Call) -> str:
    """The code a verification call reads out. Empty once used, expired or replaced."""
    verification = await session.scalar(select(PhoneVerification).where(PhoneVerification.call_id == call.id))
    if verification is None or not verification.code or _aware(verification.expires_at) <= utcnow():
        return ""
    return verification.code
