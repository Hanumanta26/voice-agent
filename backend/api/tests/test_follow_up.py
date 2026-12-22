"""Follow-up from a call's outcome: callbacks, opt-outs and hand-offs, and the lead.next_action webhook."""

import json
from datetime import datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.models.call import CallResult, CallStatus
from app.models.campaign import CampaignStatus, Contact, ContactStatus, DndEntry
from app.models.webhook import WebhookDelivery
from app.services import call_analysis as analysis
from app.services import campaigns
from app.services.call_finalize import aware
from tests.test_campaigns import _campaign, _contacts, _end_call, _tick
from tests.test_speech_to_speech import AGENT_SECRET


async def _answered_with(client: AsyncClient, headers: dict, org: dict, outcome: str, **result: object) -> Contact:
    """A one-contact campaign whose call was answered and analysed with `outcome`; follow-up has run."""
    c = await _campaign(client, headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    await client.post(
        f"{url}/contacts/import", headers=headers, json={"consent_confirmed": True, "csv": "phone\n9876543210"}
    )
    await client.post(f"{url}/start", headers=headers)
    assert await _tick() == 1
    contact = (await _contacts())[0]
    await _end_call(contact.last_call_id, CallStatus.CALL_ENDED, "user_hangup", started=True)
    await _tick()  # reconcile: answered -> DONE, waiting for the analysis
    contact = (await _contacts())[0]
    assert contact.status == ContactStatus.DONE and contact.next_action == ""
    async with get_sessionmaker()() as session:
        from app.models.call import Call

        call = await session.get(Call, contact.last_call_id)
        assert call is not None
        session.add(CallResult(call_id=call.id, org_id=call.org_id, transcript=[], outcome=outcome, **result))
        call.analyzed_at = utcnow()
        await session.commit()
    await _tick()  # follow-up
    return (await _contacts())[0]


@pytest.fixture(autouse=True)
async def hook(client: AsyncClient, owner_headers: dict, org: dict) -> None:
    r = await client.post(
        f"/v1/orgs/{org['id']}/webhooks",
        headers=owner_headers,
        json={"url": "https://crm.example.com/hook", "events": ["lead.next_action"]},
    )
    assert r.status_code == 201, r.text


async def _deliveries() -> list[WebhookDelivery]:
    async with get_sessionmaker()() as session:
        return list(await session.scalars(select(WebhookDelivery).where(WebhookDelivery.event == "lead.next_action")))


async def test_a_callback_at_the_asked_time(client: AsyncClient, owner_headers: dict, org: dict) -> None:
    when = utcnow() + timedelta(hours=26)
    contact = await _answered_with(client, owner_headers, org, "callback_requested", callback_at=when)
    assert contact.status == ContactStatus.PENDING and contact.next_action == "call_back"
    assert contact.next_attempt_at is not None and abs(aware(contact.next_attempt_at) - when) < timedelta(seconds=1)
    assert contact.callbacks == 1
    [d] = await _deliveries()
    assert d.payload["data"]["next_action"] == "call_back" and d.payload["data"]["callback_at"]


async def test_a_callback_without_a_time_is_tomorrow(client: AsyncClient, owner_headers: dict, org: dict) -> None:
    contact = await _answered_with(client, owner_headers, org, "callback_requested")
    assert contact.status == ContactStatus.PENDING and contact.next_attempt_at is not None
    assert aware(contact.next_attempt_at) - utcnow() > timedelta(hours=23)


async def test_the_campaign_waits_for_the_callback(client: AsyncClient, owner_headers: dict, org: dict) -> None:
    await _answered_with(client, owner_headers, org, "callback_requested")
    async with get_sessionmaker()() as session:
        from app.models.campaign import Campaign

        [campaign] = list(await session.scalars(select(Campaign)))
        assert campaign.status == CampaignStatus.RUNNING


async def test_callbacks_stop_after_the_limit(client: AsyncClient, owner_headers: dict, org: dict) -> None:
    contact = await _answered_with(client, owner_headers, org, "callback_requested")
    async with get_sessionmaker()() as session:
        row = await session.get(Contact, contact.id)
        assert row is not None
        row.status, row.next_action, row.callbacks = ContactStatus.DONE, "", campaigns.MAX_CALLBACKS
        await session.commit()
    await _tick()
    contact = (await _contacts())[0]
    assert contact.status == ContactStatus.DONE and contact.next_action == "call_back"  # a person takes it from here


async def test_an_opt_out_goes_on_the_do_not_call_list(client: AsyncClient, owner_headers: dict, org: dict) -> None:
    contact = await _answered_with(client, owner_headers, org, "do_not_call")
    assert contact.status == ContactStatus.DONE and contact.next_action == "do_not_call"
    async with get_sessionmaker()() as session:
        assert await session.scalar(select(DndEntry.phone)) == contact.phone


@pytest.mark.parametrize(
    ("outcome", "action"),
    [("interested", "hand_to_sales"), ("goal_met", "hand_to_sales"), ("not_interested", "closed"), ("other", "review")],
)
async def test_other_outcomes(client: AsyncClient, owner_headers: dict, org: dict, outcome: str, action: str) -> None:
    contact = await _answered_with(client, owner_headers, org, outcome)
    assert (contact.status, contact.next_action) == (ContactStatus.DONE, action)
    [d] = await _deliveries()
    assert d.payload["data"]["phone"] == contact.phone and d.payload["data"]["outcome"] == outcome
    c = (await client.get(f"/v1/orgs/{org['id']}/campaigns/{contact.campaign_id}", headers=owner_headers)).json()
    assert c["progress"].get(action, 1) == 1


async def test_analysis_reads_the_callback_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "groq_api_key", "k")
    now = datetime.fromisoformat("2026-12-22T10:00:00+05:30")
    content = json.dumps({"summary": "S", "outcome": "callback_requested", "callback_at": "2026-12-23T17:00:00+05:30"})
    seen: list[str] = []

    def groq(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content)["messages"][0]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    out = await analysis.analyze(
        [{"role": "user", "text": "Call me tomorrow at five"}],
        [],
        httpx.AsyncClient(transport=httpx.MockTransport(groq)),
        now,
    )
    assert out["callback_at"] == datetime.fromisoformat("2026-12-23T17:00:00+05:30")
    assert "Tuesday 2026-12-22 10:00" in seen[0]


