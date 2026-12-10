"""Serialize shared trial/demo admissions and reserve the full allowed duration before issuing a token."""

from datetime import UTC

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.models.call import FINAL_STATUSES, Call, CallDirection
from app.models.tenancy import Organization, OrgStatus, Plan, TrialControls
from app.services.usage import billable_minutes


def denied(code: str, message: str, status: int = 403) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def customer_only(org: Organization) -> None:
    if org.plan != Plan.CUSTOMER:
        raise denied("PLAN_FEATURE", "Upgrade to a customer workspace to use this feature.")


async def day_seconds(session: AsyncSession) -> int:
    midnight = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    seconds = case((Call.settled_at.is_(None), Call.reserved_s), else_=Call.billed_s)
    return (
        await session.scalar(
            select(func.sum(seconds)).where(
                or_(Call.settled_at.is_(None), Call.settled_at >= midnight), Call.reserved_s > 0
            )
        )
        or 0
    )


async def check_can_start_call(
    session: AsyncSession, org: Organization, direction: CallDirection, *, own_phone: bool = False
) -> tuple[int, int]:
    """(call time limit, seconds reserved from the trial). `own_phone`: an outbound call to the caller's own
    verified number, the one phone call a trial may make."""
    settings = get_settings()
    if org.plan == Plan.CUSTOMER:
        return (1200 if direction == CallDirection.WEB else settings.sip_max_call_s), 0
    if direction != CallDirection.WEB and not (own_phone and org.plan == Plan.TRIAL):
        customer_only(org)
    controls = await session.get(TrialControls, 1, with_for_update=True, populate_existing=True)
    await session.refresh(org, with_for_update=True)
    if not controls or not controls.calls_enabled or org.status != OrgStatus.ACTIVE or org.deleted_at:
        raise denied("TRIAL_BUSY", "Trial calls are currently paused.", 429)
    if org.plan == Plan.DEMO and not controls.demo_open:
        raise denied("PLAN_FEATURE", "Demo calls are currently closed.")
    if org.plan == Plan.CUSTOMER:
        return 1200, 0
    limit = 60
    if org.plan == Plan.TRIAL:
        ends = org.trial_ends_at
        # SQLite (tests) returns naive UTC; Postgres returns an aware time that must not be relabelled.
        if not ends or (ends if ends.tzinfo else ends.replace(tzinfo=UTC)) <= utcnow():
            raise denied("TRIAL_EXPIRED", "Your trial has ended.")
        limit = min(settings.trial_max_call_s, org.trial_seconds_left or 0)
        if limit < 30:
            raise denied("TRIAL_MINUTES_USED", "Your trial has less than 30 seconds left.")
    live = select(Call.id).where(Call.reserved_s > 0, Call.status.not_in(FINAL_STATUSES))
    if org.plan == Plan.TRIAL and await session.scalar(live.where(Call.org_id == org.id).limit(1)):
        raise denied("CALL_ALREADY_RUNNING", "A call is already running in this workspace.", 409)
    if (await session.scalar(select(func.count()).select_from(live.subquery())) or 0) >= settings.trial_max_live_calls:
        raise denied("TRIAL_BUSY", "All trial lines are busy. Try again shortly.", 429)
    limit = min(limit, settings.trial_daily_minutes_cap * 60 - await day_seconds(session))
    if limit < 30:
        raise denied("DAILY_CAP", "Today's shared call allowance has been used.", 429)
    org.trial_seconds_used += limit
    return limit, limit


async def settle_call(session: AsyncSession, call: Call) -> None:
    """Callers hold the call row lock through settlement and commit."""
    if call.settled_at is not None or not call.reserved_s:
        return
    org = await session.get(Organization, call.org_id, with_for_update=True, populate_existing=True)
    assert org is not None
    seconds = max(0.0, call.duration_s or 0) if call.started_at else 0.0
    call.billed_s = min(call.reserved_s, round(60 * billable_minutes(seconds)))
    org.trial_seconds_used -= call.reserved_s - call.billed_s
    call.settled_at = utcnow()
