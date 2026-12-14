"""One voice conversation: caller audio in, agent audio out, through speech-to-text -> LLM -> text-to-speech.

Turn-taking
    The caller's turn ends when Deepgram reports the end of an utterance (a pause after speech) and we have their
    words. Silero VAD runs alongside to notice the caller starting to speak quickly.

Barge-in
    If the caller talks over the agent for a moment (VAD) or says a couple of words (STT), the agent stops: audio not
    yet played is dropped, the reply is cancelled, and only what was actually heard is kept in the chat history.

Replies
    The LLM streams text; each sentence goes to the voice as soon as it is complete, so the agent starts talking
    after the first sentence instead of the whole reply. Tool calls run between LLM rounds.
"""

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from providers.cartesia import CartesiaTts
from providers.chat import ChatLLM, ToolCall
from providers.deepgram import DeepgramStt, Transcript
from runtime.latency import LatencyTracker
from runtime.transport import Transport
from voice.vad import Vad

logger = logging.getLogger("vap.conversation")

Report = Callable[[str, dict[str, Any]], None]
ToolHandler = Callable[[dict[str, Any]], Awaitable[str | None]]

# A sentence ends at . ! ? or the Hindi danda, followed by a space. Short first pieces are held back a little so the
# voice gets a natural phrase, not a single word.
SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
MIN_FIRST_CHUNK = 12
MAX_TOOL_ROUNDS = 4
INTERRUPT_AFTER_S = 0.3  # the caller must keep talking this long before the agent stops
INTERRUPT_WORDS = 2  # ...or say this many words


