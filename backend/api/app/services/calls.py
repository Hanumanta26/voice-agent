import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.models.agent import Agent, AgentVersion
from app.models.call import FINAL_STATUSES, Call, CallDirection, CallEvent, CallMetrics, CallResult, CallStatus
from app.models.tenancy import Organization, User
from app.schemas.agent import AgentVersionOut, TestCallOut, TtsConfig
from app.schemas.agent_flow import render_graph
from app.schemas.agent_tools import RuntimeTool
from app.schemas.call import (
    AgentRuntimeConfig,
    CallDetail,
    CallEventIn,
    CallEventOut,
    CallOut,
    CallResultOut,
    InboundCallIn,
    PlaygroundMetrics,
    TranscriptLine,
)
from app.schemas.playground import VOICES, CallOverrides
from app.services.agents import current_version
from app.services.call_finalize import transcript_from_events
from app.services.entitlements import check_can_start_call, settle_call
from app.services.livekit import delete_room, dispatch_agent, ensure_livekit_configured, participant_token
from app.services.phone_numbers import find_by_e164
from app.services.phone_verification import code_for_call, is_verification, spoken
from app.utils.stats import percentile

logger = logging.getLogger(__name__)


PHONE_DIRECTIONS = (CallDirection.OUTBOUND, CallDirection.INBOUND)
LIVE_STATUSES = (CallStatus.QUEUED, CallStatus.RINGING, CallStatus.IN_PROGRESS)


def _aware(dt: datetime) -> datetime:
    # SQLite (tests) hands back naive datetimes; Postgres keeps the zone.
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# --- console ------------------------------------------------------------------------------------------


async def start_test_call(
    session: AsyncSession,
    agent: Agent,
    user: User | None,
    overrides: CallOverrides | None = None,
    *,
    demo_quota: dict[str, str] | None = None,
) -> TestCallOut:
    org = await session.get(Organization, agent.org_id)
    assert org is not None
    limit, reservation = await check_can_start_call(session, org, CallDirection.WEB)
    ensure_livekit_configured()
    version = await current_version(session, agent)
    if version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Agent has no saved config yet")
    if overrides and overrides.engine == "realtime" and version.mode != "PROMPT":
        raise HTTPException(422, "Speech-to-speech works with prompt-mode agents only.")
    if overrides and (overrides.voice or reservation):
        voice = overrides.voice or version.tts.get("voice")
        if not any(v.id == voice and (overrides.language or version.language) in v.languages for v in VOICES):
            raise HTTPException(422, "Choose a listed voice for this language.")
    call_id = uuid.uuid4()
    call = Call(
        id=call_id,
        org_id=agent.org_id,
        agent_id=agent.id,
        agent_version_id=version.id,
        direction=CallDirection.WEB,
        status=CallStatus.QUEUED,
        room_name=f"call-{call_id}",
        started_by=user.id if user else None,
        max_duration_s=limit,
        reserved_s=reservation,
        metadata_=demo_quota or {},
        config_overrides=overrides.model_dump(exclude_none=True) if overrides else None,
        variables={
            "name": "Alex",
            "company": "Sample Studio",
            "amount": "500 rupees",
            "due_date": "Monday",
            "role": "support specialist",
        }
        if reservation or overrides
        else {},
    )
    session.add(call)
    token = participant_token(
        room=call.room_name,
        identity=f"user-{user.id}" if user else f"visitor-{call_id}",
        name=(user.full_name or user.email) if user else "Demo visitor",
        ttl_minutes=2 if reservation else 30,
        agent_metadata={"call_id": str(call.id)},
    )
    await session.commit()
    return TestCallOut(
        max_duration_s=limit,
        call_id=call.id,
        room_name=call.room_name,
        livekit_url=get_settings().livekit_url,
        token=token,
    )


async def live_phone_calls(session: AsyncSession, org_id: uuid.UUID) -> int:
    """Phone calls of this org that hold a trunk channel now. Calls older than the max call length are
    ignored, so a call whose agent crashed before reporting its end cannot block the org forever."""
    settings = get_settings()
    since = utcnow() - timedelta(seconds=settings.sip_max_call_s + settings.sip_ring_timeout_s + 60)
    count = await session.scalar(
        select(func.count())
        .select_from(Call)
        .where(
            Call.org_id == org_id,
            Call.direction.in_(PHONE_DIRECTIONS),
            Call.status.in_(LIVE_STATUSES),
            Call.created_at >= since,
        )
    )
    return count or 0


