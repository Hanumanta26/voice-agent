"""Where a call's audio comes from and goes to.

PhoneTransport: Asterisk's AudioSocket. Asterisk connects to us when a phone call is answered, sends the call id,
then 20 ms frames of 8 kHz PCM both ways. We hang up by sending a hangup frame and closing the socket.

BrowserTransport: a WebSocket from the console's test-call panel. Binary messages are 16 kHz PCM both ways; text
messages are JSON: the browser sends {"type": "hangup"}, we send state, transcripts and {"type": "ended"}.

Both pace outgoing audio in real time (one frame every 20 ms) from a local buffer, so that when the caller talks
over the agent we can drop what has not been played yet (`clear`) and the agent stops at once.
"""

import asyncio
import contextlib
import json
import logging
import struct
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from websockets.asyncio.server import ServerConnection
from websockets.exceptions import ConnectionClosed

from voice.audio import FRAME_MS, frame_bytes
from voice.recorder import CallRecorder

logger = logging.getLogger("vap.transport")

# AudioSocket message kinds (https://docs.asterisk.org/Configuration/Channel-Drivers/AudioSocket/).
KIND_HANGUP, KIND_UUID, KIND_AUDIO, KIND_ERROR = 0x00, 0x01, 0x10, 0xFF

# Each burst of speech starts this far ahead of real time. The far end (Asterisk's bridge, the browser's player)
# buffers it, so a timer that fires a few milliseconds late never leaves a gap in the agent's voice.
LEAD_S = 0.06

# Phone carriers (Jio) send no audio at all while a person is silent. After this long without a frame we hand out
# silence instead, in real time: end-of-turn detection and speech-to-text need to hear the pause.
GAP_S = 0.06


class Transport:
    """Audio in and out of one call, with real-time paced playout."""

    sample_rate: int = 16000
    is_phone: bool = False

    def __init__(self) -> None:
        self._out = bytearray()
        self._frame = frame_bytes(self.sample_rate)
        self._closed = asyncio.Event()
        self._idle = asyncio.Event()
        self._idle.set()
        self._pacer: asyncio.Task[None] | None = None
        # Running totals of audio queued and played, so a speech knows which of its sentences were heard in full.
        self.queued_total = 0
        self.played_total = 0
        self.close_reason = ""
        self.paused = False
        # Called with the reason just before the line is closed (the session records why the call ended, before the
        # phone switch sees the audio stop and guesses).
        self.before_close: Callable[[str], Awaitable[None]] | None = None
        # Set when the call is recorded: gets the caller's audio as it arrives and the agent's as it is played.
        self.recorder: CallRecorder | None = None

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    def start(self) -> None:
        self._pacer = asyncio.create_task(self._pace())

    async def frames(self) -> AsyncIterator[bytes]:  # pragma: no cover - implemented by subclasses
        raise NotImplementedError
        yield b""

    async def _send_audio(self, frame: bytes) -> None:  # pragma: no cover
        raise NotImplementedError

    def play(self, pcm: bytes) -> None:
        """Queue audio for playout."""
        if pcm and not self.closed:
            self._out.extend(pcm)
            self.queued_total += len(pcm)
            self._idle.clear()

    def clear(self) -> None:
        """Drop audio that has not been played (the caller interrupted)."""
        self._out.clear()
        self.queued_total = self.played_total
        self.paused = False
        self._idle.set()

    def pause(self) -> None:
        """Hold playout (keep what is queued): the caller may be starting to talk, or it may only be a noise."""
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    @property
    def queued_ms(self) -> int:
        return len(self._out) * 1000 // (self.sample_rate * 2)

    async def wait_idle(self) -> None:
        """Until everything queued has been played (or dropped)."""
        idle = asyncio.create_task(self._idle.wait())
        closed = asyncio.create_task(self._closed.wait())
        await asyncio.wait({idle, closed}, return_when=asyncio.FIRST_COMPLETED)
        for t in (idle, closed):
            t.cancel()

    async def _pace(self) -> None:
        next_at = time.monotonic()
        try:
            while not self.closed:
                if self.paused:
                    await asyncio.sleep(FRAME_MS / 1000)
                    next_at = time.monotonic() - LEAD_S
                    continue
                if not self._out:
                    self._idle.set()
                    await asyncio.sleep(FRAME_MS / 1000)
                    next_at = time.monotonic() - LEAD_S
                    continue
                frame = bytes(self._out[: self._frame])
                del self._out[: self._frame]
                self.played_total += len(frame)
                if len(frame) < self._frame:
                    frame += b"\x00" * (self._frame - len(frame))
                if self.recorder is not None:
                    self.recorder.agent(frame)
                await self._send_audio(frame)
                next_at += FRAME_MS / 1000
                delay = next_at - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
                elif delay < -0.2:  # fell far behind (a slow send): restart the clock instead of bursting
                    next_at = time.monotonic() - LEAD_S
        except (ConnectionError, ConnectionClosed, OSError) as exc:
            logger.warning("sending audio failed: %r", exc)
            await self.close("media_lost")

    def send_event(self, event: dict[str, Any]) -> None:
        """Tell the other side something (browser only)."""

    async def close(self, reason: str = "") -> None:
        if self.closed:
            return
        self.close_reason = self.close_reason or reason
        self._closed.set()
        self._idle.set()
        if self.before_close is not None:
            try:
                await asyncio.wait_for(self.before_close(self.close_reason), 3)
            except Exception:  # noqa: BLE001 - recording the reason must never keep the line open
                logger.warning("could not record why the call ended", exc_info=True)
        if self._pacer is not None and self._pacer is not asyncio.current_task():
            self._pacer.cancel()
        await self._close()

    async def _close(self) -> None:  # pragma: no cover
        raise NotImplementedError

    async def wait_closed(self) -> None:
        await self._closed.wait()


