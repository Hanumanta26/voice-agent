"""Call analytics for the dashboard: volume, connect rate, outcomes, talk time."""

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.calls.models import Call, CallDirection, CallResult, CallStatus


class AnalyticsTotals(BaseModel):
    calls: int = 0
    connected: int = 0  # the person picked up and the agent spoke
    connect_rate: float = 0  # connected / phone calls placed, 0 to 1
    avg_duration_s: float = 0
    total_minutes: float = 0
    failed: int = 0


class OutcomeCount(BaseModel):
    outcome: str
    count: int


class DayCount(BaseModel):
    day: str
    calls: int
    connected: int


class FailureCount(BaseModel):
    reason: str
    count: int


class AnalyticsOut(BaseModel):
    since: datetime
    totals: AnalyticsTotals
    outcomes: list[OutcomeCount]
    by_day: list[DayCount]
    failures: list[FailureCount]


async def analytics(session: AsyncSession, org_id: uuid.UUID, days: int, agent_id: uuid.UUID | None) -> AnalyticsOut:
    since = utcnow() - timedelta(days=days)
    q = select(Call, CallResult.outcome).outerjoin(CallResult, CallResult.call_id == Call.id)
    q = q.where(Call.org_id == org_id, Call.created_at >= since, Call.direction != CallDirection.WEB)
    if agent_id:
        q = q.where(Call.agent_id == agent_id)
    rows = (await session.execute(q)).all()

    totals = AnalyticsTotals()
    outcomes: dict[str, int] = {}
    failures: dict[str, int] = {}
    by_day: dict[str, DayCount] = {}
    seconds = 0.0
    for call, outcome in rows:
        connected = call.started_at is not None
        day = by_day.setdefault(
            call.created_at.date().isoformat(), DayCount(day=call.created_at.date().isoformat(), calls=0, connected=0)
        )
        day.calls += 1
        totals.calls += 1
        if connected:
            totals.connected += 1
            day.connected += 1
            seconds += call.duration_s or 0
            if outcome:
                outcomes[outcome] = outcomes.get(outcome, 0) + 1
        elif call.status == CallStatus.FAILED:
            totals.failed += 1
            reason = call.end_reason or "failed"
            failures[reason] = failures.get(reason, 0) + 1
    totals.connect_rate = round(totals.connected / totals.calls, 3) if totals.calls else 0
    totals.avg_duration_s = round(seconds / totals.connected, 1) if totals.connected else 0
    totals.total_minutes = round(seconds / 60, 1)
    return AnalyticsOut(
        since=since,
        totals=totals,
        outcomes=[OutcomeCount(outcome=k, count=v) for k, v in sorted(outcomes.items(), key=lambda kv: -kv[1])],
        by_day=sorted(by_day.values(), key=lambda d: d.day),
        failures=[FailureCount(reason=k, count=v) for k, v in sorted(failures.items(), key=lambda kv: -kv[1])],
    )
