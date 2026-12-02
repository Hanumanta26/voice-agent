"""Runs the tools an agent calls during a call: knowledge search, webhook tools, database lookups.

The voice agent only sends the tool name and the AI's arguments. URLs, headers and database credentials stay here.
"""

import asyncio
import json
import logging
from typing import Any

import httpx
from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import crypto
from app.core.config import get_settings
from app.core.netsafe import UnsafeUrl, assert_public_url
from app.modules.agents.models import AgentVersion
from app.modules.agents.tools import validate_query
from app.modules.calls.models import Call
from app.modules.knowledge import service as knowledge

logger = logging.getLogger(__name__)

TOOL_TIMEOUT_S = 8.0
MAX_REPLY_CHARS = 2000
MAX_ROWS = 20


class ToolCallIn(BaseModel):
    args: dict[str, Any] = {}


class ToolResult(BaseModel):
    ok: bool
    result: str


async def _version(session: AsyncSession, call: Call) -> AgentVersion:
    version = await session.get(AgentVersion, call.agent_version_id) if call.agent_version_id else None
    if version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The agent version for this call no longer exists")
    return version


async def search_knowledge(session: AsyncSession, call: Call, query: str) -> ToolResult:
    version = await _version(session, call)
    kb_ids = knowledge.kb_ids_of(version.kb_ids)
    if not kb_ids:
        return ToolResult(ok=False, result="This agent has no knowledge base.")
    hits = await knowledge.search(session, call.org_id, kb_ids, query)
    return ToolResult(ok=True, result=knowledge.format_hits(hits)[:MAX_REPLY_CHARS])


def _clip(value: str) -> str:
    return value if len(value) <= MAX_REPLY_CHARS else value[:MAX_REPLY_CHARS] + "…"


async def _webhook(tool: dict[str, Any], call: Call, args: dict[str, Any]) -> ToolResult:
    url = tool["url"]
    try:
        await assert_public_url(url)
    except UnsafeUrl as exc:
        return ToolResult(ok=False, result=f"The tool is not allowed to call that address: {exc}")
    headers = {k: crypto.decrypt(v) for k, v in (tool.get("headers") or {}).items()}
    payload = {"call_id": str(call.id), "metadata": call.metadata_ or {}, "args": args}
    try:
        async with httpx.AsyncClient(timeout=TOOL_TIMEOUT_S, follow_redirects=False) as client:
            if tool.get("method") == "GET":
                r = await client.get(url, params={k: str(v) for k, v in args.items()}, headers=headers)
            else:
                r = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("call %s: tool %s failed: %s", call.id, tool["name"], exc)
        return ToolResult(ok=False, result="The tool could not be reached right now.")
    if r.status_code >= 400:
        return ToolResult(ok=False, result=f"The tool failed with status {r.status_code}.")
    return ToolResult(ok=True, result=_clip(r.text or "Done."))


async def _db_lookup(tool: dict[str, Any], args: dict[str, Any]) -> ToolResult:
    declared = {p["name"] for p in tool.get("parameters", [])}
    validate_query(tool["query"], declared)
    dsn = crypto.decrypt(tool["dsn"])
    url = make_url(dsn)
    own = make_url(get_settings().database_url)
    if (url.host, url.port, url.database) == (own.host, own.port, own.database):
        return ToolResult(ok=False, result="This tool cannot query the platform's own database.")
    if not get_settings().allow_private_urls and not url.drivername.startswith("postgresql+asyncpg"):
        return ToolResult(ok=False, result="Only postgresql+asyncpg database urls are supported.")
    engine = create_async_engine(dsn, poolclass=NullPool)
    params = {k: v for k, v in args.items() if k in declared}
    try:
        async with asyncio.timeout(TOOL_TIMEOUT_S):
            async with engine.connect() as conn:
                if url.drivername.startswith("postgresql"):
                    await conn.execute(text("SET TRANSACTION READ ONLY"))
                rows = (await conn.execute(text(tool["query"]), params)).mappings().fetchmany(MAX_ROWS)
    except Exception as exc:
        logger.warning("db lookup %s failed: %s", tool["name"], type(exc).__name__)
        return ToolResult(ok=False, result="The lookup failed.")
    finally:
        await engine.dispose()
    if not rows:
        return ToolResult(ok=True, result="No matching records.")
    return ToolResult(ok=True, result=_clip(json.dumps([dict(r) for r in rows], default=str, ensure_ascii=False)))


async def run_tool(session: AsyncSession, call: Call, name: str, args: dict[str, Any]) -> ToolResult:
    version = await _version(session, call)
    tool = next((t for t in version.tools if t.get("name") == name), None)
    if tool is None or tool.get("type") not in ("webhook", "db_lookup"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown tool")
    required = {p["name"] for p in tool.get("parameters", []) if p.get("required", True)}
    missing = required - set(args)
    if missing:
        return ToolResult(ok=False, result=f"Missing: {', '.join(sorted(missing))}.")
    if tool["type"] == "webhook":
        return await _webhook(tool, call, args)
    return await _db_lookup(tool, args)
