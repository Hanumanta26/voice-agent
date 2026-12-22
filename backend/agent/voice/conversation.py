"""One voice conversation: caller audio in, agent audio out, through speech-to-text -> LLM -> text-to-speech.

Listening
    The caller's audio is cleaned first (noise suppression, voice/denoise.py) when it is on, so background noise
    neither pauses the agent nor becomes stray words.

Turn-taking
    Silero VAD notices the caller start and pause. With Smart Turn on (voice/smart_turn.py), each pause is judged by
    the model: finished, so we end the turn as soon as speech-to-text has the words; or only a pause, so we wait for
    them to go on (at most `turn_max_wait_s` of silence). Without it, the turn ends when Deepgram reports the end of
    an utterance, or when our VAD hears silence and Deepgram finalizes.

Barge-in
    If the caller talks over the agent for a moment (VAD) or says a couple of words (STT), the agent stops: audio not
    yet played is dropped, the reply is cancelled, and only what was actually heard is kept in the chat history.

Replies
    The LLM streams text; each sentence goes to the voice as soon as it is complete, so the agent starts talking
    after the first sentence instead of the whole reply. Tool calls run between LLM rounds. A reply ends with its
    first question, whatever the LLM wrote after it: small models go on to invent the answer and ask the next one.

Never silent
    A slow reply gets a "one moment"; a failed one an apology and another chance, and the second in a row ends the
    call politely. A caller who goes quiet is asked twice if they are there. Words speech-to-text never confirmed
    are answered anyway. The phrases are prepared early, so they can be said when text-to-speech is down.
"""

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any, Protocol

from providers.chat import ChatLLM, ToolCall
from providers.deepgram import DeepgramStt, Transcript
from providers.resilient import FallbackLLM, ResilientTts
from runtime.latency import LatencyTracker
from runtime.transport import Transport
from voice import phrases
from voice.denoise import Denoiser
from voice.smart_turn import TurnDetector
from voice.vad import Vad

logger = logging.getLogger("vap.conversation")

Report = Callable[[str, dict[str, Any]], None]
ToolHandler = Callable[[dict[str, Any]], Awaitable[str | None]]

# A sentence ends at . ! ? or the Hindi danda, followed by a space. Short first pieces are held back a little so the
# voice gets a natural phrase, not a single word.
# LLMs sometimes leave the space out after a question ("...do you have?Perfect, ..."): split there too.
SENTENCE_END = re.compile(r"(?<=[.!?।])\s+|(?<=[?।])(?=[^\W\d_])")
MIN_FIRST_CHUNK = 12
MAX_TOOL_ROUNDS = 4
INTERRUPT_AFTER_S = 0.3  # the caller must keep talking this long before the agent pauses
INTERRUPT_WORDS = 2  # the agent stops for good once the caller has said this many words
FALSE_INTERRUPTION_S = 1.5  # a pause with no words after this long was a noise: the agent carries on
# Longest the agent stays paused for a sound that brings no words. A noisy phone line can keep the voice detector
# on for good: without this limit the agent would stay silent for the rest of the call.
MAX_HOLD_S = 4.0
SHORT_ANSWER_WAIT_S = 0.35  # after "yes" or "ठीक है" the caller gets this long to go on, not turn_max_wait_s
ONE_MOMENT_S = 2.5  # no reply yet after this long: say "one moment"
STUCK_TURN_S = 3.0  # words heard but the end of the turn never confirmed: answer them anyway
IDLE_STEPS_S = (6.0, 8.0, 8.0)  # nobody speaks: ask if they are there, ask again, say goodbye
NOISE_ONLY_S = 10.0  # sound without any words for this long is noise, not a caller talking
MAX_FAILED_REPLIES = 2
TEXT_TICK_S = 0.15  # how often the live transcript of the agent's speech is updated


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


