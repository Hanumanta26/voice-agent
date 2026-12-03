"""Platform admin console: access, monitoring, users, orgs, audit."""

import pytest
from httpx import AsyncClient

from app.core import ratelimit
from tests.conftest import ADMIN_EMAIL, login

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret"}
CONFIG = {"prompt": "You are a polite loan assistant.", "first_message": "Hello!", "language": "hi"}
REASON = {"reason": "Support ticket 42"}


@pytest.fixture(autouse=True)
def no_livekit(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _noop(room: str) -> None:
        return None

    monkeypatch.setattr("app.services.calls.delete_room", _noop)


async def _test_call(client: AsyncClient, headers: dict[str, str], org_id: str) -> str:
    agent = (
        await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Loan helper", "config": CONFIG})
    ).json()
    r = await client.post(f"/v1/orgs/{org_id}/agents/{agent['id']}/test-call", headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["call_id"]


async def _admin_id(client: AsyncClient, admin_headers: dict[str, str]) -> str:
    return (await client.get("/v1/auth/me", headers=admin_headers)).json()["id"]


async def test_admin_routes_need_platform_admin(client: AsyncClient, owner_headers: dict[str, str]) -> None:
    for path in ("/v1/admin/overview", "/v1/admin/users", "/v1/admin/orgs", "/v1/admin/audit-logs", "/v1/admin/health"):
        assert (await client.get(path, headers=owner_headers)).status_code == 403, path
    assert (await client.get("/v1/admin/overview")).status_code == 401


async def test_overview_and_live_calls(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    call_id = await _test_call(client, owner_headers, org["id"])
    r = await client.get("/v1/admin/overview", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["live"]["total"] == 1
    assert body["live"]["capacity"] == 2
    assert body["counts"]["orgs_active"] == 1
    assert len(body["hourly"]) == 24

    live = (await client.get("/v1/admin/live-calls", headers=admin_headers)).json()
    assert [c["id"] for c in live["calls"]] == [call_id]
    assert live["calls"][0]["org_name"] == "Acme Loans"
    assert live["load"][0]["live"] == 1

    # Force hang-up needs a reason and is audited.
    url = f"/v1/admin/calls/{call_id}/hangup"
    assert (await client.post(url, headers=admin_headers, json={"reason": ""})).status_code == 422
    r = await client.post(url, headers=admin_headers, json=REASON)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "FAILED"
    assert r.json()["end_reason"] == "admin_hangup"
    logs = (await client.get("/v1/admin/audit-logs?action=admin.call", headers=admin_headers)).json()
    assert logs["items"][0]["reason"] == "Support ticket 42"
    assert logs["items"][0]["org_name"] == "Acme Loans"


async def test_metrics_event_feeds_call_quality(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    call_id = await _test_call(client, owner_headers, org["id"])
    internal = f"/v1/internal/calls/{call_id}/events"
    for event in (
        {"type": "answered"},
        {"type": "transcript", "payload": {"role": "agent", "text": "Hello", "interrupted": True}},
        {
            "type": "metrics",
            "payload": {
                "turns": 3,
                "avg_reply_ms": 900,
                "avg_end_of_utterance_ms": 300,
                "avg_llm_ttft_ms": 400,
                "avg_tts_ttfb_ms": 200,
                "reply_samples_ms": [700, 900, 1800, "bad", -5],
            },
        },
        {"type": "ended", "payload": {"reason": "completed"}},
    ):
        assert (await client.post(internal, headers=AGENT_SECRET, json=event)).status_code == 204

    q = (await client.get("/v1/admin/quality?include_web=true", headers=admin_headers)).json()
    assert q["latency"]["calls_measured"] == 1
    assert q["latency"]["turns"] == 3
    assert q["latency"]["p50_reply_ms"] == 900
    assert q["latency"]["p95_reply_ms"] == 1800
    assert q["latency"]["interruptions_per_call"] == 1
    assert q["outcomes"]["completed"] == 1
    # Browser tests are left out unless asked for.
    assert (await client.get("/v1/admin/quality", headers=admin_headers)).json()["latency"]["calls_measured"] == 0

    calls = (await client.get("/v1/admin/calls?direction=WEB", headers=admin_headers)).json()
    assert calls["total"] == 1
    assert calls["items"][0]["avg_reply_ms"] == 900


async def test_org_list_detail_and_soft_delete(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    rows = (await client.get("/v1/admin/orgs", headers=admin_headers)).json()
    assert rows[0]["members"] == 1
    detail = (await client.get(f"/v1/admin/orgs/{org['id']}", headers=admin_headers)).json()
    assert detail["members_list"][0]["email"] == "owner@acme.example.com"
    assert detail["recent_audit"][0]["action"] == "org.created"

    r = await client.patch(f"/v1/orgs/{org['id']}", headers=admin_headers, json={"notes": "Pilot until March"})
    assert r.status_code == 200
    detail = (await client.get(f"/v1/admin/orgs/{org['id']}", headers=admin_headers)).json()
    assert detail["notes"] == "Pilot until March"

    url = f"/v1/admin/orgs/{org['id']}"
    wrong = await client.request("DELETE", url, headers=admin_headers, json={"confirm_slug": "nope", **REASON})
    assert wrong.status_code == 400
    r = await client.request("DELETE", url, headers=admin_headers, json={"confirm_slug": "acme-loans", **REASON})
    assert r.status_code == 204

    # Gone for its members, listed under "deleted" for admins.
    assert (await client.get(f"/v1/orgs/{org['id']}", headers=owner_headers)).status_code == 404
    assert (await client.get("/v1/auth/me", headers=owner_headers)).json()["memberships"] == []
    assert (await client.get("/v1/admin/orgs", headers=admin_headers)).json() == []
    deleted = (await client.get("/v1/admin/orgs?deleted=true", headers=admin_headers)).json()
    assert deleted[0]["status"] == "SUSPENDED"

    r = await client.post(f"{url}/restore", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "SUSPENDED"


async def test_sign_out_everywhere_invalidates_tokens(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    me = (await client.get("/v1/auth/me", headers=owner_headers)).json()
    refresh = (
        await client.post("/v1/auth/login", json={"email": "owner@acme.example.com", "password": "owner-password-1"})
    ).json()["refresh_token"]
    r = await client.post(f"/v1/admin/users/{me['id']}/sign-out", headers=admin_headers, json=REASON)
    assert r.status_code == 200, r.text
    assert (await client.get("/v1/auth/me", headers=owner_headers)).status_code == 401
    assert (await client.post("/v1/auth/refresh", json={"refresh_token": refresh})).status_code == 401
    assert await login(client, "owner@acme.example.com", "owner-password-1")


async def test_reset_password_forces_change(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    me = (await client.get("/v1/auth/me", headers=owner_headers)).json()
    r = await client.post(f"/v1/admin/users/{me['id']}/reset-password", headers=admin_headers, json=REASON)
    assert r.status_code == 200, r.text
    temp = r.json()["temp_password"]
    assert r.json()["user"]["must_change_password"] is True

    headers = await login(client, "owner@acme.example.com", temp)
    assert (await client.get("/v1/auth/me", headers=headers)).json()["must_change_password"] is True
    bad = await client.post(
        "/v1/auth/change-password", headers=headers, json={"current_password": "nope", "new_password": "a-new-pass-1"}
    )
    assert bad.status_code == 400
    r = await client.post(
        "/v1/auth/change-password", headers=headers, json={"current_password": temp, "new_password": "a-new-pass-1"}
    )
    assert r.status_code == 200
    fresh = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert (await client.get("/v1/auth/me", headers=fresh)).json()["must_change_password"] is False
    assert (await client.get("/v1/auth/me", headers=headers)).status_code == 401  # the old session ended


async def test_lockout_and_unlock(client: AsyncClient, admin_headers: dict[str, str], org: dict) -> None:
    for i in range(20):
        if i % 10 == 0:
            ratelimit.reset()  # step past the per-minute rate limit, as a slow attacker would
        r = await client.post("/v1/auth/login", json={"email": "owner@acme.example.com", "password": "wrong"})
        assert r.status_code == 401
    ratelimit.reset()
    good = {"email": "owner@acme.example.com", "password": "owner-password-1"}
    assert (await client.post("/v1/auth/login", json=good)).status_code == 423

    users = (await client.get("/v1/admin/users?filter=locked", headers=admin_headers)).json()
    assert [u["email"] for u in users["items"]] == ["owner@acme.example.com"]
    events = (await client.get("/v1/admin/auth-events?ok=false", headers=admin_headers)).json()
    assert events["locked_now"] == 1
    assert {e["failure"] for e in events["items"]} == {"wrong_password", "locked"}

    r = await client.post(f"/v1/admin/users/{users['items'][0]['id']}/unlock", headers=admin_headers, json=REASON)
    assert r.status_code == 200
    assert r.json()["locked"] is False
    assert (await client.post("/v1/auth/login", json=good)).status_code == 200


async def test_platform_admin_guards(client: AsyncClient, admin_headers: dict[str, str], org: dict) -> None:
    admin_id = await _admin_id(client, admin_headers)
    demote = {"is_platform_admin": False, **REASON}
    r = await client.put(f"/v1/admin/users/{admin_id}/platform-admin", headers=admin_headers, json=demote)
    assert r.status_code == 409
    r = await client.post(f"/v1/admin/users/{admin_id}/disable", headers=admin_headers, json=REASON)
    assert r.status_code == 409

    # A second admin, created from the console with a one-time password.
    r = await client.post(
        "/v1/admin/users", headers=admin_headers, json={"email": "ops@example.com", "is_platform_admin": True}
    )
    assert r.status_code == 201, r.text
    second = r.json()
    ops = await login(client, "ops@example.com", second["temp_password"])
    me = (await client.get("/v1/auth/me", headers=ops)).json()
    assert me["is_platform_admin"] and me["must_change_password"]

    # Removing admin access ends that admin's sessions at once.
    r = await client.put(f"/v1/admin/users/{second['user']['id']}/platform-admin", headers=admin_headers, json=demote)
    assert r.json()["is_platform_admin"] is False
    assert (await client.get("/v1/admin/overview", headers=ops)).status_code == 401


async def test_create_org_user_needs_org_and_role(
    client: AsyncClient, admin_headers: dict[str, str], org: dict
) -> None:
    url = "/v1/admin/users"
    r = await client.post(url, headers=admin_headers, json={"email": "x@example.com"})
    assert r.status_code == 422
    r = await client.post(url, headers=admin_headers, json={"email": "x@example.com", "org_id": org["id"]})
    assert r.status_code == 422
    r = await client.post(
        url, headers=admin_headers, json={"email": "x@example.com", "org_id": org["id"], "role": "VIEWER"}
    )
    assert r.status_code == 201
    assert r.json()["user"]["orgs"] == [{"id": org["id"], "name": "Acme Loans", "role": "VIEWER"}]
    r = await client.post(url, headers=admin_headers, json={"email": ADMIN_EMAIL, "is_platform_admin": True})
    assert r.status_code == 409


async def test_health_reports_every_check(client: AsyncClient, admin_headers: dict[str, str]) -> None:
    body = (await client.get("/v1/admin/health", headers=admin_headers)).json()
    keys = {c["key"] for c in body["checks"]}
    assert {"database", "livekit", "sip_trunk", "agent_runtime", "jobs", "webhooks"} <= keys
    db = next(c for c in body["checks"] if c["key"] == "database")
    assert db["status"] == "ok"
