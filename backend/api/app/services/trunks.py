"""SIP trunks: our Jio line (shared, paid per minute) and customers' own SIP lines; which line a call goes out on."""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import encrypt
from app.core.db import utcnow
from app.models.call import Call, CallDirection, CallStatus
from app.models.phone_number import PhoneNumber
from app.models.telephony import SipTrunk, TrunkKind, TrunkStatus
from app.models.tenancy import Organization, User
from app.schemas.telephony import TrunkCreate, TrunkUpdate
from app.services.entitlements import denied
from app.services.tenancy import audit

logger = logging.getLogger(__name__)

LIVE = (CallStatus.QUEUED, CallStatus.RINGING, CallStatus.IN_PROGRESS)


async def platform_trunk(session: AsyncSession) -> SipTrunk:
    """Our Jio line. Created from the settings the first time it is needed; the gateway holds its real config."""
    trunk = await session.scalar(select(SipTrunk).where(SipTrunk.kind == TrunkKind.PLATFORM))
    s = get_settings()
    if trunk is None:
        trunk = SipTrunk(
            kind=TrunkKind.PLATFORM,
            name="Our phone line (Jio)",
            endpoint=s.platform_sip_endpoint,
            max_channels=s.platform_sip_channels,
            status=TrunkStatus.ACTIVE,
        )
        session.add(trunk)
        await session.flush()
    return trunk


@dataclass
class Route:
    trunk: SipTrunk
    from_number: str  # caller ID shown to the person called


async def outbound_route(session: AsyncSession, org: Organization, from_number: str | None = None) -> Route:
    """Pick the line and caller ID: the number asked for, else the org's default number, else our shared caller ID."""
    number: PhoneNumber | None = None
    if from_number:
        number = await session.scalar(
            select(PhoneNumber).where(PhoneNumber.e164 == from_number, PhoneNumber.org_id == org.id)
        )
        if number is None:
            raise HTTPException(422, f"{from_number} is not one of your numbers")
    elif org.default_number_id:
        number = await session.scalar(
            select(PhoneNumber).where(PhoneNumber.id == org.default_number_id, PhoneNumber.org_id == org.id)
        )
    if number is not None and number.trunk_id is not None:
        trunk = await session.get(SipTrunk, number.trunk_id)
        if trunk is None or trunk.status != TrunkStatus.ACTIVE:
            raise denied("TRUNK_NOT_READY", f"Your SIP line for {number.e164} is not connected yet.", 409)
        return Route(trunk, number.e164)
    trunk = await platform_trunk(session)
    caller = number.e164 if number is not None else get_settings().platform_caller_number
    if not caller:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No caller number is set (PLATFORM_CALLER_NUMBER)")
    return Route(trunk, caller)


async def check_free_channel(session: AsyncSession, trunk: SipTrunk) -> None:
    """A line carries only so many calls at once. Calls older than the longest possible call are ignored, so a call
    whose end was never reported cannot hold a channel forever."""
    s = get_settings()
    since = utcnow() - timedelta(seconds=s.sip_max_call_s + s.sip_ring_timeout_s + 60)
    busy = await session.scalar(
        select(func.count())
        .select_from(Call)
        .where(
            Call.trunk_id == trunk.id,
            Call.direction != CallDirection.WEB,
            Call.status.in_(LIVE),
            Call.created_at >= since,
        )
    )
    if (busy or 0) >= trunk.max_channels:
        who = "All our phone lines are" if trunk.kind == TrunkKind.PLATFORM else "All channels of your SIP line are"
        raise denied("LINES_BUSY", f"{who} busy. Try again in a minute.", 429)


# --- customers' own SIP lines ---------------------------------------------------------------------------------------


async def list_for_org(session: AsyncSession, org_id: uuid.UUID) -> list[SipTrunk]:
    return list(await session.scalars(select(SipTrunk).where(SipTrunk.org_id == org_id).order_by(SipTrunk.created_at)))


async def get_for_org(session: AsyncSession, org_id: uuid.UUID, trunk_id: uuid.UUID) -> SipTrunk:
    trunk = await session.scalar(select(SipTrunk).where(SipTrunk.id == trunk_id, SipTrunk.org_id == org_id))
    if trunk is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "SIP line not found")
    return trunk


async def create(session: AsyncSession, org: Organization, body: TrunkCreate, actor: User) -> SipTrunk:
    trunk_id = uuid.uuid4()
    trunk = SipTrunk(
        id=trunk_id,
        org_id=org.id,
        kind=TrunkKind.CUSTOMER,
        name=body.name,
        endpoint=f"vap-{trunk_id.hex[:12]}",
        status=TrunkStatus.PENDING,
        max_channels=body.max_channels,
        host=body.host,
        port=body.port,
        transport=body.transport,
        auth_mode=body.auth_mode,
        username=body.username,
        password_enc=encrypt(body.password) if body.password else "",
        registration=body.registration,
        number_format=body.number_format,
    )
    session.add(trunk)
    for e164 in body.numbers:
        await _add_number(session, org, trunk, e164)
    audit(session, action="trunk.create", actor=actor, org_id=org.id, target=body.host)
    await session.commit()
    return trunk


async def update(session: AsyncSession, trunk: SipTrunk, body: TrunkUpdate, actor: User) -> SipTrunk:
    changes = body.model_dump(exclude_unset=True)
    password = changes.pop("password", None)
    for key, value in changes.items():
        setattr(trunk, key, value)
    if password:
        trunk.password_enc = encrypt(password)
    trunk.status = TrunkStatus.PENDING  # pushed again with the new settings
    audit(session, action="trunk.update", actor=actor, org_id=trunk.org_id, target=trunk.host)
    await session.commit()
    return trunk


async def delete(session: AsyncSession, trunk: SipTrunk, actor: User) -> None:
    org = await session.get(Organization, trunk.org_id)
    numbers = list(await session.scalars(select(PhoneNumber).where(PhoneNumber.trunk_id == trunk.id)))
    for number in numbers:
        if org is not None and org.default_number_id == number.id:
            org.default_number_id = None
        await session.delete(number)
    audit(session, action="trunk.delete", actor=actor, org_id=trunk.org_id, target=trunk.host)
    await session.delete(trunk)
    await session.commit()


async def _add_number(session: AsyncSession, org: Organization, trunk: SipTrunk, e164: str) -> PhoneNumber:
    if await session.scalar(select(PhoneNumber.id).where(PhoneNumber.e164 == e164)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{e164} is already in use on this platform")
    number = PhoneNumber(e164=e164, label=trunk.name, org_id=org.id, trunk_id=trunk.id)
    session.add(number)
    return number


async def add_number(session: AsyncSession, org: Organization, trunk: SipTrunk, e164: str, actor: User) -> PhoneNumber:
    number = await _add_number(session, org, trunk, e164)
    audit(session, action="number.create", actor=actor, org_id=org.id, target=e164)
    await session.commit()
    return number


async def set_default_number(
    session: AsyncSession, org: Organization, number_id: uuid.UUID | None, actor: User
) -> Organization:
    if number_id is not None and not await session.scalar(
        select(PhoneNumber.id).where(PhoneNumber.id == number_id, PhoneNumber.org_id == org.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Phone number not found")
    org.default_number_id = number_id
    audit(session, action="org.default_number", actor=actor, org_id=org.id, target=str(number_id))
    await session.commit()
    return org
