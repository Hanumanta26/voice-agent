"""The AI agent designer: plain-language description in, a valid agent draft out."""

import json
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.schemas.playground import VOICES
from app.services import agent_designer as designer
from tests.test_trial_access import trial_workspace

SIYA = next(v for v in VOICES if v.name == "Siya")


def draft(**over: Any) -> dict[str, Any]:
    base = {
        "name": "Site visit booking",
        "summary": "Calls website leads, asks budget and area, and books a site visit.",
        "changes": [],
        "questions": ["Which projects are open for visits?"],
        "language": "multi",
        "voice": "Siya",
        "first_message": "Namaste {name}, main ABC Realty se bol rahi hoon.",
        "prompt": "Role: You call people who asked about flats at ABC Realty.\nGoal: book a site visit.",
        "analysis_fields": [
            {"name": "budget_lakhs", "description": "Budget in lakh rupees", "type": "number", "options": []},
            {"name": "area", "description": "Preferred area", "type": "enum", "options": ["Baner", "Wakad"]},
            {"name": "visit_booked", "description": "Was a visit booked?", "type": "boolean", "options": []},
        ],
        "can_end_call": True,
    }
    return base | over


class Model(list[list[dict[str, str]]]):
    """The messages sent to the designer model, one list per call; `queue` holds the drafts it answers with."""

    def __init__(self) -> None:
        super().__init__()
        self.queue: list[dict[str, Any]] = []


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    sent = Model()

    async def fake(messages: list[dict[str, str]], client: Any = None) -> dict[str, Any]:
        sent.append(messages)
        return sent.queue.pop(0) if sent.queue else draft()

    monkeypatch.setattr(designer, "_complete", fake)
    return sent


async def test_design_returns_a_saveable_agent(client: AsyncClient, org: dict, owner_headers: dict, model) -> None:
    body = {"description": "Call our website leads in Hinglish, ask budget and area, and book a site visit."}
    r = await client.post(f"/v1/orgs/{org['id']}/agent-designs", headers=owner_headers, json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["name"] == "Site visit booking" and out["questions"] == ["Which projects are open for visits?"]
    config = out["config"]
    assert config["language"] == "multi" and config["tts"]["voice"] == SIYA.id
    assert [t["type"] for t in config["tools"]] == ["end_call"]
    assert config["analysis_fields"][1]["options"] == ["Baner", "Wakad"]
    # The business name and the owner's words reach the model.
    assert "Acme Loans" in model[0][1]["content"] and "site visit" in model[0][1]["content"]
    created = await client.post(
        f"/v1/orgs/{org['id']}/agents", headers=owner_headers, json={"name": out["name"], "config": config}
    )
    assert created.status_code == 201, created.text


async def test_a_draft_that_breaks_a_rule_is_retried_once(
    client: AsyncClient, org: dict, owner_headers: dict, model
) -> None:
    await trial_workspace(org)
    model.queue.extend([draft(prompt="x" * 5000), draft()])
    r = await client.post(
        f"/v1/orgs/{org['id']}/agent-designs", headers=owner_headers, json={"description": "Remind customers to pay"}
    )
    assert r.status_code == 200, r.text
    assert len(model) == 2 and "cannot be saved" in model[1][-1]["content"]
    model.queue.extend(
        [draft(analysis_fields=[{"name": "Bad Name", "description": "x", "type": "string", "options": []}])] * 2
    )
    r = await client.post(
        f"/v1/orgs/{org['id']}/agent-designs", headers=owner_headers, json={"description": "Remind customers to pay"}
    )
    assert r.status_code == 502


async def test_redesign_changes_wording_but_keeps_integrations(
    client: AsyncClient, org: dict, owner_headers: dict, model
) -> None:
    config = {
        "prompt": "You remind customers about payments.",
        "first_message": "Hello!",
        "tools": [{"type": "transfer", "name": "to_human", "description": "Hand over", "phone": "+919800000000"}],
    }
    agent = (
        await client.post(
            f"/v1/orgs/{org['id']}/agents", headers=owner_headers, json={"name": "Reminder", "config": config}
        )
    ).json()
    model.queue.append(draft(changes=["Asks the budget first"], can_end_call=False, language="en-IN", voice="Siya"))
    r = await client.post(
        f"/v1/orgs/{org['id']}/agents/{agent['id']}/redesign",
        headers=owner_headers,
        json={"instruction": "Ask budget first"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["changes"] == ["Asks the budget first"]
    assert [t["name"] for t in out["config"]["tools"]] == ["to_human"]
    # Siya does not speak en-IN: the designer's pick falls back to a voice that does.
    assert out["config"]["tts"]["voice"] != SIYA.id
    sent = json.loads(model[0][1]["content"].split("The agent as it is now:\n")[1].split("\n\nThe owner")[0])
    assert sent["prompt"] == "You remind customers about payments." and "Ask budget first" in model[0][1]["content"]


async def test_openai_request_uses_strict_structured_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "openai_api_key", "sk-test")
    monkeypatch.setattr(get_settings(), "designer_provider", "openai")
    monkeypatch.setattr(get_settings(), "designer_model", "")
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(draft())}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        result = await designer._complete([{"role": "user", "content": "hi"}], client=c)
    assert result["name"] == "Site visit booking"
    assert seen["url"] == "https://api.openai.com/v1/chat/completions" and seen["auth"] == "Bearer sk-test"
    fmt = seen["body"]["response_format"]
    assert seen["body"]["model"] == "gpt-5.4-mini" and fmt["json_schema"]["strict"] is True
    schema = fmt["json_schema"]["schema"]
    assert schema["additionalProperties"] is False and set(schema["required"]) == set(schema["properties"])


async def test_designer_off_without_a_key(client: AsyncClient, org: dict, owner_headers: dict, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "openai_api_key", "")
    monkeypatch.setattr(get_settings(), "designer_provider", "openai")
    r = await client.post(
        f"/v1/orgs/{org['id']}/agent-designs", headers=owner_headers, json={"description": "Book clinic appointments"}
    )
    assert r.status_code == 503 and r.json()["detail"]["code"] == "DESIGNER_OFF"
