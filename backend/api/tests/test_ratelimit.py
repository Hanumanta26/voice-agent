"""Rate limits shared through Redis, the fallback when Redis is down, and which client IP the limits see.

The Redis tests run only when TEST_REDIS_URL points at a Redis that may be written to (CI starts one).
"""

import asyncio
import os
import uuid

import pytest
from fastapi import HTTPException
from redis.asyncio import Redis
from starlette.requests import Request

from app.core import ratelimit

REDIS_URL = os.environ.get("TEST_REDIS_URL", "")


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234)})


def test_forwarded_for_is_ignored_from_strangers() -> None:
    assert ratelimit.client_ip(_request("203.0.113.9", "1.2.3.4")) == "203.0.113.9"


def test_forwarded_for_from_our_proxies_names_the_client() -> None:
    # Caddy -> web console server -> API, all on private addresses.
    assert ratelimit.client_ip(_request("172.18.0.5", "198.51.100.7")) == "198.51.100.7"
    assert ratelimit.client_ip(_request("172.18.0.5", "198.51.100.7, 10.0.0.2")) == "198.51.100.7"
    # A made-up address to the left of the real client does not count.
    assert ratelimit.client_ip(_request("127.0.0.1", "6.6.6.6, 198.51.100.7")) == "198.51.100.7"
    assert ratelimit.client_ip(_request("127.0.0.1", "not-an-ip")) == "not-an-ip"
    # Only proxies in the chain: the leftmost is the best we know.
    assert ratelimit.client_ip(_request("127.0.0.1", "10.0.0.3, 10.0.0.2")) == "10.0.0.3"
    assert ratelimit.client_ip(_request("127.0.0.1")) == "127.0.0.1"


async def test_redis_down_falls_back_to_this_process(monkeypatch: pytest.MonkeyPatch) -> None:
    dead = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2, socket_timeout=0.2)
    monkeypatch.setattr(ratelimit, "get_redis", lambda: dead)
    for _ in range(2):
        await ratelimit.check("fallback", limit=2, window_s=60)
    with pytest.raises(HTTPException) as exc:
        await ratelimit.check("fallback", limit=2, window_s=60)
    assert exc.value.status_code == 429


@pytest.mark.skipif(not REDIS_URL, reason="set TEST_REDIS_URL to run the Redis rate limit tests")
async def test_limits_are_shared_through_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    # Two clients stand in for two API processes: hits from both count against one limit.
    a, b = Redis.from_url(REDIS_URL), Redis.from_url(REDIS_URL)
    key = f"test:{uuid.uuid4().hex}"
    try:
        monkeypatch.setattr(ratelimit, "get_redis", lambda: a)
        await ratelimit.check(key, limit=3, window_s=1)
        await ratelimit.check(key, limit=3, window_s=1)
        monkeypatch.setattr(ratelimit, "get_redis", lambda: b)
        await ratelimit.check(key, limit=3, window_s=1)
        with pytest.raises(HTTPException) as exc:
            await ratelimit.check(key, limit=3, window_s=1)
        assert exc.value.status_code == 429 and exc.value.headers == {"Retry-After": "1"}
        # Many requests at once cannot all slip under the limit.
        other = f"{key}:burst"
        results = await asyncio.gather(
            *(ratelimit.check(other, limit=5, window_s=10) for _ in range(20)), return_exceptions=True
        )
        assert sum(r is None for r in results) == 5
        # The window slides: after it passes, the key is allowed again (and Redis has expired it).
        await asyncio.sleep(1.1)
        await ratelimit.check(key, limit=3, window_s=1)
        assert 0 < await a.pttl(f"vap:rl:{key}") <= 1000
    finally:
        await a.delete(f"vap:rl:{key}", f"vap:rl:{key}:burst")
        await a.aclose()
        await b.aclose()
