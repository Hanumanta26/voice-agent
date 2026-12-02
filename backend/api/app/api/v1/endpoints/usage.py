from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import OrgContext, SessionDep, require_org_role
from app.models.tenancy import Role
from app.schemas.usage import UsageOut
from app.services import usage as service

Viewer = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.CAMPAIGN_MANAGER, Role.VIEWER))]

router = APIRouter(prefix="/orgs/{org_id}/usage", tags=["usage"])


@router.get("", response_model=UsageOut)
async def usage(ctx: Viewer, session: SessionDep, days: Annotated[int, Query(ge=1, le=366)] = 30) -> UsageOut:
    """Minutes and estimated cost per day and per agent over the last `days` days."""
    return await service.usage_report(session, ctx.org.id, days)