@pytest.mark.parametrize(
    "value", ["2026-12-21T17:00:00+05:30", "2027-06-01T10:00:00+05:30", "2026-12-23T17:00", "soon", 5]
)
def test_callback_times_that_are_ignored(value: object) -> None:
    now = datetime.fromisoformat("2026-12-22T10:00:00+05:30")
    assert analysis.parse_callback(value, now) is None


@pytest.mark.parametrize("reason", ["technical_error", "no_response"])
async def test_a_person_we_failed_is_called_again(
    client: AsyncClient, owner_headers: dict, org: dict, reason: str
) -> None:
    """The call connected, but broke down or stayed silent: that is not a conversation."""
    c = await _campaign(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    body = {"consent_confirmed": True, "csv": "phone\n9876543210"}
    await client.post(f"{url}/contacts/import", headers=owner_headers, json=body)
    await client.post(f"{url}/start", headers=owner_headers)
    await _tick()
    call_id = (await _contacts())[0].last_call_id
    r = await client.post(
        f"/v1/internal/calls/{call_id}/events",
        headers=AGENT_SECRET,
        json={"type": "warning", "payload": {"part": "llm", "message": "timeout"}},
    )
    assert r.status_code == 204, r.text
    await _end_call(call_id, CallStatus.CALL_ENDED, reason, started=True)
    await _tick()
    contact = (await _contacts())[0]
    assert (contact.status, contact.last_result) == (ContactStatus.PENDING, reason)