async def start_phone_call(
    session: AsyncSession,
    org: Organization,
    agent: Agent,
    user: User | None,
    to_number: str,
    *,
    variables: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    webhook_url: str | None = None,
    idempotency_key: str | None = None,
    api_key_id: uuid.UUID | None = None,
    campaign_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    own_phone: bool = False,
) -> Call:
    """Place an outbound call. From the console (user) or the public API (api_key_id).
    `own_phone`: the user's own verified number (start_own_phone_call), the only number a trial may call."""
    limit, reservation = await check_can_start_call(session, org, CallDirection.OUTBOUND, own_phone=own_phone)
    settings = get_settings()
    if not settings.phone_calls_configured:
        detail = "Phone calls are not configured (set LIVEKIT_SIP_TRUNK_ID and LIVEKIT_SIP_CALLER_NUMBER)"
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail)
    version = await current_version(session, agent)
    if version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Agent has no saved config yet")
    if await live_phone_calls(session, org.id) >= org.concurrency_limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Your organization already has {org.concurrency_limit} phone call(s) running; wait for one to end",
        )
    call_id = uuid.uuid4()
    call = Call(
        id=call_id,
        org_id=org.id,
        agent_id=agent.id,
        agent_version_id=version.id,
        direction=CallDirection.OUTBOUND,
        max_duration_s=limit,
        reserved_s=reservation,
        status=CallStatus.QUEUED,
        room_name=f"call-{call_id}",
        from_number=settings.livekit_sip_caller_number,
        to_number=to_number,
        started_by=user.id if user else None,
        variables=variables or {},
        metadata_=metadata or {},
        webhook_url=webhook_url,
        idempotency_key=idempotency_key,
        api_key_id=api_key_id,
        campaign_id=campaign_id,
        contact_id=contact_id,
    )
    session.add(call)
    await session.commit()
    try:
        await dispatch_agent(room=call.room_name, agent_metadata={"call_id": str(call.id)})
    except Exception as exc:
        logger.exception("call %s: agent dispatch failed", call.id)
        call.status = CallStatus.FAILED
        call.end_reason = "dispatch_failed"
        call.ended_at = utcnow()
        session.add(CallEvent(call_id=call.id, org_id=call.org_id, type="error", payload={"message": str(exc)}))
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not reach LiveKit to start the call") from exc
    return call


async def start_own_phone_call(session: AsyncSession, org: Organization, agent: Agent, user: User) -> Call:
    """ "Call my phone": the agent calls the user's own verified number, so they hear it on a real phone."""
    if not user.verified_phone:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "PHONE_NOT_VERIFIED", "message": "Verify your phone number first."}
        )
    first_name = (user.full_name or "").split(" ")[0] or "there"
    # Templates use {name}, {company} and friends: fill them so the call sounds like a real one.
    variables = {
        "name": first_name,
        "company": org.name,
        "amount": "500 rupees",
        "due_date": "Monday",
        "role": "support specialist",
    }
    return await start_phone_call(
        session,
        org,
        agent,
        user,
        user.verified_phone,
        variables=variables,
        metadata={"own_phone": True},
        own_phone=True,
    )


async def list_calls(session: AsyncSession, org_id: uuid.UUID, *, agent_id: uuid.UUID | None, limit: int) -> list[Call]:
    q = select(Call).where(Call.org_id == org_id)
    if agent_id:
        q = q.where(Call.agent_id == agent_id)
    return list(await session.scalars(q.order_by(Call.created_at.desc()).limit(limit)))


async def get_call(session: AsyncSession, org_id: uuid.UUID, call_id: uuid.UUID) -> Call:
    call = await session.scalar(select(Call).where(Call.id == call_id, Call.org_id == org_id))
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")
    return call


async def _events(session: AsyncSession, call_id: uuid.UUID) -> list[CallEvent]:
    return list(await session.scalars(select(CallEvent).where(CallEvent.call_id == call_id).order_by(CallEvent.at)))


async def call_detail(session: AsyncSession, call: Call) -> CallDetail:
    events = await _events(session, call.id)
    result = await session.scalar(select(CallResult).where(CallResult.call_id == call.id))
    agent = await session.get(Agent, call.agent_id) if call.agent_id else None
    transcript = result.transcript if result else transcript_from_events(events)
    metrics = await session.scalar(select(CallMetrics).where(CallMetrics.call_id == call.id))
    return CallDetail(
        metrics=PlaygroundMetrics.model_validate(metrics) if metrics else None,
        **CallOut.model_validate(call).model_dump(),
        agent_name=agent.name if agent else None,
        events=[CallEventOut.model_validate(e) for e in events],
        transcript=[TranscriptLine.model_validate(t) for t in transcript],
        result=CallResultOut.model_validate(result) if result else None,
    )


async def end_from_console(session: AsyncSession, call: Call) -> Call:
    """The console hung up. If the agent never joined, nobody else will close the call, so fail it here."""
    await session.refresh(call, with_for_update=True)
    if call.reserved_s and call.status not in FINAL_STATUSES:
        return await cancel_call(session, call, "user_hangup" if call.started_at else "agent_did_not_join")
    if call.status == CallStatus.QUEUED:
        call.status = CallStatus.FAILED
        call.end_reason = "agent_did_not_join"
        call.ended_at = utcnow()
        session.add(CallEvent(call_id=call.id, org_id=call.org_id, type="ended", payload={"reason": call.end_reason}))
        await settle_call(session, call)
        await session.commit()
    return call


