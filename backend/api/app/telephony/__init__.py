"""Our call control on Asterisk, in place of LiveKit SIP.

A phone call has up to four Asterisk objects, all named after the call's id so any process can find them:

    vap-<id>    the phone leg (ours: outbound or inbound through a SIP trunk)
    vapm-<id>   the media leg: AudioSocket to our voice runtime, which runs the agent
    vapb-<id>   the bridge joining the two
    vapt-<id>   a transfer leg, when the agent hands the caller to a person

The API rings numbers and hangs up (this module). The controller (app.telephony.controller, `python -m app.telephony`)
listens to Asterisk's events: when the phone answers it connects the media leg and records the call's progress.
"""

import re
import uuid

from fastapi import HTTPException

from app.core.config import get_settings
from app.models.call import Call, CallDirection
from app.models.telephony import SipTrunk, TrunkKind
from app.telephony.ari import Ari, ari_configured

# Our Jio line dials Indian phone numbers only: no international, premium or short codes on our bill.
PLATFORM_DESTINATION = re.compile(r"^\+91[2-9]\d{9}$")


def phone_channel(call_id: uuid.UUID | str) -> str:
    return f"vap-{call_id}"


def media_channel(call_id: uuid.UUID | str) -> str:
    return f"vapm-{call_id}"


def bridge_id(call_id: uuid.UUID | str) -> str:
    return f"vapb-{call_id}"


def transfer_channel(call_id: uuid.UUID | str) -> str:
    return f"vapt-{call_id}"


def call_id_of(channel_id: str) -> uuid.UUID | None:
    """The call a channel or bridge belongs to, from its name."""
    _, _, rest = channel_id.partition("-")
    try:
        return uuid.UUID(rest)
    except ValueError:
        return None


def format_number(e164: str, number_format: str) -> str:
    """The dialled number the way the trunk's provider wants it."""
    digits = e164.lstrip("+")
    if number_format == "e164":
        return "+" + digits
    if digits.startswith("91") and len(digits) == 12:
        national = digits[2:]
        return ("0" + national) if number_format == "national" else national
    return ("00" + digits) if number_format == "national" else digits


def dial_string(trunk: SipTrunk, e164: str) -> str:
    return f"PJSIP/{format_number(e164, trunk.number_format)}@{trunk.endpoint}"


def check_destination(trunk: SipTrunk, e164: str) -> None:
    if trunk.kind == TrunkKind.PLATFORM and not PLATFORM_DESTINATION.match(e164):
        raise HTTPException(422, "Our phone line calls Indian numbers only (+91 and 10 digits).")


def ensure_configured() -> None:
    if not ari_configured() or not get_settings().media_audiosocket_addr:
        raise HTTPException(
            503, "Phone calls are not configured (set ARI_URL, ARI_USER, ARI_PASSWORD and MEDIA_AUDIOSOCKET_ADDR)"
        )


async def place_call(call: Call, trunk: SipTrunk) -> None:
    """Ring call.to_number through `trunk`. The controller takes over when it answers or fails."""
    s = get_settings()
    assert call.to_number and call.max_duration_s
    async with Ari() as ari:
        await ari.originate(
            endpoint=dial_string(trunk, call.to_number),
            channel_id=phone_channel(call.id),
            app=s.ari_app,
            app_args=f"outbound,{call.id}",
            caller_id=call.from_number or "",
            timeout_s=s.sip_ring_timeout_s,
            # Asterisk itself ends the call at the limit, even if our controller or runtime is down.
            variables={"TIMEOUT(absolute)": str(call.max_duration_s + s.sip_ring_timeout_s + 15)},
        )


async def end_call(call: Call) -> None:
    """Hang up every leg of a phone call. Browser calls end when the browser or the runtime closes the socket."""
    if call.direction == CallDirection.WEB or not ari_configured():
        return
    async with Ari() as ari:
        for channel in (phone_channel(call.id), media_channel(call.id), transfer_channel(call.id)):
            await ari.hangup(channel)
        await ari.destroy_bridge(bridge_id(call.id))


async def transfer(call: Call, trunk: SipTrunk, to_e164: str) -> None:
    """Ring a person; when they answer the controller puts them in the caller's bridge and drops the agent."""
    s = get_settings()
    async with Ari() as ari:
        await ari.originate(
            endpoint=dial_string(trunk, to_e164),
            channel_id=transfer_channel(call.id),
            app=s.ari_app,
            app_args=f"transfer,{call.id}",
            caller_id=(call.from_number if call.direction == CallDirection.OUTBOUND else call.to_number) or "",
            timeout_s=s.sip_ring_timeout_s,
        )
