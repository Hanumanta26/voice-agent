
import jwt
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from tests.conftest import login

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret-that-is-32-chars-long"}
CONFIG = {"prompt": "You are a polite loan assistant.", "first_message": "Hello! How can I help?", "language": "hi"}


async def _create_agent(client: AsyncClient, headers: dict[str, str], org_id: str) -> dict:
    r = await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Loan helper", "config": CONFIG})
    assert r.status_code == 201, r.text
    return r.json()


async def test_create_agent_and_new_versions(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    v1 = agent["current_version"]
    assert v1["version"] == 1
    assert v1["stt"] == {"provider": "deepgram", "model": "nova-3"}
    assert v1["llm"]["provider"] == "groq"
    assert v1["tts"]["provider"] == "cartesia"

    base = f"/v1/orgs/{org['id']}/agents/{agent['id']}"
    r = await client.put(f"{base}/config", headers=owner_headers, json={**CONFIG, "prompt": "Be brief."})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2

    got = (await client.get(base, headers=owner_headers)).json()
    assert got["current_version"]["prompt"] == "Be brief."
    versions = (await client.get(f"{base}/versions", headers=owner_headers)).json()
    assert [v["version"] for v in versions] == [2, 1]

    r = await client.patch(base, headers=owner_headers, json={"name": "Renamed"})
    assert r.json()["name"] == "Renamed"
    assert (await client.delete(base, headers=owner_headers)).status_code == 204
    assert (await client.get(base, headers=owner_headers)).status_code == 404


async def test_invalid_config_rejected(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    url = f"/v1/orgs/{org['id']}/agents"
    bad = {"name": "x", "config": {**CONFIG, "language": "klingon"}}
    assert (await client.post(url, headers=owner_headers, json=bad)).status_code == 422
    empty = {"name": "x", "config": {**CONFIG, "prompt": ""}}
    assert (await client.post(url, headers=owner_headers, json=empty)).status_code == 422


async def test_viewer_can_read_but_not_build(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "v@acme.example.com", "role": "VIEWER", "password": "password-123"},
    )
    viewer = await login(client, "v@acme.example.com", "password-123")
    url = f"/v1/orgs/{org['id']}/agents"
    assert (await client.get(url, headers=viewer)).status_code == 200
    assert (await client.post(url, headers=viewer, json={"name": "x", "config": CONFIG})).status_code == 403
    assert (await client.post(f"{url}/{agent['id']}/test-call", headers=viewer)).status_code == 403


async def test_test_call_token_dispatches_agent(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    r = await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["room_name"] == f"web-{out['call_id']}"
    assert out["media_url"] == "ws://runtime.test:8765/ws"

    # The browser shows this token to the voice runtime, which checks it with the shared agent secret.
    claims = jwt.decode(out["token"], get_settings().agent_secret, algorithms=["HS256"], audience="vap-media")
    assert claims["call_id"] == out["call_id"]

    call = (await client.get(f"/v1/orgs/{org['id']}/calls/{out['call_id']}", headers=owner_headers)).json()
    assert call["status"] == "QUEUED"
    assert call["direction"] == "WEB"
    assert call["agent_name"] == "Loan helper"


async def test_test_call_needs_the_voice_runtime(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    monkeypatch.setattr(get_settings(), "media_public_url", "")
    r = await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)
    assert r.status_code == 503


async def test_runtime_flow(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    call_id = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)).json()[
        "call_id"
    ]
    internal = f"/v1/internal/calls/{call_id}"

    assert (await client.get(f"{internal}/config")).status_code == 401
    assert (await client.get(f"{internal}/config", headers={"X-Agent-Secret": "wrong"})).status_code == 401
    cfg = (await client.get(f"{internal}/config", headers=AGENT_SECRET)).json()
    assert cfg["prompt"] == CONFIG["prompt"]
    assert cfg["first_message"] == CONFIG["first_message"]
    assert cfg["language"] == "hi"

    for event in (
        {"type": "answered", "at": "2026-11-18T10:00:00Z"},
        {"type": "transcript", "payload": {"role": "agent", "text": "Hello! How can I help?"}},
        {"type": "transcript", "payload": {"role": "user", "text": "I need a loan."}},
        {"type": "ended", "payload": {"reason": "participant_disconnected"}, "at": "2026-11-18T10:00:42Z"},
    ):
        r = await client.post(f"{internal}/events", headers=AGENT_SECRET, json=event)
        assert r.status_code == 204, r.text

    call = (await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}", headers=owner_headers)).json()
    assert call["status"] == "CALL_ENDED"
    assert call["duration_s"] == 42.0
    assert [(t["role"], t["text"]) for t in call["transcript"]] == [
        ("agent", "Hello! How can I help?"),
        ("user", "I need a loan."),
    ]
    assert call["result"]["transcript"] == call["transcript"]

    # A late duplicate "ended" does not reopen or rewrite the call.
    await client.post(f"{internal}/events", headers=AGENT_SECRET, json={"type": "error", "payload": {}})
    again = (await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}", headers=owner_headers)).json()
    assert again["status"] == "CALL_ENDED"


async def test_hangup_before_agent_joins_fails_call(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    call_id = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)).json()[
        "call_id"
    ]
    r = await client.post(f"/v1/orgs/{org['id']}/calls/{call_id}/hangup", headers=owner_headers)
    assert r.json()["status"] == "FAILED"
    assert r.json()["end_reason"] == "agent_did_not_join"


async def test_calls_are_org_scoped(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    call_id = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)).json()[
        "call_id"
    ]
    other = await client.post(
        "/v1/orgs",
        headers=admin_headers,
        json={"name": "Other", "slug": "other", "owner_email": "o@other.example.com", "owner_password": "password-1"},
    )
    other_id = other.json()["id"]
    other_owner = await login(client, "o@other.example.com", "password-1")
    assert (await client.get(f"/v1/orgs/{other_id}/calls/{call_id}", headers=other_owner)).status_code == 404
    assert (await client.get(f"/v1/orgs/{other_id}/agents/{agent['id']}", headers=other_owner)).status_code == 404
    assert (await client.get(f"/v1/orgs/{other_id}/calls", headers=other_owner)).json() == []


async def test_activate_old_version_rolls_back(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent = await _create_agent(client, owner_headers, org["id"])
    base = f"/v1/orgs/{org['id']}/agents/{agent['id']}"
    v1 = agent["current_version"]
    await client.put(f"{base}/config", headers=owner_headers, json={**CONFIG, "prompt": "Be brief."})

    r = await client.post(f"{base}/versions/{v1['id']}/activate", headers=owner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["current_version"]["version"] == 1
    missing = await client.post(f"{base}/versions/00000000-0000-0000-0000-000000000000/activate", headers=owner_headers)
    assert missing.status_code == 404


async def test_templates_are_valid_configs(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    r = await client.get("/v1/agent-templates", headers=owner_headers)
    assert r.status_code == 200
    templates = r.json()
    assert {t["id"] for t in templates} == {
        "sales_qualifier",
        "appointment_booking",
        "payment_reminder",
        "feedback_survey",
        "candidate_screening",
        "customer_support",
    }
    created = await client.post(
        f"/v1/orgs/{org['id']}/agents",
        headers=owner_headers,
        json={"name": templates[0]["name"], "use_case": templates[0]["use_case"], "config": templates[0]["config"]},
    )
    assert created.status_code == 201, created.text
