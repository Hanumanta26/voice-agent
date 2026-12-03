"""Background jobs in the API process: post-call analysis, then webhook delivery with retries.

Both steps lock their rows with SKIP LOCKED, so several API processes can run this loop side by side.
Campaign dialling (Phase 3) moves this into the Arq worker.
"""

import asyncio
import logging
import time

from app.core import metrics
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.services import call_retention as retention
from app.services import campaigns
from app.services.admin_accounts import purge_deleted_orgs
from app.services.call_finalize import finalize_due
from app.services.webhooks import deliver_due

logger = logging.getLogger(__name__)


RETENTION_EVERY_S = 3600.0
_last_retention = 0.0


async def run_once() -> tuple[int, int]:
    global _last_retention
    if time.monotonic() - _last_retention >= RETENTION_EVERY_S:
        _last_retention = time.monotonic()
        async with get_sessionmaker()() as session:
            await retention.purge_all(session)
        async with get_sessionmaker()() as session:
            await purge_deleted_orgs(session)
    async with get_sessionmaker()() as session:
        await campaigns.tick(session)
    async with get_sessionmaker()() as session:
        finalized = await finalize_due(session)
    async with get_sessionmaker()() as session:
        delivered = await deliver_due(session)
    return finalized, delivered


async def run_forever() -> None:
    interval = get_settings().jobs_interval_s
    logger.info("background jobs started (every %.1fs)", interval)
    while True:
        try:
            finalized, delivered = await run_once()
            metrics.last_job_success = time.time()
            if finalized or delivered:
                logger.info("jobs: finalized %d call(s), sent %d webhook(s)", finalized, delivered)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("background jobs failed; retrying")
        await asyncio.sleep(interval)
