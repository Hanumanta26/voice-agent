"""Background jobs, run by the Arq worker (`python -m app.workers`), not by the API.

- campaign_tick: the campaign dialer
- finalize_calls: post-call analysis of ended calls
- deliver_webhooks: webhook delivery with retries
- purge_expired: call data past each org's retention, and orgs deleted over 30 days ago (hourly)

Each runs as an Arq cron job. Arq gives each scheduled run one job id, so with several workers only one of them runs
it; the services also lock their rows with SKIP LOCKED, so overlapping runs are safe. After each successful run the
job writes a heartbeat to Redis (app.core.job_heartbeat), which the API reads for its health page and /metrics.
"""

import logging
import sys
from typing import Any

from arq import cron
from arq.connections import RedisSettings
from fastapi import HTTPException
from sqlalchemy import select

from app.core import job_heartbeat
from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.models.call import Call, CallStatus
from app.models.tenancy import Organization, OrgStatus, TrialControls
from app.services import billing, calls, campaigns
from app.services import call_retention as retention
from app.services.admin_accounts import purge_deleted_orgs
from app.services.call_finalize import finalize_due
from app.services.webhooks import deliver_due

logger = logging.getLogger(__name__)

Ctx = dict[str, Any]


async def campaign_tick(ctx: Ctx) -> int:
    async with get_sessionmaker()() as session:
        placed = await campaigns.tick(session)
    await job_heartbeat.record(ctx["redis"], "campaign_tick")
    if placed:
        logger.info("campaigns: placed %d call(s)", placed)
    return placed


async def finalize_calls(ctx: Ctx) -> int:
    async with get_sessionmaker()() as session:
        finalized = await finalize_due(session)
    await job_heartbeat.record(ctx["redis"], "finalize_calls")
    if finalized:
        logger.info("finalized %d call(s)", finalized)
    return finalized


async def deliver_webhooks(ctx: Ctx) -> int:
    async with get_sessionmaker()() as session:
        delivered = await deliver_due(session)
    await job_heartbeat.record(ctx["redis"], "deliver_webhooks")
    if delivered:
        logger.info("sent %d webhook(s)", delivered)
    return delivered


async def purge_expired(ctx: Ctx) -> int:
    async with get_sessionmaker()() as session:
        purged = await retention.purge_all(session)
    async with get_sessionmaker()() as session:
        purged += await purge_deleted_orgs(session)
    await job_heartbeat.record(ctx["redis"], "purge_expired")
    return purged


async def charge_number_rent(ctx: Ctx) -> int:
    async with get_sessionmaker()() as session:
        charged = await billing.charge_number_rent(session)
    await job_heartbeat.record(ctx["redis"], "charge_number_rent")
    if charged:
        logger.info("charged rent for %d number(s)", charged)
    return charged


async def enforce_call_limits(ctx: Ctx) -> int:
    ended = 0
    async with get_sessionmaker()() as session:
        controls = await session.get(TrialControls, 1)
        live = await session.scalars(
            select(Call).where(Call.status.in_(calls.LIVE_STATUSES), Call.max_duration_s.is_not(None))
        )
        for call in live.all():
            org = await session.get(Organization, call.org_id) if call.reserved_s else None
            paused = org and (org.status != OrgStatus.ACTIVE or not controls or not controls.calls_enabled)
            since = call.started_at or call.created_at
            limit = (
                call.max_duration_s
                if call.started_at
                else (60 if call.status == CallStatus.QUEUED else get_settings().sip_ring_timeout_s + 60)
            )
            if paused or (limit and (utcnow() - calls._aware(since)).total_seconds() >= limit):
                await session.refresh(call, with_for_update=True)
                if call.started_at != since and call.started_at is not None:
                    continue
                try:
                    reason = "trial_paused" if paused else ("time_limit" if call.started_at else "agent_did_not_join")
                    await calls.cancel_call(session, call, reason)
                except HTTPException:
                    logger.warning("Call %s still needs room shutdown", call.id)
                    # Release the row lock without expiring every object in this batch.
                    await session.commit()
                    continue
                ended += 1
    if "redis" in ctx:
        await job_heartbeat.record(ctx["redis"], "enforce_call_limits")
    return ended


def _every(seconds: int) -> set[int]:
    """Cron seconds for 'every N seconds' (N is rounded to a divisor of 60 so the gap stays even across minutes)."""
    n = max(1, min(60, seconds))
    while 60 % n:
        n -= 1
    return set(range(0, 60, n))


def _cron_jobs() -> list[Any]:
    tick = _every(get_settings().jobs_interval_s)
    return [
        cron(enforce_call_limits, second={0, 30}, timeout=120),
        cron(campaign_tick, second=tick, run_at_startup=True, timeout=120),
        cron(finalize_calls, second=tick, run_at_startup=True, timeout=300),
        cron(deliver_webhooks, second=tick, run_at_startup=True, timeout=120),
        cron(purge_expired, minute=0, second=0, run_at_startup=True, timeout=1800),
        cron(charge_number_rent, minute=15, second=0, run_at_startup=True, timeout=600),
    ]


async def _startup(_: Ctx) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logger.info("worker started; jobs every %ss", get_settings().jobs_interval_s)


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url or "redis://127.0.0.1:6379/0")
    cron_jobs = _cron_jobs()
    on_startup = _startup
    max_jobs = 10
    # Cron results are not needed afterwards; keep Redis small.
    keep_result = 0
    # The event loop on Windows cannot install signal handlers (local development only).
    handle_signals = sys.platform != "win32"