# --- agent runtime (internal) -------------------------------------------------------------------------


async def get_call_any_org(session: AsyncSession, call_id: uuid.UUID) -> Call:
    call = await session.get(Call, call_id)
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")
    return call


def render(text: str, variables: dict[str, Any]) -> str:
    """Fill {name} placeholders from the call's variables. Unknown placeholders are left as they are."""
    for key, value in variables.items():
        text = text.replace("{" + key + "}", str(value))
    return text


async def cancel_call(session: AsyncSession, call: Call, end_reason: str = "cancelled") -> Call:
    """Hang up a call that is still queued, ringing or running."""
    await session.refresh(call, with_for_update=True)
    if call.status in FINAL_STATUSES:
        return call
    try:
        await delete_room(call.room_name)
    except Exception as exc:
        if (call.reserved_s or end_reason == "time_limit") and getattr(exc, "code", None) != "not_found":
            # Keep the reservation until room shutdown is confirmed. The watchdog retries.
            raise HTTPException(503, "Could not confirm that the call ended. Please retry.") from exc
        logger.warning("call %s: deleting room %s failed", call.id, call.room_name, exc_info=True)
    at = utcnow()
    call.status = CallStatus.CALL_ENDED if call.started_at else CallStatus.FAILED
    call.end_reason = end_reason
    call.ended_at = at
    if call.started_at:
        call.duration_s = round((_aware(at) - _aware(call.started_at)).total_seconds(), 1)
    session.add(CallEvent(call_id=call.id, org_id=call.org_id, type="ended", payload={"reason": end_reason}, at=at))
    await settle_call(session, call)
    await session.commit()
    return call


async def runtime_config(session: AsyncSession, call: Call) -> AgentRuntimeConfig:
    # A room can be recreated while its hangup transaction is closing the previous room.
    await session.refresh(call, with_for_update=True)
    if call.status in FINAL_STATUSES:
        raise HTTPException(409, "This call has ended")
    version = await session.get(AgentVersion, call.agent_version_id) if call.agent_version_id else None
    if version is None or call.agent_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The agent version for this call no longer exists")
    v = AgentVersionOut.model_validate(version)
    if is_verification(call):
        code = await code_for_call(session, call)
        if not code:
            raise HTTPException(409, "This verification code is no longer valid")
        digits = spoken(code)
        return AgentRuntimeConfig(
            call_id=call.id,
            org_id=call.org_id,
            agent_id=call.agent_id,
            agent_version_id=v.id,
            direction=call.direction,
            to_number=call.to_number,
            from_number=call.from_number,
            sip_trunk_id=get_settings().livekit_sip_trunk_id,
            ring_timeout_s=get_settings().sip_ring_timeout_s,
            max_call_s=call.max_duration_s or 45,
            mode="PROMPT",
            prompt="You read out a verification code. Say nothing else.",
            first_message=f"Hello. Your Voice Agents verification code is {digits}. Once more: {digits}. Goodbye.",
            language="en-IN",
            stt=v.stt,
            llm=v.llm,
            tts=TtsConfig(),
            announce_only=True,
        )
    overrides = call.config_overrides or {}
    if overrides.get("voice"):
        v.tts.voice = overrides["voice"]
    variables = call.variables or {}
    return AgentRuntimeConfig(
        call_id=call.id,
        org_id=call.org_id,
        agent_id=call.agent_id,
        agent_version_id=v.id,
        direction=call.direction,
        to_number=call.to_number,
        from_number=call.from_number,
        sip_trunk_id=get_settings().livekit_sip_trunk_id if call.direction == CallDirection.OUTBOUND else None,
        ring_timeout_s=get_settings().sip_ring_timeout_s,
        max_call_s=call.max_duration_s or get_settings().sip_max_call_s,
        mode=v.mode,
        prompt=render(v.prompt, variables),
        flow_graph=render_graph(v.flow_graph.model_dump(), variables) if v.flow_graph else None,
        call_flow=v.call_flow.value,
        has_knowledge=bool(v.kb_ids),
        tools=[RuntimeTool.model_validate(t.model_dump()) for t in v.tools],
        first_message=render(v.first_message, variables),
        language=overrides.get("language", v.language),
        stt=v.stt,
        llm=v.llm,
        tts=v.tts,
        engine=overrides.get("engine", v.engine) if v.mode == "PROMPT" else "pipeline",
        realtime=v.realtime.model_copy(update={"voice": overrides.get("realtime_voice", v.realtime.voice)}),
    )


