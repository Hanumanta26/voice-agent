"""A small in-memory sliding-window rate limiter.

It counts per process. With several API processes behind a load balancer the real limit is N times higher; that is
fine for slowing down password guessing and runaway clients. Move it to Redis if a hard global limit is needed.
"""

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

_hits: dict[str, deque[float]] = defaultdict(deque)


def reset() -> None:
    _hits.clear()


def check(key: str, *, limit: int, window_s: float) -> None:
    """Record one hit for `key`; raise 429 when it has more than `limit` hits in the last `window_s` seconds."""
    now = time.monotonic()
    q = _hits[key]
    while q and q[0] <= now - window_s:
        q.popleft()
    if len(q) >= limit:
        retry = max(1, int(window_s - (now - q[0])))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Try again shortly.",
            headers={"Retry-After": str(retry)},
        )
    q.append(now)
    if len(_hits) > 50_000:  # never grow without bound
        for k in [k for k, v in _hits.items() if not v or v[-1] <= now - window_s][:10_000]:
            _hits.pop(k, None)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
