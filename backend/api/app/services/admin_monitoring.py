"""Platform-wide monitoring for the admin console: command center, health, live calls, call log and call quality.

Numbers are computed from bounded time windows of the calls table (indexed on created_at). When volume grows,
these move to a daily rollup table; the response shapes stay the same.
"""

import asyncio
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import job_heartbeat
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.redis import get_redis
from app.models.agent import Agent
from app.models.call import FINAL_STATUSES, Call, CallDirection, CallMetrics, CallStatus
from app.models.phone_number import PhoneNumber
from app.models.tenancy import Organization, OrgStatus, User
from app.models.usage import UsageRecord
from app.models.webhook import DeliveryStatus, WebhookDelivery
from app.schemas.admin import (
    AdminCall,
    AgentQuality,
    AttentionItem,
    CallPage,
    CheckStatus,
    HealthCheck,
    HealthOut,
    HourBucket,
    LatencySummary,
    LiveCallsOut,
    LiveCounts,
    OrgLoad,
    OutcomeMix,
    OverviewOut,
    PeriodTotals,
    PlatformCounts,
    QualityDay,
    QualityOut,
    ReasonCount,
    TopOrg,
)
from app.services.call_retention import mask_phone
from app.utils.stats import percentile

logger = logging.getLogger(__name__)

STUCK_IN_QUEUE_S = 120
LONG_CALL_S = 30 * 60
EARLY_HANGUP_S = 10
SLOW_REPLY_MS = 2000


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


@dataclass
class _CallRow:
    id: uuid.UUID
    org_id: uuid.UUID
    agent_id: uuid.UUID | None
    direction: CallDirection
    status: CallStatus
    created_at: datetime
    started_at: datetime | None
    duration_s: float | None
    end_reason: str


async def _calls_since(
    session: AsyncSession, since: datetime, *, org_id: uuid.UUID | None = None, include_web: bool = False
) -> list[_CallRow]:
    q = select(
        Call.id,
        Call.org_id,
        Call.agent_id,
        Call.direction,
        Call.status,
        Call.created_at,
        Call.started_at,
        Call.duration_s,
        Call.end_reason,
    ).where(Call.created_at >= since)
    if not include_web:
        q = q.where(Call.direction != CallDirection.WEB)
    if org_id:
        q = q.where(Call.org_id == org_id)
    return [
        _CallRow(
            id=r[0],
            org_id=r[1],
            agent_id=r[2],
            direction=r[3],
            status=r[4],
            created_at=aware(r[5]),
            started_at=aware(r[6]) if r[6] else None,
            duration_s=r[7],
            end_reason=r[8] or "",
        )
        for r in await session.execute(q)
    ]


async def _samples_since(
    session: AsyncSession, since: datetime, until: datetime | None = None, org_id: uuid.UUID | None = None
) -> list[CallMetrics]:
    q = select(CallMetrics).where(CallMetrics.created_at >= since)
    if until:
        q = q.where(CallMetrics.created_at < until)
    if org_id:
        q = q.where(CallMetrics.org_id == org_id)
    return list(await session.scalars(q))


def _totals(rows: list[_CallRow], samples: list[CallMetrics], cost: float) -> PeriodTotals:
    t = PeriodTotals(cost_usd=round(cost, 2))
    finished = 0
    seconds = 0.0
    for r in rows:
        t.calls += 1
        connected = r.started_at is not None
        if connected:
            t.connected += 1
            seconds += r.duration_s or 0
        if r.status in FINAL_STATUSES:
            finished += 1
        if r.status == CallStatus.FAILED:
            t.failed += 1
        if r.direction == CallDirection.OUTBOUND:
            t.outbound += 1
            t.outbound_connected += int(connected)
    t.minutes = round(seconds / 60, 1)
    t.answer_rate = _rate(t.outbound_connected, t.outbound)
    t.failure_rate = _rate(t.failed, finished)
    turns = [v for m in samples for v in (m.reply_samples or [])]
    t.p50_reply_ms = percentile(turns, 0.5)
    t.p95_reply_ms = percentile(turns, 0.95)
    return t


