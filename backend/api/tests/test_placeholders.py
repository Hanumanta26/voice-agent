"""A caller never hears "{name}": calls with a missing detail are refused, and blanks are never read aloud."""

from typing import Any

import pytest
from httpx import AsyncClient

from app.models.campaign import ContactStatus
from app.services import placeholders
from tests import test_campaigns
from tests.test_campaigns import _campaign, _contacts, _tick
from tests.test_speech_to_speech import AGENT_SECRET, _agent

TEXTS = {"prompt": "You call {name} about the {role} role.", "first_message": "Hi {name}! This is {company} calling."}


async def test_the_console_call_needs_every_detail(
    client: AsyncClient, org: dict, owner_headers: dict, switch: Any
) -> None:
    agent = await _agent(client, owner_headers, org["id"], **TEXTS)
    url = f"/v1/orgs/{org['id']}/agents/{agent['id']}/phone-call"
    body: dict[str, Any] = {"to_number": "+919876543210", "variables": {"name": "  "}}
    r = await client.post(url, headers=owner_headers, json=body)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "MISSING_DETAILS" and r.json()["detail"]["fields"] == ["name", "role"]
    assert switch.rang == []  # nobody was rung

    body["variables"] = {"name": "Asha", "role": "support"}
    r = await client.post(url, headers=owner_headers, json=body)
    assert r.status_code == 201, r.text
    cfg = (await client.get(f"/v1/internal/calls/{r.json()['id']}/config", headers=AGENT_SECRET)).json()
    assert cfg["first_message"] == f"Hi Asha! This is {org['name']} calling."
    assert cfg["prompt"] == "You call Asha about the support role."


async def test_browser_tests_get_sample_details(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    agent = await _agent(client, owner_headers, org["id"], **(TEXTS | {"prompt": "About {role} and {salary_band}."}))
    r = await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)
    cfg = (await client.get(f"/v1/internal/calls/{r.json()['call_id']}/config", headers=AGENT_SECRET)).json()
    assert cfg["first_message"] == "Hi Alex! This is Sample Studio calling."
    assert cfg["prompt"] == "About support specialist and (not known)."


async def test_a_campaign_skips_only_the_contact_with_a_blank(
    client: AsyncClient, org: dict, owner_headers: dict, switch: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(test_campaigns.CONFIG, "first_message", "Hello {name}!")
    c = await _campaign(client, owner_headers, org["id"], max_concurrency=5)
    url = f"/v1/orgs/{org['id']}"
    body = {"consent_confirmed": True, "csv": "phone,name\n9876543210,\n9876543211,Asha"}
    await client.post(f"{url}/campaigns/{c['id']}/contacts/import", headers=owner_headers, json=body)
    await client.post(f"{url}/campaigns/{c['id']}/start", headers=owner_headers)
    await _tick()
    blank, asha = await _contacts()
    assert (blank.status, blank.last_result) == (ContactStatus.SKIPPED, "missing name")
    assert asha.status == ContactStatus.CALLING and len(switch.rang) == 1


async def test_a_full_workspace_does_not_break_the_dialler(
    client: AsyncClient, org: dict, owner_headers: dict, admin_headers: dict, switch: Any
) -> None:
    """The second call is refused (one call at a time): the contact waits, and other campaigns are still served."""
    await client.patch(f"/v1/orgs/{org['id']}", headers=admin_headers, json={"concurrency_limit": 1})
    for phones in ("9876543210\n9876543211\n9876543212", "9876543213"):
        c = await _campaign(client, owner_headers, org["id"], max_concurrency=3)
        url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
        body = {"consent_confirmed": True, "csv": f"phone\n{phones}"}
        await client.post(f"{url}/contacts/import", headers=owner_headers, json=body)
        await client.post(f"{url}/start", headers=owner_headers)
    assert await _tick() == 1
    statuses = [x.status for x in await _contacts()]
    assert statuses.count(ContactStatus.CALLING) == 1 and statuses.count(ContactStatus.PENDING) == 3
    assert len(switch.rang) == 1


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Hello, am I speaking with {name}? I am calling from Acme.", "I am calling from Acme."),
        ("Hi {name}!", ""),
        ("Hello there.", "Hello there."),
        ("क्या मैं {name} से बात कर रही हूं? नमस्ते।", "नमस्ते।"),
    ],
)
def test_sentences_with_a_blank_are_not_read_out(text: str, said: str) -> None:
    assert placeholders.spoken(text) == said
