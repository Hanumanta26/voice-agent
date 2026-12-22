"""Public calls API for customer systems. Auth: X-API-Key (scopes calls:write / calls:read)."""

import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import ApiKeyContext, SessionDep, require_api_key
from app.core import ratelimit
from app.models.call import Call, CallResult, CallStatus
from app.schemas.call import PublicCall, PublicCallCreate
from app.services import agents as agents_service
from app.services import calls as service
from app.services import recordings
from app.services.call_finalize import public_call


async def _rate_limit(request: Request) -> None:
    """300 requests a minute per API key. A key is identified by a hash of its header, never stored."""
    key = hashlib.sha256(
        request.headers.get("authorization", request.headers.get("x-api-key", "")).encode()
    ).hexdigest()
    await ratelimit.check(f"api:{key}", limit=300, window_s=60)


router = APIRouter(prefix="/calls", tags=["public api"], dependencies=[Depends(_rate_limit)])

ApiKey = Annotated[ApiKeyContext, Depends(require_api_key)]


def _need(ctx: ApiKeyContext, scope: str) -> None:
    if scope not in (ctx.key.scopes or []):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This API key lacks the {scope} scope")


async def _out(session: SessionDep, call: Call) -> PublicCall:
    result = await session.scalar(select(CallResult).where(CallResult.call_id == call.id))
    return public_call(call, result)


@router.post("", response_model=PublicCall, status_code=status.HTTP_201_CREATED)
async def create_call(
    body: PublicCallCreate,
    ctx: ApiKey,
    session: SessionDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=200)] = None,
) -> PublicCall:
    """Place an outbound call with an agent's live version.

    Send an `Idempotency-Key` header to retry safely: the same key returns the call already created (HTTP 200)
    instead of dialling again. Results arrive by webhook (`call.completed`) and at `GET /v1/calls/{id}`.
    """
    _need(ctx, "calls:write")
    if idempotency_key:
        existing = await session.scalar(
            select(Call).where(Call.org_id == ctx.org.id, Call.idempotency_key == idempotency_key)
        )
        if existing is not None:
            response.status_code = status.HTTP_200_OK
            return await _out(session, existing)
    agent = await agents_service.get_agent(session, ctx.org.id, body.agent_id)
    try:
        call = await service.start_phone_call(
            session,
            ctx.org,
            agent,
            None,
            body.to_number,
            variables=body.variables,
            metadata=body.metadata,
            webhook_url=str(body.webhook_url) if body.webhook_url else None,
            idempotency_key=idempotency_key,
            api_key_id=ctx.key.id,
            from_number=body.from_number,
        )
    except IntegrityError:
        # Two requests with the same key raced; the other one created the call.
        await session.rollback()
        existing = await session.scalar(
            select(Call).where(Call.org_id == ctx.org.id, Call.idempotency_key == idempotency_key)
        )
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        return await _out(session, existing)
    return await _out(session, call)


@router.get("", response_model=list[PublicCall])
async def list_calls(
    ctx: ApiKey,
    session: SessionDep,
    call_status: Annotated[CallStatus | None, Query(alias="status")] = None,
    agent_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[PublicCall]:
    """Newest first."""
    _need(ctx, "calls:read")
    q = select(Call).where(Call.org_id == ctx.org.id)
    if call_status:
        q = q.where(Call.status == call_status)
    if agent_id:
        q = q.where(Call.agent_id == agent_id)
    calls = list(await session.scalars(q.order_by(Call.created_at.desc()).limit(limit)))
    return [await _out(session, c) for c in calls]


@router.get("/{call_id}", response_model=PublicCall)
async def get_call(call_id: uuid.UUID, ctx: ApiKey, session: SessionDep) -> PublicCall:
    """Status, transcript and results. `analyzed` turns true once summary, outcome and fields are final."""
    _need(ctx, "calls:read")
    return await _out(session, await service.get_call(session, ctx.org.id, call_id))


@router.get(
    "/{call_id}/recording",
    response_class=FileResponse,
    responses={200: {"content": {"audio/wav": {}}, "description": "Stereo WAV: the caller left, the agent right"}},
)
async def get_recording(call_id: uuid.UUID, ctx: ApiKey, session: SessionDep) -> FileResponse:
    """The call's recording, when the workspace records calls. 404 if there is none (yet, or any more)."""
    _need(ctx, "calls:read")
    call = await service.get_call(session, ctx.org.id, call_id)
    return FileResponse(recordings.file_for(call), media_type="audio/wav", filename=f"call-{call.id}.wav")


@router.post("/{call_id}/cancel", response_model=PublicCall)
async def cancel_call(call_id: uuid.UUID, ctx: ApiKey, session: SessionDep) -> PublicCall:
    """Hang up a call that is queued, ringing or running. Calls that already ended are returned unchanged."""
    _need(ctx, "calls:write")
    call = await service.get_call(session, ctx.org.id, call_id)
    return await _out(session, await service.cancel_call(session, call))
