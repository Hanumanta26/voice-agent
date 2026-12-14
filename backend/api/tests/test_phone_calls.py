from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import get_settings

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret-that-is-32-chars-long"}
CONFIG = {"prompt": "You remind customers about payments.", "first_message": "Hello!", "language": "en-IN"}
MOBILE = "+919876543210"


@pytest.fixture
def dispatched(switch) -> list[dict[str, Any]]:  # noqa: ANN001
    """What the API asked Asterisk to ring."""
    return switch.rang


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
    assert [{"room": d["room"], "metadata": d["metadata"]} for d in dispatched] == [
        {"room": f"vap-{call['id']}", "metadata": {"call_id": call["id"]}}
    ]
    assert dispatched[0]["endpoint"] == "PJSIP/+919876543210@jio"

    cfg = (await client.get(f"/v1/internal/calls/{call['id']}/config", headers=AGENT_SECRET)).json()
    assert (cfg["to_number"], cfg["from_number"], cfg["max_call_s"]) == (MOBILE, "+912200000000", 1200)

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


@pytest.mark.parametrize("number", ["9876543210", "+14155550100", "+910876543210", "+91987654321"])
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
    client: AsyncClient, owner_headers: dict[str, str], org: dict, switch: Any
) -> None:
    switch.fail_next = True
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
    monkeypatch.setattr(get_settings(), "ari_url", "")
    agent_id = await _agent(client, owner_headers, org["id"])
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": MOBILE}
    )
    assert r.status_code == 503
