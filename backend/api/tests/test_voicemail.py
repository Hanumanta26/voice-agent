"""Answering machines on outbound calls: the agent setting, what the runtime gets, and how such a call is counted."""

import uuid
from typing import Any

from httpx import AsyncClient

from app.core.db import get_sessionmaker
from app.models.call import Call, CallStatus
from app.models.campaign import ContactStatus
from app.services import call_finalize
from tests.test_campaigns import _campaign, _contacts, _end_call, _tick
from tests.test_speech_to_speech import AGENT_SECRET, _agent


async def test_detection_is_on_by_default(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    agent = await _agent(client, owner_headers, org["id"])
    assert agent["current_version"]["voicemail"] == {"detect": True, "action": "hangup", "message": ""}


async def test_message_to_leave_reaches_the_runtime(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    vm = {"detect": True, "action": "leave_message", "message": "Hi, this is Acme. Please call us back."}
    agent = await _agent(client, owner_headers, org["id"], voicemail=vm)
    assert agent["current_version"]["voicemail"] == vm
    call = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)).json()
    cfg = (await client.get(f"/v1/internal/calls/{call['call_id']}/config", headers=AGENT_SECRET)).json()
    assert cfg["voicemail"] == vm


async def test_leaving_a_message_needs_the_message(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents",
        headers=owner_headers,
        json={"name": "X", "config": {"prompt": "Hi.", "voicemail": {"action": "leave_message", "message": " "}}},
    )
    assert r.status_code == 422 and "message to leave" in r.text


async def test_a_voicemail_call_is_labelled_without_analysis(
    client: AsyncClient, org: dict, owner_headers: dict
) -> None:
    agent = await _agent(client, owner_headers, org["id"])
    call_id = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)).json()[
        "call_id"
    ]
    internal = f"/v1/internal/calls/{call_id}"
    events: list[dict[str, Any]] = [
        {"type": "answered"},
        {"type": "transcript", "payload": {"role": "user", "text": "The number you are calling is switched off"}},
        {"type": "voicemail", "payload": {"via": "phrase", "heard": "switched off", "action": "hangup"}},
        {"type": "ended", "payload": {"reason": "voicemail"}},
    ]
    for event in events:
        r = await client.post(f"{internal}/events", headers=AGENT_SECRET, json=event)
        assert r.status_code == 204, r.text
    async with get_sessionmaker()() as session:
        call = await session.get(Call, uuid.UUID(call_id))
        assert call is not None and call.end_reason == "voicemail"
        await call_finalize.finalize(session, call)  # no LLM: the words came from a recording
    out = (await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}", headers=owner_headers)).json()
    assert out["result"]["outcome"] == "voicemail"
    assert "voicemail" in [e["type"] for e in out["events"]]


async def test_campaign_calls_a_voicemail_contact_again(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, switch: Any
) -> None:
    c = await _campaign(client, owner_headers, org["id"], max_attempts=2, retry_delay_min=30)
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    await client.post(
        f"{url}/contacts/import", headers=owner_headers, json={"consent_confirmed": True, "csv": "phone\n9876543210"}
    )
    await client.post(f"{url}/start", headers=owner_headers)
    assert await _tick() == 1
    contact = (await _contacts())[0]
    await _end_call(contact.last_call_id, CallStatus.COMPLETED, "voicemail", started=True)
    await _tick()
    contact = (await _contacts())[0]
    assert (contact.status, contact.last_result) == (ContactStatus.PENDING, "voicemail")
