import json
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app.core.netsafe import UnsafeUrl, assert_public_url
from app.modules.calls import tool_runner
from app.modules.knowledge.embeddings import chunk_text, cosine, local_embed
from tests.conftest import login

AGENT_SECRET = {"X-Agent-Secret": "test-agent-secret"}
FAQ = (
    "Our office is open Monday to Saturday, from 9 AM to 6 PM. We are closed on Sundays.\n\n"
    "Home loans start at 8.5 percent interest per year with a tenure up to 30 years.\n\n"
    "To apply you need an Aadhaar card, a PAN card and the last three salary slips."
)


async def _kb(client: AsyncClient, headers: dict[str, str], org_id: str) -> dict:
    r = await client.post(f"/v1/orgs/{org_id}/knowledge-bases", headers=headers, json={"name": "FAQ"})
    assert r.status_code == 201, r.text
    return r.json()


def test_chunking_and_local_embedding() -> None:
    chunks = chunk_text("Hello there. " * 200, size=300, overlap=40)
    assert len(chunks) > 3 and all(len(c) <= 340 for c in chunks)
    assert chunk_text("   ") == []
    a, b, c = (
        local_embed("loan interest rate"),
        local_embed("what is the interest rate of the loan"),
        local_embed("cat"),
    )
    assert cosine(a, b) > cosine(a, c)


