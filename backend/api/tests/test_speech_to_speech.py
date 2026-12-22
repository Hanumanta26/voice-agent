"""Speech-to-speech agents: saved per version, tried per call from the playground."""

from httpx import AsyncClient

from tests.test_flow_agents import GRAPH
from tests.test_trial_access import trial_workspace

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret-that-is-32-chars-long"}
PROMPT = {"prompt": "You book clinic appointments.", "first_message": "Hello!"}


async def _agent(client: AsyncClient, headers: dict, org_id: str, **config: object) -> dict:
    r = await client.post(
        f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "Clinic", "config": PROMPT | config}
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_engine_is_saved_and_reaches_the_runtime(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    agent = await _agent(client, owner_headers, org["id"], engine="realtime", realtime={"voice": "cedar"})
    version = agent["current_version"]
    assert version["engine"] == "realtime"
    assert version["realtime"] == {"provider": "openai", "model": "gpt-realtime", "voice": "cedar"}
    call = (await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=owner_headers)).json()
    cfg = (await client.get(f"/v1/internal/calls/{call['call_id']}/config", headers=AGENT_SECRET)).json()
    assert cfg["engine"] == "realtime" and cfg["realtime"]["voice"] == "cedar"


async def test_playground_tries_the_other_engine(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    agent = await _agent(client, owner_headers, org["id"])
    assert agent["current_version"]["engine"] == "pipeline"
    url = f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call"
    call = (await client.post(url, headers=owner_headers, json={"engine": "realtime", "realtime_voice": "ash"})).json()
    cfg = (await client.get(f"/v1/internal/calls/{call['call_id']}/config", headers=AGENT_SECRET)).json()
    assert cfg["engine"] == "realtime" and cfg["realtime"]["voice"] == "ash"
    bad = await client.post(url, headers=owner_headers, json={"engine": "realtime", "realtime_voice": "nobody"})
    assert bad.status_code == 422


async def test_flow_agents_stay_on_the_pipeline(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    flow = {"mode": "FLOW", "engine": "realtime", "flow_graph": GRAPH}
    r = await client.post(f"/v1/orgs/{org['id']}/agents", headers=owner_headers, json={"name": "Flow", "config": flow})
    assert r.status_code == 422 and "prompt mode" in r.text


async def test_trials_may_use_speech_to_speech_with_the_default_model(
    client: AsyncClient, org: dict, owner_headers: dict
) -> None:
    await trial_workspace(org)
    assert (await _agent(client, owner_headers, org["id"], engine="realtime")).get("id")
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents",
        headers=owner_headers,
        json={"name": "Pricey", "config": PROMPT | {"engine": "realtime", "realtime": {"model": "some-big-model"}}},
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "PLAN_FEATURE"
