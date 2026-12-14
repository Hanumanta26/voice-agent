"""Deepgram streaming speech-to-text over its WebSocket API."""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlencode

import websockets

logger = logging.getLogger("vap.stt")

URL = "wss://api.deepgram.com/v1/listen"
KEEPALIVE_S = 5.0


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
        self._url = f"{URL}?{urlencode(params)}"
        self._api_key = api_key
        self._on_transcript = on_transcript
        self._on_utterance_end = on_utterance_end
        self._ws: websockets.ClientConnection | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._last_send = time.monotonic()
        self._closing = False

    async def start(self) -> None:
        self._ws = await websockets.connect(
            self._url, additional_headers={"Authorization": f"Token {self._api_key}"}, max_size=2**22
        )
        self._tasks = [asyncio.create_task(self._read()), asyncio.create_task(self._keepalive())]

    async def send(self, pcm: bytes) -> None:
        if self._ws is None or self._closing:
            return
        try:
            await self._ws.send(pcm)
            self._last_send = time.monotonic()
        except websockets.ConnectionClosed:
            logger.warning("Deepgram connection closed while sending audio")

    async def finalize(self) -> None:
        """Ask for the final transcript of what was said so far now, instead of waiting for Deepgram's own pause
        detection. Used when our VAD hears the caller stop: it saves a few hundred milliseconds per turn."""
        if self._ws is None or self._closing:
            return
        with contextlib.suppress(websockets.ConnectionClosed):
            await self._ws.send(json.dumps({"type": "Finalize"}))

    async def _keepalive(self) -> None:
        while self._ws is not None and not self._closing:
            await asyncio.sleep(1.0)
            if time.monotonic() - self._last_send > KEEPALIVE_S:
                with contextlib.suppress(websockets.ConnectionClosed):
                    await self._ws.send(json.dumps({"type": "KeepAlive"}))
                    self._last_send = time.monotonic()

    async def _read(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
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
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.send(json.dumps({"type": "CloseStream"}))
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._ws.close(), 2)
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
