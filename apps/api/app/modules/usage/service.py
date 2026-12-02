import math
import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.modules.calls.models import Call, CallDirection
from app.modules.usage.models import UsageRecord


class UsageTotals(BaseModel):
    calls: int = 0
    minutes: float = 0
    cost_usd: float = 0
    stt_usd: float = 0
    llm_usd: float = 0
    tts_usd: float = 0
    telephony_usd: float = 0


class UsageDay(BaseModel):
    day: str
    calls: int
    minutes: float
    cost_usd: float


class UsageAgent(BaseModel):
    agent_id: uuid.UUID | None
    calls: int
    minutes: float
    cost_usd: float


class UsageOut(BaseModel):
    since: datetime
    totals: UsageTotals
    by_day: list[UsageDay]
    by_agent: list[UsageAgent]


def billable_minutes(duration_s: float) -> float:
    """Rounded up to the next 6 seconds, so a 1-second call is not free and a 61-second call is not two minutes."""
    return round(math.ceil(duration_s / 6) * 6 / 60, 2)


async def record_call(session: AsyncSession, call: Call) -> UsageRecord | None:
    """One usage row per connected call. Calls that never connected cost nothing."""
    if call.direction == CallDirection.WEB and not call.duration_s:
        return None
    if not call.duration_s or call.started_at is None:
        return None
    if await session.scalar(select(UsageRecord.id).where(UsageRecord.call_id == call.id)):
        return None
    s = get_settings()
    minutes = billable_minutes(call.duration_s)
    phone = call.direction != CallDirection.WEB
    record = UsageRecord(
        org_id=call.org_id,
        call_id=call.id,
        agent_id=call.agent_id,
        campaign_id=call.campaign_id,
        direction=call.direction.value,
        minutes=minutes,
        stt_cost=round(minutes * s.cost_stt_per_min, 5),
        llm_cost=round(minutes * s.cost_llm_per_min, 5),
        tts_cost=round(minutes * s.cost_tts_per_min, 5),
        telephony_cost=round(minutes * s.cost_telephony_per_min, 5) if phone else 0,
    )
    session.add(record)
    return record


def _cost(r: UsageRecord) -> float:
    return r.stt_cost + r.llm_cost + r.tts_cost + r.telephony_cost


async def usage_report(session: AsyncSession, org_id: uuid.UUID, days: int) -> UsageOut:
    since = utcnow() - timedelta(days=days)
    rows = list(
        await session.scalars(select(UsageRecord).where(UsageRecord.org_id == org_id, UsageRecord.created_at >= since))
    )
    totals = UsageTotals()
    by_day: dict[str, UsageDay] = {}
    by_agent: dict[uuid.UUID | None, UsageAgent] = {}
    for r in rows:
        cost = _cost(r)
        totals.calls += 1
        totals.minutes += r.minutes
        totals.cost_usd += cost
        totals.stt_usd += r.stt_cost
        totals.llm_usd += r.llm_cost
        totals.tts_usd += r.tts_cost
        totals.telephony_usd += r.telephony_cost
        day = by_day.setdefault(
            r.created_at.date().isoformat(),
            UsageDay(day=r.created_at.date().isoformat(), calls=0, minutes=0, cost_usd=0),
        )
        day.calls, day.minutes, day.cost_usd = day.calls + 1, day.minutes + r.minutes, day.cost_usd + cost
        agent = by_agent.setdefault(r.agent_id, UsageAgent(agent_id=r.agent_id, calls=0, minutes=0, cost_usd=0))
        agent.calls, agent.minutes, agent.cost_usd = agent.calls + 1, agent.minutes + r.minutes, agent.cost_usd + cost
    for model in (totals, *by_day.values(), *by_agent.values()):
        for name in ("minutes", "cost_usd", "stt_usd", "llm_usd", "tts_usd", "telephony_usd"):
            if hasattr(model, name):
                setattr(model, name, round(getattr(model, name), 4))
    return UsageOut(
        since=since,
        totals=totals,
        by_day=sorted(by_day.values(), key=lambda d: d.day),
        by_agent=sorted(by_agent.values(), key=lambda a: -a.cost_usd),
    )


async def minutes_in_month(session: AsyncSession, org_id: uuid.UUID) -> float:
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = await session.scalar(
        select(func.coalesce(func.sum(UsageRecord.minutes), 0)).where(
            UsageRecord.org_id == org_id, UsageRecord.created_at >= start
        )
    )
    return float(total or 0)
