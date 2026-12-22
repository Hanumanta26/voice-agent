"""The conversation loop with fake providers: turn-taking, barge-in, tool calls, flow mode."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest

from modes.flow_mode import FlowAgent
from modes.prompt_mode import PromptAgent
from providers.chat import Delta, ToolCall
from providers.deepgram import Transcript
from runtime.config import AgentRuntimeConfig
from runtime.latency import LatencyTracker
from runtime.transport import Transport
from voice.conversation import Conversation, Tool
from voice.vad import Vad, load_session

WORD = b"\x10\x00" * 160  # 20 ms of audio at 8 kHz per spoken word


class FakeTransport(Transport):
    sample_rate = 8000

    def __init__(self) -> None:
        super().__init__()
        self.inbox: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.sent = 0
        self.events: list[dict[str, Any]] = []

    async def frames(self) -> AsyncIterator[bytes]:
        while (frame := await self.inbox.get()) is not None:
            yield frame

    async def _send_audio(self, frame: bytes) -> None:
        self.sent += len(frame)

    def send_event(self, event: dict[str, Any]) -> None:
        self.events.append(event)

    async def _close(self) -> None:
        self.inbox.put_nowait(None)


class FakeStt:
    async def start(self) -> None: ...

    async def finalize(self) -> None: ...

    async def send(self, pcm: bytes) -> None: ...

    async def aclose(self) -> None: ...


class FakeLLM:
    def __init__(self, *responses: list[Delta]) -> None:
        self.responses = list(responses)
        self.requests: list[list[dict[str, Any]]] = []

    async def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncIterator[Delta]:
        self.requests.append([dict(m) for m in messages])
        for delta in self.responses.pop(0) if self.responses else [Delta(text="Okay.")]:
            await asyncio.sleep(0)
            yield delta

    async def aclose(self) -> None: ...


class FakeTts:
    sample_rate = 8000

    def __init__(self) -> None:
        self.texts: list[str] = []

    def cached(self, text: str) -> bytes | None:
        return None

    async def prefetch(self, texts: list[str]) -> None: ...

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        self.texts.append(text)
        for _ in text.split():
            yield WORD

    async def aclose(self) -> None: ...


def cfg(**over: Any) -> AgentRuntimeConfig:
    base = {
        "call_id": uuid.uuid4(),
        "org_id": uuid.uuid4(),
        "agent_id": uuid.uuid4(),
        "agent_version_id": uuid.uuid4(),
        "direction": "WEB",
        "mode": "PROMPT",
        "prompt": "You help.",
        "first_message": "Hello there.",
        "language": "en-IN",
        "stt": {},
        "llm": {},
        "tts": {},
    }
    return AgentRuntimeConfig.model_validate(base | over)


@pytest.fixture(scope="module")
def vad_session() -> Any:
    return load_session()


async def start(llm: FakeLLM, mode: Any, vad_session: Any) -> tuple[Conversation, FakeTransport, list, asyncio.Task]:
    transport = FakeTransport()
    transport.start()
    reports: list[tuple[str, dict[str, Any]]] = []
    conv = Conversation(
        transport=transport,
        vad=Vad(vad_session, 8000),
        llm=llm,  # type: ignore[arg-type]
        tts=FakeTts(),  # type: ignore[arg-type]
        make_stt=lambda _: FakeStt(),  # type: ignore[arg-type,return-value]
        report=lambda kind, payload: reports.append((kind, payload)),
        latency=LatencyTracker(),
    )
    task = asyncio.create_task(conv.run(mode))
    await conv.entered.wait()
    return conv, transport, reports, task


async def user_says(conv: Conversation, text: str) -> None:
    await conv.on_transcript(Transcript(text, is_final=True, speech_final=True))


async def settle(conv: Conversation) -> None:
    """Until the agent has nothing left to say."""
    for _ in range(500):
        await asyncio.sleep(0.02)
        if conv.current is None and conv._queue.empty() and not conv.transport.queued_ms:
            return
    raise AssertionError("the agent never went quiet")


def transcripts(reports: list) -> list[tuple[str, str]]:
    return [(p["role"], p["text"]) for kind, p in reports if kind == "transcript"]


async def finish(conv: Conversation, task: asyncio.Task) -> None:
    await conv.hangup()
    await task
    await conv.aclose()


async def test_opening_then_a_reply_to_the_caller(vad_session: Any) -> None:
    llm = FakeLLM([Delta(text="Sure. "), Delta(text="Your loan is due on Monday.")])
    conv, transport, reports, task = await start(llm, PromptAgent(cfg()), vad_session)
    await settle(conv)
    await user_says(conv, "When is my payment due?")
    await settle(conv)
    assert transcripts(reports) == [
        ("agent", "Hello there."),
        ("user", "When is my payment due?"),
        ("agent", "Sure. Your loan is due on Monday."),
    ]
    # The system prompt goes first, then the conversation so far.
    assert llm.requests[0][0]["role"] == "system" and llm.requests[0][-1]["content"] == "When is my payment due?"
    assert conv.chat[-1] == {"role": "assistant", "content": "Sure. Your loan is due on Monday."}
    assert conv.latency.summary()["turns"] == 1
    assert transport.sent > 0
    assert {"type": "state", "state": "speaking"} in transport.events
    await finish(conv, task)


async def test_caller_talking_over_the_agent_stops_it(vad_session: Any) -> None:
    long_reply = [Delta(text=f"Sentence number {i} is a fairly long one to say. ") for i in range(8)]
    conv, transport, reports, task = await start(FakeLLM(long_reply), PromptAgent(cfg(first_message="")), vad_session)
    await user_says(conv, "Tell me everything.")
    for _ in range(100):  # until the agent is a little way into its answer
        await asyncio.sleep(0.02)
        if conv.current is not None and conv.current.heard(transport.played_total):
            break
    await conv.on_transcript(Transcript("wait wait stop", is_final=False, speech_final=False))
    await settle(conv)
    agent_lines = [p for kind, p in reports if kind == "transcript" and p["role"] == "agent"]
    assert agent_lines and agent_lines[-1].get("interrupted") is True
    heard = agent_lines[-1]["text"]
    assert heard.startswith("Sentence number 0") and "Sentence number 7" not in heard
    # The chat keeps only what the caller heard.
    assert conv.chat[-1] == {"role": "assistant", "content": heard}
    await finish(conv, task)


async def test_tool_result_is_fed_back_to_the_llm(vad_session: Any) -> None:
    looked_up: list[dict[str, Any]] = []

    async def check_order(args: dict[str, Any]) -> str:
        looked_up.append(args)
        return "Order 42 shipped yesterday."

    tool = Tool("check_order", "Look up an order", {"type": "object", "properties": {}}, check_order)
    llm = FakeLLM(
        [Delta(tool_calls=[ToolCall(id="t1", name="check_order", arguments='{"order_id": "42"}')])],
        [Delta(text="Your order shipped yesterday.")],
    )
    conv, _, reports, task = await start(llm, PromptAgent(cfg(first_message=""), tools=[tool]), vad_session)
    await user_says(conv, "Where is order 42?")
    await settle(conv)
    assert looked_up == [{"order_id": "42"}]
    second = llm.requests[1]
    assert second[-2]["tool_calls"][0]["function"]["name"] == "check_order"
    assert second[-1] == {"role": "tool", "tool_call_id": "t1", "content": "Order 42 shipped yesterday."}
    assert transcripts(reports)[-1] == ("agent", "Your order shipped yesterday.")
    await finish(conv, task)


async def test_unsaid_goodbye_is_not_interrupted(vad_session: Any) -> None:
    conv, _, reports, task = await start(FakeLLM(), PromptAgent(cfg(first_message="")), vad_session)
    conv.say("Our time is up. Thank you for calling. Goodbye!", allow_interruptions=False)
    await asyncio.sleep(0.05)
    await conv.on_transcript(Transcript("hello hello hello", is_final=False, speech_final=False))
    await settle(conv)
    assert transcripts(reports) == [("agent", "Our time is up. Thank you for calling. Goodbye!")]
    await finish(conv, task)


FLOW = {
    "flow": [
        {"id": "q1", "question": "Can you pay today?", "pre_id": None, "pre_tag": ["start"]},
        {"id": "yes", "question": "Thank you, goodbye.", "pre_id": "q1", "pre_tag": ["yes"], "hangup": True},
        {"id": "no", "question": "When can you pay?", "pre_id": "q1", "pre_tag": ["no"]},
    ]
}


async def test_ivr_flow_follows_keywords_and_hangs_up(vad_session: Any) -> None:
    hung_up = asyncio.Event()
    reports: list[tuple[str, dict[str, Any]]] = []

    async def hangup() -> None:
        hung_up.set()

    flow_cfg = cfg(mode="FLOW", flow_graph=FLOW, call_flow="ivr")
    mode = FlowAgent(flow_cfg, report=lambda k, p: reports.append((k, p)), hangup=hangup)
    llm = FakeLLM()
    conv, _, conv_reports, task = await start(llm, mode, vad_session)
    await settle(conv)
    await user_says(conv, "yes I can")
    await asyncio.wait_for(hung_up.wait(), 10)
    assert transcripts(conv_reports) == [
        ("agent", "Can you pay today?"),
        ("user", "yes I can"),
        ("agent", "Thank you, goodbye."),
    ]
    assert llm.requests == []  # ivr: the script speaks, no LLM
    assert [p.get("step") for k, p in reports if k == "step"][:2] == ["q1", "q1"]
    await finish(conv, task)


async def test_a_noise_pauses_the_agent_then_it_carries_on(vad_session: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import voice.conversation as conversation

    monkeypatch.setattr(conversation, "FALSE_INTERRUPTION_S", 0.2)
    long_reply = [Delta(text=f"Part {i} of a fairly long answer to say. ") for i in range(4)]
    conv, transport, reports, task = await start(FakeLLM(long_reply), PromptAgent(cfg(first_message="")), vad_session)
    await user_says(conv, "Tell me everything.")
    for _ in range(100):
        await asyncio.sleep(0.02)
        if transport.played_total and conv.current is not None:
            break
    conv._hold_for_caller()  # what a cough over the agent looks like: sound, but no words
    assert transport.paused
    await settle(conv)
    agent_lines = [p for kind, p in reports if kind == "transcript" and p["role"] == "agent"]
    assert not agent_lines[-1].get("interrupted")
    assert "Part 3" in agent_lines[-1]["text"]  # nothing was lost
    assert conv.latency.false_interruptions == 1
    await finish(conv, task)


async def test_a_reply_stops_at_its_first_question(vad_session: Any) -> None:
    """Seen on real calls: the LLM asks, answers for the caller, and asks the next question in one reply."""
    words = "Awesome. How many years of experience do you have?Perfect, that fits. Do you speak Hindi?Great."
    llm = FakeLLM([Delta(text=w) for w in words.split(" ") for w in (w, " ")], [Delta(text="Thanks.")])
    conv, _, reports, task = await start(llm, PromptAgent(cfg(first_message="")), vad_session)
    await user_says(conv, "Yes.")
    await settle(conv)
    asked = "Awesome. How many years of experience do you have?"
    assert transcripts(reports)[-1] == ("agent", asked)
    await user_says(conv, "Two years.")
    await settle(conv)
    assert {"role": "assistant", "content": asked} in llm.requests[1]  # nor does the LLM see what was dropped
    assert "Perfect" not in str(llm.requests[1])
    await finish(conv, task)


async def test_no_tool_runs_on_an_answer_not_yet_given(vad_session: Any) -> None:
    ran: list[dict] = []

    async def end(args: dict[str, Any]) -> str | None:
        ran.append(args)
        return None

    mode = PromptAgent(cfg(first_message=""))
    mode.tools = [Tool("end_call", "End the call", {"type": "object", "properties": {}}, end)]
    llm = FakeLLM([Delta(text="Are you still interested? "), Delta(tool_calls=[ToolCall("t1", "end_call", "{}")])])
    conv, _, reports, task = await start(llm, mode, vad_session)
    await user_says(conv, "Hello.")
    await settle(conv)
    assert transcripts(reports)[-1] == ("agent", "Are you still interested?") and ran == []
    await finish(conv, task)


async def test_endless_noise_does_not_silence_the_agent(vad_session: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A noisy line keeps the voice detector on: without words, the agent carries on after MAX_HOLD_S."""
    import voice.conversation as conversation

    monkeypatch.setattr(conversation, "FALSE_INTERRUPTION_S", 0.1)
    monkeypatch.setattr(conversation, "MAX_HOLD_S", 0.4)
    long_reply = [Delta(text=f"Part {i} of a fairly long answer to say. ") for i in range(4)]
    conv, transport, reports, task = await start(FakeLLM(long_reply), PromptAgent(cfg(first_message="")), vad_session)
    await user_says(conv, "Tell me everything.")
    for _ in range(100):
        await asyncio.sleep(0.02)
        if transport.played_total and conv.current is not None:
            break
    conv.vad.speaking = True  # and it never stops
    conv._hold_for_caller()
    assert transport.paused
    await asyncio.sleep(0.6)
    assert not transport.paused  # carried on although the "sound" never stopped
    assert conv.latency.false_interruptions == 1
    conv.vad.speaking = False
    await settle(conv)
    agent_lines = [p for kind, p in reports if kind == "transcript" and p["role"] == "agent"]
    assert "Part 3" in agent_lines[-1]["text"]
    await finish(conv, task)


