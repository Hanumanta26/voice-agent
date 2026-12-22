"""The Arq job worker: schedule, heartbeats, and how the API reports on them (health page and /metrics)."""

import time

import pytest
from httpx import AsyncClient

from app.core import job_heartbeat
from app.workers import jobs


class FakeRedis:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}

    async def hset(self, key: str, field: str, value: str) -> None:
        self.hashes.setdefault(key, {})[field] = value


def test_every_keeps_an_even_gap() -> None:
    assert jobs._every(3) == set(range(0, 60, 3))
    assert jobs._every(7) == set(range(0, 60, 6))  # rounded down to a divisor of 60
    assert jobs._every(0) == set(range(60))
    assert jobs._every(300) == {0}


def test_worker_schedules_every_job() -> None:
    names = {c.name for c in jobs.WorkerSettings.cron_jobs}
    assert {
        f"cron:{n}"
        for n in (*job_heartbeat.FREQUENT_JOBS, "purge_expired", "enforce_call_limits", "charge_number_rent")
    } == names


async def test_jobs_run_and_leave_a_heartbeat() -> None:
    redis = FakeRedis()
    ctx = {"redis": redis}
    assert await jobs.campaign_tick(ctx) == 0
    assert await jobs.finalize_calls(ctx) == 0
    assert await jobs.deliver_webhooks(ctx) == 0
    assert await jobs.purge_expired(ctx) == 0
    beats = redis.hashes[job_heartbeat.HEARTBEAT_KEY]
    assert set(beats) == {*job_heartbeat.FREQUENT_JOBS, "purge_expired"}
    assert all(time.time() - float(v) < 5 for v in beats.values())


def test_stalest_ignores_the_hourly_purge() -> None:
    now = time.time()
    assert job_heartbeat.stalest({}) is None
    assert job_heartbeat.stalest({"purge_expired": now}) is None
    job, age = job_heartbeat.stalest({"campaign_tick": now - 2, "finalize_calls": now - 40, "deliver_webhooks": now})
    assert job == "finalize_calls" and 39 < age < 42
    job, age = job_heartbeat.stalest({"campaign_tick": now, "finalize_calls": now})
    assert job == "deliver_webhooks" and age == float("inf")


async def _jobs_check(client: AsyncClient, headers: dict[str, str]) -> dict:
    body = (await client.get("/v1/admin/health", headers=headers)).json()
    return next(c for c in body["checks"] if c["key"] == "jobs")


async def test_health_follows_the_heartbeats(
    client: AsyncClient, admin_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await _jobs_check(client, admin_headers))["status"] == "off"  # no Redis in tests

    beats: dict[str, float] = {}

    async def read() -> dict[str, float]:
        return beats

    monkeypatch.setattr(job_heartbeat, "read", read)
    assert (await _jobs_check(client, admin_headers))["status"] == "warn"  # worker never reported

    now = time.time()
    beats.update({j: now for j in job_heartbeat.FREQUENT_JOBS})
    assert (await _jobs_check(client, admin_headers))["status"] == "ok"

    beats["finalize_calls"] = now - 300
    check = await _jobs_check(client, admin_headers)
    assert check["status"] == "down" and "finalize_calls" in check["detail"]
    overview = (await client.get("/v1/admin/overview", headers=admin_headers)).json()
    assert any(a["kind"] == "jobs_stalled" for a in overview["attention"])

    metrics = (await client.get("/metrics")).text
    assert 'vap_jobs_seconds_since_success{job="finalize_calls"}' in metrics
    assert "vap_redis_up 1" in metrics


async def test_unreachable_redis_is_down(
    client: AsyncClient, admin_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def read() -> dict[str, float]:
        raise job_heartbeat.RedisUnavailable("connection refused")

    monkeypatch.setattr(job_heartbeat, "read", read)
    assert (await _jobs_check(client, admin_headers))["status"] == "down"
    assert "vap_redis_up 0" in (await client.get("/metrics")).text
