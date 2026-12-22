import uuid
from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.db import get_sessionmaker, utcnow
from app.models.call import Call, CallStatus
from app.models.campaign import Campaign, Contact, ContactStatus
from app.services import call_finalize, campaigns

CONFIG = {"prompt": "You remind customers about payments.", "first_message": "Hello {name}!", "language": "en-IN"}
CSV = "\n".join(
    [
        "phone,name,amount,consent",
        "9876543210,Asha,500,yes",
        "+91 98765 43211,Ravi,700,",
        "12345,Bad,1,",
        "9876543210,Dup,2,",
        "9876543212,NoConsent,3,no",
    ]
)


@pytest.fixture
def dispatched(switch) -> list[dict[str, Any]]:  # noqa: ANN001
    """What the API asked Asterisk to ring."""
    return switch.rang


async def _campaign(client: AsyncClient, headers: dict[str, str], org_id: str, **over: object) -> dict:
    agent = (
        await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Reminder", "config": CONFIG})
    ).json()
    body = {"name": "Dec reminders", "agent_id": agent["id"], "window_start": "00:00", "window_end": "23:59", **over}
    r = await client.post(f"/v1/orgs/{org_id}/campaigns", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _tick() -> int:
    async with get_sessionmaker()() as session:
        return await campaigns.tick(session)


async def _contacts() -> list[Contact]:
    async with get_sessionmaker()() as session:
        return list(await session.scalars(select(Contact).order_by(Contact.phone)))


async def _end_call(call_id: object, status: CallStatus, reason: str, started: bool) -> None:
    async with get_sessionmaker()() as session:
        call = await session.get(Call, call_id)
        assert call is not None
        call.status, call.end_reason, call.ended_at = status, reason, utcnow()
        call.started_at = utcnow() if started else None
        await session.commit()


async def test_csv_import_cleans_numbers_and_flags(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    c = await _campaign(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    r = await client.post(f"{url}/contacts/import", headers=owner_headers, json={"csv": CSV})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["added"], out["duplicates"], out["dnd"], out["no_consent"]) == (3, 1, 0, 2)
    assert len(out["rejected"]) == 1 and "12345" in out["rejected"][0]

    contacts = (await client.get(f"{url}/contacts", headers=owner_headers)).json()
    by_phone = {x["phone"]: x for x in contacts}
    assert by_phone["+919876543210"]["variables"] == {"name": "Asha", "amount": "500"}
    assert by_phone["+919876543210"]["status"] == "PENDING"  # consent: yes
    assert by_phone["+919876543212"]["status"] == "SKIPPED"  # consent: no
    assert by_phone["+919876543211"]["status"] == "SKIPPED"  # consent left empty: never assumed
    assert (await client.get(url, headers=owner_headers)).json()["progress"]["total"] == 3


async def test_csv_consent_is_never_assumed(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    c = await _campaign(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    r = await client.post(f"{url}/contacts/import", headers=owner_headers, json={"csv": "phone\n9876543210"})
    assert r.status_code == 422 and "agreed to be called" in r.text

    # Confirmed for the whole file: empty values count as yes; an explicit "no" or an unknown word does not.
    body = {"consent_confirmed": True, "csv": "phone,consent\n9876543210,\n9876543211,no\n9876543212,maybe"}
    out = (await client.post(f"{url}/contacts/import", headers=owner_headers, json=body)).json()
    assert (out["added"], out["no_consent"]) == (3, 2)
    statuses = {x["phone"]: x["status"] for x in (await client.get(f"{url}/contacts", headers=owner_headers)).json()}
    assert statuses == {"+919876543210": "PENDING", "+919876543211": "SKIPPED", "+919876543212": "SKIPPED"}

    logs = (await client.get(f"/v1/orgs/{org['id']}/audit-logs", headers=owner_headers)).json()
    imported = [x for x in logs if x["action"] == "campaign.contacts_imported"]
    assert imported and imported[0]["details"]["consent_confirmed"] is True


async def test_dnd_blocks_import_and_waiting_contacts(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    c = await _campaign(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    await client.post(
        f"{url}/contacts/import",
        headers=owner_headers,
        json={"consent_confirmed": True, "csv": "phone\n9876543210\n9876543211"},
    )
    r = await client.post(f"/v1/orgs/{org['id']}/dnd", headers=owner_headers, json={"phones": ["9876543210"]})
    assert r.json() == {"added": 1}
    after = {x["phone"]: x["status"] for x in (await client.get(f"{url}/contacts", headers=owner_headers)).json()}
    assert after == {"+919876543210": "DND", "+919876543211": "PENDING"}

    again = await client.post(
        f"{url}/contacts/import", headers=owner_headers, json={"consent_confirmed": True, "csv": "phone\n9876543210"}
    )
    assert again.json()["duplicates"] == 1


async def test_dialer_respects_concurrency_and_finishes(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    c = await _campaign(client, owner_headers, org["id"], max_concurrency=2)
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    csv_text = "phone,name\n9876543210,A\n9876543211,B\n9876543212,C\n"
    await client.post(
        f"{url}/contacts/import", headers=owner_headers, json={"consent_confirmed": True, "csv": csv_text}
    )
    assert (await _tick()) == 0  # still a draft
    assert (await client.post(f"{url}/start", headers=owner_headers)).json()["status"] == "RUNNING"

    assert await _tick() == 2  # two at a time
    assert await _tick() == 0  # both still ringing
    assert len(dispatched) == 2
    calling = [x for x in await _contacts() if x.status == ContactStatus.CALLING]
    assert len(calling) == 2 and all(x.attempts == 1 for x in calling)

    async with get_sessionmaker()() as session:
        first = await session.get(Call, calling[0].last_call_id)
        assert first is not None and first.campaign_id is not None
        assert first.variables["name"] in ("A", "B")

    await _end_call(calling[0].last_call_id, CallStatus.COMPLETED, "completed", started=True)
    assert await _tick() == 1  # one slot freed -> the third contact
    await _end_call(calling[1].last_call_id, CallStatus.COMPLETED, "completed", started=True)
    third = next(x for x in await _contacts() if x.attempts == 1 and x.id not in {c.id for c in calling})
    await _end_call(third.last_call_id, CallStatus.COMPLETED, "completed", started=True)
    await _tick()

    assert {x.status for x in await _contacts()} == {ContactStatus.DONE}
    # Answered calls are analysed first (a callback would keep the campaign open), then it completes.
    assert (await client.get(url, headers=owner_headers)).json()["status"] == "RUNNING"
    async with get_sessionmaker()() as session:
        while await call_finalize.finalize_due(session):
            pass
    await _tick()
    final = (await client.get(url, headers=owner_headers)).json()
    assert final["status"] == "COMPLETED"
    assert final["progress"]["done"] == 3


async def test_busy_contact_is_retried_then_exhausted(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    c = await _campaign(client, owner_headers, org["id"], max_attempts=2, retry_delay_min=30)
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    await client.post(
        f"{url}/contacts/import", headers=owner_headers, json={"consent_confirmed": True, "csv": "phone\n9876543210"}
    )
    await client.post(f"{url}/start", headers=owner_headers)

    assert await _tick() == 1
    contact = (await _contacts())[0]
    await _end_call(contact.last_call_id, CallStatus.FAILED, "busy", started=False)
    assert await _tick() == 0  # reconciled, but not due for 30 minutes
    contact = (await _contacts())[0]
    assert (contact.status, contact.attempts, contact.last_result) == (ContactStatus.PENDING, 1, "busy")

    async with get_sessionmaker()() as session:  # time passes
        row = await session.get(Contact, contact.id)
        assert row is not None
        row.next_attempt_at = utcnow() - timedelta(minutes=1)
        await session.commit()
    assert await _tick() == 1
    contact = (await _contacts())[0]
    assert contact.attempts == 2
    await _end_call(contact.last_call_id, CallStatus.FAILED, "no_answer", started=False)
    await _tick()
    assert (await _contacts())[0].status == ContactStatus.EXHAUSTED
    assert (await client.get(url, headers=owner_headers)).json()["status"] == "COMPLETED"


async def test_outside_calling_hours_nothing_is_dialled(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    c = await _campaign(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    await client.post(
        f"{url}/contacts/import", headers=owner_headers, json={"consent_confirmed": True, "csv": "phone\n9876543210"}
    )
    await client.post(f"{url}/start", headers=owner_headers)
    async with get_sessionmaker()() as session:
        campaign = await session.get(Campaign, uuid.UUID(c["id"]))
        assert campaign is not None
        # A one-minute window that is certainly not "now" in IST.
        now = utcnow()
        local = now.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
        hour = (local.hour + 12) % 24
        campaign.window_start, campaign.window_end = f"{hour:02d}:00", f"{hour:02d}:01"
        await session.commit()
    assert await _tick() == 0
    assert dispatched == []


async def test_pause_stops_dialling_and_rules(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, dispatched: list[dict[str, Any]]
) -> None:
    c = await _campaign(client, owner_headers, org["id"])
    url = f"/v1/orgs/{org['id']}/campaigns/{c['id']}"
    assert (await client.post(f"{url}/start", headers=owner_headers)).status_code == 409  # no contacts yet
    await client.post(
        f"{url}/contacts/import", headers=owner_headers, json={"consent_confirmed": True, "csv": "phone\n9876543210"}
    )
    await client.post(f"{url}/start", headers=owner_headers)
    assert (await client.post(f"{url}/pause", headers=owner_headers)).json()["status"] == "PAUSED"
    assert await _tick() == 0
    assert (await client.delete(url, headers=owner_headers)).status_code == 204


async def test_viewer_cannot_manage_campaigns(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    from tests.conftest import login

    await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "v@acme.example.com", "role": "VIEWER", "password": "password-123"},
    )
    viewer = await login(client, "v@acme.example.com", "password-123")
    assert (await client.get(f"/v1/orgs/{org['id']}/campaigns", headers=viewer)).status_code == 200
    r = await client.post(f"/v1/orgs/{org['id']}/dnd", headers=viewer, json={"phones": ["9876543210"]})
    assert r.status_code == 403
