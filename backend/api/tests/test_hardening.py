import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.models.call import Call, CallDirection, CallEvent, CallResult, CallStatus
from app.services.call_retention import mask_phone, purge_all


async def test_login_is_rate_limited(client: AsyncClient, org: dict) -> None:
    body = {"email": "owner@acme.example.com", "password": "wrong-password"}
    codes = [(await client.post("/v1/auth/login", json=body)).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10
    assert codes[10:] == [429, 429]
    # Another account is not affected, and the right password works again after the window.
    other = await client.post("/v1/auth/login", json={"email": "someone@else.example.com", "password": "x"})
    assert other.status_code == 401
    ratelimit.reset()
    good = await client.post("/v1/auth/login", json={"email": "owner@acme.example.com", "password": "owner-password-1"})
    assert good.status_code == 200


async def test_rate_limit_window_slides(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    now = [100.0]
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: now[0])
    for _ in range(3):
        await ratelimit.check("k", limit=3, window_s=10)
    with pytest.raises(HTTPException):
        await ratelimit.check("k", limit=3, window_s=10)
    now[0] = 111.0
    await ratelimit.check("k", limit=3, window_s=10)


async def test_security_headers_and_metrics(client: AsyncClient, owner_headers: dict[str, str]) -> None:
    r = await client.get("/healthz")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    m = await client.get("/metrics")
    assert m.status_code == 200 and "vap_calls_stuck_queued 0" in m.text and "vap_webhooks_failed" in m.text


async def test_metrics_token(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "metrics_token", "s3cret-token")
    assert (await client.get("/metrics")).status_code == 401
    ok = await client.get("/metrics", headers={"Authorization": "Bearer s3cret-token"})
    assert ok.status_code == 200


def test_mask_phone() -> None:
    assert mask_phone("+919876543210") == "*********3210"
    assert mask_phone(None) is None


async def test_retention_erases_old_content_only(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    r = await client.put(f"/v1/orgs/{org['id']}/retention", headers=owner_headers, json={"retention_days": 30})
    assert r.status_code == 200 and r.json()["retention_days"] == 30
    org_id = uuid.UUID(org["id"])
    async with get_sessionmaker()() as session:
        ids = {}
        for name, age in (("old", 45), ("recent", 5)):
            call = Call(
                org_id=org_id,
                direction=CallDirection.OUTBOUND,
                status=CallStatus.COMPLETED,
                room_name=f"call-ret-{name}",
                to_number="+919876543210",
                variables={"name": "Asha"},
                started_at=utcnow() - timedelta(days=age),
                ended_at=utcnow() - timedelta(days=age),
                duration_s=60,
            )
            session.add(call)
            await session.flush()
            session.add(
                CallResult(call_id=call.id, org_id=org_id, transcript=[{"role": "user", "text": "hi"}], summary="s")
            )
            session.add(CallEvent(call_id=call.id, org_id=org_id, type="transcript", payload={"text": "hi"}))
            ids[name] = call.id
        await session.commit()

        assert await purge_all(session) == 1
        old = await session.get(Call, ids["old"])
        recent = await session.get(Call, ids["recent"])
        assert old is not None and recent is not None
        assert old.purged_at is not None and old.variables == {} and old.to_number == "*********3210"
        assert recent.purged_at is None and recent.to_number == "+919876543210"
        old_result = await session.scalar(select(CallResult).where(CallResult.call_id == ids["old"]))
        assert old_result is not None and old_result.transcript == [] and old_result.summary == ""
        events = list(await session.scalars(select(CallEvent)))
        assert [e.call_id for e in events] == [ids["recent"]]


async def test_viewer_cannot_change_retention(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    from tests.conftest import login

    await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "v@acme.example.com", "role": "VIEWER", "password": "password-123"},
    )
    viewer = await login(client, "v@acme.example.com", "password-123")
    r = await client.put(f"/v1/orgs/{org['id']}/retention", headers=viewer, json={"retention_days": 1})
    assert r.status_code == 403


async def test_webhook_to_private_address_is_refused(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "allow_private_urls", False)
    r = await client.post(
        f"/v1/orgs/{org['id']}/webhooks", headers=owner_headers, json={"url": "http://127.0.0.1:9000/hook"}
    )
    assert r.status_code == 422


def test_prod_refuses_unsafe_settings() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            environment="prod",
            jwt_secret="change-me-placeholder-value-32-chars!!",
            agent_secret="a" * 30,
            allow_private_urls=False,
        )
    with pytest.raises(ValidationError, match="AGENT_SECRET"):
        Settings(environment="prod", jwt_secret="x" * 40, agent_secret="short")
    with pytest.raises(ValidationError, match="ALLOW_PRIVATE_URLS"):
        Settings(environment="prod", jwt_secret="x" * 40, agent_secret="a" * 30, allow_private_urls=True)
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(environment="prod", jwt_secret="x" * 40, agent_secret="a" * 30, redis_url="")
    Settings(
        environment="prod",
        jwt_secret="x" * 40,
        agent_secret="a" * 30,
        allow_private_urls=False,
        redis_url="redis://redis:6379/0",
    )