# --- phone ----------------------------------------------------------------------------------------------------------


async def read_message(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    header = await reader.readexactly(3)
    kind, length = header[0], struct.unpack(">H", header[1:3])[0]
    payload = await reader.readexactly(length) if length else b""
    return kind, payload


def message(kind: int, payload: bytes = b"") -> bytes:
    return bytes([kind]) + struct.pack(">H", len(payload)) + payload


async def read_call_id(reader: asyncio.StreamReader, timeout_s: float = 5.0) -> uuid.UUID:
    """The first AudioSocket message carries the call id (Asterisk's externalMedia `data`) as 16 raw bytes."""
    kind, payload = await asyncio.wait_for(read_message(reader), timeout_s)
    if kind != KIND_UUID or len(payload) != 16:
        raise ValueError(f"expected the call id first, got message kind {kind:#x}")
    return uuid.UUID(bytes=payload)


class PhoneTransport(Transport):
    sample_rate = 8000
    is_phone = True

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        super().__init__()
        self._reader, self._writer = reader, writer

    async def frames(self) -> AsyncIterator[bytes]:
        silence = b"\x00" * self._frame
        heard_until = time.monotonic()
        # One read at a time, never cancelled by a gap: a message may arrive in pieces.
        reading: asyncio.Task[tuple[int, bytes]] | None = None
        try:
            while not self.closed:
                if reading is None:
                    reading = asyncio.create_task(read_message(self._reader))
                wait_s = max(0.0, heard_until + GAP_S - time.monotonic())
                done, _ = await asyncio.wait({reading}, timeout=wait_s)
                if not done:
                    heard_until += FRAME_MS / 1000
                    yield silence
                    continue
                kind, payload = reading.result()
                reading = None
                heard_until = time.monotonic()
                if kind == KIND_AUDIO:
                    if self.recorder is not None:
                        self.recorder.caller(payload)
                    yield payload
                elif kind == KIND_HANGUP:
                    self.close_reason = self.close_reason or "user_hangup"
                    break
                elif kind == KIND_ERROR:
                    logger.warning("AudioSocket error from Asterisk: %s", payload.hex())
                    self.close_reason = self.close_reason or "media_error"
                    break
        except asyncio.IncompleteReadError:
            # Asterisk closed the socket without a hangup message: the phone leg ended.
            self.close_reason = self.close_reason or "user_hangup"
        except (ConnectionError, OSError) as exc:
            logger.warning("reading phone audio failed: %r", exc)
            self.close_reason = self.close_reason or "media_lost"
        finally:
            if reading is not None:
                reading.cancel()
        await self.close()

    async def _send_audio(self, frame: bytes) -> None:
        self._writer.write(message(KIND_AUDIO, frame))
        await self._writer.drain()

    async def _close(self) -> None:
        with contextlib.suppress(Exception):
            self._writer.write(message(KIND_HANGUP))
            await asyncio.wait_for(self._writer.drain(), 1)
        with contextlib.suppress(Exception):
            self._writer.close()


# --- browser --------------------------------------------------------------------------------------------------------


class BrowserTransport(Transport):
    sample_rate = 16000

    def __init__(self, ws: ServerConnection) -> None:
        super().__init__()
        self._ws = ws
        self._events: asyncio.Queue[str | None] = asyncio.Queue()
        self._sender: asyncio.Task[None] | None = None

    def start(self) -> None:
        super().start()
        self._sender = asyncio.create_task(self._send_events())

    async def frames(self) -> AsyncIterator[bytes]:
        try:
            async for msg in self._ws:
                if isinstance(msg, bytes):
                    if self.recorder is not None:
                        self.recorder.caller(msg)
                    yield msg
                    continue
                try:
                    data = json.loads(msg)
                except ValueError:
                    continue
                if data.get("type") == "hangup":
                    self.close_reason = self.close_reason or "user_hangup"
                    break
        except ConnectionClosed:
            pass
        self.close_reason = self.close_reason or "user_hangup"
        await self.close()

    async def _send_audio(self, frame: bytes) -> None:
        await self._ws.send(frame)

    def send_event(self, event: dict[str, Any]) -> None:
        if not self.closed:
            self._events.put_nowait(json.dumps(event))

    async def _send_events(self) -> None:
        while (item := await self._events.get()) is not None:
            try:
                await self._ws.send(item)
            except ConnectionClosed:
                return

    async def _close(self) -> None:
        with contextlib.suppress(Exception):
            await self._ws.send(json.dumps({"type": "ended", "reason": self.close_reason}))
        self._events.put_nowait(None)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._ws.close(), 2)
