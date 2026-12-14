"""Speech-to-speech conversations: one OpenAI Realtime model hears the caller and answers in its own voice.

The model's own voice activity detection decides when the caller has finished and when they talk over the agent.
Audio is 24 kHz PCM on the model's side; we resample to and from the call's rate.
"""

import asyncio
import base64
import contextlib
import json
import logging
import os
import time
from typing import Any

import websockets

from runtime.latency import LatencyTracker
from runtime.transport import Transport
from voice.audio import Resampler
from voice.conversation import Mode, Report, Speech, Tool

logger = logging.getLogger("vap.realtime")

URL = "wss://api.openai.com/v1/realtime"
MODEL_RATE = 24000


class RealtimeConversation:
    def __init__(
        self, *, transport: Transport, model: str, voice: str, report: Report, latency: LatencyTracker
    ) -> None:
        self.transport = transport
        self.model, self.voice = model, voice
        self.report = report
        self.latency = latency
        self.mode: Mode | None = None
        self.instructions = ""
        self.current: Speech | None = None
        self._ws: websockets.ClientConnection | None = None
        self._tools: dict[str, Tool] = {}
        self._to_model = Resampler(transport.sample_rate, MODEL_RATE)
        self._from_model = Resampler(MODEL_RATE, transport.sample_rate)
        self._tasks: list[asyncio.Task[Any]] = []
        self._responses: list[Speech] = []  # waiting for the model to start them, in order
        self._item_id: str | None = None  # the agent audio item being played
        self._item_started_at = 0  # transport.played_total when that item's audio began
        self._speech_stopped_at: float | None = None
        self._reply_measured = True
        self.entered = asyncio.Event()  # set once the mode has queued its opening

    # --- what modes and the session use ------------------------------------------------------------------------------

    def say(self, text: str, *, allow_interruptions: bool = True) -> Speech:
        """The model has no separate voice to read text aloud: it is asked to say the line itself."""
        if not text.strip():
            return self.generate_reply(None, allow_interruptions=allow_interruptions, marker=True)
        return self.generate_reply(
            f'Say exactly this, in this language, and nothing else: "{text.strip()}"',
            allow_interruptions=allow_interruptions,
        )

    def generate_reply(
        self, instructions: str | None = None, *, allow_interruptions: bool = True, marker: bool = False
    ) -> Speech:
        speech = Speech(instructions=instructions, allow_interruptions=allow_interruptions)
        if marker:
            asyncio.create_task(self._finish_marker(speech))
            return speech
        self._responses.append(speech)
        response: dict[str, Any] = {}
        if instructions:
            response["instructions"] = instructions
        self._send({"type": "response.create", "response": response})
        return speech

    async def _finish_marker(self, speech: Speech) -> None:
        while self._responses or self.current is not None:  # noqa: ASYNC110 - state changes come from model events
            await asyncio.sleep(0.1)
        await self.transport.wait_idle()
        speech.done.set()

    def update_instructions(self, instructions: str) -> None:
        self.instructions = instructions
        self._send({"type": "session.update", "session": {"type": "realtime", "instructions": instructions}})

    async def hangup(self, reason: str = "agent_hangup") -> None:
        await self.transport.close(reason)

    async def run(self, mode: Mode) -> None:
        self.mode = mode
        self.instructions = mode.instructions
        self._tools = {t.name: t for t in mode.tools}
        api_key = os.environ.get("OPENAI_API_KEY", "")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        self._ws = await websockets.connect(
            f"{URL}?model={self.model}", additional_headers={"Authorization": f"Bearer {api_key}"}, max_size=2**24
        )
        self._send(
            {
                "type": "session.update",
                "session": {
                    "type": "realtime",
                    "instructions": self.instructions,
                    "output_modalities": ["audio"],
                    "audio": {
                        "input": {
                            "format": {"type": "audio/pcm", "rate": MODEL_RATE},
                            "transcription": {"model": "gpt-4o-mini-transcribe"},
                            "turn_detection": {"type": "semantic_vad", "interrupt_response": True},
                        },
                        "output": {"format": {"type": "audio/pcm", "rate": MODEL_RATE}, "voice": self.voice},
                    },
                    "tools": [
                        {"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters}
                        for t in mode.tools
                    ],
                    "tool_choice": "auto",
                },
            }
        )
        self._tasks = [asyncio.create_task(self._pump()), asyncio.create_task(self._read())]
        await mode.on_enter(self)  # type: ignore[arg-type]
        self.entered.set()
        await self.transport.wait_closed()

    async def aclose(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._ws.close(), 2)

    # --- plumbing ----------------------------------------------------------------------------------------------------

    def _send(self, event: dict[str, Any]) -> None:
        if self._ws is None:
            return
        asyncio.create_task(self._send_now(event))

    async def _send_now(self, event: dict[str, Any]) -> None:
        assert self._ws is not None
        with contextlib.suppress(websockets.ConnectionClosed):
            await self._ws.send(json.dumps(event))

    async def _pump(self) -> None:
        assert self._ws is not None
        async for frame in self.transport.frames():
            audio = self._to_model(frame)
            if audio:
                with contextlib.suppress(websockets.ConnectionClosed):
                    await self._ws.send(
                        json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(audio).decode()})
                    )

    async def _read(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                await self._handle(json.loads(raw))
        except websockets.ConnectionClosed as exc:
            if not self.transport.closed:
                logger.warning("realtime connection closed: %s", exc)
                await self.transport.close("model_disconnected")

    async def _handle(self, ev: dict[str, Any]) -> None:
        kind = ev.get("type", "")
        if kind == "input_audio_buffer.speech_started":
            self._interrupt()
        elif kind == "input_audio_buffer.speech_stopped":
            self._speech_stopped_at = time.monotonic()
            self._reply_measured = False
        elif kind == "response.created":
            if not self._responses:
                # The model answered the caller on its own (its turn detection): track it like any reply.
                self._responses.append(Speech())
            self.current = self._responses.pop(0)
            self.transport.send_event({"type": "state", "state": "thinking"})
        elif kind in ("response.output_audio.delta", "response.audio.delta"):
            if ev.get("item_id") != self._item_id:
                self._item_id = ev.get("item_id")
                self._item_started_at = self.transport.played_total
            if not self._reply_measured and self._speech_stopped_at is not None:
                self.latency.add_reply(time.monotonic() - self._speech_stopped_at)
                self._reply_measured = True
            self.transport.send_event({"type": "state", "state": "speaking"})
            self.transport.play(self._from_model(base64.b64decode(ev.get("delta", ""))))
        elif kind in ("response.output_audio_transcript.done", "response.audio_transcript.done"):
            text = str(ev.get("transcript") or "").strip()
            if text:
                self.report("transcript", {"role": "agent", "text": text})
                self.transport.send_event({"type": "transcript", "role": "agent", "text": text})
        elif kind == "conversation.item.input_audio_transcription.completed":
            text = str(ev.get("transcript") or "").strip()
            if text:
                self.report("transcript", {"role": "user", "text": text})
                self.transport.send_event({"type": "transcript", "role": "user", "text": text})
        elif kind == "response.function_call_arguments.done":
            asyncio.create_task(self._call_tool(ev))
        elif kind == "response.done":
            speech, self.current = self.current, None
            if speech is not None:
                asyncio.create_task(self._done_when_played(speech))
        elif kind == "error":
            logger.warning("realtime error: %s", ev.get("error"))

    async def _done_when_played(self, speech: Speech) -> None:
        await self.transport.wait_idle()
        speech.done.set()
        if not self.transport.closed and self.current is None:
            self.transport.send_event({"type": "state", "state": "listening"})

    def _interrupt(self) -> None:
        speech = self.current
        if speech is not None and not speech.allow_interruptions:
            return
        if self._item_id and self.transport.queued_ms:
            # Tell the model how much of its answer the caller actually heard.
            heard_ms = (self.transport.played_total - self._item_started_at) * 1000 // (self.transport.sample_rate * 2)
            self._send(
                {
                    "type": "conversation.item.truncate",
                    "item_id": self._item_id,
                    "content_index": 0,
                    "audio_end_ms": max(0, heard_ms),
                }
            )
        self.transport.clear()
        if speech is not None:
            speech.interrupted = True

    async def _call_tool(self, ev: dict[str, Any]) -> None:
        name, call_id = str(ev.get("name", "")), str(ev.get("call_id", ""))
        tool = self._tools.get(name)
        try:
            args = json.loads(ev.get("arguments") or "{}")
        except ValueError:
            args = {}
        try:
            result = await tool.handler(args if isinstance(args, dict) else {}) if tool else f"No tool called {name}."
        except Exception:
            logger.exception("tool %s failed", name)
            result = "The tool is not available right now."
        self._send(
            {
                "type": "conversation.item.create",
                "item": {"type": "function_call_output", "call_id": call_id, "output": result or "Done."},
            }
        )
        if result is not None:
            self._responses.append(Speech())
            self._send({"type": "response.create"})
