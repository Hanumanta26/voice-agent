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

from app.core import job_heartbeat
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.services import call_retention as retention
from app.services import campaigns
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


def _every(seconds: int) -> set[int]:
    """Cron seconds for 'every N seconds' (N is rounded to a divisor of 60 so the gap stays even across minutes)."""
    n = max(1, min(60, seconds))
    while 60 % n:
        n -= 1
    return set(range(0, 60, n))


def _cron_jobs() -> list[Any]:
    tick = _every(get_settings().jobs_interval_s)
    return [
        cron(campaign_tick, second=tick, run_at_startup=True, timeout=120),
        cron(finalize_calls, second=tick, run_at_startup=True, timeout=300),
        cron(deliver_webhooks, second=tick, run_at_startup=True, timeout=120),
        cron(purge_expired, minute=0, second=0, run_at_startup=True, timeout=1800),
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
