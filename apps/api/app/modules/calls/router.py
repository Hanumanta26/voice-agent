import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.deps import OrgContext, SessionDep, require_org_role
from app.modules.calls import analytics, service, tool_runner
from app.modules.calls.schemas import AgentRuntimeConfig, CallDetail, CallEventIn, CallOut, InboundCallIn

AnyMember = Annotated[OrgContext, Depends(require_org_role())]


class KnowledgeQuery(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


# --- console ------------------------------------------------------------------------------------------

router = APIRouter(prefix="/v1/orgs/{org_id}/calls", tags=["calls"])


@router.get("", response_model=list[CallOut])
async def list_calls(
    ctx: AnyMember,
    session: SessionDep,
    agent_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[CallOut]:
    calls = await service.list_calls(session, ctx.org.id, agent_id=agent_id, limit=limit)
    return [CallOut.model_validate(c) for c in calls]


@router.get("/analytics/summary", response_model=analytics.AnalyticsOut)
async def call_analytics(
    ctx: AnyMember,
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=366)] = 30,
    agent_id: uuid.UUID | None = None,
) -> analytics.AnalyticsOut:
    """Phone-call volume, connect rate, outcomes and failure reasons over the last `days` days."""
    return await analytics.analytics(session, ctx.org.id, days, agent_id)


@router.get("/{call_id}", response_model=CallDetail)
async def get_call(call_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> CallDetail:
    return await service.call_detail(session, await service.get_call(session, ctx.org.id, call_id))


@router.post("/{call_id}/hangup", response_model=CallOut)
async def hangup(call_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> CallOut:
    """Tell the API the console left a test call. Closes calls the agent never joined."""
    call = await service.get_call(session, ctx.org.id, call_id)
    return CallOut.model_validate(await service.end_from_console(session, call))


# --- agent runtime (internal, shared secret) ----------------------------------------------------------


async def require_agent_secret(x_agent_secret: Annotated[str | None, Header(alias="X-Agent-Secret")] = None) -> None:
    expected = get_settings().agent_secret
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "AGENT_SECRET is not configured")
    if not x_agent_secret or not secrets.compare_digest(x_agent_secret, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid agent secret")


internal_router = APIRouter(
    prefix="/v1/internal/calls",
    tags=["internal"],
    dependencies=[Depends(require_agent_secret)],
    include_in_schema=False,
)


@internal_router.post("/inbound", response_model=AgentRuntimeConfig)
async def inbound_call(body: InboundCallIn, session: SessionDep) -> AgentRuntimeConfig:
    """A phone call arrived on a DID: create the call and return the config of the agent that answers it."""
    return await service.runtime_config(session, await service.start_inbound_call(session, body))


@internal_router.get("/{call_id}/config", response_model=AgentRuntimeConfig)
async def runtime_config(call_id: uuid.UUID, session: SessionDep) -> AgentRuntimeConfig:
    return await service.runtime_config(session, await service.get_call_any_org(session, call_id))


@internal_router.post("/{call_id}/knowledge/search", response_model=tool_runner.ToolResult)
async def knowledge_search(call_id: uuid.UUID, body: KnowledgeQuery, session: SessionDep) -> tool_runner.ToolResult:
    call = await service.get_call_any_org(session, call_id)
    return await tool_runner.search_knowledge(session, call, body.query)


@internal_router.post("/{call_id}/tools/{name}", response_model=tool_runner.ToolResult)
async def run_tool(
    call_id: uuid.UUID, name: str, body: tool_runner.ToolCallIn, session: SessionDep
) -> tool_runner.ToolResult:
    call = await service.get_call_any_org(session, call_id)
    return await tool_runner.run_tool(session, call, name, body.args)


@internal_router.post("/{call_id}/events", status_code=status.HTTP_204_NO_CONTENT)
async def post_event(call_id: uuid.UUID, body: CallEventIn, session: SessionDep) -> None:
    await service.record_event(session, await service.get_call_any_org(session, call_id), body)
