"""Endpoints the voice runtime calls during a call. Protected by the shared AGENT_SECRET."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import SessionDep, require_agent_secret
from app.core.config import get_settings
from app.models.call import FINAL_STATUSES, Call
from app.schemas.call import (
    AgentRuntimeConfig,
    CallEventIn,
    ControllerCall,
    InboundCallIn,
    KnowledgeQuery,
    ToolCallIn,
    ToolResult,
    TransferIn,
)
from app.services import calls as service
from app.services import recordings, tool_runner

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


@router.post("/{call_id}/recording", status_code=status.HTTP_204_NO_CONTENT)
async def upload_recording(call_id: uuid.UUID, request: Request, session: SessionDep) -> None:
    """The runtime uploads the call's recording (a WAV, body only) once the call has ended."""
    call = await service.get_call_any_org(session, call_id)
    limit = get_settings().recording_max_mb * 1024 * 1024
    declared = int(request.headers.get("content-length") or 0)
    if declared > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Recording is too large")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Recording is too large")
    await recordings.save(session, call, bytes(data))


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


# --- the call controller (python -m app.telephony): follows Asterisk and reports what happens to each call -------

telephony_router = APIRouter(
    prefix="/internal/telephony",
    tags=["internal"],
    dependencies=[Depends(require_agent_secret)],
    include_in_schema=False,
)


def _controller_view(call: Call) -> ControllerCall:
    return ControllerCall(
        call_id=call.id,
        phone_channel=call.room_name,
        answered=call.started_at is not None,
        ended=call.status in FINAL_STATUSES,
    )


@telephony_router.post("/inbound", response_model=ControllerCall)
async def inbound(body: InboundCallIn, session: SessionDep) -> ControllerCall:
    """A call came in: create it for the org that owns the number (4xx: nobody answers it, hang up)."""
    call = await service.start_inbound_call(session, body.channel_id, body.dialled, body.caller)
    return _controller_view(call)


@telephony_router.get("/calls/{call_id}", response_model=ControllerCall)
async def controller_call(call_id: uuid.UUID, session: SessionDep) -> ControllerCall:
    return _controller_view(await service.get_call_any_org(session, call_id))


@telephony_router.get("/channels/{channel_id}", response_model=ControllerCall)
async def controller_call_by_channel(channel_id: str, session: SessionDep) -> ControllerCall:
    """The call whose phone leg is this Asterisk channel (404: not one of ours)."""
    call = await session.scalar(select(Call).where(Call.room_name == channel_id))
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No call on this channel")
    return _controller_view(call)


@telephony_router.post("/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
async def controller_heartbeat() -> None:
    """The controller is alive (it runs next to Asterisk, away from our Redis): System health reads this."""
    import time

    from app.core.redis import get_redis
    from app.telephony.controller import HEARTBEAT_KEY

    redis = get_redis()
    if redis is not None:
        await redis.set(HEARTBEAT_KEY, str(time.time()), ex=120)
