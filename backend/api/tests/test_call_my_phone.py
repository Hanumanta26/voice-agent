"""Verify your own phone by a code we read out, then have a trial agent call it."""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import ratelimit
from app.core.db import get_sessionmaker
from app.models.call import Call
from app.models.tenancy import PhoneVerification
from app.services import call_finalize, phone_verification
from app.services import calls as calls_service
from tests.test_trial_access import trial_workspace

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret"}
CONFIG = {"prompt": "You remind {name} from {company} about payments.", "first_message": "Hello {name}!"}


@pytest.fixture
def dispatched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    rooms: list[str] = []

    async def fake_dispatch(*, room: str, agent_metadata: dict[str, Any]) -> None:
        rooms.append(room)

    monkeypatch.setattr(calls_service, "dispatch_agent", fake_dispatch)
    monkeypatch.setattr(phone_verification, "dispatch_agent", fake_dispatch)

    # Shared (Redis) limits fall back to the in-process counter in tests.
    async def local(key: str, *, limit: int, window_s: float, shared: bool = False) -> None:
        ratelimit._check_local(key, limit, window_s)

    monkeypatch.setattr(ratelimit, "check", local)
    return rooms


async def _agent(client: AsyncClient, headers: dict[str, str], org_id: str) -> str:
    r = await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Reminder", "config": CONFIG})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _code(phone: str) -> str:
    async with get_sessionmaker()() as s:
        row = await s.scalar(
            select(PhoneVerification)
            .where(PhoneVerification.phone == phone)
            .order_by(PhoneVerification.created_at.desc())
        )
        return row.code


async def test_verify_then_call_my_phone_on_a_trial(client, org, owner_headers, dispatched):
    agent_id = await _agent(client, owner_headers, org["id"])
    await trial_workspace(org)
    base = f"/v1/orgs/{org['id']}"
    # Before verifying, a trial can call no phone at all.
    r = await client.post(f"{base}/agents/{agent_id}/call-me", headers=owner_headers)
    assert r.json()["detail"]["code"] == "PHONE_NOT_VERIFIED"
    assert (
        await client.post(f"{base}/phone-verification", headers=owner_headers, json={"phone": "+14155550100"})
    ).json()["detail"]["code"] == "PHONE_INVALID"

    r = await client.post(f"{base}/phone-verification", headers=owner_headers, json={"phone": "098765 43210"})
    assert r.status_code == 202, r.text
    assert r.json() == {"phone": "+919876543210", "expires_in_s": 600}
    assert len(dispatched) == 1
    code = await _code("+919876543210")
    assert len(code) == 6

    # The runtime reads the code out and hangs up; the code never reaches the call log.
    call_id = dispatched[0].removeprefix("call-")
    cfg = (await client.get(f"/v1/internal/calls/{call_id}/config", headers=AGENT_SECRET)).json()
    assert cfg["announce_only"] and ", ".join(code) in cfg["first_message"] and cfg["to_number"] == "+919876543210"
    events = f"/v1/internal/calls/{call_id}/events"
    for event in (
        {"type": "answered"},
        {"type": "transcript", "payload": {"role": "agent", "text": cfg["first_message"]}},
        {"type": "ended", "payload": {"reason": "announced"}},
    ):
        assert (await client.post(events, headers=AGENT_SECRET, json=event)).status_code == 204
    detail = (await client.get(f"{base}/calls/{call_id}", headers=owner_headers)).json()
    assert code not in str(detail) and detail["transcript"] == []
    async with get_sessionmaker()() as s:
        call = await s.get(Call, uuid.UUID(call_id))
        await call_finalize.finalize(s, call)
        assert call.analyzed_at is not None and not call.reserved_s

    confirm = f"{base}/phone-verification/confirm"
    wrong = "000000" if code != "000000" else "111111"
    assert (await client.post(confirm, headers=owner_headers, json={"code": wrong})).json()["detail"][
        "code"
    ] == "CODE_WRONG"
    r = await client.post(confirm, headers=owner_headers, json={"code": code})
    assert r.status_code == 200 and r.json() == {"verified_phone": "+919876543210"}
    assert (await client.get("/v1/auth/me", headers=owner_headers)).json()["verified_phone"] == "+919876543210"
    # A used code cannot be replayed.
    assert (await client.post(confirm, headers=owner_headers, json={"code": code})).status_code == 410

    r = await client.post(f"{base}/agents/{agent_id}/call-me", headers=owner_headers)
    assert r.status_code == 201, r.text
    call = r.json()
    assert call["direction"] == "OUTBOUND" and call["to_number"] == "+919876543210"
    cfg = (await client.get(f"/v1/internal/calls/{call['id']}/config", headers=AGENT_SECRET)).json()
    assert not cfg["announce_only"] and cfg["max_call_s"] == 180 and "Acme Loans" in cfg["prompt"]
    async with get_sessionmaker()() as s:
        assert (await s.get(Call, uuid.UUID(call["id"]))).reserved_s == 180
    # One trial call at a time, and still no other number: the customer-only phone-call route stays closed.
    assert (await client.post(f"{base}/agents/{agent_id}/call-me", headers=owner_headers)).status_code == 409
    other = await client.post(
        f"{base}/agents/{agent_id}/phone-call", headers=owner_headers, json={"to_number": "+919800000000"}
    )
    assert other.status_code == 403


async def test_codes_expire_after_five_wrong_tries_and_calls_are_rate_limited(client, org, owner_headers, dispatched):
    await _agent(client, owner_headers, org["id"])
    base = f"/v1/orgs/{org['id']}/phone-verification"
    assert (await client.post(base, headers=owner_headers, json={"phone": "+919876543210"})).status_code == 202
    first = await _code("+919876543210")
    assert (await client.post(base, headers=owner_headers, json={"phone": "+919876543210"})).status_code == 202
    second = await _code("+919876543210")
    # Asking again cancels the earlier code.
    async with get_sessionmaker()() as s:
        codes = list(await s.scalars(select(PhoneVerification.code).order_by(PhoneVerification.created_at)))
    assert codes == ["", second] and first
    wrong = "000000" if second != "000000" else "111111"
    for _ in range(5):
        await client.post(f"{base}/confirm", headers=owner_headers, json={"code": wrong})
    r = await client.post(f"{base}/confirm", headers=owner_headers, json={"code": second})
    assert r.status_code == 410
    assert (await client.post(base, headers=owner_headers, json={"phone": "+919876543210"})).status_code == 202
    assert (await client.post(base, headers=owner_headers, json={"phone": "+919876543210"})).status_code == 429
