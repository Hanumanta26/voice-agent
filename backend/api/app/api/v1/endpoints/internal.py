"""Endpoints the voice agent runtime calls during a call. Protected by the shared AGENT_SECRET."""

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import SessionDep, require_agent_secret
from app.schemas.call import (
    AgentRuntimeConfig,
    CallEventIn,
    InboundCallIn,
    KnowledgeQuery,
    ToolCallIn,
    ToolResult,
)
from app.services import calls as service
from app.services import tool_runner

router = APIRouter(
    prefix="/internal/calls",
    tags=["internal"],
    dependencies=[Depends(require_agent_secret)],
    include_in_schema=False,
)


@router.post("/inbound", response_model=AgentRuntimeConfig)
async def inbound_call(body: InboundCallIn, session: SessionDep) -> AgentRuntimeConfig:
    """A phone call arrived on a DID: create the call and return the config of the agent that answers it."""
    return await service.runtime_config(session, await service.start_inbound_call(session, body))


@router.get("/{call_id}/config", response_model=AgentRuntimeConfig)
async def runtime_config(call_id: uuid.UUID, session: SessionDep) -> AgentRuntimeConfig:
    return await service.runtime_config(session, await service.get_call_any_org(session, call_id))


@router.post("/{call_id}/knowledge/search", response_model=ToolResult)
async def knowledge_search(call_id: uuid.UUID, body: KnowledgeQuery, session: SessionDep) -> ToolResult:
    call = await service.get_call_any_org(session, call_id)
    return await tool_runner.search_knowledge(session, call, body.query)


@router.post("/{call_id}/tools/{name}", response_model=ToolResult)
async def run_tool(call_id: uuid.UUID, name: str, body: ToolCallIn, session: SessionDep) -> ToolResult:
    call = await service.get_call_any_org(session, call_id)
    return await tool_runner.run_tool(session, call, name, body.args)


@router.post("/{call_id}/events", status_code=status.HTTP_204_NO_CONTENT)
async def post_event(call_id: uuid.UUID, body: CallEventIn, session: SessionDep) -> None:
    await service.record_event(session, await service.get_call_any_org(session, call_id), body)
