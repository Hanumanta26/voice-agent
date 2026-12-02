from httpx import AsyncClient

from app.modules.agents.flow import FlowGraph, render_graph, variables_used

GRAPH = {
    "flow": [
        {"id": "identity", "pre_id": None, "pre_tag": ["start"], "question": "Hi, am I speaking with {name}?"},
        {"id": "wrong_person", "pre_id": "identity", "pre_tag": ["no"], "question": "Sorry. Goodbye.", "hangup": True},
        {"id": "budget", "pre_id": "identity", "pre_tag": ["yes"], "question": "What is your monthly budget?"},
        {"id": "closing", "pre_id": "budget", "pre_tag": ["answered"], "question": "Thanks {name}!", "hangup": True},
    ]
}


def _config(**over: object) -> dict:
    return {"mode": "FLOW", "flow_graph": GRAPH, "call_flow": "ivr_ai", **over}


async def test_create_flow_agent(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents", headers=owner_headers, json={"name": "Flow", "config": _config()}
    )
    assert r.status_code == 201, r.text
    v = r.json()["current_version"]
    assert v["mode"] == "FLOW"
    assert v["call_flow"] == "ivr_ai"
    assert [s["id"] for s in v["flow_graph"]["flow"]] == ["identity", "wrong_person", "budget", "closing"]


async def test_flow_mode_needs_graph_and_prompt_mode_needs_prompt(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    url = f"/v1/orgs/{org['id']}/agents"
    no_graph = await client.post(url, headers=owner_headers, json={"name": "x", "config": {"mode": "FLOW"}})
    assert no_graph.status_code == 422
    no_prompt = await client.post(url, headers=owner_headers, json={"name": "x", "config": {"mode": "PROMPT"}})
    assert no_prompt.status_code == 422


def test_graph_validation() -> None:
    steps = GRAPH["flow"]
    FlowGraph.model_validate(GRAPH)
    bad = [
        {"flow": [*steps, {"id": "identity", "pre_id": "budget", "pre_tag": ["x"], "question": "dup"}]},
        {"flow": [*steps, {"id": "orphan", "pre_id": "nope", "pre_tag": ["x"], "question": "?"}]},
        {"flow": [*steps, {"id": "second_root", "question": "?"}]},
        {"flow": [*steps, {"id": "twin", "pre_id": "identity", "pre_tag": ["yes"], "question": "?"}]},
        {"flow": [*steps, {"id": "after_hangup", "pre_id": "closing", "pre_tag": ["x"], "question": "?"}]},
        {
            "flow": [
                {"id": "a", "pre_id": "b", "pre_tag": ["x"], "question": "?"},
                {"id": "b", "pre_id": "a", "pre_tag": ["x"], "question": "?"},
            ]
        },
    ]
    for graph in bad:
        try:
            FlowGraph.model_validate(graph)
        except ValueError:
            continue
        raise AssertionError(f"accepted a bad graph: {graph}")


def test_variables() -> None:
    graph = FlowGraph.model_validate(GRAPH)
    assert variables_used(graph) == ["name"]
    rendered = render_graph(graph.model_dump(), {"name": "Rohit"})
    assert rendered["flow"][0]["question"] == "Hi, am I speaking with Rohit?"
