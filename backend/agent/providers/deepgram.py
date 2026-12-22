"""Deepgram streaming speech-to-text over its WebSocket API."""

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlencode

import websockets

logger = logging.getLogger("vap.stt")

URL = "wss://api.deepgram.com/v1/listen"
KEEPALIVE_S = 5.0
CONNECT_S = 4.0
KEEP_S = 8.0  # how much of the caller's speech is kept while disconnected
STABLE_S = 5.0  # a connection that lasted this long was a good one: count the next outage from its end
GIVE_UP_S = 12.0


@dataclass
class Transcript:
    text: str
    is_final: bool  # this stretch of audio will not be transcribed again
    speech_final: bool  # Deepgram heard the end of an utterance (endpointing)


OnTranscript = Callable[[Transcript], Awaitable[None]]
OnUtteranceEnd = Callable[[], Awaitable[None]]


class DeepgramStt:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        language: str,
        sample_rate: int,
        on_transcript: OnTranscript,
        on_utterance_end: OnUtteranceEnd,
        endpointing_ms: int = 400,
        keyterms: list[str] | None = None,
        on_problem: Callable[[str, str], None] | None = None,
        on_down: Callable[[], Awaitable[None]] | None = None,
        url: str = URL,
    ) -> None:
        params: list[tuple[str, str]] = [
            ("model", model),
            ("language", language),
            ("encoding", "linear16"),
            ("sample_rate", str(sample_rate)),
            ("channels", "1"),
            ("interim_results", "true"),
            ("punctuate", "true"),
            ("filler_words", "true"),
            ("endpointing", str(endpointing_ms)),
            ("utterance_end_ms", "1000"),
            ("vad_events", "true"),
        ]
        params += [("keyterm", k) for k in (keyterms or [])[:50] if model.startswith("nova-3")]
        self._url = f"{url}?{urlencode(params)}"
        self._api_key = api_key
        self._on_transcript = on_transcript
        self._on_utterance_end = on_utterance_end
        self._on_problem = on_problem  # told once per outage
        self._on_down = on_down  # called if it cannot be brought back
        self._ws: websockets.ClientConnection | None = None  # set only while it takes live audio
        self._opened: websockets.ClientConnection | None = None
        self._waiting: deque[bytes] = deque()  # audio heard while disconnected
        self._max_waiting = int(KEEP_S * sample_rate) * 2
        self._finalize_asked = False
        self._tasks: list[asyncio.Task[None]] = []
        self._last_send = time.monotonic()
        self._closing = False

    async def start(self) -> None:
        """Connect in the background: the agent's opening line does not wait for it, and audio is kept meanwhile."""
        self._tasks = [asyncio.create_task(self._run()), asyncio.create_task(self._keepalive())]

    async def _run(self) -> None:
        """Stay connected for the whole call. What the caller says during a gap is kept and sent afterwards."""
        down_since = time.monotonic()
        tries = 0
        while not self._closing:
            try:
                ws = await websockets.connect(
                    self._url,
                    additional_headers={"Authorization": f"Token {self._api_key}"},
                    max_size=2**22,
                    open_timeout=CONNECT_S,
                )
                self._opened = ws
                while self._waiting:
                    chunk = self._waiting.popleft()
                    try:
                        await ws.send(chunk)
                    except BaseException:
                        self._waiting.appendleft(chunk)
                        raise
                if self._finalize_asked:
                    self._finalize_asked = False
                    await ws.send(json.dumps({"type": "Finalize"}))
                self._last_send = opened = time.monotonic()
                self._ws = ws
                await self._read(ws)
                self._ws = None
                if time.monotonic() - opened > STABLE_S:
                    down_since, tries = time.monotonic(), 0
                problem = "speech-to-text disconnected"
            except (OSError, TimeoutError, websockets.WebSocketException) as exc:
                self._ws = None
                problem = f"speech-to-text could not connect: {type(exc).__name__}: {exc}"[:200]
            if self._closing:
                return
            logger.warning("%s", problem)
            if self._on_problem is not None and tries == 0:
                self._on_problem("stt", problem)
            if time.monotonic() - down_since > GIVE_UP_S:
                if self._on_down is not None:
                    await self._on_down()
                return
            await asyncio.sleep(min(0.2 * 2**tries, 2.0))
            tries += 1

    async def send(self, pcm: bytes) -> None:
        if self._closing:
            return
        ws = self._ws
        if ws is not None:
            try:
                await ws.send(pcm)
                self._last_send = time.monotonic()
                return
            except websockets.ConnectionClosed:
                pass  # _run notices too, and reconnects
        self._waiting.append(pcm)
        kept = sum(map(len, self._waiting))
        while kept > self._max_waiting:
            kept -= len(self._waiting.popleft())

    async def finalize(self) -> None:
        """Ask for the final transcript of what was said so far now, instead of waiting for Deepgram's own pause
        detection. Used when our VAD hears the caller stop: it saves a few hundred milliseconds per turn."""
        if self._closing:
            return
        if self._ws is None:
            self._finalize_asked = True
            return
        try:
            await self._ws.send(json.dumps({"type": "Finalize"}))
        except websockets.ConnectionClosed:
            self._finalize_asked = True

    async def _keepalive(self) -> None:
        while not self._closing:
            await asyncio.sleep(1.0)
            if self._ws is not None and time.monotonic() - self._last_send > KEEPALIVE_S:
                with contextlib.suppress(websockets.ConnectionClosed):
                    await self._ws.send(json.dumps({"type": "KeepAlive"}))
                    self._last_send = time.monotonic()

    async def _read(self, ws: websockets.ClientConnection) -> None:
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind == "Results":
                    alts = (msg.get("channel") or {}).get("alternatives") or [{}]
                    text = str(alts[0].get("transcript") or "").strip()
                    t = Transcript(text, bool(msg.get("is_final")), bool(msg.get("speech_final")))
                    # An empty result still matters when it ends an utterance or answers our Finalize: it says
                    # there are no more words to wait for.
                    if text or t.speech_final or msg.get("from_finalize"):
                        await self._on_transcript(t)
                elif kind == "UtteranceEnd":
                    await self._on_utterance_end()
                elif kind == "Error" or msg.get("err_code"):
                    logger.warning("Deepgram error: %s", msg)
        except websockets.ConnectionClosed as exc:
            if not self._closing:
                logger.warning("Deepgram connection closed: %s", exc)

    async def aclose(self) -> None:
        self._closing = True
        ws = self._ws or self._opened
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.send(json.dumps({"type": "CloseStream"}))
            with contextlib.suppress(Exception):
                await asyncio.wait_for(ws.close(), 2)
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
