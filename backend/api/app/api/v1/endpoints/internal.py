"""Endpoints the voice runtime calls during a call. Protected by the shared AGENT_SECRET."""

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import SessionDep, require_agent_secret
from app.schemas.call import (
    AgentRuntimeConfig,
    CallEventIn,
    KnowledgeQuery,
    ToolCallIn,
    ToolResult,
    TransferIn,
)
from app.services import calls as service
from app.services import tool_runner

router = APIRouter(
    prefix="/internal/calls",
    tags=["internal"],
    dependencies=[Depends(require_agent_secret)],
    include_in_schema=False,
)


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


@router.post("/{call_id}/transfer", status_code=status.HTTP_204_NO_CONTENT)
async def transfer(call_id: uuid.UUID, body: TransferIn, session: SessionDep) -> None:
    """The agent hands the caller to a person. Returns once the person's phone is ringing."""
    await service.transfer_call(session, await service.get_call_any_org(session, call_id), body.to_number)


@router.get("/{call_id}/status")
async def call_status(call_id: uuid.UUID, session: SessionDep) -> dict[str, str]:
    """The runtime polls this during a call: once the platform has ended the call (hang-up from the console, time
    limit, balance), the runtime stops talking."""
    call = await service.get_call_any_org(session, call_id)
    return {"status": call.status.value}
