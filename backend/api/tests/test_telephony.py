"""Our own call control (Asterisk via ARI), customers' own SIP lines, prices and prepaid balances."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.models.call import Call
from app.models.tenancy import Organization
from app.services import billing
from app.telephony.controller import Controller, classify

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret-that-is-32-chars-long"}
CONFIG = {"prompt": "You remind customers about payments.", "first_message": "Hello!"}
MOBILE = "+919876543210"


async def _agent(client: AsyncClient, headers: dict[str, str], org_id: str) -> str:
    r = await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Reminder", "config": CONFIG})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _call(client: AsyncClient, headers: dict[str, str], org_id: str, agent_id: str, **body: Any) -> Any:
    return await client.post(
        f"/v1/orgs/{org_id}/agents/{agent_id}/phone-call", headers=headers, json={"to_number": MOBILE} | body
    )


async def _detail(client: AsyncClient, headers: dict[str, str], org_id: str, call_id: str) -> dict:
    return (await client.get(f"/v1/orgs/{org_id}/calls/{call_id}", headers=headers)).json()


async def _talked_for(call_id: str, seconds: int) -> None:
    async with get_sessionmaker()() as s:
        call = await s.get(Call, uuid.UUID(call_id))
        assert call is not None
        call.started_at = utcnow() - timedelta(seconds=seconds)
        await s.commit()


# --- the controller -------------------------------------------------------------------------------------------------


async def test_outbound_call_is_bridged_to_the_runtime_and_ends_when_the_agent_leaves(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, fake_ari: Any
) -> None:
    call = (await _call(client, owner_headers, org["id"], await _agent(client, owner_headers, org["id"]))).json()
    phone, controller = f"vap-{call['id']}", Controller()

    await controller.handle({"type": "ChannelStateChange", "channel": {"id": phone, "state": "Ringing"}})
    assert (await _detail(client, owner_headers, org["id"], call["id"]))["status"] == "RINGING"

    await controller.handle({"type": "StasisStart", "args": ["outbound", call["id"]], "channel": {"id": phone}})
    assert fake_ari.media == [(f"vapm-{call['id']}", call["id"])]
    assert fake_ari.bridged == [(f"vapb-{call['id']}", (phone, f"vapm-{call['id']}"))]
    assert (await _detail(client, owner_headers, org["id"], call["id"]))["status"] == "IN_PROGRESS"

    # The agent hung up: the runtime records why, then its media leg ends and the controller ends the phone leg.
    internal = f"/v1/internal/calls/{call['id']}/events"
    await client.post(internal, headers=AGENT_SECRET, json={"type": "ended", "payload": {"reason": "agent_hangup"}})
    await controller.handle({"type": "ChannelDestroyed", "channel": {"id": f"vapm-{call['id']}"}, "cause": 16})
    detail = await _detail(client, owner_headers, org["id"], call["id"])
    assert (detail["status"], detail["end_reason"]) == ("COMPLETED", "agent_hangup")
    assert phone in fake_ari.hung_up
    assert [e["type"] for e in detail["events"]].count("ended") == 1

    # The phone leg's own end, arriving afterwards, changes nothing.
    await controller.handle({"type": "ChannelDestroyed", "channel": {"id": phone}, "cause": 16})
    assert (await _detail(client, owner_headers, org["id"], call["id"]))["end_reason"] == "agent_hangup"


async def test_media_lost_without_a_reason_still_ends_the_call(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, fake_ari: Any
) -> None:
    call = (await _call(client, owner_headers, org["id"], await _agent(client, owner_headers, org["id"]))).json()
    phone, controller = f"vap-{call['id']}", Controller()
    await controller.handle({"type": "StasisStart", "args": ["outbound", call["id"]], "channel": {"id": phone}})
    # The runtime died without a word: the controller closes the call and hangs up the phone.
    await controller.handle({"type": "ChannelDestroyed", "channel": {"id": f"vapm-{call['id']}"}, "cause": 16})
    detail = await _detail(client, owner_headers, org["id"], call["id"])
    assert (detail["status"], detail["end_reason"]) == ("COMPLETED", "media_closed")
    assert phone in fake_ari.hung_up


@pytest.mark.parametrize(("cause", "reason"), [(17, "busy"), (19, "no_answer"), (1, "dial_failed")])
async def test_unanswered_call_ends_with_the_carriers_reason(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, fake_ari: Any, cause: int, reason: str
) -> None:
    call = (await _call(client, owner_headers, org["id"], await _agent(client, owner_headers, org["id"]))).json()
    await Controller().handle({"type": "ChannelDestroyed", "channel": {"id": f"vap-{call['id']}"}, "cause": cause})
    detail = await _detail(client, owner_headers, org["id"], call["id"])
    assert (detail["status"], detail["end_reason"]) == ("FAILED", reason)
    assert classify(cause) == reason


async def test_call_fails_cleanly_when_the_runtime_is_unreachable(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, fake_ari: Any
) -> None:
    call = (await _call(client, owner_headers, org["id"], await _agent(client, owner_headers, org["id"]))).json()
    fake_ari.fail_media = True
    phone = f"vap-{call['id']}"
    await Controller().handle({"type": "StasisStart", "args": ["outbound", call["id"]], "channel": {"id": phone}})
    assert phone in fake_ari.hung_up
    assert (await _detail(client, owner_headers, org["id"], call["id"]))["status"] == "FAILED"


async def test_transfer_hands_the_caller_to_a_person(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, fake_ari: Any, switch: Any
) -> None:
    call = (await _call(client, owner_headers, org["id"], await _agent(client, owner_headers, org["id"]))).json()
    phone, controller = f"vap-{call['id']}", Controller()
    internal = f"/v1/internal/calls/{call['id']}/transfer"
    # Not before the call is answered.
    assert (await client.post(internal, headers=AGENT_SECRET, json={"to_number": "+919999988888"})).status_code == 409
    await controller.handle({"type": "StasisStart", "args": ["outbound", call["id"]], "channel": {"id": phone}})
    r = await client.post(internal, headers=AGENT_SECRET, json={"to_number": "+919999988888"})
    assert r.status_code == 204, r.text
    assert switch.transfers == [(call["id"], "+919999988888")]

    leg = f"vapt-{call['id']}"
    await controller.handle({"type": "StasisStart", "args": ["transfer", call["id"]], "channel": {"id": leg}})
    assert fake_ari.bridged[-1] == (f"vapb-{call['id']}", (leg,))
    assert f"vapm-{call['id']}" in fake_ari.hung_up
    # The agent's media leg leaving for the transfer does not end the call...
    await controller.handle({"type": "ChannelDestroyed", "channel": {"id": f"vapm-{call['id']}"}, "cause": 16})
    assert (await _detail(client, owner_headers, org["id"], call["id"]))["status"] == "IN_PROGRESS"
    # ...the caller hanging up does.
    await controller.handle({"type": "ChannelDestroyed", "channel": {"id": phone}, "cause": 16})
    assert (await _detail(client, owner_headers, org["id"], call["id"]))["end_reason"] == "user_hangup"


async def test_our_line_has_a_shared_channel_limit(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "platform_sip_channels", 1)
    agent_id = await _agent(client, owner_headers, org["id"])
    assert (await _call(client, owner_headers, org["id"], agent_id)).status_code == 201
    r = await _call(client, owner_headers, org["id"], agent_id)
    assert (r.status_code, r.json()["detail"]["code"]) == (429, "LINES_BUSY")


# --- prices and balances --------------------------------------------------------------------------------------------


async def test_calls_on_our_line_are_paid_from_the_balance(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict, fake_ari: Any
) -> None:
    rates = {"phone_minute_paise": 100, "ai_minute_paise": 50, "pulse_s": 60, "carrier_minute_paise": 40}
    r = await client.put("/v1/admin/rates", headers=admin_headers, json=rates)
    assert r.status_code == 200, r.text
    assert (await client.get("/v1/admin/rates", headers=owner_headers)).status_code == 403

    agent_id = await _agent(client, owner_headers, org["id"])
    r = await _call(client, owner_headers, org["id"], agent_id)
    assert (r.status_code, r.json()["detail"]["code"]) == (402, "INSUFFICIENT_BALANCE")

    credit = await client.post(
        f"/v1/admin/orgs/{org['id']}/credit", headers=admin_headers, json={"amount_paise": 1000, "note": "UPI 123"}
    )
    assert credit.json()["balance_paise"] == 1000
    call = (await _call(client, owner_headers, org["id"], agent_id)).json()
    # ₹1.50 a minute and ₹10 of credit: the call may last 6 whole minutes.
    assert call["max_duration_s"] == 360

    phone, controller = f"vap-{call['id']}", Controller()
    await controller.handle({"type": "StasisStart", "args": ["outbound", call["id"]], "channel": {"id": phone}})
    await _talked_for(call["id"], 61)
    await controller.handle({"type": "ChannelDestroyed", "channel": {"id": phone}, "cause": 16})

    # 61 seconds = 2 started minutes at ₹1.50.
    bill = (await client.get(f"/v1/orgs/{org['id']}/billing", headers=owner_headers)).json()
    assert bill["balance_paise"] == 700
    assert bill["prices"] == {"phone_minute_paise": 100, "ai_minute_paise": 50, "number_month_paise": 0, "pulse_s": 60}
    assert "carrier_minute_paise" not in bill["prices"]
    charge = bill["transactions"][0]
    assert (charge["kind"], charge["amount_paise"], charge["call_id"]) == ("CALL", -300, call["id"])

    # Ending twice never charges twice.
    async with get_sessionmaker()() as s:
        row = await s.get(Call, uuid.UUID(call["id"]))
        assert row is not None
        await billing.charge_call(s, row)
        await s.commit()
    assert (await client.get(f"/v1/orgs/{org['id']}/billing", headers=owner_headers)).json()["balance_paise"] == 700


async def test_unanswered_calls_cost_nothing(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict, fake_ari: Any
) -> None:
    await client.put("/v1/admin/rates", headers=admin_headers, json={"phone_minute_paise": 100})
    await client.post(f"/v1/admin/orgs/{org['id']}/credit", headers=admin_headers, json={"amount_paise": 500})
    call = (await _call(client, owner_headers, org["id"], await _agent(client, owner_headers, org["id"]))).json()
    await Controller().handle({"type": "ChannelDestroyed", "channel": {"id": f"vap-{call['id']}"}, "cause": 17})
    assert (await client.get(f"/v1/orgs/{org['id']}/billing", headers=owner_headers)).json()["balance_paise"] == 500


async def test_number_rent_is_charged_monthly(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    await client.put("/v1/admin/rates", headers=admin_headers, json={"number_month_paise": 50000})
    r = await client.post("/v1/admin/phone-numbers", headers=admin_headers, json={"e164": "+912235346110"})
    await client.patch(f"/v1/admin/phone-numbers/{r.json()['id']}", headers=admin_headers, json={"org_id": org["id"]})
    async with get_sessionmaker()() as s:
        assert await billing.charge_number_rent(s) == 1
    async with get_sessionmaker()() as s:
        assert await billing.charge_number_rent(s) == 0  # paid for 30 days
    bill = (await client.get(f"/v1/orgs/{org['id']}/billing", headers=owner_headers)).json()
    assert (bill["balance_paise"], bill["transactions"][0]["kind"]) == (-50000, "NUMBER_RENT")


# --- customers' own SIP lines ---------------------------------------------------------------------------------------

TRUNK = {
    "name": "Our Exotel line",
    "host": "sip.example.com",
    "port": 5060,
    "transport": "udp",
    "auth_mode": "password",
    "username": "acme",
    "password": "s3cret-pass",
    "registration": True,
    "number_format": "national",
    "max_channels": 3,
    "numbers": ["+918061234567"],
}


async def test_own_sip_line_is_provisioned_and_its_calls_carry_no_phone_charge(
    client: AsyncClient,
    admin_headers: dict[str, str],
    owner_headers: dict[str, str],
    org: dict,
    fake_ari: Any,
    switch: Any,
) -> None:
    await client.put("/v1/admin/rates", headers=admin_headers, json={"phone_minute_paise": 100, "ai_minute_paise": 50})
    await client.post(f"/v1/admin/orgs/{org['id']}/credit", headers=admin_headers, json={"amount_paise": 1000})
    base = f"/v1/orgs/{org['id']}"
    async with get_sessionmaker()() as s:
        org_row = await s.get(Organization, uuid.UUID(org["id"]))
        assert org_row is not None
        org_row.concurrency_limit = 10  # this test keeps several calls open
        await s.commit()

    r = await client.post(f"{base}/sip-trunks", headers=owner_headers, json=TRUNK)
    assert r.status_code == 201, r.text
    trunk = r.json()
    assert (trunk["status"], trunk["has_password"]) == ("ACTIVE", True)
    assert "password" not in trunk and "password_enc" not in trunk
    endpoint = next(oid for (kind, oid) in fake_ari.objects if kind == "endpoint")
    assert fake_ari.objects[("auth", f"{endpoint}-auth")]["password"] == "s3cret-pass"
    assert fake_ari.objects[("registration", f"{endpoint}-reg")]["server_uri"] == "sip:sip.example.com:5060"
    assert fake_ari.objects[("endpoint", endpoint)]["context"] == "vap-inbound"

    numbers = (await client.get(f"{base}/phone-numbers", headers=owner_headers)).json()
    own = next(n for n in numbers if n["e164"] == "+918061234567")
    assert own["trunk_id"] == trunk["id"]

    agent_id = await _agent(client, owner_headers, org["id"])
    call = (await _call(client, owner_headers, org["id"], agent_id, from_number="+918061234567")).json()
    assert call["from_number"] == "+918061234567"
    assert switch.rang[-1]["endpoint"] == f"PJSIP/09876543210@{endpoint}"
    # Only AI is charged on an own line: ₹0.50 a minute, so ₹10 covers 20 minutes (capped at the 20-minute max).
    assert call["max_duration_s"] == 1200

    # An own line may call abroad; ours may not.
    abroad = await _call(
        client, owner_headers, org["id"], agent_id, to_number="+14155550100", from_number="+918061234567"
    )
    assert abroad.status_code == 201, abroad.text
    assert (await _call(client, owner_headers, org["id"], agent_id, to_number="+14155550100")).status_code == 422

    # The default number decides the line when the call does not name one.
    r = await client.put(f"{base}/default-number", headers=owner_headers, json={"number_id": own["id"]})
    assert r.json()["default_number_id"] == own["id"]
    call = (await _call(client, owner_headers, org["id"], agent_id)).json()
    assert call["from_number"] == "+918061234567"

    assert (await client.get(f"{base}/sip-trunks/{trunk['id']}/state", headers=owner_headers)).json() == {
        "state": "online"
    }
    assert (await client.delete(f"{base}/sip-trunks/{trunk['id']}", headers=owner_headers)).status_code == 204
    assert fake_ari.objects == {}
    numbers = (await client.get(f"{base}/phone-numbers", headers=owner_headers)).json()
    assert all(n["e164"] != "+918061234567" for n in numbers)
    async with get_sessionmaker()() as s:
        org_row = await s.get(Organization, uuid.UUID(org["id"]))
        assert org_row is not None and org_row.default_number_id is None


async def test_own_sip_line_rules(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, fake_ari: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"/v1/orgs/{org['id']}/sip-trunks"
    no_password = TRUNK | {"password": ""}
    assert (await client.post(url, headers=owner_headers, json=no_password)).status_code == 422
    ip_auth = TRUNK | {"auth_mode": "ip", "username": "", "password": "", "registration": False, "numbers": []}
    r = await client.post(url, headers=owner_headers, json=ip_auth)
    assert r.status_code == 201, r.text
    assert not any(kind in ("auth", "registration") for kind, _ in fake_ari.objects)

    monkeypatch.setattr(get_settings(), "allow_private_urls", False)
    private = TRUNK | {"host": "127.0.0.1"}
    assert (await client.post(url, headers=owner_headers, json=private)).status_code == 422

    # Numbers belong to one line on the whole platform.
    monkeypatch.setattr(get_settings(), "allow_private_urls", True)
    assert (await client.post(url, headers=owner_headers, json=TRUNK)).status_code == 201
    assert (await client.post(url, headers=owner_headers, json=TRUNK)).status_code == 409