def asks(sentence: str) -> bool:
    """The sentence is a question: the caller speaks next."""
    return sentence.rstrip(" \"'”’)*").endswith("?")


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
    # (audio position where the sentence starts, where it ends, sentence): a sentence counts as said once played to
    # its end. The end is set when its audio is fully queued.
    marks: list[list[Any]] = field(default_factory=list)
    in_chat: bool = False
    is_notice: bool = False  # one of our own phrases about a problem
    seq: int = 0
    done: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None

    def heard(self, played_total: int) -> str:
        return " ".join(s for _, end, s in self.marks if end is not None and end <= played_total).strip()

    def hearing(self, played_total: int) -> str:
        """What the caller has heard so far, word by word: whole sentences, plus the share of the current one."""
        words: list[str] = []
        for start, end, sentence in self.marks:
            if end is not None and end <= played_total:
                words += sentence.split()
            elif start <= played_total and end is not None and end > start:
                parts = sentence.split()
                words += parts[: int(len(parts) * (played_total - start) / (end - start))]
                break
            else:
                break
        return " ".join(words)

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
        llm: ChatLLM | FallbackLLM,
        tts: ResilientTts,
        make_stt: Callable[["Conversation"], DeepgramStt],
        report: Report,
        latency: LatencyTracker,
        denoiser: Denoiser | None = None,
        denoise_stt: bool = True,
        turn: TurnDetector | None = None,
        turn_max_wait_s: float = 2.0,
        language: str = "en-IN",
        watch_silence: bool = True,
    ) -> None:
        self.transport = transport
        self.vad = vad
        self.denoiser = denoiser
        self.denoise_stt = denoise_stt
        self.turn = turn
        self.turn_max_wait_s = turn_max_wait_s
        self.llm = llm
        self.tts = tts
        self.report = report
        self.latency = latency
        self.language = language
        self.watch_silence = watch_silence
        self._last_said = ""
        self.caller_language: str | None = None  # Hinglish agents answer in the caller's language
        self._failed_replies = 0
        self._last_words = 0.0  # when speech-to-text last heard a word
        self._quiet_until = 0.0  # no "are you there?" before this (a transfer is ringing)
        self._closing_call = False  # a goodbye is queued: nothing else is said
        self._helpers: set[asyncio.Task[Any]] = set()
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
        self._vad_heard_turn = False  # our VAD heard the caller during the current turn
        self._speech_since_final = False  # our VAD heard the caller after the last final words came in
        self._turn_wait: asyncio.Task[None] | None = None  # judging a pause with the turn model
        # Others who listen in (answering-machine detection): the caller's original audio, and their words as they
        # come in (text, final).
        self.audio_taps: list[Callable[[bytes], None]] = []
        self.text_taps: list[Callable[[str, bool], None]] = []
        self.hold_replies = False  # set when a machine answered: keep the transcript, never reply
        self._tasks: list[asyncio.Task[Any]] = []
        self._interrupt_check: asyncio.Task[None] | None = None
        self._resume_check: asyncio.Task[None] | None = None
        self._speech_seq = 0
        self._turn_seq = 1
        self.state = ""
        self.entered = asyncio.Event()  # set once the mode has queued its opening
        self._set_state("listening")

    # --- public, used by modes and the session -------------------------------------------------------------------

    def say(self, text: str, *, allow_interruptions: bool = True) -> Speech:
        return self._enqueue(Speech(text=text, allow_interruptions=allow_interruptions))

    def generate_reply(self, instructions: str | None = None, *, allow_interruptions: bool = True) -> Speech:
        return self._enqueue(Speech(instructions=instructions, allow_interruptions=allow_interruptions))

    def hold(self, seconds: float) -> None:
        """The caller was asked to wait (a transfer is ringing): their silence means nothing."""
        self._quiet_until = time.monotonic() + seconds

    def end_with(self, text: str, reason: str) -> None:
        """Say a last sentence, then hang up."""
        if self._closing_call or self.transport.closed:
            return
        self._closing_call = True
        speech = self._notice(text, allow_interruptions=False)

        async def later() -> None:
            await speech.wait_for_playout()
            await self.hangup(reason)

        self._helper(later())

    async def on_stt_down(self) -> None:
        """Speech-to-text cannot be brought back: we cannot hear the caller any more."""
        self.end_with(self.phrases.trouble_goodbye, "technical_error")

    @property
    def phrases(self) -> phrases.Phrases:
        return phrases.pick(self.language, self._last_said)

    def _notice(self, text: str, *, allow_interruptions: bool = True) -> Speech:
        return self._enqueue(Speech(text=text, allow_interruptions=allow_interruptions, is_notice=True))

    def _helper(self, coro: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coro)
        self._helpers.add(task)
        task.add_done_callback(self._helpers.discard)

    def update_instructions(self, instructions: str) -> None:
        self.instructions = instructions

    async def hangup(self, reason: str = "agent_hangup") -> None:
        await self.transport.close(reason)

    async def run(self, mode: Mode) -> None:
        """Talk until the call ends."""
        self.mode = mode
        self.instructions = mode.instructions
        await self.stt.start()
        self._tasks = [
            asyncio.create_task(self._listen()),
            asyncio.create_task(self._speak()),
            asyncio.create_task(self._live_text()),
        ]
        if self.watch_silence:
            self._tasks.append(asyncio.create_task(self._watch()))
            self._helper(self.tts.prefetch(phrases.to_prepare(self.language)))
        for task in self._tasks:
            task.add_done_callback(self._task_died)
        await mode.on_enter(self)
        self.entered.set()
        await self.transport.wait_closed()

    def _task_died(self, task: asyncio.Task[Any]) -> None:
        """A loop of the conversation must never stop silently: that would leave the caller in dead air."""
        if task.cancelled() or self.transport.closed:
            return
        exc = task.exception()
        if exc is not None:
            logger.error("conversation loop failed", exc_info=exc)
            asyncio.create_task(self.transport.close("runtime_error"))

    async def aclose(self) -> None:
        for task in [
            *self._tasks,
            *self._helpers,
            *(t for t in (self._interrupt_check, self._resume_check, self._turn_wait) if t),
        ]:
            task.cancel()
        if self.current is not None and self.current.task is not None:
            self.current.task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.stt.aclose()
        await self.llm.aclose()
        await self.tts.aclose()

    # --- caller audio ------------------------------------------------------------------------------------------------

    async def _listen(self) -> None:
        async for raw in self.transport.frames():
            for audio_tap in self.audio_taps:
                audio_tap(raw)
            frame = self.denoiser.process(raw) if self.denoiser is not None else raw
            if self.denoiser is not None and not self.denoise_stt:
                await self.stt.send(raw)
            if not frame:
                continue  # the denoiser hands out audio in 16 ms steps
            events = self.vad.push(frame)
            if self.turn is not None:
                self.turn.push(frame)
            if self.denoiser is None or self.denoise_stt:
                await self.stt.send(frame)
            for event in events:
                if event.kind == "start":
                    self._finalizing = False
                    self._vad_heard_turn = True
                    self._speech_since_final = True
                    self._stop_judging()
                    if self.turn is not None:
                        self.turn.speech_started(event.at_sample)
                    self._on_speech_start()
                else:
                    # When the caller actually went quiet (the VAD needs a stretch of silence to be sure).
                    silent_for = (self.vad.samples - event.at_sample) / self.vad.sample_rate
                    self._last_speech_end = time.monotonic() - silent_for
                    if self.turn is None:
                        await self._on_speech_end()
                    else:
                        self._turn_wait = asyncio.create_task(self._judge_pause())

    def _stop_judging(self) -> None:
        if self._turn_wait is not None:
            self._turn_wait.cancel()
            self._turn_wait = None

    async def _judge_pause(self) -> None:
        """The caller paused: ask the turn model whether they have finished. If not, give them time to go on; their
        next sound cancels this task."""
        assert self.turn is not None
        started = time.monotonic()
        probability = await self.turn.probability()
        self.latency.add_turn_model(time.monotonic() - started)
        if self.vad.speaking:
            return  # they went on while the model was thinking
        if probability < self.turn.threshold:
            self.latency.turns_held += 1
            logger.debug("turn model: only a pause (p=%.2f), waiting", probability)
            give_up = started + self.turn_max_wait_s
            while (now := time.monotonic()) < give_up:
                # One word sounds unfinished to the model, but "yes" is an answer: do not leave the caller waiting.
                heard = " ".join([*self._pending, self._interim])
                if now - started >= SHORT_ANSWER_WAIT_S and phrases.is_short_answer(heard):
                    break
                await asyncio.sleep(0.05)
            if self.vad.speaking:
                return
        self._turn_wait = None  # decided: from here on a new sound must not cancel ending the turn
        await self._on_speech_end()

    def _on_speech_start(self) -> None:
        if self._interrupt_check is not None:
            self._interrupt_check.cancel()

        async def check() -> None:
            await asyncio.sleep(INTERRUPT_AFTER_S)
            if self.vad.speaking:
                self._hold_for_caller()

        self._interrupt_check = asyncio.create_task(check())

    def _hold_for_caller(self) -> None:
        """The caller made a sound over the agent. Pause (keep the rest of the sentence): if they say words, the
        agent stops for good; if not (a cough, a door, background talk), it carries on where it paused."""
        speech = self.current
        if speech is None or not speech.allow_interruptions or self.transport.paused:
            return
        self.transport.pause()
        self._set_state("listening")
        words_before = self._words_heard()
        if self._resume_check is not None:
            self._resume_check.cancel()

        async def resume_if_noise() -> None:
            await asyncio.sleep(FALSE_INTERRUPTION_S)
            give_up = time.monotonic() + max(0.0, MAX_HOLD_S - FALSE_INTERRUPTION_S)
            # Wait for the sound to stop before deciding, unless it never brings words (steady line noise).
            while self.vad.speaking and time.monotonic() < give_up:  # noqa: ASYNC110 - polls two conditions
                await asyncio.sleep(0.1)
            if self.transport.paused and self.current is speech and self._words_heard() == words_before:
                logger.info("false interruption: carrying on")
                self.latency.false_interruptions += 1
                self.transport.resume()
                self._set_state("speaking")

        self._resume_check = asyncio.create_task(resume_if_noise())

    def _words_heard(self) -> int:
        return len(" ".join([*self._pending, self._interim]).split())

    def _send_user_text(self, final: bool) -> None:
        text = " ".join([*self._pending, *([self._interim] if self._interim else [])]).strip()
        if text:
            self.transport.send_event(
                {"type": "transcript", "role": "user", "id": f"u{self._turn_seq}", "text": text, "final": final}
            )

    async def _on_speech_end(self) -> None:
        if self._pending and not self._interim and not self._speech_since_final:
            await self._end_of_turn()  # every word is already final
        else:
            self._finalizing = True
            await self.stt.finalize()

    async def on_transcript(self, t: Transcript) -> None:
        for text_tap in self.text_taps:
            if t.text:
                text_tap(t.text, t.is_final)
        if t.text:
            self._last_words = time.monotonic()
        if t.text and not t.is_final:
            self._interim = t.text
            self._send_user_text(final=False)
            if len(t.text.split()) >= INTERRUPT_WORDS:
                self.interrupt()
            return
        if t.text:
            self._pending.append(t.text)
            self._interim = ""
            if not self.vad.speaking:
                self._speech_since_final = False
            self._send_user_text(final=False)
            if len(" ".join(self._pending).split()) >= INTERRUPT_WORDS:
                self.interrupt()
        # With the turn model, Deepgram's own end of utterance does not end the turn: the model decides (via
        # _finalizing). Without it, either signal does.
        speech_final = t.speech_final and self.turn is None
        if self._pending and (speech_final or (self._finalizing and not self.vad.speaking)):
            await self._end_of_turn()

    async def on_utterance_end(self) -> None:
        """Deepgram heard no words for a while. With the turn model this only ends the turn when our VAD cannot
        judge it: it never heard this caller (very quiet speech), or it is stuck hearing noise as speech."""
        if not self._pending:
            return
        if self.turn is None or self._finalizing or not self._vad_heard_turn or self.vad.speaking:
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
        self._vad_heard_turn = False
        self._speech_since_final = False
        self._stop_judging()
        if self.turn is not None:
            self.turn.turn_ended()
        now = time.monotonic()
        ended_at = self._last_speech_end if self._last_speech_end and not self.vad.speaking else now
        self.latency.add_eou(now - ended_at)
        self.interrupt()  # a reply still being prepared for the previous turn is out of date
        self.chat.append({"role": "user", "content": text})
        if self.language == "multi":
            self.caller_language = phrases.caller_language(text, self.caller_language)
        self.report("transcript", {"role": "user", "text": text})
        self.transport.send_event(
            {"type": "transcript", "role": "user", "id": f"u{self._turn_seq}", "text": text, "final": True}
        )
        self._turn_seq += 1
        if self.hold_replies or self._closing_call:
            return
        assert self.mode is not None
        if await self.mode.on_user_turn(self, text):
            return
        speech = self.generate_reply()
        speech.after_user_turn_at = ended_at

    async def _watch(self) -> None:
        """Nobody may be left in silence: neither a caller whose words got stuck, nor one who thinks we are gone."""
        await self.entered.wait()
        quiet_since = time.monotonic()
        sound_since: float | None = None
        asked = 0
        while not self.transport.closed:
            await asyncio.sleep(0.1)
            now = time.monotonic()
            busy = self.current is not None or not self._queue.empty() or self.transport.queued_ms > 0
            if (self._pending or self._interim) and now - self._last_words > STUCK_TURN_S and not busy:
                logger.warning("the end of the caller's turn was never confirmed: answering what was heard")
                if self._interim:
                    self._pending.append(self._interim)
                    self._interim = ""
                await self._end_of_turn()
                continue
            sound_since = (sound_since or now) if self.vad.speaking else None
            talking = sound_since is not None and now - sound_since < NOISE_ONLY_S
            if self._last_words > quiet_since:
                asked = 0
            if busy or talking or now < self._quiet_until or self.hold_replies or self._closing_call:
                quiet_since = now
                continue
            quiet_since = max(quiet_since, self._last_words)
            if now - quiet_since < IDLE_STEPS_S[asked]:
                continue
            quiet_since = now
            asked += 1
            if asked == len(IDLE_STEPS_S):
                spoke = any(m["role"] == "user" for m in self.chat)
                self.end_with(self.phrases.silence_goodbye, "caller_silent" if spoke else "no_response")
            else:
                self._notice(self.phrases.still_there if asked == 1 else self.phrases.hear_me)

    # --- agent audio -------------------------------------------------------------------------------------------------

    def _enqueue(self, speech: Speech) -> Speech:
        self._speech_seq += 1
        speech.seq = self._speech_seq
        self._queue.put_nowait(speech)
        return speech

    async def _live_text(self) -> None:
        """The agent's words as the caller hears them, for the live transcript (browser calls)."""
        last = ""
        while True:
            await asyncio.sleep(TEXT_TICK_S)
            speech = self.current
            if speech is None or self.transport.is_phone:
                last = ""
                continue
            text = speech.hearing(self.transport.played_total)
            if text and text != last:
                last = text
                self.transport.send_event(
                    {"type": "transcript", "role": "agent", "id": f"a{speech.seq}", "text": text, "final": False}
                )

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.transport.send_event({"type": "state", "state": state})

    async def _speak(self) -> None:
        while True:
            speech = await self._queue.get()
            if speech.done.is_set():
                continue  # dropped by an interruption while it waited
            if self._closing_call and not speech.is_notice:
                speech.done.set()
                continue
            self.current = speech
            failed = False
            speech.task = asyncio.create_task(self._run(speech))
            try:
                await speech.task
            except asyncio.CancelledError:
                # The reply was cut short by the caller: carry on. But if this loop itself is being stopped (end of
                # the call), stop, even when that happens right after an interruption.
                me = asyncio.current_task()
                if not speech.interrupted or (me is not None and me.cancelling()):
                    raise
            except Exception:
                # Every retry and backup failed (timeout, rate limit).
                logger.exception("speaking failed")
                failed = True
            else:
                if speech.generate:
                    self._failed_replies = 0
            finally:
                self._record(speech)
                speech.done.set()
                self.current = None
                if not self.transport.closed:
                    self._set_state("listening")
            if failed and self.watch_silence and not self.transport.closed:
                await self._recover(speech)

    async def _recover(self, failed: Speech) -> None:
        """A reply or a line could not be said: tell the caller instead of leaving them in silence."""
        self._failed_replies += 1
        if failed.is_notice:  # not even our own words can be spoken
            await self.hangup("technical_error")
        elif self._failed_replies >= MAX_FAILED_REPLIES:
            self.end_with(self.phrases.trouble_goodbye, "technical_error")
        else:
            self._notice(self.phrases.trouble)

    def _record(self, speech: Speech) -> None:
        text = speech.heard(self.transport.played_total)
        if not text:
            return
        self._last_said = text
        if not speech.in_chat:
            self.chat.append({"role": "assistant", "content": text})
        payload: dict[str, Any] = {"role": "agent", "text": text}
        if speech.interrupted:
            payload["interrupted"] = True
        self.report("transcript", payload)
        self.transport.send_event(
            {"type": "transcript", "role": "agent", "id": f"a{speech.seq}", "text": text, "final": True}
        )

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
        mark: list[Any] = [self.transport.queued_total, None, sentence]
        speech.marks.append(mark)
        first = True
        async for chunk in self.tts.synthesize(sentence):
            if first:
                self.latency.add_tts_ttfb(time.monotonic() - started)
                first_audio()
                if not self.transport.paused:
                    self._set_state("speaking")
                mark[0] = self.transport.queued_total
                first = False
            self.transport.play(chunk)
        mark[1] = self.transport.queued_total

    async def _reply(self, speech: Speech) -> None:
        self._set_state("thinking")
        reply_measured = False

        async def one_moment() -> None:
            await asyncio.sleep(ONE_MOMENT_S)
            text = self.phrases.one_moment
            audio = self.tts.cached(text) if self.watch_silence else None
            if audio:
                start = self.transport.queued_total
                self.transport.play(audio)
                # Before a sentence whose audio is still on its way.
                at = next((i for i, m in enumerate(speech.marks) if m[1] is None), len(speech.marks))
                speech.marks.insert(at, [start, self.transport.queued_total, text])

        waiting = asyncio.create_task(one_moment())

        def first_audio() -> None:
            nonlocal reply_measured
            waiting.cancel()
            if speech.after_user_turn_at is not None and not reply_measured:
                self.latency.add_reply(time.monotonic() - speech.after_user_turn_at)
                reply_measured = True

        try:
            await self._reply_rounds(speech, first_audio)
        finally:
            waiting.cancel()

    async def _reply_rounds(self, speech: Speech, first_audio: Callable[[], None]) -> None:
        tools = self.mode.tools if self.mode else []
        by_name = {t.name: t for t in tools}
        for _ in range(MAX_TOOL_ROUNDS):
            messages: list[dict[str, Any]] = [{"role": "system", "content": self.instructions}, *self.chat]
            if self.caller_language is not None:
                messages.append({"role": "system", "content": phrases.SPEAK[self.caller_language]})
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
            said: list[str] = []
            asked = False
            async with contextlib.aclosing(self.llm.stream(messages, tools)) as stream:
                async for delta in stream:
                    if delta.tool_calls:
                        calls = delta.tool_calls
                    if not delta.text:
                        continue
                    if first_token:
                        self.latency.add_llm_ttft(time.monotonic() - started)
                        first_token = False
                    buffer += delta.text
                    *complete, buffer = SENTENCE_END.split(buffer)
                    for part in complete:
                        if part.strip() and not asked:
                            said.append(part.strip())
                            sentences.put_nowait(part.strip())
                            asked = asks(part)
                    if asked:
                        # The caller answers now. The rest (and any tool call built on an answer not yet given) is
                        # dropped, and it must not reach the chat either.
                        buffer = ""
                        break
            if buffer.strip():
                said.append(buffer.strip())
                sentences.put_nowait(buffer.strip())
            text = " ".join(said)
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