async def test_upload_and_search(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    kb = await _kb(client, owner_headers, org["id"])
    base = f"/v1/orgs/{org['id']}/knowledge-bases/{kb['id']}"
    r = await client.post(
        f"{base}/documents", headers=owner_headers, files={"file": ("faq.txt", FAQ.encode(), "text/plain")}
    )
    assert r.status_code == 200, r.text
    assert r.json()["documents"] == [{"source": "faq.txt", "chunks": 1}]

    hits = (
        await client.post(f"{base}/search", headers=owner_headers, json={"query": "what documents to apply"})
    ).json()
    assert hits and "Aadhaar" in hits[0]["text"]
    none = (await client.post(f"{base}/search", headers=owner_headers, json={"query": "zzzz qqqq"})).json()
    assert none == []

    bad = await client.post(
        f"{base}/documents", headers=owner_headers, files={"file": ("x.exe", b"MZ", "application/x")}
    )
    assert bad.status_code == 415
    r = await client.delete(f"{base}/documents", headers=owner_headers, params={"source": "faq.txt"})
    assert r.json()["documents"] == []


async def test_kbs_are_private_to_their_org(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    kb = await _kb(client, owner_headers, org["id"])
    other = (
        await client.post(
            "/v1/orgs",
            headers=admin_headers,
            json={
                "name": "Other",
                "slug": "other",
                "owner_email": "o@other.example.com",
                "owner_password": "password-123",
            },
        )
    ).json()
    other_headers = await login(client, "o@other.example.com", "password-123")
    r = await client.get(f"/v1/orgs/{other['id']}/knowledge-bases/{kb['id']}", headers=other_headers)
    assert r.status_code == 404


async def _agent_with_tools(client: AsyncClient, headers: dict[str, str], org_id: str, kb_id: str) -> tuple[dict, str]:
    tools = [
        {
            "type": "webhook",
            "name": "check_order",
            "description": "Look up an order status",
            "url": "https://shop.example.com/order",
            "headers": {"Authorization": "Bearer s3cret"},
            "parameters": [{"name": "order_id", "description": "The order number"}],
        },
        {"type": "transfer", "name": "to_human", "description": "Hand over to a person", "phone": "+919876543210"},
    ]
    config = {"prompt": "Help callers.", "kb_ids": [kb_id], "tools": tools}
    r = await client.post(f"/v1/orgs/{org_id}/agents", headers=headers, json={"name": "T", "config": config})
    assert r.status_code == 201, r.text
    agent = r.json()
    call = await client.post(f"/v1/orgs/{org_id}/agents/{agent['id']}/test-call", headers=headers)
    return agent, call.json()["call_id"]


async def test_tool_secrets_are_hidden_and_survive_a_resave(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    kb = await _kb(client, owner_headers, org["id"])
    agent, _ = await _agent_with_tools(client, owner_headers, org["id"], kb["id"])
    version = agent["current_version"]
    hook = next(t for t in version["tools"] if t["name"] == "check_order")
    assert hook["headers"] == {"Authorization": "********"}
    assert "s3cret" not in json.dumps(agent)

    # Save again with the masked value: the stored secret is kept, not overwritten with asterisks.
    base = f"/v1/orgs/{org['id']}/agents/{agent['id']}"
    config = {"prompt": "Help callers v2.", "kb_ids": [kb["id"]], "tools": version["tools"]}
    r = await client.put(f"{base}/config", headers=owner_headers, json=config)
    assert r.status_code == 200, r.text

    from app.core import crypto
    from app.core.db import get_sessionmaker
    from app.modules.agents.models import AgentVersion

    async with get_sessionmaker()() as session:
        stored = await session.get(AgentVersion, __import__("uuid").UUID(r.json()["id"]))
        assert stored is not None
        raw = next(t for t in stored.tools if t["name"] == "check_order")["headers"]["Authorization"]
        assert raw.startswith("enc:") and crypto.decrypt(raw) == "Bearer s3cret"


async def test_runtime_config_has_tools_without_secrets(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    kb = await _kb(client, owner_headers, org["id"])
    _, call_id = await _agent_with_tools(client, owner_headers, org["id"], kb["id"])
    cfg = (await client.get(f"/v1/internal/calls/{call_id}/config", headers=AGENT_SECRET)).json()
    assert cfg["has_knowledge"] is True
    assert {t["name"] for t in cfg["tools"]} == {"check_order", "to_human"}
    assert "s3cret" not in json.dumps(cfg) and "shop.example.com" not in json.dumps(cfg)
    assert next(t for t in cfg["tools"] if t["name"] == "to_human")["phone"] == "+919876543210"


async def test_agent_searches_knowledge_during_a_call(
    client: AsyncClient, owner_headers: dict[str, str], org: dict
) -> None:
    kb = await _kb(client, owner_headers, org["id"])
    await client.post(
        f"/v1/orgs/{org['id']}/knowledge-bases/{kb['id']}/text",
        headers=owner_headers,
        json={"title": "faq", "text": FAQ},
    )
    _, call_id = await _agent_with_tools(client, owner_headers, org["id"], kb["id"])
    r = await client.post(
        f"/v1/internal/calls/{call_id}/knowledge/search", headers=AGENT_SECRET, json={"query": "office open on Sunday"}
    )
    assert r.status_code == 200 and "closed on Sundays" in r.json()["result"]


async def test_webhook_tool_calls_the_customer_url_with_secret_header(
    client: AsyncClient, owner_headers: dict[str, str], org: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    kb = await _kb(client, owner_headers, org["id"])
    _, call_id = await _agent_with_tools(client, owner_headers, org["id"], kb["id"])
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, text="Order 42 shipped yesterday")

    real = httpx.AsyncClient
    monkeypatch.setattr(
        tool_runner.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )

    async def allow(_url: str) -> None:
        return None

    monkeypatch.setattr(tool_runner, "assert_public_url", allow)
    url = f"/v1/internal/calls/{call_id}/tools/check_order"
    r = await client.post(url, headers=AGENT_SECRET, json={"args": {"order_id": "42"}})
    assert r.json() == {"ok": True, "result": "Order 42 shipped yesterday"}
    assert seen["auth"] == "Bearer s3cret" and seen["body"]["args"] == {"order_id": "42"}

    missing = await client.post(url, headers=AGENT_SECRET, json={"args": {}})
    assert missing.json()["ok"] is False
    unknown = await client.post(f"/v1/internal/calls/{call_id}/tools/to_human", headers=AGENT_SECRET, json={"args": {}})
    assert unknown.status_code == 404


async def test_private_urls_are_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "allow_private_urls", False)
    for url in ("http://127.0.0.1/x", "http://localhost/x", "http://169.254.169.254/latest", "ftp://example.com"):
        with pytest.raises(UnsafeUrl):
            await assert_public_url(url)


async def test_db_lookup_rules(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    tool = {
        "type": "db_lookup",
        "name": "find_customer",
        "description": "Find a customer",
        "dsn": "postgresql+asyncpg://ro:pw@db.example.com/crm",
        "query": "select name, plan from customers where phone = :phone",
        "parameters": [{"name": "phone", "description": "Phone number"}],
    }
    url = f"/v1/orgs/{org['id']}/agents"

    def body(t: dict[str, Any]) -> dict[str, Any]:
        return {"name": "D", "config": {"prompt": "x", "tools": [t]}}

    assert (await client.post(url, headers=owner_headers, json=body(tool))).status_code == 201
    for bad_query in ("delete from customers", "select 1; drop table x", "select * from t where a = :other"):
        r = await client.post(url, headers=owner_headers, json=body({**tool, "query": bad_query}))
        assert r.status_code == 422, bad_query

    await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "b@acme.example.com", "role": "BUILDER", "password": "password-123"},
    )
    builder = await login(client, "b@acme.example.com", "password-123")
    assert (await client.post(url, headers=builder, json=body(tool))).status_code == 403
