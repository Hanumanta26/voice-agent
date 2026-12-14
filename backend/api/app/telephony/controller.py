"""The call controller: follows Asterisk's events and drives each phone call. Run one: `python -m app.telephony`.

    outbound  API rings the number (app.telephony.place_call) -> Ringing -> answered (StasisStart "outbound,<id>")
              -> we bridge the phone with a media leg to our voice runtime -> ... -> a leg hangs up -> we end the rest.
    inbound   a caller dials one of our numbers -> Asterisk sends it here (StasisStart "inbound,<dialled number>")
              -> we create the call for the org that owns the number, answer, and bridge it with the runtime.
    transfer  the agent asks for a person -> API rings them (StasisStart "transfer,<id>") -> they join the caller's
              bridge and the agent's media leg is dropped.

The controller keeps no state it cannot rebuild: the legs are named after the call (see app.telephony), so after a
restart it carries on with calls already in progress.
"""

import asyncio
import contextlib
import logging
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.redis import get_redis
from app.models.call import FINAL_STATUSES, Call
from app.schemas.call import CallEventIn
from app.services import calls
from app.telephony import bridge_id, call_id_of, media_channel, transfer_channel
from app.telephony.ari import Ari, AriError, events

logger = logging.getLogger("vap.telephony")

HEARTBEAT_KEY = "vap:telephony:heartbeat"

# Q.850 cause codes Asterisk reports when a channel ends before it was answered.
BUSY_CAUSES = {17, 21}  # user busy, call rejected
NO_ANSWER_CAUSES = {16, 18, 19, 20}  # (cleared while ringing), no user responding, no answer, subscriber absent


def classify(cause: int | None) -> str:
    if cause in BUSY_CAUSES:
        return "busy"
    if cause in NO_ANSWER_CAUSES:
        return "no_answer"
    return "dial_failed"


