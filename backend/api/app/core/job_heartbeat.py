"""Heartbeats from the Arq worker, kept in Redis so the API (health page, /metrics) can see whether jobs run.

The worker writes `time.time()` into one hash field per job after each successful run. The API only reads.
"""

import logging
import time

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

HEARTBEAT_KEY = "vap:jobs:heartbeat"
# Jobs that run every few seconds; the hourly purge is recorded but not used to judge whether jobs are stalled.
FREQUENT_JOBS = ("campaign_tick", "finalize_calls", "deliver_webhooks")

_client: Redis | None = None


def _redis() -> Redis | None:
    global _client
    url = get_settings().redis_url
    if not url:
        return None
    if _client is None:
        _client = Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
    return _client


async def record(redis: Redis, job: str) -> None:
    await redis.hset(HEARTBEAT_KEY, job, str(time.time()))  # type: ignore[misc]


class RedisUnavailable(Exception):
    pass


async def read() -> dict[str, float] | None:
    """Last success per job (epoch seconds), or None when no Redis is configured.

    Raises RedisUnavailable when Redis is configured but cannot be reached.
    """
    redis = _redis()
    if redis is None:
        return None
    try:
        raw = await redis.hgetall(HEARTBEAT_KEY)  # type: ignore[misc]
    except Exception as exc:
        logger.warning("cannot read job heartbeats: %s", exc)
        raise RedisUnavailable(str(exc)) from exc
    return {k.decode(): float(v) for k, v in raw.items()}


def stalest(beats: dict[str, float]) -> tuple[str, float] | None:
    """The frequent job that ran longest ago, with its age in seconds. A job that never ran counts as stalest."""
    if not any(j in beats for j in FREQUENT_JOBS):
        return None
    now = time.time()
    return max(((j, now - beats[j] if j in beats else float("inf")) for j in FREQUENT_JOBS), key=lambda x: x[1])
