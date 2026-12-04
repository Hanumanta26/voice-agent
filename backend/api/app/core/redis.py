"""One shared Redis client for the API process (rate limits, job heartbeats). None when REDIS_URL is empty."""

from redis.asyncio import Redis

from app.core.config import get_settings

_client: Redis | None = None


def get_redis() -> Redis | None:
    global _client
    url = get_settings().redis_url
    if not url:
        return None
    if _client is None:
        _client = Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
    return _client
