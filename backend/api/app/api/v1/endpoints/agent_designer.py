"""Create or change an agent by describing it: the AI designer returns a draft, the console saves it."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import OrgContext, SessionDep, require_org_role
from app.core import ratelimit
from app.models.tenancy import Plan, Role
from app.schemas.agent import AgentVersionOut
from app.services import agent_designer as designer
from app.services import agents as agents_service

Builder = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.BUILDER))]

router = APIRouter(prefix="/orgs/{org_id}", tags=["agent designer"])


async def _limit(ctx: OrgContext) -> None:
    # Each design is a paid model call: a handful a day for trials, plenty for customers.
    trial = ctx.org.plan != Plan.CUSTOMER
    await ratelimit.check(f"designer:{ctx.org.id}", limit=20 if trial else 200, window_s=86400)


@router.post("/agent-designs", response_model=designer.DesignOut)
async def design_agent(body: designer.DesignRequest, ctx: Builder) -> designer.DesignOut:
    """Describe the agent you need; get a complete draft to review. Nothing is saved until you create it."""
    await _limit(ctx)
    return await designer.design(ctx.org, body)


@router.post("/agents/{agent_id}/redesign", response_model=designer.DesignOut)
async def redesign_agent(
    agent_id: uuid.UUID, body: designer.RedesignRequest, ctx: Builder, session: SessionDep
) -> designer.DesignOut:
    """Say what to change ("ask the budget first"); get the updated draft. Saving it makes a new version."""
    agent = await agents_service.get_agent(session, ctx.org.id, agent_id)
    version = await agents_service.current_version(session, agent)
    if version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save the agent once before changing it with AI.")
    await _limit(ctx)
    return await designer.redesign(ctx.org, agent.name, AgentVersionOut.model_validate(version), body)
