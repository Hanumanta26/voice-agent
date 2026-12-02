"""Tools the AI can call during a call: knowledge search, webhook tools, database lookups, transfer, end call.

Webhook and database tools run on the API, which holds their URLs and credentials; this module only passes
the AI's arguments over and speaks the reply. Transfers and hang-ups need the live room, so they run here.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from livekit import api
from livekit.agents import RunContext, function_tool

from runtime.api_client import PlatformApi
from runtime.config import AgentRuntimeConfig, ToolSpec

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
    return (KNOWLEDGE_HINT if cfg.has_knowledge else "") + (TOOLS_HINT if cfg.tools else "")


def build_tools(
    cfg: AgentRuntimeConfig,
    api_client: PlatformApi,
    lk: api.LiveKitAPI,
    *,
    room_name: str,
    phone_identity: str,
    report: Report,
    hangup: Hangup,
    speech_done: Callable[[], Awaitable[None]],
) -> list[Any]:
    call_id = str(cfg.call_id)
    tools: list[Any] = []

    if cfg.has_knowledge:

        async def search_knowledge(raw_arguments: dict[str, object], context: RunContext) -> str:
            query = str(raw_arguments.get("query", "")).strip()
            report("tool", {"name": "search_knowledge", "query": query})
            try:
                return await api_client.search_knowledge(call_id, query)
            except Exception:
                logger.exception("call %s: knowledge search failed", call_id)
                return "The knowledge base is not available right now."

        tools.append(
            function_tool(
                search_knowledge,
                raw_schema={
                    "name": "search_knowledge",
                    "description": "Search the business's documents and FAQs for facts to answer the caller.",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string", "description": "What to look up, in a few words"}},
                        "required": ["query"],
                    },
                },
            )
        )

    for spec in cfg.tools:
        tools.append(_build_one(spec, call_id, api_client, lk, room_name, phone_identity, report, hangup, speech_done))
    return tools


def _build_one(
    spec: ToolSpec,
    call_id: str,
    api_client: PlatformApi,
    lk: api.LiveKitAPI,
    room_name: str,
    phone_identity: str,
    report: Report,
    hangup: Hangup,
    speech_done: Callable[[], Awaitable[None]],
) -> Any:
    async def handler(raw_arguments: dict[str, object], context: RunContext) -> str:
        report("tool", {"name": spec.name, "args": raw_arguments if spec.type != "db_lookup" else {}})
        if spec.type == "end_call":

            async def _later() -> None:
                await speech_done()
                await hangup()

            asyncio.create_task(_later())
            return "The call will end after you say goodbye."
        if spec.type == "transfer":
            try:
                await lk.sip.transfer_sip_participant(
                    api.TransferSIPParticipantRequest(
                        participant_identity=phone_identity, room_name=room_name, transfer_to=f"tel:{spec.phone}"
                    )
                )
            except Exception as exc:
                logger.warning("call %s: transfer failed: %s", call_id, exc)
                report("transfer", {"to": spec.phone, "ok": False})
                return "The transfer did not work. Apologise and say someone will call back."
            report("transfer", {"to": spec.phone, "ok": True})
            return "The caller is being transferred. Say nothing more."
        try:
            return await api_client.run_tool(call_id, spec.name, dict(raw_arguments))
        except Exception:
            logger.exception("call %s: tool %s failed", call_id, spec.name)
            return "The tool is not available right now."

    return function_tool(
        handler,
        raw_schema={"name": spec.name, "description": spec.description, "parameters": _schema(spec)},
    )
