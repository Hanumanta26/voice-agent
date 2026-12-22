import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import telephony
from app.core.config import get_settings
from app.core.db import utcnow
from app.models.agent import Agent, AgentVersion
from app.models.call import FINAL_STATUSES, Call, CallDirection, CallEvent, CallMetrics, CallResult, CallStatus
from app.models.telephony import SipTrunk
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
    PlaygroundMetrics,
    TranscriptLine,
)
from app.schemas.playground import VOICES, CallOverrides
from app.services import billing, placeholders, trunks
from app.services.agents import current_version
from app.services.call_finalize import transcript_from_events
from app.services.entitlements import check_can_start_call, settle_call
from app.services.media import ensure_media_configured, media_token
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
    ensure_media_configured()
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
        room_name=f"web-{call_id}",
        started_by=user.id if user else None,
        max_duration_s=limit,
        reserved_s=reservation,
        metadata_=demo_quota or {},
        config_overrides=overrides.model_dump(exclude_none=True) if overrides else None,
        # Browser tests always get sample details, so the agent never reads out a blank.
        variables={
            "name": "Alex",
            "company": "Sample Studio",
            "amount": "500 rupees",
            "due_date": "Monday",
            "role": "support specialist",
        },
    )
    call.max_duration_s = limit = await billing.cap_to_balance(session, org, call, None, limit)
    session.add(call)
    # The token only opens the call; how long it may last is the call's own limit, enforced by the runtime.
    token = media_token(call.id, timedelta(minutes=2 if reservation else 10))
    await session.commit()
    return TestCallOut(
        max_duration_s=limit,
        call_id=call.id,
        room_name=call.room_name,
        media_url=get_settings().media_public_url,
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
    from_number: str | None = None,
) -> Call:
    """Place an outbound call. From the console (user) or the public API (api_key_id).
    `own_phone`: the user's own verified number (start_own_phone_call), the only number a trial may call.
    `from_number`: one of the org's numbers; it decides the line (ours or the org's own SIP line)."""
    limit, reservation = await check_can_start_call(session, org, CallDirection.OUTBOUND, own_phone=own_phone)
    telephony.ensure_configured()
    version = await current_version(session, agent)
    if version is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Agent has no saved config yet")
    placeholders.require(version, {"company": org.name, **(variables or {})})
    # Trials call from our line only; their one allowed number is the user's own phone.
    route = await trunks.outbound_route(session, org, None if reservation else from_number)
    telephony.check_destination(route.trunk, to_number)
    if await live_phone_calls(session, org.id) >= org.concurrency_limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Your organization already has {org.concurrency_limit} phone call(s) running; wait for one to end",
        )
    await trunks.check_free_channel(session, route.trunk)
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
        room_name=telephony.phone_channel(call_id),
        trunk_id=route.trunk.id,
        from_number=route.from_number,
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
    call.max_duration_s = await billing.cap_to_balance(session, org, call, route.trunk, limit)
    session.add(call)
    await session.commit()
    await dial(session, call, route.trunk)
    return call


async def dial(session: AsyncSession, call: Call, trunk: SipTrunk) -> None:
    """Ask Asterisk to ring the number. If it cannot even be asked, the call fails here (and costs nothing)."""
    try:
        await telephony.place_call(call, trunk)
    except Exception as exc:
        logger.exception("call %s: could not ring %s", call.id, call.to_number)
        call.status = CallStatus.FAILED
        call.end_reason = "dispatch_failed"
        call.ended_at = utcnow()
        session.add(CallEvent(call_id=call.id, org_id=call.org_id, type="error", payload={"message": str(exc)}))
        await settle_call(session, call)
        await billing.charge_call(session, call)
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not reach the phone switch to start the call") from exc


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
        await billing.charge_call(session, call)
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
        await telephony.end_call(call)
    except Exception as exc:
        if call.reserved_s or end_reason == "time_limit":
            # Keep the reservation until the hang-up is confirmed. The watchdog retries.
            raise HTTPException(503, "Could not confirm that the call ended. Please retry.") from exc
        logger.warning("call %s: hanging up failed", call.id, exc_info=True)
    at = utcnow()
    call.status = CallStatus.CALL_ENDED if call.started_at else CallStatus.FAILED
    call.end_reason = end_reason
    call.ended_at = at
    if call.started_at:
        call.duration_s = round((_aware(at) - _aware(call.started_at)).total_seconds(), 1)
    session.add(CallEvent(call_id=call.id, org_id=call.org_id, type="ended", payload={"reason": end_reason}, at=at))
    await settle_call(session, call)
    await billing.charge_call(session, call)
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
    org = await session.get(Organization, call.org_id)
    overrides = call.config_overrides or {}
    if overrides.get("voice"):
        v.tts.voice = overrides["voice"]
    variables = {"company": org.name if org else "", **(call.variables or {})}
    graph = render_graph(v.flow_graph.model_dump(), variables) if v.flow_graph else None
    for step in (graph or {}).get("flow", []):
        for key in ("question", "fallback_question"):
            step[key] = placeholders.spoken(step.get(key) or "")
    return AgentRuntimeConfig(
        call_id=call.id,
        org_id=call.org_id,
        agent_id=call.agent_id,
        agent_version_id=v.id,
        direction=call.direction,
        to_number=call.to_number,
        from_number=call.from_number,
        max_call_s=call.max_duration_s or get_settings().sip_max_call_s,
        mode=v.mode,
        prompt=placeholders.for_prompt(render(v.prompt, variables)),
        flow_graph=graph,
        call_flow=v.call_flow.value,
        has_knowledge=bool(v.kb_ids),
        tools=[RuntimeTool.model_validate(t.model_dump()) for t in v.tools],
        first_message=placeholders.spoken(render(v.first_message, variables)),
        language=overrides.get("language", v.language),
        stt=v.stt,
        llm=v.llm,
        tts=v.tts,
        engine=overrides.get("engine", v.engine) if v.mode == "PROMPT" else "pipeline",
        realtime=v.realtime.model_copy(update={"voice": overrides.get("realtime_voice", v.realtime.voice)}),
        voicemail=v.voicemail.model_copy(
            update={"message": placeholders.spoken(render(v.voicemail.message, variables))}
        ),
        record=bool(org and org.record_calls),
    )