@dataclass
class Tool:
    """A function the LLM may call. The handler returns text for the LLM, or None when the tool already did the
    talking (the LLM is then not asked to reply)."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


class Mode(Protocol):
    """How the agent behaves: prompt mode or a step-by-step flow (modes/)."""

    instructions: str
    tools: list[Tool]

    async def on_enter(self, conv: "Conversation") -> None: ...

    async def on_user_turn(self, conv: "Conversation", text: str) -> bool:
        """Return True if the mode answered the turn itself (no LLM reply)."""
        ...


@dataclass
class Speech:
    """One thing the agent says: fixed text, or an LLM reply."""

    text: str | None = None  # say this, word for word
    instructions: str | None = None  # or: generate a reply (with these extra instructions, if any)
    allow_interruptions: bool = True
    after_user_turn_at: float | None = None  # when the caller stopped talking (for the reply-time metric)
    interrupted: bool = False
    # (audio position where the sentence ends, sentence): a sentence counts as said once played up to there.
    marks: list[tuple[int, str]] = field(default_factory=list)
    in_chat: bool = False
    done: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None

    def heard(self, played_total: int) -> str:
        return " ".join(s for end, s in self.marks if end <= played_total).strip()

    @property
    def generate(self) -> bool:
        return self.text is None

    async def wait_for_playout(self) -> None:
        await self.done.wait()


class Conversation:
    def __init__(
        self,
        *,
        transport: Transport,
        vad: Vad,
        llm: ChatLLM,
        tts: CartesiaTts,
        make_stt: Callable[["Conversation"], DeepgramStt],
        report: Report,
        latency: LatencyTracker,
    ) -> None:
        self.transport = transport
        self.vad = vad
        self.llm = llm
        self.tts = tts
        self.report = report
        self.latency = latency
        self.stt = make_stt(self)
        self.mode: Mode | None = None
        self.instructions = ""
        self.chat: list[dict[str, Any]] = []
        self.current: Speech | None = None
        self._queue: asyncio.Queue[Speech] = asyncio.Queue()
        self._pending: list[str] = []  # final transcript pieces of the caller's current turn
        self._interim = ""
        self._last_speech_end: float | None = None
        # Our VAD heard the caller stop and we asked STT to finalize: end the turn as soon as the final text is in.
        self._finalizing = False
        self._tasks: list[asyncio.Task[Any]] = []
        self._interrupt_check: asyncio.Task[None] | None = None
        self.state = ""
        self.entered = asyncio.Event()  # set once the mode has queued its opening
        self._set_state("listening")

    # --- public, used by modes and the session -------------------------------------------------------------------

    def say(self, text: str, *, allow_interruptions: bool = True) -> Speech:
        return self._enqueue(Speech(text=text, allow_interruptions=allow_interruptions))

    def generate_reply(self, instructions: str | None = None, *, allow_interruptions: bool = True) -> Speech:
        return self._enqueue(Speech(instructions=instructions, allow_interruptions=allow_interruptions))

    def update_instructions(self, instructions: str) -> None:
        self.instructions = instructions

    async def hangup(self, reason: str = "agent_hangup") -> None:
        await self.transport.close(reason)

    async def run(self, mode: Mode) -> None:
        """Talk until the call ends."""
        self.mode = mode
        self.instructions = mode.instructions
        await self.stt.start()
        self._tasks = [asyncio.create_task(self._listen()), asyncio.create_task(self._speak())]
        await mode.on_enter(self)
        self.entered.set()
        await self.transport.wait_closed()

    async def aclose(self) -> None:
        for task in [*self._tasks, *([self._interrupt_check] if self._interrupt_check else [])]:
            task.cancel()
        if self.current is not None and self.current.task is not None:
            self.current.task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.stt.aclose()
        await self.llm.aclose()
        await self.tts.aclose()

    # --- caller audio ------------------------------------------------------------------------------------------------

    async def _listen(self) -> None:
        async for frame in self.transport.frames():
            events = self.vad.push(frame)
            await self.stt.send(frame)
            for event in events:
                if event.kind == "start":
                    self._finalizing = False
                    self._on_speech_start()
                else:
                    # When the caller actually went quiet (the VAD needs a stretch of silence to be sure).
                    silent_for = (self.vad.samples - event.at_sample) / self.vad.sample_rate
                    self._last_speech_end = time.monotonic() - silent_for
                    await self._on_speech_end()

    def _on_speech_start(self) -> None:
        if self._interrupt_check is not None:
            self._interrupt_check.cancel()

        async def check() -> None:
            await asyncio.sleep(INTERRUPT_AFTER_S)
            if self.vad.speaking:
                self.interrupt()

        self._interrupt_check = asyncio.create_task(check())

    async def _on_speech_end(self) -> None:
        if self._pending and not self._interim:
            await self._end_of_turn()  # every word is already final
        else:
            self._finalizing = True
            await self.stt.finalize()

    async def on_transcript(self, t: Transcript) -> None:
        if t.text and not t.is_final:
            self._interim = t.text
            if len(t.text.split()) >= INTERRUPT_WORDS:
                self.interrupt()
            return
        if t.text:
            self._pending.append(t.text)
            self._interim = ""
            if len(" ".join(self._pending).split()) >= INTERRUPT_WORDS:
                self.interrupt()
        if self._pending and (t.speech_final or (self._finalizing and not self.vad.speaking)):
            await self._end_of_turn()

    async def on_utterance_end(self) -> None:
        if self._pending:
            await self._end_of_turn()

    def interrupt(self) -> None:
        """The caller is talking: stop the agent if what it is saying may be interrupted."""
        speech = self.current
        if speech is None or not speech.allow_interruptions:
            return
        speech.interrupted = True
        self.transport.clear()
        if speech.task is not None:
            speech.task.cancel()
        # Anything else queued was a reply to what came before; the caller has moved on.
        while not self._queue.empty():
            queued = self._queue.get_nowait()
            if queued.allow_interruptions:
                queued.interrupted = True
                queued.done.set()
            else:
                self._queue.put_nowait(queued)
                break
        self._set_state("listening")

    async def _end_of_turn(self) -> None:
        text = " ".join(self._pending).strip()
        self._pending = []
        self._finalizing = False
        if not text:
            return
        now = time.monotonic()
        ended_at = self._last_speech_end if self._last_speech_end and not self.vad.speaking else now
        self.latency.add_eou(now - ended_at)
        self.interrupt()  # a reply still being prepared for the previous turn is out of date
        self.chat.append({"role": "user", "content": text})
        self.report("transcript", {"role": "user", "text": text})
        self.transport.send_event({"type": "transcript", "role": "user", "text": text})
        assert self.mode is not None
        if await self.mode.on_user_turn(self, text):
            return
        speech = self.generate_reply()
        speech.after_user_turn_at = ended_at

    # --- agent audio -------------------------------------------------------------------------------------------------

    def _enqueue(self, speech: Speech) -> Speech:
        self._queue.put_nowait(speech)
        return speech

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.transport.send_event({"type": "state", "state": state})

    async def _speak(self) -> None:
        while True:
            speech = await self._queue.get()
            if speech.done.is_set():
                continue  # dropped by an interruption while it waited
            self.current = speech
            speech.task = asyncio.create_task(self._run(speech))
            try:
                await speech.task
            except asyncio.CancelledError:
                if not speech.interrupted:
                    raise
            except Exception:
                # A provider failed mid-reply (timeout, rate limit): the caller hears silence for this turn and can
                # speak again; one failed reply should not end the call.
                logger.exception("speaking failed")
            finally:
                self._record(speech)
                speech.done.set()
                self.current = None
                if not self.transport.closed:
                    self._set_state("listening")

    def _record(self, speech: Speech) -> None:
        text = speech.heard(self.transport.played_total)
        if not text:
            return
        if not speech.in_chat:
            self.chat.append({"role": "assistant", "content": text})
        payload: dict[str, Any] = {"role": "agent", "text": text}
        if speech.interrupted:
            payload["interrupted"] = True
        self.report("transcript", payload)
        self.transport.send_event({"type": "transcript", "role": "agent", "text": text})

    async def _run(self, speech: Speech) -> None:
        if speech.text is not None:
            if speech.text.strip():
                await self._voice([speech.text.strip()], speech, first_audio=lambda: None)
            else:  # a marker: done once everything before it has played
                await self.transport.wait_idle()
            return
        await self._reply(speech)

    async def _voice(self, sentences: list[str], speech: Speech, first_audio: Callable[[], None]) -> None:
        for sentence in sentences:
            await self._play_sentence(sentence, speech, first_audio)
        await self.transport.wait_idle()

    async def _play_sentence(self, sentence: str, speech: Speech, first_audio: Callable[[], None]) -> None:
        """Synthesize and queue one sentence. Returns once its audio is queued (not played): the next sentence is
        synthesized while this one plays, so there is no gap between them."""
        started = time.monotonic()
        first = True
        async for chunk in self.tts.synthesize(sentence):
            if first:
                self.latency.add_tts_ttfb(time.monotonic() - started)
                first_audio()
                self._set_state("speaking")
                first = False
            self.transport.play(chunk)
        speech.marks.append((self.transport.queued_total, sentence))

    async def _reply(self, speech: Speech) -> None:
        self._set_state("thinking")
        reply_measured = False

        def first_audio() -> None:
            nonlocal reply_measured
            if speech.after_user_turn_at is not None and not reply_measured:
                self.latency.add_reply(time.monotonic() - speech.after_user_turn_at)
                reply_measured = True

        tools = self.mode.tools if self.mode else []
        by_name = {t.name: t for t in tools}
        for _ in range(MAX_TOOL_ROUNDS):
            messages: list[dict[str, Any]] = [{"role": "system", "content": self.instructions}, *self.chat]
            if speech.instructions:
                messages.append({"role": "system", "content": speech.instructions})
            calls, text = await self._stream_reply(messages, [t.schema() for t in tools], speech, first_audio)
            # Played in full (an interruption would have cancelled us): the whole reply is in the chat.
            await self.transport.wait_idle()
            if not calls:
                if text.strip():
                    self.chat.append({"role": "assistant", "content": text.strip()})
                    speech.in_chat = True
                return
            speech.in_chat = True  # the text goes in with the tool calls
            self.chat.append(
                {
                    "role": "assistant",
                    "content": text or None,
                    "tool_calls": [
                        {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                        for c in calls
                    ],
                }
            )
            wants_reply = False
            for call in calls:
                result = await self._run_tool(by_name.get(call.name), call)
                self.chat.append({"role": "tool", "tool_call_id": call.id, "content": result or "Done."})
                wants_reply = wants_reply or result is not None
            if not wants_reply:
                return
            speech.instructions = None  # the tool result now tells the LLM what to do

    async def _stream_reply(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        speech: Speech,
        first_audio: Callable[[], None],
    ) -> tuple[list[ToolCall], str]:
        """Stream one LLM response, speaking each sentence as it completes. Returns (tool calls, full text)."""
        sentences: asyncio.Queue[str | None] = asyncio.Queue()

        async def voice() -> None:
            while (sentence := await sentences.get()) is not None:
                await self._play_sentence(sentence, speech, first_audio)

        speaker = asyncio.create_task(voice())
        text, buffer, calls = "", "", []
        started = time.monotonic()
        first_token = True
        try:
            async for delta in self.llm.stream(messages, tools):
                if delta.tool_calls:
                    calls = delta.tool_calls
                if not delta.text:
                    continue
                if first_token:
                    self.latency.add_llm_ttft(time.monotonic() - started)
                    first_token = False
                text += delta.text
                buffer += delta.text
                parts = SENTENCE_END.split(buffer)
                for part in parts[:-1]:
                    if part.strip():
                        sentences.put_nowait(part.strip())
                buffer = parts[-1]
            if buffer.strip():
                sentences.put_nowait(buffer.strip())
            sentences.put_nowait(None)
            await speaker
        finally:
            if not speaker.done():
                speaker.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await speaker
        return calls, text

    async def _run_tool(self, tool: Tool | None, call: ToolCall) -> str | None:
        if tool is None:
            return f"There is no tool called {call.name}."
        try:
            return await tool.handler(call.args())
        except Exception:
            logger.exception("tool %s failed", call.name)
            return "The tool is not available right now."
