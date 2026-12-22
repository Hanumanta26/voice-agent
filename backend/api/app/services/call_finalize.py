"""After a call ends: analyse it once, then queue the call.completed webhook."""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.models.agent import AgentVersion
from app.models.call import FINAL_STATUSES, Call, CallDirection, CallEvent, CallResult
from app.schemas.call import PublicCall, TranscriptLine
from app.services import call_analysis as analysis
from app.services import usage, webhooks

logger = logging.getLogger(__name__)


def aware(dt: datetime) -> datetime:
    # SQLite (tests) hands back naive datetimes; Postgres keeps the zone.
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def transcript_from_events(events: list[CallEvent]) -> list[dict[str, Any]]:
    return [
        {"role": e.payload.get("role"), "text": e.payload.get("text", ""), "at": aware(e.at).isoformat()}
        for e in events
        if e.type == "transcript" and e.payload.get("role") in ("agent", "user") and e.payload.get("text")
    ]


async def result_for(session: AsyncSession, call: Call) -> CallResult:
    """The call's result row, created (with the transcript so far) if the call ended without one."""
    result = await session.scalar(select(CallResult).where(CallResult.call_id == call.id))
    if result is None:
        events = list(
            await session.scalars(select(CallEvent).where(CallEvent.call_id == call.id).order_by(CallEvent.at))
        )
        result = CallResult(call_id=call.id, org_id=call.org_id, transcript=transcript_from_events(events))
        session.add(result)
        await session.flush()
    return result


def public_call(call: Call, result: CallResult | None) -> PublicCall:
    return PublicCall(
        id=call.id,
        agent_id=call.agent_id,
        agent_version_id=call.agent_version_id,
        direction=call.direction,
        status=call.status,
        to_number=call.to_number,
        from_number=call.from_number,
        created_at=call.created_at,
        started_at=call.started_at,
        ended_at=call.ended_at,
        duration_s=call.duration_s,
        end_reason=call.end_reason,
        variables=call.variables or {},
        metadata=call.metadata_ or {},
        transcript=[TranscriptLine.model_validate(t) for t in (result.transcript if result else [])],
        summary=result.summary if result else "",
        outcome=result.outcome if result else "",
        extracted=result.extracted if result else {},
        # API keys fetch it from the public API (the stored path is the console's).
        recording_url=f"/v1/calls/{call.id}/recording" if result and result.recording_url else None,
        analyzed=call.analyzed_at is not None,
    )


async def _analyse(session: AsyncSession, call: Call, result: CallResult) -> None:
    spoke = any(t.get("role") == "user" for t in result.transcript)
    if not spoke or call.end_reason in analysis.MACHINE_END_REASONS:
        result.outcome = analysis.END_REASON_OUTCOMES.get(call.end_reason, "no_conversation")
        return
    if not get_settings().groq_api_key:
        result.outcome = "other"
        logger.info("call %s: GROQ_API_KEY not set, skipping post-call analysis", call.id)
        return
    version = await session.get(AgentVersion, call.agent_version_id) if call.agent_version_id else None
    fields: list[dict[str, Any]] = version.analysis_fields if version else []
    try:
        out = await analysis.analyze(result.transcript, fields)
    except Exception:
        # Results still go out (transcript, status); a broken analysis must not hold back the webhook.
        logger.exception("call %s: post-call analysis failed", call.id)
        result.outcome = "other"
        return
    result.summary, result.outcome, result.extracted = out["summary"], out["outcome"], out["extracted"]
    result.callback_at = out.get("callback_at")


async def finalize(session: AsyncSession, call: Call) -> None:
    if (call.metadata_ or {}).get("purpose") == "phone_verification":
        # Our own call to read out a code: nothing to analyse, bill or send to the customer's systems.
        call.analyzed_at = utcnow()
        await session.commit()
        return
    result = await result_for(session, call)
    await _analyse(session, call, result)
    call.analyzed_at = utcnow()
    await usage.record_call(session, call)
    # Browser tests are for the builder, not for the customer's systems.
    if call.direction != CallDirection.WEB:
        data = public_call(call, result).model_dump(mode="json")
        await webhooks.enqueue(
            session, org_id=call.org_id, event="call.completed", data=data, call_id=call.id, extra_url=call.webhook_url
        )
    await session.commit()


async def finalize_due(session: AsyncSession, limit: int = 5) -> int:
    """Finalize ended calls that have not been analysed yet. Locked rows are skipped by other processes."""
    calls = list(
        await session.scalars(
            select(Call)
            .where(Call.status.in_(FINAL_STATUSES), Call.analyzed_at.is_(None), Call.ended_at.is_not(None))
            .order_by(Call.ended_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for call in calls:
        await finalize(session, call)
    return len(calls)
