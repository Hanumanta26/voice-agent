from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import OrgContext, SessionDep, require_org_role
from app.modules.tenancy.models import Role
from app.modules.usage import service
from app.modules.usage.service import UsageOut

Viewer = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.CAMPAIGN_MANAGER, Role.VIEWER))]

router = APIRouter(prefix="/v1/orgs/{org_id}/usage", tags=["usage"])


@router.get("", response_model=UsageOut)
async def usage(ctx: Viewer, session: SessionDep, days: Annotated[int, Query(ge=1, le=366)] = 30) -> UsageOut:
    """Minutes and estimated cost per day and per agent over the last `days` days."""
    return await service.usage_report(session, ctx.org.id, days)