async def start_inbound_call(session: AsyncSession, channel_id: str, dialled: str, caller: str) -> Call:
    """A caller dialled one of our numbers or an org's own. Create the call for the org that owns the number, with
    its inbound agent. `channel_id`: the Asterisk channel of the caller (kept as the call's room_name)."""
    number = await find_by_e164(session, normalize_e164(dialled))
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
    existing = await session.scalar(select(Call).where(Call.room_name == channel_id))
    if existing is not None:  # the event was delivered twice; reuse the call
        return existing
    trunk = await session.get(SipTrunk, number.trunk_id) if number.trunk_id else await trunks.platform_trunk(session)
    assert trunk is not None
    call = Call(
        org_id=org.id,
        agent_id=agent.id,
        agent_version_id=version.id,
        direction=CallDirection.INBOUND,
        max_duration_s=limit,
        status=CallStatus.RINGING,
        room_name=channel_id,
        trunk_id=trunk.id,
        from_number=caller or None,
        to_number=number.e164,
    )
    call.max_duration_s = await billing.cap_to_balance(session, org, call, trunk, limit)
    session.add(call)
    await session.commit()
    return call


def normalize_e164(raw: str) -> str:
    """Carriers send the called number in their own form: '+912235346110', '912235346110', '02235346110' or
    '2235346110'. Bare 10-digit and 0-prefixed numbers are taken as Indian."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.strip().startswith("+"):
        return "+" + digits
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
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
    if event.type in ("ringing", "answered", "ended", "error") and call.status in FINAL_STATUSES:
        # The phone switch and the runtime both report the end; the first one closed the call.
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
    elif event.type == "transcript" and call.status in FINAL_STATUSES and call.analyzed_at is None:
        # The last line of a call can arrive just after its end (the agent was cut off mid-sentence): keep the saved
        # transcript complete until the post-call analysis has read it.
        await session.flush()
        result = await session.scalar(select(CallResult).where(CallResult.call_id == call.id))
        if result is not None:
            result.transcript = transcript_from_events(await _events(session, call.id))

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
    await billing.charge_call(session, call)
    transcript = transcript_from_events(await _events(session, call.id))
    session.add(CallResult(call_id=call.id, org_id=call.org_id, transcript=transcript))


async def transfer_call(session: AsyncSession, call: Call, to_number: str) -> None:
    """The agent hands the caller to a person: ring them on the call's own line (the controller joins them in)."""
    if call.direction == CallDirection.WEB:
        raise HTTPException(409, "A browser call cannot be transferred to a phone")
    if call.status != CallStatus.IN_PROGRESS:
        raise HTTPException(409, "The call is not in progress")
    trunk = await session.get(SipTrunk, call.trunk_id) if call.trunk_id else await trunks.platform_trunk(session)
    assert trunk is not None
    telephony.check_destination(trunk, to_number)
    try:
        await telephony.transfer(call, trunk, to_number)
    except Exception as exc:
        logger.warning("call %s: transfer to %s failed: %s", call.id, to_number, exc)
        raise HTTPException(502, "Could not ring the transfer number") from exc