async def _cost_between(session: AsyncSession, since: datetime, until: datetime) -> float:
    total = await session.scalar(
        select(
            func.coalesce(
                func.sum(
                    UsageRecord.stt_cost + UsageRecord.llm_cost + UsageRecord.tts_cost + UsageRecord.telephony_cost
                ),
                0,
            )
        ).where(UsageRecord.created_at >= since, UsageRecord.created_at < until)
    )
    return float(total or 0)


async def _org_names(session: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    return dict(
        (await session.execute(select(Organization.id, Organization.name).where(Organization.id.in_(wanted)))).all()
    )  # type: ignore[arg-type]


async def _agent_names(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return dict((await session.execute(select(Agent.id, Agent.name).where(Agent.id.in_(wanted)))).all())  # type: ignore[arg-type]


async def _live_calls(session: AsyncSession) -> list[Call]:
    return list(
        await session.scalars(
            select(Call).where(Call.status.notin_(FINAL_STATUSES)).order_by(Call.created_at.desc()).limit(500)
        )
    )


async def _active_orgs(session: AsyncSession) -> list[Organization]:
    return list(
        await session.scalars(
            select(Organization).where(Organization.status == OrgStatus.ACTIVE, Organization.deleted_at.is_(None))
        )
    )


# --- command center -----------------------------------------------------------------------------------


async def overview(session: AsyncSession) -> OverviewOut:
    now = utcnow()
    day_ago = now - timedelta(hours=24)
    two_days_ago = now - timedelta(hours=48)
    eight_days_ago = now - timedelta(days=8)

    rows = await _calls_since(session, eight_days_ago)
    last = [r for r in rows if r.created_at >= day_ago]
    prev = [r for r in rows if two_days_ago <= r.created_at < day_ago]
    samples_last = await _samples_since(session, day_ago)
    samples_prev = await _samples_since(session, two_days_ago, day_ago)
    last_24h = _totals(last, samples_last, await _cost_between(session, day_ago, now))
    previous_24h = _totals(prev, samples_prev, await _cost_between(session, two_days_ago, day_ago))

    # Live calls and capacity.
    live_calls = await _live_calls(session)
    active_orgs = await _active_orgs(session)
    live = LiveCounts(capacity=sum(o.concurrency_limit for o in active_orgs))
    live_by_org: dict[uuid.UUID, int] = defaultdict(int)
    stuck = 0
    for c in live_calls:
        live.total += 1
        live_by_org[c.org_id] += 1
        if c.status == CallStatus.QUEUED:
            live.queued += 1
            if (now - aware(c.created_at)).total_seconds() > STUCK_IN_QUEUE_S:
                stuck += 1
        elif c.status == CallStatus.RINGING:
            live.ringing += 1
        else:
            live.in_progress += 1

    # Calls per hour for the last 24 hours, by how they ended.
    start_hour = (now - timedelta(hours=23)).replace(minute=0, second=0, microsecond=0)
    buckets = [HourBucket(hour=start_hour + timedelta(hours=i)) for i in range(24)]
    for r in last:
        idx = int((r.created_at - start_hour).total_seconds() // 3600)
        if 0 <= idx < 24:
            if r.status == CallStatus.COMPLETED:
                buckets[idx].completed += 1
            elif r.status == CallStatus.CALL_ENDED:
                buckets[idx].ended_early += 1
            elif r.status == CallStatus.FAILED:
                buckets[idx].failed += 1

    # Busiest organizations today against their usual day.
    minutes_now: dict[uuid.UUID, float] = defaultdict(float)
    minutes_before: dict[uuid.UUID, float] = defaultdict(float)
    calls_now: dict[uuid.UUID, int] = defaultdict(int)
    failed_now: dict[uuid.UUID, int] = defaultdict(int)
    finished_now: dict[uuid.UUID, int] = defaultdict(int)
    for r in rows:
        mins = (r.duration_s or 0) / 60 if r.started_at else 0
        if r.created_at >= day_ago:
            minutes_now[r.org_id] += mins
            calls_now[r.org_id] += 1
            finished_now[r.org_id] += int(r.status in FINAL_STATUSES)
            failed_now[r.org_id] += int(r.status == CallStatus.FAILED)
        elif r.created_at < day_ago:
            minutes_before[r.org_id] += mins
    names = await _org_names(session, list(calls_now) + list(live_by_org))
    top_orgs = sorted(
        (
            TopOrg(
                org_id=org_id,
                name=names.get(org_id, "Deleted organization"),
                calls=calls_now[org_id],
                minutes=round(minutes_now[org_id], 1),
                failure_rate=_rate(failed_now[org_id], finished_now[org_id]),
                usual_minutes=round(minutes_before[org_id] / 7, 1),
            )
            for org_id in calls_now
        ),
        key=lambda t: (-t.minutes, -t.calls),
    )[:8]

    attention = await _attention(
        session,
        now=now,
        stuck=stuck,
        live_by_org=live_by_org,
        active_orgs=active_orgs,
        top=top_orgs,
        failed_now=failed_now,
        finished_now=finished_now,
        names=names,
        p95=last_24h.p95_reply_ms,
    )
    return OverviewOut(
        generated_at=now,
        live=live,
        last_24h=last_24h,
        previous_24h=previous_24h,
        hourly=buckets,
        top_orgs=top_orgs,
        attention=attention,
        counts=await _counts(session),
    )


async def _counts(session: AsyncSession) -> PlatformCounts:
    by_status = dict(
        (
            await session.execute(
                select(Organization.status, func.count())
                .where(Organization.deleted_at.is_(None))
                .group_by(Organization.status)
            )
        ).all()  # type: ignore[arg-type]
    )
    assigned = await session.scalar(select(func.count()).select_from(PhoneNumber).where(PhoneNumber.org_id.isnot(None)))
    free = await session.scalar(select(func.count()).select_from(PhoneNumber).where(PhoneNumber.org_id.is_(None)))
    return PlatformCounts(
        orgs_active=by_status.get(OrgStatus.ACTIVE, 0),
        orgs_suspended=by_status.get(OrgStatus.SUSPENDED, 0),
        users=await session.scalar(select(func.count()).select_from(User)) or 0,
        platform_admins=await session.scalar(select(func.count()).select_from(User).where(User.is_platform_admin)) or 0,
        agents=await session.scalar(select(func.count()).select_from(Agent)) or 0,
        numbers_assigned=assigned or 0,
        numbers_free=free or 0,
    )


async def _attention(
    session: AsyncSession,
    *,
    now: datetime,
    stuck: int,
    live_by_org: dict[uuid.UUID, int],
    active_orgs: list[Organization],
    top: list[TopOrg],
    failed_now: dict[uuid.UUID, int],
    finished_now: dict[uuid.UUID, int],
    names: dict[uuid.UUID, str],
    p95: float | None,
) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    if (await _jobs_check()).status == "down":
        items.append(
            AttentionItem(
                severity="critical",
                kind="jobs_stalled",
                title="Background jobs have stopped",
                detail="Post-call analysis, webhooks and campaign dialling are not running. Check the job worker.",
                href="/admin/health",
            )
        )
    if stuck:
        items.append(
            AttentionItem(
                severity="critical",
                kind="stuck_in_queue",
                title=f"{stuck} call{'s' if stuck != 1 else ''} stuck in the queue",
                detail="Queued for over 2 minutes: the voice agent did not join. Check the agent runtime.",
                href="/admin/live",
            )
        )
    for org in active_orgs:
        n = live_by_org.get(org.id, 0)
        if n and n >= org.concurrency_limit:
            items.append(
                AttentionItem(
                    severity="warning",
                    kind="at_line_limit",
                    title=f"{org.name} is using all its phone lines",
                    detail=f"{n} of {org.concurrency_limit} concurrent calls. New calls wait or are refused.",
                    org_id=org.id,
                    href=f"/admin/orgs/{org.id}",
                )
            )
    for org_id, finished in finished_now.items():
        rate = failed_now[org_id] / finished if finished else 0
        if finished >= 5 and rate >= 0.25:
            items.append(
                AttentionItem(
                    severity="critical" if rate >= 0.5 else "warning",
                    kind="high_failure_rate",
                    title=f"{names.get(org_id, 'An organization')}: {round(rate * 100)}% of calls failed",
                    detail=f"{failed_now[org_id]} of {finished} calls in the last 24 hours did not connect.",
                    org_id=org_id,
                    href=f"/admin/orgs/{org_id}",
                )
            )
    for t in top:
        if t.minutes >= 30 and t.minutes >= 3 * max(t.usual_minutes, 1):
            items.append(
                AttentionItem(
                    severity="info",
                    kind="usage_spike",
                    title=f"{t.name}: usage spike",
                    detail=f"{t.minutes:g} min in 24 hours against a usual {t.usual_minutes:g} min a day.",
                    org_id=t.org_id,
                    href=f"/admin/orgs/{t.org_id}",
                )
            )
    if p95 is not None and p95 > SLOW_REPLY_MS:
        items.append(
            AttentionItem(
                severity="warning",
                kind="slow_replies",
                title="Agents are replying slowly",
                detail=f"95% of replies took up to {p95 / 1000:.1f} s in the last 24 hours (target under 1.2 s).",
                href="/admin/quality",
            )
        )
    failed_hooks = await session.scalar(
        select(func.count())
        .select_from(WebhookDelivery)
        .where(WebhookDelivery.status == DeliveryStatus.FAILED, WebhookDelivery.created_at >= now - timedelta(hours=24))
    )
    if failed_hooks:
        items.append(
            AttentionItem(
                severity="info",
                kind="webhook_failures",
                title=f"{failed_hooks} webhook deliver{'ies' if failed_hooks != 1 else 'y'} gave up",
                detail="Customers' endpoints refused or timed out after every retry in the last 24 hours.",
                href="/admin/health",
            )
        )
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(items, key=lambda i: order[i.severity])


# --- health -------------------------------------------------------------------------------------------


PROBE_TIMEOUT_S = 3.0


async def _timed[T](aw: Awaitable[T]) -> tuple[T, float]:
    """Await with the probe timeout; returns the result and how long it took in ms."""
    started = time.perf_counter()
    async with asyncio.timeout(PROBE_TIMEOUT_S):
        result = await aw
    return result, round((time.perf_counter() - started) * 1000, 1)


async def _jobs_check() -> HealthCheck:
    """The Arq worker's state, from the heartbeats it leaves in Redis after each job."""

    def check(status: CheckStatus, detail: str) -> HealthCheck:
        return HealthCheck(key="jobs", label="Background jobs", group="jobs", status=status, detail=detail)

    try:
        beats = await job_heartbeat.read()
    except job_heartbeat.RedisUnavailable:
        return check("down", "Redis is unreachable, so the job worker cannot run")
    if beats is None:
        return check("off", "No Redis configured: the job worker is not set up")
    worst = job_heartbeat.stalest(beats)
    if worst is None:
        return check("warn", "No job has finished yet. Is the worker running (python -m app.workers)?")
    job, age = worst
    status: CheckStatus = "ok" if age < 15 else "warn" if age < 60 else "down"
    if age == float("inf"):
        return check("down", f"Job {job} has never finished")
    return check(status, f"Last run {age:.0f} s ago" if status == "ok" else f"Job {job} last finished {age:.0f} s ago")


async def _telephony_checks(session: AsyncSession) -> list[HealthCheck]:
    """Our phone switch (Asterisk), the call controller that follows it, and whether our line has a price."""
    from app.services import billing
    from app.telephony.ari import Ari, ari_configured
    from app.telephony.controller import HEARTBEAT_KEY

    s = get_settings()
    out: list[HealthCheck] = []

    def add(key: str, label: str, status: CheckStatus, detail: str, latency_ms: float | None = None) -> None:
        out.append(
            HealthCheck(key=key, label=label, group="voice", status=status, detail=detail, latency_ms=latency_ms)
        )

    if not ari_configured():
        add("asterisk", "Phone switch (Asterisk)", "off", "Not configured (ARI_URL): phone calls cannot be placed")
    else:
        try:
            async with Ari() as ari:
                info, ms = await _timed(ari.info())
            version = ((info or {}).get("system") or {}).get("version", "")
            add("asterisk", "Phone switch (Asterisk)", "ok", f"Answering, Asterisk {version}".strip(), ms)
        except Exception as exc:  # noqa: BLE001
            add("asterisk", "Phone switch (Asterisk)", "down", f"Not reachable: {str(exc)[:160]}")

        redis = get_redis()
        beat = None
        if redis is not None:
            try:
                beat = await redis.get(HEARTBEAT_KEY)
            except Exception:  # noqa: BLE001
                beat = None
        if redis is None:
            add("call_controller", "Call controller", "off", "No Redis configured: cannot see the controller")
        elif beat is None:
            add("call_controller", "Call controller", "down", "Not running (python -m app.telephony)")
        else:
            age = time.time() - float(beat)
            add("call_controller", "Call controller", "ok" if age < 90 else "down", f"Last seen {age:.0f} s ago")

    rates = await billing.rates(session)
    if not s.platform_caller_number:
        add("sip_trunk", "Our phone line", "off", "PLATFORM_CALLER_NUMBER is not set: calls on our line cannot start")
    elif rates.phone_minute_paise <= 0:
        add("sip_trunk", "Our phone line", "warn", "No per-minute price set: customers' calls on our line are free")
    else:
        add(
            "sip_trunk",
            "Our phone line",
            "ok",
            f"Caller ID {s.platform_caller_number}, {s.platform_sip_channels} channels, "
            f"₹{rates.phone_minute_paise / 100:.2f}/min",
        )
    return out


async def health(session: AsyncSession) -> HealthOut:
    s = get_settings()
    now = utcnow()
    checks: list[HealthCheck] = []

    try:
        _, ms = await _timed(session.execute(text("SELECT 1")))
        checks.append(
            HealthCheck(key="database", label="Database", group="core", status="ok", detail="Answering", latency_ms=ms)
        )
    except Exception as exc:  # noqa: BLE001 - any failure is "down"
        checks.append(HealthCheck(key="database", label="Database", group="core", status="down", detail=str(exc)[:200]))

    checks.extend(await _telephony_checks(session))

    hour_ago = now - timedelta(hours=1)
    joined = await session.scalar(
        select(func.count()).select_from(Call).where(Call.created_at >= hour_ago, Call.started_at.isnot(None))
    )
    stuck = await session.scalar(
        select(func.count())
        .select_from(Call)
        .where(Call.status == CallStatus.QUEUED, Call.created_at < now - timedelta(seconds=STUCK_IN_QUEUE_S))
    )
    checks.append(
        HealthCheck(
            key="agent_runtime",
            label="Voice agent runtime",
            group="voice",
            status="down" if stuck else "ok",
            detail=f"{stuck} calls waiting for an agent to join"
            if stuck
            else f"{joined or 0} calls connected in the last hour",
        )
    )

    checks.append(await _jobs_check())

    unfinalized = await session.scalar(
        select(func.count())
        .select_from(Call)
        .where(
            Call.status.in_(FINAL_STATUSES),
            Call.analyzed_at.is_(None),
            Call.ended_at < now - timedelta(minutes=5),
            Call.created_at >= now - timedelta(days=2),
        )
    )
    checks.append(
        HealthCheck(
            key="analysis",
            label="Post-call analysis",
            group="jobs",
            status="off" if not s.groq_api_key else ("warn" if unfinalized else "ok"),
            detail="No analysis key set: summaries and outcomes are skipped"
            if not s.groq_api_key
            else (f"{unfinalized} calls waiting over 5 minutes" if unfinalized else f"Model {s.analysis_model}"),
        )
    )

    day_ago = now - timedelta(hours=24)
    by_status = dict(
        (
            await session.execute(
                select(WebhookDelivery.status, func.count())
                .where(WebhookDelivery.created_at >= day_ago)
                .group_by(WebhookDelivery.status)
            )
        ).all()  # type: ignore[arg-type]
    )
    failed = by_status.get(DeliveryStatus.FAILED, 0)
    pending = by_status.get(DeliveryStatus.PENDING, 0)
    delivered = by_status.get(DeliveryStatus.DELIVERED, 0)
    checks.append(
        HealthCheck(
            key="webhooks",
            label="Customer webhooks",
            group="integrations",
            status="warn" if failed else "ok",
            detail=f"{delivered} delivered, {pending} retrying, {failed} gave up (24 h)",
        )
    )
    checks.append(
        HealthCheck(
            key="embeddings",
            label="Knowledge embeddings",
            group="integrations",
            status="ok" if s.openai_api_key else "warn",
            detail=s.embedding_model if s.openai_api_key else "No OpenAI key: using the local fallback (weaker search)",
        )
    )

    worst: CheckStatus = "ok"
    if any(c.status == "down" for c in checks):
        worst = "down"
    elif any(c.status == "warn" for c in checks):
        worst = "warn"
    return HealthOut(checked_at=now, status=worst, checks=checks)


# --- live calls and the call log ----------------------------------------------------------------------


def _admin_call(
    c: Call, org_names: dict[uuid.UUID, str], agent_names: dict[uuid.UUID, str], now: datetime, reply: float | None
) -> AdminCall:
    flags = []
    if c.status == CallStatus.QUEUED and (now - aware(c.created_at)).total_seconds() > STUCK_IN_QUEUE_S:
        flags.append("stuck_in_queue")
    if (
        c.status == CallStatus.IN_PROGRESS
        and c.started_at
        and (now - aware(c.started_at)).total_seconds() > LONG_CALL_S
    ):
        flags.append("long_call")
    return AdminCall(
        id=c.id,
        org_id=c.org_id,
        org_name=org_names.get(c.org_id, "Deleted organization"),
        agent_id=c.agent_id,
        agent_name=agent_names.get(c.agent_id) if c.agent_id else None,
        campaign_id=c.campaign_id,
        direction=c.direction,
        status=c.status,
        from_number=mask_phone(c.from_number),
        to_number=mask_phone(c.to_number),
        created_at=c.created_at,
        started_at=c.started_at,
        ended_at=c.ended_at,
        duration_s=c.duration_s,
        end_reason=c.end_reason,
        avg_reply_ms=reply,
        flags=flags,
    )


async def one_call(session: AsyncSession, call: Call) -> AdminCall:
    orgs = await _org_names(session, [call.org_id])
    agents = await _agent_names(session, [call.agent_id])
    return _admin_call(call, orgs, agents, utcnow(), None)


async def live_calls(session: AsyncSession) -> LiveCallsOut:
    now = utcnow()
    calls = await _live_calls(session)
    orgs = await _org_names(session, [c.org_id for c in calls])
    agents = await _agent_names(session, [c.agent_id for c in calls])
    active = await _active_orgs(session)
    per_org: dict[uuid.UUID, int] = defaultdict(int)
    for c in calls:
        per_org[c.org_id] += 1
    limits = {o.id: o for o in active}
    load = sorted(
        (
            OrgLoad(
                org_id=org_id,
                name=orgs.get(org_id, "Deleted organization"),
                live=n,
                limit=limits[org_id].concurrency_limit if org_id in limits else 0,
            )
            for org_id, n in per_org.items()
        ),
        key=lambda x: -(x.live / x.limit if x.limit else 1),
    )
    return LiveCallsOut(
        calls=[_admin_call(c, orgs, agents, now, None) for c in calls],
        load=load,
        capacity=sum(o.concurrency_limit for o in active),
    )


async def call_log(
    session: AsyncSession,
    *,
    org_id: uuid.UUID | None,
    status: CallStatus | None,
    direction: CallDirection | None,
    days: int,
    limit: int,
    offset: int,
) -> CallPage:
    where = [Call.created_at >= utcnow() - timedelta(days=days)]
    if org_id:
        where.append(Call.org_id == org_id)
    if status:
        where.append(Call.status == status)
    if direction:
        where.append(Call.direction == direction)
    total = await session.scalar(select(func.count()).select_from(Call).where(*where)) or 0
    calls = list(
        await session.scalars(select(Call).where(*where).order_by(Call.created_at.desc()).limit(limit).offset(offset))
    )
    orgs = await _org_names(session, [c.org_id for c in calls])
    agents = await _agent_names(session, [c.agent_id for c in calls])
    replies = (
        dict(
            (
                await session.execute(
                    select(CallMetrics.call_id, CallMetrics.avg_reply_ms).where(
                        CallMetrics.call_id.in_([c.id for c in calls])
                    )
                )
            ).all()  # type: ignore[arg-type]
        )
        if calls
        else {}
    )
    now = utcnow()
    return CallPage(items=[_admin_call(c, orgs, agents, now, replies.get(c.id)) for c in calls], total=total)


# --- call quality -------------------------------------------------------------------------------------


async def quality(session: AsyncSession, *, days: int, org_id: uuid.UUID | None, include_web: bool) -> QualityOut:
    since = utcnow() - timedelta(days=days)
    rows = await _calls_since(session, since, org_id=org_id, include_web=include_web)
    samples = await _samples_since(session, since, org_id=org_id)
    if not include_web:
        phone_ids = {r.id for r in rows}
        samples = [m for m in samples if m.call_id in phone_ids]

    turns = [v for m in samples for v in (m.reply_samples or [])]

    def avg(values: list[float | None]) -> float | None:
        vals = [v for v in values if v is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    latency = LatencySummary(
        calls_measured=len(samples),
        turns=sum(m.turns for m in samples),
        p50_reply_ms=percentile(turns, 0.5),
        p95_reply_ms=percentile(turns, 0.95),
        avg_eou_ms=avg([m.avg_eou_ms for m in samples]),
        avg_llm_ttft_ms=avg([m.avg_llm_ttft_ms for m in samples]),
        avg_tts_ttfb_ms=avg([m.avg_tts_ttfb_ms for m in samples]),
        interruptions_per_call=round(sum(m.interruptions for m in samples) / len(samples), 2) if samples else None,
    )

    outcomes = OutcomeMix()
    failures: dict[str, int] = defaultdict(int)
    joins: list[float] = []
    day_calls: dict[str, int] = defaultdict(int)
    day_failed: dict[str, int] = defaultdict(int)
    per_agent: dict[uuid.UUID, list[_CallRow]] = defaultdict(list)
    for r in rows:
        day = r.created_at.date().isoformat()
        day_calls[day] += 1
        if r.agent_id:
            per_agent[r.agent_id].append(r)
        if r.status not in FINAL_STATUSES:
            continue
        outcomes.finished += 1
        if r.status == CallStatus.COMPLETED:
            outcomes.completed += 1
        elif r.status == CallStatus.CALL_ENDED:
            outcomes.ended_by_caller += 1
        else:
            outcomes.failed += 1
            day_failed[day] += 1
            failures[r.end_reason or "failed"] += 1
        if r.started_at and (r.duration_s or 0) < EARLY_HANGUP_S and r.status == CallStatus.CALL_ENDED:
            outcomes.early_hangups += 1
        if r.started_at and r.direction in (CallDirection.WEB, CallDirection.INBOUND):
            joins.append((r.started_at - r.created_at).total_seconds() * 1000)

    day_turns: dict[str, list[float]] = defaultdict(list)
    agent_turns: dict[uuid.UUID, list[float]] = defaultdict(list)
    for m in samples:
        day_turns[aware(m.created_at).date().isoformat()].extend(m.reply_samples or [])
        if m.agent_id:
            agent_turns[m.agent_id].extend(m.reply_samples or [])
    by_day = [
        QualityDay(
            day=day,
            calls=day_calls.get(day, 0),
            failed=day_failed.get(day, 0),
            p50_reply_ms=percentile(day_turns.get(day, []), 0.5),
            p95_reply_ms=percentile(day_turns.get(day, []), 0.95),
        )
        for day in sorted(set(day_calls) | set(day_turns))
    ]

    agent_names = await _agent_names(session, per_agent)
    agent_orgs = {a: rs[0].org_id for a, rs in per_agent.items()}
    org_names = await _org_names(session, agent_orgs.values())
    worst = []
    for agent_id, rs in per_agent.items():
        finished = [r for r in rs if r.status in FINAL_STATUSES]
        if len(finished) < 3:
            continue
        failed = sum(1 for r in finished if r.status == CallStatus.FAILED)
        worst.append(
            AgentQuality(
                agent_id=agent_id,
                agent_name=agent_names.get(agent_id, "Deleted agent"),
                org_id=agent_orgs[agent_id],
                org_name=org_names.get(agent_orgs[agent_id], "Deleted organization"),
                calls=len(rs),
                failure_rate=round(failed / len(finished), 4),
                p95_reply_ms=percentile(agent_turns.get(agent_id, []), 0.95),
            )
        )
    worst.sort(key=lambda a: -(a.p95_reply_ms or 0) / SLOW_REPLY_MS - a.failure_rate * 2)
    return QualityOut(
        days=days,
        latency=latency,
        by_day=by_day,
        outcomes=outcomes,
        failures=[ReasonCount(reason=k, count=v) for k, v in sorted(failures.items(), key=lambda kv: -kv[1])][:10],
        agent_join_p50_ms=percentile(joins, 0.5),
        agent_join_p95_ms=percentile(joins, 0.95),
        worst_agents=worst[:8],
    )
