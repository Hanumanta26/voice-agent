"""Tools the AI can call during a call: knowledge search, webhook tools, database lookups, transfer, end call.

Webhook and database tools run on the API, which holds their URLs and credentials; this module only passes the
AI's arguments over and speaks the reply. Transfers ask the API to ring the person (Asterisk joins them in);
hang-ups end this call's audio.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from runtime.api_client import PlatformApi
from runtime.config import AgentRuntimeConfig, ToolSpec

if TYPE_CHECKING:
    from voice.conversation import Tool

logger = logging.getLogger("vap.agent.tools")

Report = Callable[[str, dict[str, Any]], None]
Hangup = Callable[[], Awaitable[None]]

KNOWLEDGE_HINT = (
    "\n\n# Knowledge\nFor questions about the business, its products, prices or policies, call search_knowledge "
    "first and answer only from what it returns. If it finds nothing, say you will have someone follow up."
)
TOOLS_HINT = (
    "\n\n# Tools\nUse a tool only when the caller's request needs it. Tell the caller briefly what you are doing."
)


def _schema(spec: ToolSpec) -> dict[str, Any]:
    props = {p["name"]: {"type": p.get("type", "string"), "description": p["description"]} for p in spec.parameters}
    required = [p["name"] for p in spec.parameters if p.get("required", True)]
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def extra_instructions(cfg: AgentRuntimeConfig) -> str:
    from voice.voicemail import TOOL_HINT, VoicemailWatch

    voicemail = TOOL_HINT if VoicemailWatch.wanted(cfg) and cfg.engine == "pipeline" else ""
    return (KNOWLEDGE_HINT if cfg.has_knowledge else "") + (TOOLS_HINT if cfg.tools else "") + voicemail


def build_tools(
    cfg: AgentRuntimeConfig,
    api_client: PlatformApi,
    *,
    report: Report,
    hangup: Hangup,
    speech_done: Callable[[], Awaitable[None]],
) -> "list[Tool]":
    from voice.conversation import Tool

    call_id = str(cfg.call_id)
    tools: list[Tool] = []

    if cfg.has_knowledge:

        async def search_knowledge(args: dict[str, Any]) -> str:
            query = str(args.get("query", "")).strip()
            report("tool", {"name": "search_knowledge", "query": query})
            try:
                return await api_client.search_knowledge(call_id, query)
            except Exception:
                logger.exception("call %s: knowledge search failed", call_id)
                return "The knowledge base is not available right now."

        tools.append(
            Tool(
                name="search_knowledge",
                description="Search the business's documents and FAQs for facts to answer the caller.",
                parameters={
                    "type": "object",
                    "properties": {"query": {"type": "string", "description": "What to look up, in a few words"}},
                    "required": ["query"],
                },
                handler=search_knowledge,
            )
        )

    for spec in cfg.tools:
        tools.append(_build_one(spec, cfg, api_client, report, hangup, speech_done))
    return tools


def _build_one(
    spec: ToolSpec,
    cfg: AgentRuntimeConfig,
    api_client: PlatformApi,
    report: Report,
    hangup: Hangup,
    speech_done: Callable[[], Awaitable[None]],
) -> "Tool":
    from voice.conversation import Tool

    call_id = str(cfg.call_id)

    async def handler(args: dict[str, Any]) -> str:
        report("tool", {"name": spec.name, "args": args if spec.type != "db_lookup" else {}})
        if spec.type == "end_call":

            async def later() -> None:
                await speech_done()
                await hangup()

            asyncio.create_task(later())
            return "The call will end after you say goodbye."
        if spec.type == "transfer":
            if cfg.direction == "WEB" or not spec.phone:
                return "Transfers work on phone calls only. Say that a colleague will call back."
            try:
                await api_client.transfer(call_id, spec.phone)
            except Exception as exc:
                logger.warning("call %s: transfer failed: %s", call_id, exc)
                report("transfer", {"to": spec.phone, "ok": False})
                return "The transfer did not work. Apologise and say someone will call back."
            report("transfer", {"to": spec.phone, "requested": True})
            return "The caller is being transferred: tell them in one short sentence to hold for a moment."
        try:
            return await api_client.run_tool(call_id, spec.name, dict(args))
        except Exception:
            logger.exception("call %s: tool %s failed", call_id, spec.name)
            return "The tool is not available right now."

    return Tool(name=spec.name, description=spec.description, parameters=_schema(spec), handler=handler)
