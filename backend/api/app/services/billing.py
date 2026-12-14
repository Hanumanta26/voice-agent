"""Prices, prepaid balances and per-call charges.

Customer orgs pay from a prepaid balance (in paise):
- every started minute ("pulse") of any call: the AI price;
- outbound calls on our phone line (the Jio trunk): the phone price on top;
- calls on the org's own SIP trunk: no phone price (their carrier bills them);
- each of our numbers given to the org: a monthly rent.

Before a call starts we cap its length to what the balance covers, so the balance cannot run far below zero; the
charge is taken once, when the call ends. Trial and demo workspaces use their free trial seconds instead.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.models.call import Call, CallDirection
from app.models.phone_number import PhoneNumber
from app.models.telephony import CreditKind, CreditTransaction, RateCard, SipTrunk, TrunkKind
from app.models.tenancy import Organization, Plan, User
from app.services.entitlements import denied

RENT_PERIOD = timedelta(days=30)


@dataclass(frozen=True)
class Rates:
    phone_minute_paise: int
    ai_minute_paise: int
    number_month_paise: int
    pulse_s: int
    carrier_minute_paise: int


async def rates(session: AsyncSession) -> Rates:
    s = get_settings()
    card = await session.get(RateCard, 1)

    def pick(field: str, default: int) -> int:
        value = getattr(card, field) if card is not None else None
        return default if value is None else int(value)

    return Rates(
        phone_minute_paise=pick("phone_minute_paise", s.price_phone_minute_paise),
        ai_minute_paise=pick("ai_minute_paise", s.price_ai_minute_paise),
        number_month_paise=pick("number_month_paise", s.price_number_month_paise),
        pulse_s=pick("pulse_s", s.billing_pulse_s),
        carrier_minute_paise=pick("carrier_minute_paise", s.carrier_minute_paise),
    )


async def save_rates(session: AsyncSession, changes: dict[str, int | None]) -> Rates:
    card = await session.get(RateCard, 1)
    if card is None:
        card = RateCard(id=1)
        session.add(card)
    for key, value in changes.items():
        setattr(card, key, value)
    await session.commit()
    return await rates(session)


def pulses(duration_s: float | None, pulse_s: int) -> int:
    """Billing steps used: each started step counts in full, like a telco bill. A call that never connected: 0."""
    if not duration_s or duration_s <= 0:
        return 0
    return math.ceil(duration_s / pulse_s)


def billed_minutes(duration_s: float | None, pulse_s: int) -> float:
    return pulses(duration_s, pulse_s) * pulse_s / 60


def phone_rate_for(trunk: SipTrunk | None, direction: CallDirection, r: Rates) -> int:
    """Our line costs us money per outbound minute; incoming calls and customers' own lines do not."""
    if trunk is None or trunk.kind != TrunkKind.PLATFORM or direction != CallDirection.OUTBOUND:
        return 0
    return r.phone_minute_paise


def pays(org: Organization) -> bool:
    return org.plan == Plan.CUSTOMER


async def cap_to_balance(
    session: AsyncSession, org: Organization, call: Call, trunk: SipTrunk | None, limit_s: int
) -> int:
    """Set the call's prices and return the longest the balance allows (at most `limit_s`).

    Raises 402 if the balance does not cover one billing step."""
    if not pays(org):
        return limit_s
    r = await rates(session)
    call.phone_rate_paise = phone_rate_for(trunk, call.direction, r)
    call.ai_rate_paise = r.ai_minute_paise
    per_minute = call.phone_rate_paise + call.ai_rate_paise
    if per_minute <= 0:
        return limit_s
    per_pulse = math.ceil(per_minute * r.pulse_s / 60)
    affordable = (org.balance_paise // per_pulse) * r.pulse_s
    if affordable < r.pulse_s:
        raise denied(
            "INSUFFICIENT_BALANCE",
            f"Your balance (₹{org.balance_paise / 100:.2f}) is too low for a call at ₹{per_minute / 100:.2f} a minute. "
            "Add credit to continue.",
            402,
        )
    return min(limit_s, affordable)


async def charge_call(session: AsyncSession, call: Call) -> None:
    """Take the call's charge from the balance, once. Callers hold the call row lock and commit."""
    if call.charged_at is not None:
        return
    call.charged_at = utcnow()
    per_minute = call.phone_rate_paise + call.ai_rate_paise
    if per_minute <= 0 or call.started_at is None:
        return
    r = await rates(session)
    amount = math.ceil(billed_minutes(call.duration_s, r.pulse_s) * per_minute)
    if amount <= 0:
        return
    org = await session.get(Organization, call.org_id, with_for_update=True, populate_existing=True)
    assert org is not None
    call.charge_paise = amount
    org.balance_paise -= amount
    minutes = billed_minutes(call.duration_s, r.pulse_s)
    where = "our line" if call.phone_rate_paise else ("browser" if call.direction == CallDirection.WEB else "own line")
    session.add(
        CreditTransaction(
            org_id=org.id,
            kind=CreditKind.CALL,
            amount_paise=-amount,
            balance_after_paise=org.balance_paise,
            call_id=call.id,
            note=f"{call.direction.value.lower()} call, {minutes:g} min, {where}",
        )
    )


async def add_credit(
    session: AsyncSession,
    org: Organization,
    amount_paise: int,
    *,
    kind: CreditKind = CreditKind.TOPUP,
    note: str = "",
    actor: User | None = None,
) -> CreditTransaction:
    await session.refresh(org, with_for_update=True)
    org.balance_paise += amount_paise
    tx = CreditTransaction(
        org_id=org.id,
        kind=kind,
        amount_paise=amount_paise,
        balance_after_paise=org.balance_paise,
        note=note[:300],
        created_by=actor.id if actor else None,
    )
    session.add(tx)
    await session.commit()
    return tx


async def transactions(session: AsyncSession, org_id: uuid.UUID, limit: int = 100) -> list[CreditTransaction]:
    return list(
        await session.scalars(
            select(CreditTransaction)
            .where(CreditTransaction.org_id == org_id)
            .order_by(CreditTransaction.created_at.desc())
            .limit(limit)
        )
    )


async def charge_number_rent(session: AsyncSession) -> int:
    """Charge a month's rent for each of our numbers whose paid period ran out. Returns how many were charged.

    Rent is charged in advance and may take the balance below zero: the number is not taken away automatically,
    the platform admin decides that."""
    r = await rates(session)
    if r.number_month_paise <= 0:
        return 0
    now = utcnow()
    due = list(
        await session.scalars(
            select(PhoneNumber)
            .where(PhoneNumber.trunk_id.is_(None), PhoneNumber.org_id.is_not(None))
            .with_for_update(skip_locked=True)
        )
    )
    charged = 0
    for number in due:
        paid_until = number.rent_paid_until
        if (
            paid_until is not None
            and (paid_until if paid_until.tzinfo else paid_until.replace(tzinfo=now.tzinfo)) > now
        ):
            continue
        org = await session.get(Organization, number.org_id, with_for_update=True)
        if org is None or not pays(org):
            continue
        org.balance_paise -= r.number_month_paise
        session.add(
            CreditTransaction(
                org_id=org.id,
                kind=CreditKind.NUMBER_RENT,
                amount_paise=-r.number_month_paise,
                balance_after_paise=org.balance_paise,
                note=f"Number {number.e164}, 30 days",
            )
        )
        number.rent_paid_until = now + RENT_PERIOD
        charged += 1
    await session.commit()
    return charged
