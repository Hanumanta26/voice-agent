import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.deps import CurrentUser, OrgContext, SessionDep, require_org_role
from app.modules.agents import service
from app.modules.agents.schemas import (
    AgentConfig,
    AgentCreate,
    AgentOut,
    AgentUpdate,
    AgentVersionOut,
    TestCallOut,
)
from app.modules.agents.templates import TEMPLATES, AgentTemplate
from app.modules.calls import service as calls_service
from app.modules.calls.schemas import CallOut, PhoneCallCreate
from app.modules.tenancy.models import Role

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
Builder = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.BUILDER))]


def _check_db_tools(ctx: OrgContext, config: AgentConfig) -> None:
    """Database lookups run with credentials we store, so only owners and admins may set them up."""
    if any(t.type == "db_lookup" for t in config.tools) and ctx.role not in (Role.OWNER, Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners and admins can add database lookups")


router = APIRouter(prefix="/v1/orgs/{org_id}/agents", tags=["agents"])
templates_router = APIRouter(prefix="/v1/agent-templates", tags=["agents"])


@templates_router.get("", response_model=list[AgentTemplate])
async def list_templates(_user: CurrentUser) -> list[AgentTemplate]:
    """Starter agents for each use case. Load one into the builder, edit it, save."""
    return TEMPLATES


@router.get("", response_model=list[AgentOut])
async def list_agents(ctx: AnyMember, session: SessionDep) -> list[AgentOut]:
    return [await service.to_out(session, a) for a in await service.list_agents(session, ctx.org.id)]


@router.post("", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
async def create_agent(body: AgentCreate, ctx: Builder, session: SessionDep) -> AgentOut:
    _check_db_tools(ctx, body.config)
    return await service.to_out(session, await service.create_agent(session, ctx.org, body, ctx.user))


@router.get("/{agent_id}", response_model=AgentOut)
async def get_agent(agent_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> AgentOut:
    return await service.to_out(session, await service.get_agent(session, ctx.org.id, agent_id))


@router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(agent_id: uuid.UUID, body: AgentUpdate, ctx: Builder, session: SessionDep) -> AgentOut:
    agent = await service.get_agent(session, ctx.org.id, agent_id)
    return await service.to_out(session, await service.update_agent(session, agent, body, ctx.user))


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: uuid.UUID, ctx: Builder, session: SessionDep) -> None:
    await service.delete_agent(session, await service.get_agent(session, ctx.org.id, agent_id), ctx.user)


@router.put("/{agent_id}/config", response_model=AgentVersionOut)
async def save_config(agent_id: uuid.UUID, body: AgentConfig, ctx: Builder, session: SessionDep) -> AgentVersionOut:
    """Save a new config. Creates a new version and makes it the live one."""
    _check_db_tools(ctx, body)
    agent = await service.get_agent(session, ctx.org.id, agent_id)
    return AgentVersionOut.model_validate(await service.save_config(session, agent, body, ctx.user))


@router.get("/{agent_id}/versions", response_model=list[AgentVersionOut])
async def list_versions(agent_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> list[AgentVersionOut]:
    agent = await service.get_agent(session, ctx.org.id, agent_id)
    return [AgentVersionOut.model_validate(v) for v in await service.list_versions(session, agent)]


@router.post("/{agent_id}/test-call", response_model=TestCallOut, status_code=status.HTTP_201_CREATED)
async def start_test_call(agent_id: uuid.UUID, ctx: Builder, session: SessionDep) -> TestCallOut:
    """Start a browser call with the agent's live version. Returns a LiveKit token for the browser."""
    agent = await service.get_agent(session, ctx.org.id, agent_id)
    return await calls_service.start_test_call(session, agent, ctx.user)


@router.post("/{agent_id}/phone-call", response_model=CallOut, status_code=status.HTTP_201_CREATED)
async def start_phone_call(agent_id: uuid.UUID, body: PhoneCallCreate, ctx: Builder, session: SessionDep) -> CallOut:
    """Call a phone number with the agent's live version, through the org's SIP trunk."""
    agent = await service.get_agent(session, ctx.org.id, agent_id)
    call = await calls_service.start_phone_call(session, ctx.org, agent, ctx.user, body.to_number)
    return CallOut.model_validate(call)


@router.post("/{agent_id}/versions/{version_id}/activate", response_model=AgentOut)
async def activate_version(agent_id: uuid.UUID, version_id: uuid.UUID, ctx: Builder, session: SessionDep) -> AgentOut:
    """Roll back (or forward) to another version. Nothing is copied: the agent just points at it again."""
    agent = await service.get_agent(session, ctx.org.id, agent_id)
    await service.activate_version(session, agent, version_id, ctx.user)
    return await service.to_out(session, agent)
