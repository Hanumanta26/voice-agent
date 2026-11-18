from httpx import AsyncClient

from tests.conftest import login

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret"}
CONFIG = {"prompt": "You answer questions about Acme Loans.", "first_message": "Acme Loans, hello!", "language": "hi"}
DID = "+912235346110"


async def _setup(client: AsyncClient, admin: dict[str, str], owner: dict[str, str], org_id: str) -> tuple[str, str]:
    """Add a DID, give it to the org, and point it at a new agent. Returns (number_id, agent_id)."""
    number = await client.post("/v1/admin/phone-numbers", headers=admin, json={"e164": DID, "org_id": org_id})
    assert number.status_code == 201, number.text
    agent = await client.post(f"/v1/orgs/{org_id}/agents", headers=owner, json={"name": "Front desk", "config": CONFIG})
    number_id, agent_id = number.json()["id"], agent.json()["id"]
    r = await client.patch(
        f"/v1/orgs/{org_id}/phone-numbers/{number_id}", headers=owner, json={"inbound_agent_id": agent_id}
    )
    assert r.status_code == 200, r.text
    return number_id, agent_id


async def test_inbound_call_runs_the_numbers_agent(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    _, agent_id = await _setup(client, admin_headers, owner_headers, org["id"])
    body = {"room_name": "call-in-abc", "to_number": "2235346110", "from_number": "+919876543210"}
    r = await client.post("/v1/internal/calls/inbound", headers=AGENT_SECRET, json=body)
    assert r.status_code == 200, r.text
    cfg = r.json()
    assert (cfg["direction"], cfg["agent_id"], cfg["first_message"]) == ("INBOUND", agent_id, "Acme Loans, hello!")
    assert cfg["sip_trunk_id"] is None  # inbound: nothing to dial

    # A retry for the same room returns the same call instead of creating a second one.
    again = await client.post("/v1/internal/calls/inbound", headers=AGENT_SECRET, json=body)
    assert again.json()["call_id"] == cfg["call_id"]

    call = (await client.get(f"/v1/orgs/{org['id']}/calls/{cfg['call_id']}", headers=owner_headers)).json()
    assert (call["direction"], call["status"]) == ("INBOUND", "RINGING")
    assert (call["to_number"], call["from_number"]) == (DID, "+919876543210")


async def test_inbound_rejected_without_agent_or_owner(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    url = "/v1/internal/calls/inbound"
    body = {"room_name": "call-in-1", "to_number": DID}
    assert (await client.post(url, headers=AGENT_SECRET, json=body)).status_code == 404  # unknown number

    number = (await client.post("/v1/admin/phone-numbers", headers=admin_headers, json={"e164": DID})).json()
    assert (await client.post(url, headers=AGENT_SECRET, json=body)).status_code == 404  # not assigned

    await client.patch(f"/v1/admin/phone-numbers/{number['id']}", headers=admin_headers, json={"org_id": org["id"]})
    assert (await client.post(url, headers=AGENT_SECRET, json=body)).status_code == 409  # no agent picked
    assert (await client.post(url, json=body)).status_code == 401  # needs the agent secret


async def test_reassigning_a_number_clears_its_agent(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    number_id, _ = await _setup(client, admin_headers, owner_headers, org["id"])
    r = await client.patch(f"/v1/admin/phone-numbers/{number_id}", headers=admin_headers, json={"org_id": None})
    assert (r.json()["org_id"], r.json()["inbound_agent_id"]) == (None, None)
    assert (await client.get(f"/v1/orgs/{org['id']}/phone-numbers", headers=owner_headers)).json() == []


async def test_org_cannot_use_another_orgs_agent_or_number(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    number_id, agent_id = await _setup(client, admin_headers, owner_headers, org["id"])
    other = (
        await client.post(
            "/v1/orgs",
            headers=admin_headers,
            json={
                "name": "Other",
                "slug": "other",
                "owner_email": "o@other.example.com",
                "owner_password": "password-1",
            },
        )
    ).json()
    other_owner = await login(client, "o@other.example.com", "password-1")
    # Other org cannot touch our number...
    r = await client.patch(
        f"/v1/orgs/{other['id']}/phone-numbers/{number_id}", headers=other_owner, json={"inbound_agent_id": None}
    )
    assert r.status_code == 404
    # ...and we cannot point our number at their agent.
    their_agent = (
        await client.post(f"/v1/orgs/{other['id']}/agents", headers=other_owner, json={"name": "x", "config": CONFIG})
    ).json()
    r = await client.patch(
        f"/v1/orgs/{org['id']}/phone-numbers/{number_id}",
        headers=owner_headers,
        json={"inbound_agent_id": their_agent["id"]},
    )
    assert r.status_code == 404


async def test_only_platform_admins_manage_the_pool(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str]
) -> None:
    assert (await client.get("/v1/admin/phone-numbers", headers=owner_headers)).status_code == 403
    bad = await client.post("/v1/admin/phone-numbers", headers=admin_headers, json={"e164": "2235346110"})
    assert bad.status_code == 422
    ok = await client.post("/v1/admin/phone-numbers", headers=admin_headers, json={"e164": DID})
    assert ok.status_code == 201
    dup = await client.post("/v1/admin/phone-numbers", headers=admin_headers, json={"e164": DID})
    assert dup.status_code == 409
