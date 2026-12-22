import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from app.api.deps import OrgContext, SessionDep, require_org_role
from app.schemas.call import (
    CallDetail,
    CallOut,
)
from app.schemas.call_analytics import AnalyticsOut
from app.services import call_analytics as analytics
from app.services import calls as service
from app.services import recordings

AnyMember = Annotated[OrgContext, Depends(require_org_role())]

router = APIRouter(prefix="/orgs/{org_id}/calls", tags=["calls"])


@router.get("", response_model=list[CallOut])
async def list_calls(
    ctx: AnyMember,
    session: SessionDep,
    agent_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[CallOut]:
    calls = await service.list_calls(session, ctx.org.id, agent_id=agent_id, limit=limit)
    return [CallOut.model_validate(c) for c in calls]


@router.get("/analytics/summary", response_model=AnalyticsOut)
async def call_analytics(
    ctx: AnyMember,
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=366)] = 30,
    agent_id: uuid.UUID | None = None,
) -> AnalyticsOut:
    """Phone-call volume, connect rate, outcomes and failure reasons over the last `days` days."""
    return await analytics.analytics(session, ctx.org.id, days, agent_id)


@router.get("/{call_id}", response_model=CallDetail)
async def get_call(call_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> CallDetail:
    return await service.call_detail(session, await service.get_call(session, ctx.org.id, call_id))


@router.get(
    "/{call_id}/recording",
    response_class=FileResponse,
    responses={200: {"content": {"audio/wav": {}}, "description": "The call's recording: caller left, agent right"}},
)
async def get_recording(call_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> FileResponse:
    """The call's recording as a stereo WAV (left: the caller, right: the agent). 404 if it was not recorded."""
    call = await service.get_call(session, ctx.org.id, call_id)
    return FileResponse(recordings.file_for(call), media_type="audio/wav", filename=f"call-{call.id}.wav")


@router.post("/{call_id}/hangup", response_model=CallOut)
async def hangup(call_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> CallOut:
    """Tell the API the console left a test call. Closes calls the agent never joined."""
    call = await service.get_call(session, ctx.org.id, call_id)
    return CallOut.model_validate(await service.end_from_console(session, call))