class Controller:
    def __init__(self) -> None:
        self.settings = get_settings()
        # Calls whose agent left on purpose for a transfer: their media leg ending must not end the call.
        self._transferring: set[uuid.UUID] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def run_forever(self) -> None:
        heartbeat = asyncio.create_task(self._heartbeat())
        delay = 1.0
        try:
            while True:
                try:
                    async with events() as stream:
                        logger.info("connected to Asterisk events for app %r", self.settings.ari_app)
                        delay = 1.0
                        async for event in stream:
                            self._spawn(event)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Asterisk events connection lost: %s; retrying in %.0fs", exc, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)
        finally:
            heartbeat.cancel()

    def _spawn(self, event: dict[str, Any]) -> None:
        task = asyncio.create_task(self._handle_safely(event))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle_safely(self, event: dict[str, Any]) -> None:
        try:
            await self.handle(event)
        except Exception:
            logger.exception("handling %s for %s failed", event.get("type"), (event.get("channel") or {}).get("id"))

    async def _heartbeat(self) -> None:
        import time

        redis = get_redis()
        while redis is not None:
            with contextlib.suppress(Exception):
                await redis.set(HEARTBEAT_KEY, str(time.time()), ex=120)
            await asyncio.sleep(30)

    # --- events -------------------------------------------------------------------------------------------------

    async def handle(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        channel = event.get("channel") or {}
        channel_id = str(channel.get("id", ""))
        if kind == "StasisStart":
            args = list(event.get("args") or [])
            if channel_id.startswith("vapm-"):
                return  # our media leg joining the app; nothing to do
            if args[:1] == ["outbound"] and len(args) > 1:
                await self.on_answered(uuid.UUID(args[1]), channel_id)
            elif args[:1] == ["transfer"] and len(args) > 1:
                await self.on_transfer_answered(uuid.UUID(args[1]), channel_id)
            elif args[:1] == ["inbound"]:
                caller = (channel.get("caller") or {}).get("number", "")
                await self.on_inbound(channel_id, args[1] if len(args) > 1 else "", caller)
        elif kind == "ChannelStateChange" and channel.get("state") == "Ringing":
            await self._record_for_channel(channel_id, "ringing", {})
        elif kind == "ChannelDestroyed":
            await self.on_destroyed(channel_id, event.get("cause"), str(event.get("cause_txt", "")))

    async def on_answered(self, call_id: uuid.UUID, phone: str) -> None:
        if not await self._connect_media(call_id, phone):
            return
        await self._record(call_id, "answered", {})

    async def on_inbound(self, channel_id: str, dialled: str, caller: str) -> None:
        async with get_sessionmaker()() as session:
            try:
                call = await calls.start_inbound_call(session, channel_id, dialled, caller)
            except HTTPException as exc:
                logger.info("inbound call to %s from %s rejected: %s", dialled, caller, exc.detail)
                async with Ari() as ari:
                    await ari.hangup(channel_id, "busy" if exc.status_code == 429 else "congestion")
                return
            call_id = call.id
        async with Ari() as ari:
            await ari.answer(channel_id)
        await self.on_answered(call_id, channel_id)

    async def on_transfer_answered(self, call_id: uuid.UUID, leg: str) -> None:
        self._transferring.add(call_id)
        async with Ari() as ari:
            try:
                await ari.add_to_bridge(bridge_id(call_id), leg)
            except AriError:
                # The caller hung up while the person was being rung.
                self._transferring.discard(call_id)
                await ari.hangup(leg)
                return
            await ari.hangup(media_channel(call_id))
        await self._record(call_id, "transfer", {"ok": True})

    async def on_destroyed(self, channel_id: str, cause: int | None, cause_txt: str) -> None:
        if channel_id.startswith("vapm-"):
            call_id = call_id_of(channel_id)
            if call_id is None or call_id in self._transferring:
                return
            # The agent hung up (or the runtime went away): end the phone leg too.
            call = await self._call(call_id)
            if call is not None:
                # Record first: ending the phone leg fires its own event, which must find the call already closed.
                await self._record(call_id, "ended", {"reason": "agent_hangup"})
                await self._end_legs(call)
            return
        if channel_id.startswith("vapt-"):
            call_id = call_id_of(channel_id)
            if call_id is None:
                return
            if call_id in self._transferring:
                # The person the call was transferred to hung up: end the call.
                call = await self._call(call_id)
                if call is not None:
                    await self._end_legs(call)
            else:
                await self._record(call_id, "transfer", {"ok": False, "cause": cause, "detail": cause_txt})
            return
        call = await self._call_by_channel(channel_id)
        if call is None:
            return
        self._transferring.discard(call.id)
        if call.started_at is None:
            reason = classify(cause)
            await self._record(call.id, "ended", {"reason": reason, "sip_cause": cause, "detail": cause_txt})
        else:
            await self._record(call.id, "ended", {"reason": "user_hangup", "sip_cause": cause})
        await self._end_legs(call)

    # --- helpers ------------------------------------------------------------------------------------------------

    async def _connect_media(self, call_id: uuid.UUID, phone: str) -> bool:
        """Bridge the phone leg with a media leg to our voice runtime. False if the runtime cannot be reached."""
        bridge = bridge_id(call_id)
        async with Ari() as ari:
            try:
                await ari.create_bridge(bridge)
                await ari.external_media(
                    channel_id=media_channel(call_id),
                    app=self.settings.ari_app,
                    host=self.settings.media_audiosocket_addr,
                    call_id=str(call_id),
                )
                await ari.add_to_bridge(bridge, phone, media_channel(call_id))
            except AriError as exc:
                logger.error("call %s: could not connect the voice runtime: %s", call_id, exc)
                await ari.hangup(phone)
                await ari.hangup(media_channel(call_id))
                await ari.destroy_bridge(bridge)
                await self._record(call_id, "error", {"message": "the voice runtime could not be reached"})
                return False
        return True

    async def _end_legs(self, call: Call) -> None:
        async with Ari() as ari:
            for leg in (call.room_name, media_channel(call.id), transfer_channel(call.id)):
                await ari.hangup(leg)
            await ari.destroy_bridge(bridge_id(call.id))

    async def _call(self, call_id: uuid.UUID) -> Call | None:
        async with get_sessionmaker()() as session:
            return await session.get(Call, call_id)

    async def _call_by_channel(self, channel_id: str) -> Call | None:
        """The call whose phone leg this is (outbound: vap-<id>; inbound: the id Asterisk gave the channel)."""
        async with get_sessionmaker()() as session:
            return await session.scalar(select(Call).where(Call.room_name == channel_id))

    async def _record_for_channel(self, channel_id: str, kind: str, payload: dict[str, Any]) -> None:
        call = await self._call_by_channel(channel_id)
        if call is not None:
            await self._record(call.id, kind, payload)

    async def _record(self, call_id: uuid.UUID, kind: str, payload: dict[str, Any]) -> None:
        async with get_sessionmaker()() as session:
            call = await session.get(Call, call_id)
            if call is None or (call.status in FINAL_STATUSES and kind != "transfer"):
                return
            await calls.record_event(session, call, CallEventIn(type=kind, payload=payload))


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.telephony.ari import ari_configured

    if not ari_configured():
        raise SystemExit("Set ARI_URL, ARI_USER and ARI_PASSWORD to run the call controller")
    await Controller().run_forever()