async def test_words_after_a_pause_stop_the_agent(vad_session: Any) -> None:
    long_reply = [Delta(text=f"Part {i} of a fairly long answer to say. ") for i in range(6)]
    conv, transport, reports, task = await start(FakeLLM(long_reply), PromptAgent(cfg(first_message="")), vad_session)
    await user_says(conv, "Tell me everything.")
    for _ in range(100):
        await asyncio.sleep(0.02)
        if transport.played_total and conv.current is not None:
            break
    conv._hold_for_caller()
    await conv.on_transcript(Transcript("no wait", is_final=False, speech_final=False))
    await settle(conv)
    agent_lines = [p for kind, p in reports if kind == "transcript" and p["role"] == "agent"]
    assert not agent_lines or agent_lines[-1].get("interrupted") is True
    assert not transport.paused
    await finish(conv, task)


async def test_live_transcript_streams_both_sides(vad_session: Any) -> None:
    reply = [Delta(text="One two three four five six. "), Delta(text="Seven eight nine ten eleven twelve.")]
    conv, transport, _, task = await start(FakeLLM(reply), PromptAgent(cfg(first_message="")), vad_session)
    await conv.on_transcript(Transcript("when is", is_final=False, speech_final=False))
    await user_says(conv, "when is my payment due")
    await settle(conv)
    lines = [e for e in transport.events if e["type"] == "transcript"]
    user = [e for e in lines if e["role"] == "user"]
    assert user[0] == {"type": "transcript", "role": "user", "id": "u1", "text": "when is", "final": False}
    assert user[-1]["final"] is True and user[-1]["text"] == "when is my payment due"
    agent = [e for e in lines if e["role"] == "agent"]
    partial = [e["text"] for e in agent if not e["final"]]
    assert partial and len(partial[0].split()) < 12  # words appear while they are spoken, not all at the end
    assert agent[-1]["final"] is True and agent[-1]["text"].endswith("twelve.")
    await finish(conv, task)


async def test_the_call_can_end_right_after_an_interruption(vad_session: Any) -> None:
    """Interrupting the agent and closing the call at once (as on an answering machine) must not hang the end."""
    long_reply = [Delta(text=f"Sentence number {i} is a fairly long one to say. ") for i in range(8)]
    conv, _, _, task = await start(FakeLLM(long_reply), PromptAgent(cfg(first_message="")), vad_session)
    await user_says(conv, "Tell me everything.")
    for _ in range(100):
        await asyncio.sleep(0.01)
        if conv.current is not None and conv.current.marks:
            break
    conv.interrupt()  # the reply's cancellation is still on its way when the conversation is closed
    await asyncio.wait_for(conv.aclose(), 2)
    await conv.hangup()
    await asyncio.wait_for(task, 2)
