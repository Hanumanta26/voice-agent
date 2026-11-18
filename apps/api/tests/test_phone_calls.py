from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.modules.calls import service as calls_service

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret"}
CONFIG = {"prompt": "You remind customers about payments.", "first_message": "Hello!", "language": "en-IN"}
MOBILE = "+919876543210"


@pytest.fixture
def dispatched(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Capture agent dispatches instead of calling LiveKit."""
    calls: list[dict[str, Any]] = []

    async def fake_dispatch(*, room: str, agent_metadata: dict[str, Any]) -> None:
        calls.append({"room": room, "metadata": agent_metadata})

    monkeypatch.setattr(calls_service, "dispatch_agent", fake_dispatch)
    return calls


async def _agent(client: AsyncClient, headers: dict[str, str], org_id: str) -> str:
    r = await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Reminder", "config": CONFIG})
    return r.json()["id"]


async def test_phone_call_dispatches_agent_with_dial_details(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    agent_id = await _agent(client, owner_headers, org["id"])
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": MOBILE}
    )
    assert r.status_code == 201, r.text
    call = r.json()
    assert (call["direction"], call["status"]) == ("OUTBOUND", "QUEUED")
    assert (call["to_number"], call["from_number"]) == (MOBILE, "+912200000000")
    assert dispatched == [{"room": f"call-{call['id']}", "metadata": {"call_id": call["id"]}}]

    cfg = (await client.get(f"/v1/internal/calls/{call['id']}/config", headers=AGENT_SECRET)).json()
    assert (cfg["to_number"], cfg["sip_trunk_id"], cfg["ring_timeout_s"]) == (MOBILE, "ST_test", 40)

    internal = f"/v1/internal/calls/{call['id']}/events"
    await client.post(internal, headers=AGENT_SECRET, json={"type": "ringing"})
    detail = (await client.get(f"/v1/orgs/{org['id']}/calls/{call['id']}", headers=owner_headers)).json()
    assert detail["status"] == "RINGING"


async def test_unanswered_call_fails_with_reason(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    agent_id = await _agent(client, owner_headers, org["id"])
    call_id = (
        await client.post(
            f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": MOBILE}
        )
    ).json()["id"]
    internal = f"/v1/internal/calls/{call_id}/events"
    await client.post(internal, headers=AGENT_SECRET, json={"type": "ringing"})
    await client.post(
        internal, headers=AGENT_SECRET, json={"type": "ended", "payload": {"reason": "busy", "sip_status_code": "486"}}
    )
    detail = (await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}", headers=owner_headers)).json()
    assert (detail["status"], detail["end_reason"]) == ("FAILED", "busy")


@pytest.mark.parametrize("number", ["9876543210", "+14155550100", "+915876543210", "+91987654321"])
async def test_only_indian_mobiles(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]], number: str
) -> None:
    agent_id = await _agent(client, owner_headers, org["id"])
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": number}
    )
    assert r.status_code == 422
    assert dispatched == []


async def test_concurrency_limit(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    agent_id = await _agent(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call"
    limit = org["concurrency_limit"]
    for _ in range(limit):
        assert (await client.post(url, headers=owner_headers, json={"to_number": MOBILE})).status_code == 201
    r = await client.post(url, headers=owner_headers, json={"to_number": MOBILE})
    assert r.status_code == 429
    # Browser test calls do not use trunk channels and are not limited.
    test_call = await client.post(f"/v1/orgs/{org['id']}/agents/{agent_id}/test-call", headers=owner_headers)
    assert test_call.status_code == 201


async def test_dispatch_failure_marks_call_failed(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(**_: Any) -> None:
        raise ConnectionError("livekit down")

    monkeypatch.setattr(calls_service, "dispatch_agent", broken)
    agent_id = await _agent(client, owner_headers, org["id"])
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": MOBILE}
    )
    assert r.status_code == 502
    calls = (await client.get(f"/v1/orgs/{org['id']}/calls", headers=owner_headers)).json()
    assert (calls[0]["status"], calls[0]["end_reason"]) == ("FAILED", "dispatch_failed")


async def test_phone_calls_need_trunk(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "livekit_sip_trunk_id", "")
    agent_id = await _agent(client, owner_headers, org["id"])
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": MOBILE}
    )
    assert r.status_code == 503
