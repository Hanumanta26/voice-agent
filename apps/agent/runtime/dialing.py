"""Outbound phone calls: dial through the LiveKit SIP trunk and turn failures into a call outcome."""

import logging
import time
from dataclasses import dataclass

from google.protobuf.duration_pb2 import Duration
from livekit import api
from livekit.agents import JobContext

from runtime.config import AgentRuntimeConfig

logger = logging.getLogger("vap.agent.dial")

# The phone's participant in the room. The agent session links to it.
PHONE_IDENTITY = "phone"

BUSY = {"486", "600", "603"}  # busy here, busy everywhere, declined
NO_ANSWER = {"408", "480", "487"}  # rang out, unavailable/switched off, cancelled


@dataclass
class DialFailure:
    reason: str  # busy | no_answer | dial_failed
    sip_status_code: str | None
    detail: str


def classify(sip_status_code: str | None) -> str:
    if sip_status_code in BUSY:
        return "busy"
    if sip_status_code in NO_ANSWER:
        return "no_answer"
    return "dial_failed"


async def dial(ctx: JobContext, cfg: AgentRuntimeConfig) -> DialFailure | None:
    """Ring cfg.to_number and wait until it is answered. Returns None once the phone is in the room."""
    if not (cfg.to_number and cfg.sip_trunk_id):
        return DialFailure("dial_failed", None, "call has no number or SIP trunk")
    started = time.monotonic()
    try:
        await ctx.api.sip.create_sip_participant(
            api.CreateSIPParticipantRequest(
                sip_trunk_id=cfg.sip_trunk_id,
                sip_call_to=cfg.to_number,
                room_name=ctx.room.name,
                participant_identity=PHONE_IDENTITY,
                participant_name=cfg.to_number,
                wait_until_answered=True,
                ringing_timeout=Duration(seconds=cfg.ring_timeout_s),
                max_call_duration=Duration(seconds=cfg.max_call_s),
            )
        )
    except api.TwirpError as exc:
        code = (exc.metadata or {}).get("sip_status_code")
        if not code and (exc.code == "deadline_exceeded" or "timeout" in exc.message.lower()):
            # LiveKit's own ring timeout carries no SIP code. If this happens at exactly the ring timeout on every
            # call, the INVITE probably never reached the gateway (address, port forward, or gateway down).
            code = "408"
        logger.warning(
            "call %s: dial %s via %s failed after %.1fs: SIP %s | twirp %s %s %s",
            cfg.call_id, cfg.to_number, cfg.sip_trunk_id, time.monotonic() - started,
            code, exc.code, exc.message, dict(exc.metadata or {}),
        )  # fmt: skip
        return DialFailure(classify(code), code, exc.message)
    except Exception as exc:
        logger.exception("call %s: dialing %s failed", cfg.call_id, cfg.to_number)
        return DialFailure("dial_failed", None, str(exc))
    logger.info("call %s: %s answered after %.1fs", cfg.call_id, cfg.to_number, time.monotonic() - started)
    return None
