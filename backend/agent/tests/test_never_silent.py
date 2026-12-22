"""Whatever fails, the caller hears something: each provider is broken on purpose, and so is the caller's side."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from websockets.asyncio.server import ServerConnection, serve

import providers.deepgram as deepgram
import providers.resilient as resilient
import voice.conversation as conversation
from modes.prompt_mode import PromptAgent
from providers.chat import Delta
from providers.deepgram import DeepgramStt, Transcript
from providers.resilient import FallbackLLM, ResilientTts
from runtime.latency import LatencyTracker
from tests.test_conversation import FakeLLM, FakeStt, FakeTransport, FakeTts, cfg, settle, transcripts, user_says
from voice.conversation import Conversation
from voice.phrases import ENGLISH, HINDI, SPEAK, caller_language, pick
from voice.vad import Vad, load_session


class Model:
    """An LLM that answers, fails, hangs, or breaks off."""

    def __init__(self, name: str, how: str = "ok") -> None:
        self.model, self.how, self.asked = name, how, 0

    async def stream(self, messages: Any, tools: Any) -> AsyncIterator[Delta]:
        self.asked += 1
        if self.how == "timeout":
            raise httpx.ConnectTimeout("")
        if self.how == "limit":
            raise RuntimeError("LLM request failed (429)")
        if self.how == "hang":
            await asyncio.sleep(60)
        if self.how == "empty":
            return
        yield Delta(text=f"{self.model} here. ")
        if self.how == "breaks":
            raise httpx.ReadError("")

    async def aclose(self) -> None: ...


async def _ask(llm: FallbackLLM) -> str:
    return "".join([d.text async for d in llm.stream([], [])]).strip()


@pytest.mark.parametrize("how", ["timeout", "limit", "hang", "empty"])
async def test_a_backup_model_answers(how: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resilient, "FIRST_TOKEN_S", 0.05)
    first, backup, problems = Model("first", how), Model("backup"), []
    llm = FallbackLLM([first, backup], lambda part, message: problems.append((part, message)))  # type: ignore[list-item]
    assert await _ask(llm) == "backup here."
    assert await _ask(llm) == "backup here." and first.asked == 1  # not asked again right away
    assert len(problems) == 1 and problems[0][0] == "llm" and "first failed" in problems[0][1]


async def test_a_reply_that_breaks_off_is_kept_and_not_repeated() -> None:
    backup = Model("backup")
    assert await _ask(FallbackLLM([Model("first", "breaks"), backup])) == "first here."  # type: ignore[list-item]
    assert backup.asked == 0


async def test_when_no_model_answers_it_says_so() -> None:
    only = Model("only", "timeout")
    with pytest.raises(RuntimeError, match="no LLM answered"):
        await _ask(FallbackLLM([only]))  # type: ignore[list-item]
    assert only.asked == 2


class Voice:
    sample_rate = 8000

    def __init__(self, fail: int = 0) -> None:
        self.fail, self.asked, self.settings = fail, 0, {"voice": id(self)}

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        self.asked += 1
        if self.asked <= self.fail:
            raise RuntimeError("TTS request failed (429)")
        yield b"\x01\x00" * 160

    async def aclose(self) -> None: ...


async def test_the_voice_is_retried_and_prepared_phrases_survive_an_outage() -> None:
    voice = Voice(fail=1)
    tts = ResilientTts(voice)  # type: ignore[arg-type]
    assert b"".join([c async for c in tts.synthesize("Hi.")])
    await tts.prefetch([ENGLISH.trouble])
    voice.fail = 1000
    assert b"".join([c async for c in tts.synthesize(ENGLISH.trouble)])
    with pytest.raises(RuntimeError):
        _ = [c async for c in tts.synthesize("Anything else.")]


# --- the conversation -----------------------------------------------------------------------------------------------


class Broken(FakeLLM):
    def __init__(self, failures: int, delay: float = 0) -> None:
        super().__init__()
        self.failures, self.delay = failures, delay

    async def stream(self, messages: Any, tools: Any) -> AsyncIterator[Delta]:
        await asyncio.sleep(self.delay)
        if self.failures:
            self.failures -= 1
            raise RuntimeError("no LLM answered")
        yield Delta(text="All good.")


class CachedTts(FakeTts):
    def cached(self, text: str) -> bytes | None:
        return b"\x01\x00" * 800


async def _start(llm: Any, tts: Any = None, **over: Any) -> tuple[Conversation, FakeTransport, list, asyncio.Task]:
    transport = FakeTransport()
    transport.start()
    reports: list[tuple[str, dict[str, Any]]] = []
    conv = Conversation(
        transport=transport,
        vad=Vad(load_session(), 8000),
        llm=llm,
        tts=tts or FakeTts(),  # type: ignore[arg-type]
        make_stt=lambda _: FakeStt(),  # type: ignore[arg-type,return-value]
        report=lambda kind, payload: reports.append((kind, payload)),
        latency=LatencyTracker(),
    )
    task = asyncio.create_task(conv.run(PromptAgent(cfg(**({"first_message": ""} | over)))))
    await conv.entered.wait()
    return conv, transport, reports, task


async def _stop(conv: Conversation, task: asyncio.Task) -> None:
    await conv.hangup()
    await task
    await conv.aclose()


async def test_a_failed_reply_is_apologised_for_and_the_call_goes_on() -> None:
    conv, transport, reports, task = await _start(Broken(1))
    await user_says(conv, "Hello.")
    await settle(conv)
    assert transcripts(reports)[-1] == ("agent", ENGLISH.trouble)
    await user_says(conv, "Hello again.")
    await settle(conv)
    assert transcripts(reports)[-1] == ("agent", "All good.") and not transport.closed
    await _stop(conv, task)


async def test_two_failures_in_a_row_end_the_call_politely() -> None:
    conv, transport, reports, task = await _start(Broken(9))
    await user_says(conv, "Hello.")
    await settle(conv)
    await user_says(conv, "Hello again.")
    await asyncio.wait_for(task, 15)
    assert transcripts(reports)[-1] == ("agent", ENGLISH.trouble_goodbye)
    assert transport.close_reason == "technical_error"
    await conv.aclose()


async def test_a_slow_reply_gets_one_moment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation, "ONE_MOMENT_S", 0.1)
    conv, _, reports, task = await _start(Broken(0, delay=0.5), CachedTts())
    await user_says(conv, "Hello.")
    await settle(conv)
    assert transcripts(reports)[-1] == ("agent", f"{ENGLISH.one_moment} All good.")
    assert conv.chat[-1] == {"role": "assistant", "content": "All good."}  # the LLM need not know
    await _stop(conv, task)


async def test_a_quiet_caller_is_asked_twice_then_the_call_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation, "IDLE_STEPS_S", (0.3, 0.3, 0.3))
    conv, transport, reports, task = await _start(FakeLLM())
    await asyncio.wait_for(task, 20)
    said = [text for _, text in transcripts(reports)]
    assert said == [ENGLISH.still_there, ENGLISH.hear_me, ENGLISH.silence_goodbye]
    assert transport.close_reason == "no_response"
    await conv.aclose()


async def test_nobody_is_asked_while_a_transfer_rings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation, "IDLE_STEPS_S", (0.2, 0.2, 0.2))
    conv, _, reports, task = await _start(FakeLLM())
    conv.hold(30)
    await asyncio.sleep(0.8)
    assert transcripts(reports) == []
    await _stop(conv, task)


async def test_words_that_were_never_confirmed_are_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation, "STUCK_TURN_S", 0.3)
    conv, _, reports, task = await _start(FakeLLM())
    await conv.on_transcript(Transcript("I want to know", is_final=False, speech_final=False))
    await asyncio.sleep(0.6)
    await settle(conv)
    assert transcripts(reports) == [("user", "I want to know"), ("agent", "Okay.")]
    await _stop(conv, task)


def test_hinglish_agents_use_the_language_they_last_spoke() -> None:
    assert pick("multi", "जी, बताइए।") is HINDI and pick("multi", "Sure.") is ENGLISH
    assert pick("hi", "") is HINDI and pick("en-IN", "नमस्ते") is ENGLISH


@pytest.mark.parametrize(
    ("said", "before", "now"),
    [
        ("भाई, हिंदी में बात करो.", None, "hi"),
        ("Can you explain this in Hindi?", "en", "hi"),
        ("मुझे दो साल का experience है.", "hi", "hi"),
        ("Yes.", "hi", "hi"),  # one word does not switch back
        ("I have two years of experience.", "hi", "en"),
        ("English में बोलिए", "hi", "en"),
        ("I am comfortable with both English and Hindi for calls and emails.", "en", "en"),
        ("Ok.", None, None),
    ],
)
def test_the_callers_language_is_followed(said: str, before: str | None, now: str | None) -> None:
    assert caller_language(said, before) == now


async def test_the_llm_is_reminded_of_the_language_each_turn() -> None:
    llm = FakeLLM()
    conv, _, _, task = await _start(llm)
    conv.language = "multi"
    for said in ("हिंदी में बात करो", "Yes."):
        await user_says(conv, said)
        await settle(conv)
    assert [r[-1]["content"] for r in llm.requests] == [SPEAK["hi"]] * 2
    await _stop(conv, task)


class Unsure:
    """A turn model that always takes a pause for unfinished."""

    threshold = 0.5

    async def probability(self) -> float:
        return 0.1

    def turn_ended(self) -> None: ...


@pytest.mark.parametrize(
    ("heard", "waits"), [("Yes.", False), ("हां जी.", False), ("ठीक है", False), ("Yes, I have", True), ("मुझे दो", True)]
)
async def test_a_short_answer_is_not_kept_waiting(heard: str, waits: bool) -> None:
    conv, _, _, task = await _start(FakeLLM())
    conv.turn, conv.turn_max_wait_s = Unsure(), 1.2  # type: ignore[assignment]
    conv._interim = heard
    conv._last_words = asyncio.get_running_loop().time() + 60  # keep the stuck-turn check out of it
    started = asyncio.get_running_loop().time()
    await conv._judge_pause()
    took = asyncio.get_running_loop().time() - started
    assert took > 1.1 if waits else 0.3 < took < 0.8
    conv._interim = ""
    await _stop(conv, task)


# --- speech-to-text -------------------------------------------------------------------------------------------------


async def test_speech_to_text_reconnects_and_loses_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    got: list[bytes] = []
    connections = 0

    async def server(ws: ServerConnection) -> None:
        nonlocal connections
        connections += 1
        async for raw in ws:
            if isinstance(raw, bytes):
                got.append(raw)
                if raw == b"2" * 4:  # drop the line in the middle of the call
                    await ws.close()
                    return
            elif json.loads(raw)["type"] == "Finalize":
                text = f"heard {len(got)}"
                alternatives = {"alternatives": [{"transcript": text}]}
                await ws.send(json.dumps({"type": "Results", "is_final": True, "channel": alternatives}))

    heard: list[str] = []
    problems: list[str] = []

    async def on_transcript(t: Transcript) -> None:
        heard.append(t.text)

    async def nothing() -> None: ...

    async with serve(server, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        stt = DeepgramStt(
            api_key="k",
            model="nova-3",
            language="hi",
            sample_rate=8000,
            on_transcript=on_transcript,
            on_utterance_end=nothing,
            on_problem=lambda part, message: problems.append(part),
            url=f"ws://127.0.0.1:{port}",
        )
        await stt.start()
        await stt.send(b"1" * 4)  # before it is even connected
        await asyncio.sleep(0.3)
        await stt.send(b"2" * 4)
        await asyncio.sleep(0.1)
        await stt.send(b"3" * 4)  # while it is down
        await stt.finalize()
        for _ in range(50):
            await asyncio.sleep(0.05)
            if heard:
                break
        await stt.aclose()
    assert connections == 2 and got == [b"1" * 4, b"2" * 4, b"3" * 4]
    assert heard == ["heard 3"] and problems == ["stt"]


async def test_speech_to_text_that_stays_down_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deepgram, "GIVE_UP_S", 0.3)
    down = asyncio.Event()

    async def on_down() -> None:
        down.set()

    async def nothing(*_: Any) -> None: ...

    stt = DeepgramStt(
        api_key="k",
        model="nova-3",
        language="hi",
        sample_rate=8000,
        on_transcript=nothing,
        on_utterance_end=nothing,
        on_down=on_down,
        url="ws://127.0.0.1:9",
    )
    await stt.start()
    await asyncio.wait_for(down.wait(), 15)
    await stt.aclose()
