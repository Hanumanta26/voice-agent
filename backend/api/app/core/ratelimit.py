"""Sliding-window rate limits, shared by every API process through Redis.

Each key is a Redis sorted set of hit times, checked and updated by one Lua script so concurrent requests cannot
both slip under the limit. Without Redis (REDIS_URL empty, as in tests) or when Redis cannot be reached, the limits
are counted in this process instead: weaker with several processes, but never off.
"""

import ipaddress
import logging
import time
import uuid
from collections import defaultdict, deque
from functools import lru_cache

from fastapi import HTTPException, Request, status

from app.core.config import get_settings
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

_hits: dict[str, deque[float]] = defaultdict(deque)

# KEYS[1] = set of hit times; ARGV = now, window (s), limit, unique member. Returns {allowed, oldest hit time}.
_SCRIPT = """
local key, now, window, limit = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
if redis.call('ZCARD', key) >= limit then
  return {0, redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')[2]}
end
redis.call('ZADD', key, now, ARGV[4])
redis.call('PEXPIRE', key, math.ceil(window * 1000))
return {1, ''}
"""


def reset() -> None:
    _hits.clear()


def _too_many(retry_s: float) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too many requests. Try again shortly.",
        headers={"Retry-After": str(max(1, int(retry_s)))},
    )


def _check_local(key: str, limit: int, window_s: float) -> None:
    now = time.monotonic()
    q = _hits[key]
    while q and q[0] <= now - window_s:
        q.popleft()
    if len(q) >= limit:
        raise _too_many(window_s - (now - q[0]))
    q.append(now)
    if len(_hits) > 50_000:  # never grow without bound
        for k in [k for k, v in _hits.items() if not v or v[-1] <= now - window_s][:10_000]:
            _hits.pop(k, None)


async def check(key: str, *, limit: int, window_s: float, shared: bool = False) -> None:
    """Record one hit for `key`; raise 429 when it has more than `limit` hits in the last `window_s` seconds."""
    redis = get_redis()
    if redis is None:
        if shared:
            raise HTTPException(503, "Shared rate limits are unavailable. Try again later.")
        _check_local(key, limit, window_s)
        return
    now = time.time()
    try:
        allowed, oldest = await redis.eval(  # type: ignore[misc]
            _SCRIPT, 1, f"vap:rl:{key}", str(now), str(window_s), str(limit), f"{now}:{uuid.uuid4().hex}"
        )
    except Exception as exc:
        if shared:
            raise HTTPException(503, "Shared rate limits are unavailable. Try again later.") from exc
        logger.warning("rate limit falls back to this process; Redis failed: %s", exc)
        _check_local(key, limit, window_s)
        return
    if not allowed:
        raise _too_many(window_s - (now - float(oldest)))


@lru_cache
def _trusted_networks() -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    return tuple(
        ipaddress.ip_network(n.strip(), strict=False) for n in get_settings().trusted_proxies.split(",") if n.strip()
    )


def _trusted(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return any(ip in net for net in _trusted_networks())


def client_ip(request: Request) -> str:
    """The caller's address. X-Forwarded-For is read only when the request came through one of our proxies
    (TRUSTED_PROXIES): walking it from the right, the first address that is not a proxy of ours is the client.
    Anything to the left of it was written by the client and could be made up."""
    peer = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded or not _trusted(peer):
        return peer
    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    for hop in reversed(hops):
        if not _trusted(hop):
            return hop
    return hops[0] if hops else peer