async def start_inbound_call(session: AsyncSession, body: InboundCallIn) -> Call:
    """A caller dialled one of our DIDs. Create the call for the org that owns the number, run its inbound agent."""
    number = await find_by_e164(session, normalize_e164(body.to_number))
    if number is None or number.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Number is not assigned to an organization")
    if number.inbound_agent_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No agent answers this number")
    org = await session.get(Organization, number.org_id)
    agent = await session.get(Agent, number.inbound_agent_id)
    if org is None or agent is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No agent answers this number")
    limit, _ = await check_can_start_call(session, org, CallDirection.INBOUND)
    if org.status != "ACTIVE":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Organization is suspended")
    version = await current_version(session, agent)
    if version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Agent has no saved config yet")
    if await live_phone_calls(session, org.id) >= org.concurrency_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Organization is at its phone call limit")
    existing = await session.scalar(select(Call).where(Call.room_name == body.room_name))
    if existing is not None:  # the agent retried after a timeout; reuse the call
        return existing
    call = Call(
        org_id=org.id,
        agent_id=agent.id,
        agent_version_id=version.id,
        direction=CallDirection.INBOUND,
        max_duration_s=limit,
        status=CallStatus.RINGING,
        room_name=body.room_name,
        from_number=body.from_number or None,
        to_number=number.e164,
    )
    session.add(call)
    await session.commit()
    return call


def normalize_e164(raw: str) -> str:
    """LiveKit gives the called number as the trunk sent it: '+912235346110', '912235346110' or '2235346110'."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.strip().startswith("+"):
        return "+" + digits
    if len(digits) == 10:
        return "+91" + digits
    return "+" + digits


async def record_event(session: AsyncSession, call: Call, event: CallEventIn) -> Call:
    await session.refresh(call, with_for_update=True)
    at = event.at or utcnow()
    if event.type == "transcript" and is_verification(call):
        # The code is the whole conversation: keep it out of the call log.
        await session.commit()
        return call
    session.add(CallEvent(call_id=call.id, org_id=call.org_id, type=event.type, payload=event.payload, at=at))

    if event.type == "ringing" and call.status == CallStatus.QUEUED:
        call.status = CallStatus.RINGING
    elif event.type == "answered" and call.status in (CallStatus.QUEUED, CallStatus.RINGING):
        call.status = CallStatus.IN_PROGRESS
        call.started_at = at
    elif event.type in ("ended", "error") and call.status not in FINAL_STATUSES:
        await session.flush()
        await _finish(session, call, event, at)
    elif event.type == "metrics":
        await session.flush()
        await _store_metrics(session, call, event.payload)

    await session.commit()
    return call


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


async def _store_metrics(session: AsyncSession, call: Call, payload: dict[str, Any]) -> None:
    """Keep the runtime's latency summary as one queryable row per call (sent once, when the call closes)."""
    samples = [float(v) for v in payload.get("reply_samples_ms") or [] if _num(v) is not None and 0 <= v < 120_000]
    samples = samples[:300]
    interrupted = sum(
        1
        for e in await _events(session, call.id)
        if e.type == "transcript" and isinstance(e.payload, dict) and e.payload.get("interrupted")
    )
    row = await session.scalar(select(CallMetrics).where(CallMetrics.call_id == call.id))
    if row is None:
        row = CallMetrics(call_id=call.id, org_id=call.org_id, agent_id=call.agent_id)
        session.add(row)
    turns = payload.get("turns")
    row.turns = int(turns) if isinstance(turns, int) and turns >= 0 else len(samples)
    row.avg_reply_ms = _num(payload.get("avg_reply_ms"))
    row.avg_eou_ms = _num(payload.get("avg_end_of_utterance_ms"))
    row.avg_llm_ttft_ms = _num(payload.get("avg_llm_ttft_ms"))
    row.avg_tts_ttfb_ms = _num(payload.get("avg_tts_ttfb_ms"))
    row.reply_samples = samples
    row.p95_reply_ms = percentile(samples, 0.95)
    row.interruptions = interrupted


async def _finish(session: AsyncSession, call: Call, event: CallEventIn, at: datetime) -> None:
    reason = str(event.payload.get("reason") or ("error" if event.type == "error" else "completed"))
    if event.type == "error" or call.started_at is None:
        call.status = CallStatus.FAILED
    elif reason in ("user_hangup", "participant_disconnected"):
        call.status = CallStatus.CALL_ENDED
    else:
        call.status = CallStatus.COMPLETED
    call.end_reason = reason[:80]
    call.ended_at = at
    if call.started_at:
        call.duration_s = round((_aware(at) - _aware(call.started_at)).total_seconds(), 1)
    await settle_call(session, call)
    transcript = transcript_from_events(await _events(session, call.id))
    session.add(CallResult(call_id=call.id, org_id=call.org_id, transcript=transcript))
