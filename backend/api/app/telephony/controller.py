"""The call controller: follows Asterisk's events and drives each phone call. Run one per Asterisk:
`python -m app.telephony`.

It runs next to Asterisk (on the server that holds the phone lines) and needs no database: it reports to the
platform API over HTTP (/v1/internal/telephony and /v1/internal/calls, with AGENT_SECRET), like the voice runtime.

    outbound  API rings the number (app.telephony.place_call) -> Ringing -> answered (StasisStart "outbound,<id>")
              -> we bridge the phone with a media leg to the voice runtime -> ... -> a leg hangs up -> we end the rest.
    inbound   a caller dials one of our numbers -> Asterisk sends it here (StasisStart "inbound,<dialled number>")
              -> the API creates the call for the org that owns the number; we answer and bridge it to the runtime.
    transfer  the agent asks for a person -> API rings them (StasisStart "transfer,<id>") -> they join the caller's
              bridge and the agent's media leg is dropped.

The controller keeps no state it cannot rebuild: the legs are named after the call (see app.telephony), so after a
restart it carries on with calls already in progress.
"""

import asyncio
import logging
import uuid
from typing import Any

import httpx

from app.core.config import get_settings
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


class Platform:
    """The platform API, as the controller sees it."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        s = get_settings()
        self._client = client or httpx.AsyncClient(
            base_url=s.platform_api_url.rstrip("/"),
            headers={"X-Agent-Secret": s.agent_secret},
            timeout=httpx.Timeout(10.0),
        )

    async def call(self, call_id: uuid.UUID) -> dict[str, Any] | None:
        r = await self._client.get(f"/v1/internal/telephony/calls/{call_id}")
        return None if r.status_code == 404 else r.raise_for_status().json()

    async def call_on_channel(self, channel_id: str) -> dict[str, Any] | None:
        r = await self._client.get(f"/v1/internal/telephony/channels/{channel_id}")
        return None if r.status_code == 404 else r.raise_for_status().json()

    async def inbound(self, channel_id: str, dialled: str, caller: str) -> tuple[dict[str, Any] | None, int, str]:
        r = await self._client.post(
            "/v1/internal/telephony/inbound", json={"channel_id": channel_id, "dialled": dialled, "caller": caller}
        )
        if r.status_code >= 400:
            return None, r.status_code, r.text[:200]
        return r.json(), r.status_code, ""

    async def record(self, call_id: uuid.UUID | str, kind: str, payload: dict[str, Any]) -> None:
        r = await self._client.post(f"/v1/internal/calls/{call_id}/events", json={"type": kind, "payload": payload})
        if r.status_code not in (204, 404):
            r.raise_for_status()

    async def heartbeat(self) -> None:
        r = await self._client.post("/v1/internal/telephony/heartbeat")
        r.raise_for_status()

    async def aclose(self) -> None:
        await self._client.aclose()


class Controller:
    def __init__(self, platform: Platform | None = None) -> None:
        self.settings = get_settings()
        self.platform = platform or Platform()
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
            await self.platform.aclose()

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
        """Tell the platform we are alive (System health shows it), through the API: we need no Redis here."""
        while True:
            try:
                await self.platform.heartbeat()
            except Exception as exc:  # noqa: BLE001
                logger.warning("cannot reach the platform API: %s", exc)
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
            call = await self.platform.call_on_channel(channel_id)
            if call is not None:
                await self.platform.record(call["call_id"], "ringing", {})
        elif kind == "ChannelDestroyed":
            await self.on_destroyed(channel_id, event.get("cause"), str(event.get("cause_txt", "")))

    async def on_answered(self, call_id: uuid.UUID, phone: str) -> None:
        if not await self._connect_media(call_id, phone):
            return
        await self.platform.record(call_id, "answered", {})

    async def on_inbound(self, channel_id: str, dialled: str, caller: str) -> None:
        call, status, detail = await self.platform.inbound(channel_id, dialled, caller)
        if call is None:
            logger.info("inbound call to %s from %s rejected (%s): %s", dialled, caller, status, detail)
            async with Ari() as ari:
                await ari.hangup(channel_id, "busy" if status == 429 else "congestion")
            return
        async with Ari() as ari:
            await ari.answer(channel_id)
        await self.on_answered(uuid.UUID(call["call_id"]), channel_id)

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
        await self.platform.record(call_id, "transfer", {"ok": True})

    async def on_destroyed(self, channel_id: str, cause: int | None, cause_txt: str) -> None:
        if channel_id.startswith("vapm-"):
            call_id = call_id_of(channel_id)
            if call_id is None or call_id in self._transferring:
                return
            # The runtime's audio stopped. It records its own reason first (agent hung up, time limit...); if it
            # could not (it crashed, the network dropped), this one closes the call.
            call = await self.platform.call(call_id)
            if call is not None:
                await self.platform.record(call_id, "ended", {"reason": "media_closed"})
                await self._end_legs(call_id, call["phone_channel"])
            return
        if channel_id.startswith("vapt-"):
            call_id = call_id_of(channel_id)
            if call_id is None:
                return
            if call_id in self._transferring:
                # The person the call was transferred to hung up: end the call.
                call = await self.platform.call(call_id)
                if call is not None:
                    await self._end_legs(call_id, call["phone_channel"])
            else:
                await self.platform.record(call_id, "transfer", {"ok": False, "cause": cause, "detail": cause_txt})
            return
        call = await self.platform.call_on_channel(channel_id)
        if call is None:
            return
        call_id = uuid.UUID(call["call_id"])
        self._transferring.discard(call_id)
        if not call["answered"]:
            reason = classify(cause)
            await self.platform.record(call_id, "ended", {"reason": reason, "sip_cause": cause, "detail": cause_txt})
        else:
            await self.platform.record(call_id, "ended", {"reason": "user_hangup", "sip_cause": cause})
        await self._end_legs(call_id, channel_id)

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
                await self.platform.record(call_id, "error", {"message": "the voice runtime could not be reached"})
                await ari.hangup(phone)
                await ari.hangup(media_channel(call_id))
                await ari.destroy_bridge(bridge)
                return False
        return True

    async def _end_legs(self, call_id: uuid.UUID, phone: str) -> None:
        async with Ari() as ari:
            for leg in (phone, media_channel(call_id), transfer_channel(call_id)):
                await ari.hangup(leg)
            await ari.destroy_bridge(bridge_id(call_id))


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.telephony.ari import ari_configured

    s = get_settings()
    if not ari_configured():
        raise SystemExit("Set ARI_URL, ARI_USER and ARI_PASSWORD to run the call controller")
    if not s.agent_secret or not s.media_audiosocket_addr:
        raise SystemExit("Set AGENT_SECRET, PLATFORM_API_URL and MEDIA_AUDIOSOCKET_ADDR to run the call controller")
    await Controller().run_forever()
