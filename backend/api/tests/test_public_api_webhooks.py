import json
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.services import call_analysis as analysis
from app.services import call_finalize as finalize
from app.services import calls as calls_service
from app.services import webhooks

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret"}
MOBILE = "+919876543210"
CONFIG = {
    "prompt": "You remind {name} that EMI {amount} is due.",
    "first_message": "Hello {name}!",
    "language": "en-IN",
    "analysis_fields": [
        {"name": "will_pay", "description": "Did they agree to pay?", "type": "boolean"},
        {"name": "pay_date", "description": "When they will pay", "type": "string"},
    ],
}


@pytest.fixture(autouse=True)
def no_livekit(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    deleted: list[str] = []

    async def fake_dispatch(**_: Any) -> None:
        return None

    async def fake_delete(room: str) -> None:
        deleted.append(room)

    monkeypatch.setattr(calls_service, "dispatch_agent", fake_dispatch)
    monkeypatch.setattr(calls_service, "delete_room", fake_delete)
    return deleted


async def _key(client: AsyncClient, owner: dict[str, str], org_id: str, scopes: list[str] | None = None) -> dict:
    body: dict[str, Any] = {"name": "CRM"} | ({"scopes": scopes} if scopes is not None else {})
    r = await client.post(f"/v1/orgs/{org_id}/api-keys", headers=owner, json=body)
    return {"X-API-Key": r.json()["key"]}


async def _agent(client: AsyncClient, owner: dict[str, str], org_id: str) -> str:
    r = await client.post(f"/v1/orgs/{org_id}/agents", headers=owner, json={"name": "EMI reminder", "config": CONFIG})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _place(client: AsyncClient, key: dict[str, str], agent_id: str, **extra: Any) -> httpx.Response:
    body = {"agent_id": agent_id, "to_number": MOBILE, "variables": {"name": "Rohit", "amount": "5,000"}} | extra
    return await client.post("/v1/calls", headers=key, json=body)


async def _talk_and_hang_up(client: AsyncClient, call_id: str) -> None:
    url = f"/v1/internal/calls/{call_id}/events"
    for event in (
        {"type": "answered"},
        {"type": "transcript", "payload": {"role": "agent", "text": "Hello Rohit!"}},
        {"type": "transcript", "payload": {"role": "user", "text": "I will pay on Friday."}},
        {"type": "ended", "payload": {"reason": "participant_disconnected"}},
    ):
        assert (await client.post(url, headers=AGENT_SECRET, json=event)).status_code == 204


# --- public API -----------------------------------------------------------------------------------------


async def test_create_call_fills_variables_and_is_idempotent(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    key = await _key(client, owner_headers, org["id"])
    agent_id = await _agent(client, owner_headers, org["id"])

    r = await _place(client, key | {"Idempotency-Key": "lead-42"}, agent_id, metadata={"lead_id": 42})
    assert r.status_code == 201, r.text
    call = r.json()
    assert (call["status"], call["metadata"], call["analyzed"]) == ("QUEUED", {"lead_id": 42}, False)

    again = await _place(client, key | {"Idempotency-Key": "lead-42"}, agent_id)
    assert (again.status_code, again.json()["id"]) == (200, call["id"])

    cfg = (await client.get(f"/v1/internal/calls/{call['id']}/config", headers=AGENT_SECRET)).json()
    assert cfg["prompt"] == "You remind Rohit that EMI 5,000 is due."
    assert cfg["first_message"] == "Hello Rohit!"

    listed = (await client.get("/v1/calls", headers=key)).json()
    assert [c["id"] for c in listed] == [call["id"]]


async def test_scopes_and_org_isolation(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent_id = await _agent(client, owner_headers, org["id"])
    read_only = await _key(client, owner_headers, org["id"], scopes=["calls:read"])
    assert (await _place(client, read_only, agent_id)).status_code == 403
    assert (await client.get("/v1/calls", headers=read_only)).status_code == 200
    assert (await client.get("/v1/calls")).status_code == 401
    assert (await client.get(f"/v1/calls/{agent_id}", headers=read_only)).status_code == 404


async def test_cancel(client: AsyncClient, owner_headers: dict[str, str], org: dict, no_livekit: list[str]) -> None:
    key = await _key(client, owner_headers, org["id"])
    call = (await _place(client, key, await _agent(client, owner_headers, org["id"]))).json()
    r = await client.post(f"/v1/calls/{call['id']}/cancel", headers=key)
    assert (r.json()["status"], r.json()["end_reason"]) == ("FAILED", "cancelled")
    assert no_livekit == [f"call-{call['id']}"]


# --- finalize: analysis + webhooks ----------------------------------------------------------------------


async def test_completed_call_is_analysed_and_signed_webhooks_go_out(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "groq_api_key", "test")

    async def fake_analyze(transcript: list[dict[str, Any]], fields: list[dict[str, Any]]) -> dict[str, Any]:
        assert [f["name"] for f in fields] == ["will_pay", "pay_date"]
        assert transcript[-1]["text"] == "I will pay on Friday."
        return {"summary": "Rohit will pay on Friday.", "outcome": "goal_met", "extracted": {"will_pay": True}}

    monkeypatch.setattr(analysis, "analyze", fake_analyze)

    hook = await client.post(
        f"/v1/orgs/{org['id']}/webhooks", headers=owner_headers, json={"url": "https://crm.example.com/hook"}
    )
    assert hook.status_code == 201, hook.text
    secret = (await client.get(f"/v1/orgs/{org['id']}/webhooks/signing-secret", headers=owner_headers)).json()["secret"]

    key = await _key(client, owner_headers, org["id"])
    agent_id = await _agent(client, owner_headers, org["id"])
    call = (await _place(client, key, agent_id, webhook_url="https://other.example.com/cb")).json()
    await _talk_and_hang_up(client, call["id"])

    async with get_sessionmaker()() as session:
        assert await finalize.finalize_due(session) == 1
        assert await finalize.finalize_due(session) == 0  # only once

    got = (await client.get(f"/v1/calls/{call['id']}", headers=key)).json()
    assert (got["analyzed"], got["outcome"], got["summary"]) == (True, "goal_met", "Rohit will pay on Friday.")
    assert got["extracted"] == {"will_pay": True}

    received: list[httpx.Request] = []

    def receiver(request: httpx.Request) -> httpx.Response:
        received.append(request)
        # The registered endpoint is down the first time; the per-call URL works.
        fail = (
            request.url.host == "crm.example.com" and len([r for r in received if r.url.host == "crm.example.com"]) == 1
        )
        return httpx.Response(500 if fail else 204)

    transport = httpx.AsyncClient(transport=httpx.MockTransport(receiver))
    async with get_sessionmaker()() as session:
        assert await webhooks.deliver_due(session, transport) == 2
        assert await webhooks.deliver_due(session, transport) == 0  # the failed one waits for its retry

    assert sorted(r.url.host for r in received) == ["crm.example.com", "other.example.com"]
    for request in received:
        assert request.headers["X-VAP-Event"] == "call.completed"
        assert webhooks.verify(secret, request.content, request.headers["X-VAP-Signature"])
        payload = json.loads(request.content)
        assert payload["data"]["id"] == call["id"]
        assert payload["data"]["extracted"] == {"will_pay": True}
        assert payload["data"]["variables"] == {"name": "Rohit", "amount": "5,000"}

    deliveries = (await client.get(f"/v1/orgs/{org['id']}/webhooks/deliveries", headers=owner_headers)).json()
    by_url = {d["url"]: d for d in deliveries}
    assert by_url["https://other.example.com/cb"]["status"] == "DELIVERED"
    failed = by_url["https://crm.example.com/hook"]
    assert (failed["status"], failed["attempts"], failed["last_status_code"]) == ("PENDING", 1, 500)


async def test_unanswered_call_gets_outcome_without_llm(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def must_not_run(*_: Any) -> dict[str, Any]:
        raise AssertionError("no transcript, no LLM call")

    monkeypatch.setattr(analysis, "analyze", must_not_run)
    key = await _key(client, owner_headers, org["id"])
    call = (await _place(client, key, await _agent(client, owner_headers, org["id"]))).json()
    await client.post(
        f"/v1/internal/calls/{call['id']}/events",
        headers=AGENT_SECRET,
        json={"type": "ended", "payload": {"reason": "busy"}},
    )
    async with get_sessionmaker()() as session:
        await finalize.finalize_due(session)
    got = (await client.get(f"/v1/calls/{call['id']}", headers=key)).json()
    assert (got["status"], got["outcome"], got["analyzed"]) == ("FAILED", "busy", True)


async def test_browser_test_calls_send_no_webhooks(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    await client.post(
        f"/v1/orgs/{org['id']}/webhooks", headers=owner_headers, json={"url": "https://crm.example.com/h"}
    )
    agent_id = await _agent(client, owner_headers, org["id"])
    call_id = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent_id}/test-call", headers=owner_headers)).json()[
        "call_id"
    ]
    await client.post(f"/v1/orgs/{org['id']}/calls/{call_id}/hangup", headers=owner_headers)
    async with get_sessionmaker()() as session:
        assert await finalize.finalize_due(session) == 1
    assert (await client.get(f"/v1/orgs/{org['id']}/webhooks/deliveries", headers=owner_headers)).json() == []


async def test_ping_and_secret_rotation(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    base = f"/v1/orgs/{org['id']}/webhooks"
    hook = (await client.post(base, headers=owner_headers, json={"url": "https://crm.example.com/h"})).json()
    ping = await client.post(f"{base}/{hook['id']}/test", headers=owner_headers)
    assert (ping.status_code, ping.json()["event"]) == (202, "ping")
    first = (await client.get(f"{base}/signing-secret", headers=owner_headers)).json()["secret"]
    second = (await client.post(f"{base}/signing-secret/rotate", headers=owner_headers)).json()["secret"]
    assert first.startswith("whsec_") and second != first
    assert (await client.delete(f"{base}/{hook['id']}", headers=owner_headers)).status_code == 204


# --- units ----------------------------------------------------------------------------------------------


def test_signature_round_trip_and_tamper() -> None:
    body = b'{"event":"call.completed"}'
    header = webhooks.sign("whsec_x", body, 1_700_000_000)
    assert webhooks.verify("whsec_x", body, header, now=1_700_000_010)
    assert not webhooks.verify("whsec_x", body + b" ", header, now=1_700_000_010)
    assert not webhooks.verify("whsec_y", body, header, now=1_700_000_010)
    assert not webhooks.verify("whsec_x", body, header, now=1_700_000_000 + 3600)  # replayed too late
    assert not webhooks.verify("whsec_x", body, "garbage")


def test_field_coercion() -> None:
    fields = [
        {"name": "budget", "type": "number"},
        {"name": "ok", "type": "boolean"},
        {"name": "tier", "type": "enum", "options": ["gold", "silver"]},
        {"name": "note", "type": "string"},
    ]
    raw = {"budget": "50,000", "ok": "yes", "tier": "bronze", "note": 7, "extra": "dropped"}
    assert analysis.coerce_fields(raw, fields) == {"budget": 50000.0, "ok": True, "tier": None, "note": "7"}


async def test_analyze_parses_groq_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "groq_api_key", "k")
    content = json.dumps({"summary": "S", "outcome": "made_up", "fields": {"budget": "12"}})

    def groq(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        assert sent["response_format"] == {"type": "json_object"}
        assert "budget" in sent["messages"][0]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    out = await analysis.analyze(
        [{"role": "user", "text": "Twelve"}],
        [{"name": "budget", "description": "Budget", "type": "number"}],
        httpx.AsyncClient(transport=httpx.MockTransport(groq)),
    )
    assert out == {"summary": "S", "outcome": "other", "extracted": {"budget": 12.0}}
