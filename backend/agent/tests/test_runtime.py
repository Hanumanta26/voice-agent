import asyncio
import json
import uuid
import wave
from pathlib import Path

import httpx
import jwt
import pytest
import websockets

from modes.prompt_mode import VOICE_RULES, instructions_for
from providers import LANGUAGES, build_llm, build_stt, build_tts
from providers.cartesia import CartesiaTts
from providers.chat import ChatLLM
from runtime.api_client import CallReporter, PlatformApi
from runtime.config import AgentRuntimeConfig, Settings
from runtime.latency import LatencyTracker
from runtime.transport import KIND_AUDIO, KIND_HANGUP, KIND_UUID, message, read_call_id, read_message
from voice.audio import FrameBuffer, Resampler
from voice.vad import Vad, load_session

VOICE_SAMPLE = Path(__file__).resolve().parents[3] / "frontend" / "public" / "voices" / "default-en-IN.wav"


def _cfg(**over: object) -> AgentRuntimeConfig:
    base: dict[str, object] = {
        "call_id": uuid.uuid4(),
        "org_id": uuid.uuid4(),
        "agent_id": uuid.uuid4(),
        "agent_version_id": uuid.uuid4(),
        "direction": "WEB",
        "mode": "PROMPT",
        "prompt": "  You sell loans.  ",
        "first_message": "Hello!",
        "language": "hi",
        "stt": {"provider": "deepgram", "model": "nova-3"},
        "llm": {"provider": "groq", "model": "openai/gpt-oss-20b", "temperature": 0.5},
        "tts": {"provider": "cartesia", "model": "sonic-3", "voice": "voice-123"},
    }
    return AgentRuntimeConfig.model_validate({**base, **over})


def test_instructions_add_voice_rules() -> None:
    text = instructions_for(_cfg(language="en-IN"))
    assert text.startswith("You sell loans." + VOICE_RULES + "\n\n# Today")


def test_hindi_agents_are_told_their_language() -> None:
    hindi = instructions_for(_cfg(language="hi"))
    assert hindi.startswith("You sell loans." + VOICE_RULES) and "Devanagari" in hindi
    assert "Hinglish" in instructions_for(_cfg(language="multi"))
    assert "# Language" not in instructions_for(_cfg(language="en-IN"))


def test_every_api_language_is_mapped() -> None:
    # Keep in sync with Language in backend/api/app/schemas/agent.py.
    assert set(LANGUAGES) == {"en-IN", "en-US", "hi", "multi"}


async def test_providers_build(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("DEEPGRAM_API_KEY", "GROQ_API_KEY", "CARTESIA_API_KEY"):
        monkeypatch.setenv(key, "test")
    cfg = _cfg()

    async def nothing(*_: object) -> None:
        return None

    stt = build_stt(cfg, 8000, nothing, nothing)  # type: ignore[arg-type]
    assert "sample_rate=8000" in stt._url and "language=hi" in stt._url
    llm = build_llm(cfg)
    assert isinstance(llm, ChatLLM) and llm._extra == {"reasoning_effort": "low"}
    tts = build_tts(cfg, 8000)
    assert isinstance(tts, CartesiaTts)
    body: dict = dict(tts._body)
    assert body["voice"] == {"mode": "id", "id": "voice-123"}
    assert body["output_format"]["sample_rate"] == 8000
    await llm.aclose()
    await tts.aclose()


def test_missing_key_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    from providers import MissingKey

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(MissingKey):
        build_llm(_cfg())


async def test_reporter_sends_events_in_order() -> None:
    seen: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Agent-Secret"] == "s3cret"
        seen.append((request.url.path, *(lambda b: (b["type"], b["payload"]))(json.loads(request.content))))
        return httpx.Response(204)

    settings = Settings(api_url="http://api", agent_secret="s3cret")
    client = httpx.AsyncClient(
        base_url="http://api", headers={"X-Agent-Secret": "s3cret"}, transport=httpx.MockTransport(handler)
    )
    reporter = CallReporter(PlatformApi(settings, client), "c1")
    reporter.send("answered")
    reporter.send("transcript", {"role": "agent", "text": "Hi"})
    reporter.send("ended", {"reason": "user_hangup"})
    await reporter.aclose()

    assert [s[1] for s in seen] == ["answered", "transcript", "ended"]
    assert seen[0][0] == "/v1/internal/calls/c1/events"
    assert seen[1][2] == {"role": "agent", "text": "Hi"}


def test_the_real_date_and_language_rules_reach_the_llm() -> None:
    text = instructions_for(_cfg(language="multi", prompt="Today is 10 December 2026. You screen candidates."))
    assert "This is the real date and time" in text and "ignore it" in text
    assert "Never answer in any other language" in text
    assert LANGUAGES["multi"] == ("hi", "hi")  # Deepgram's own "multi" heard Hindi as Spanish


def test_latency_summary() -> None:
    t = LatencyTracker()
    assert t.summary()["avg_reply_ms"] is None and t.summary()["turns"] == 0
    t.add_reply(0.8)
    t.add_reply(1.2)
    t.add_llm_ttft(0.3)
    t.add_tts_ttfb(0.2)
    t.add_eou(0.1)
    t.add_reply(500)  # nonsense values are dropped
    s = t.summary()
    assert (s["turns"], s["avg_reply_ms"], s["reply_samples_ms"]) == (2, 1000, [800, 1200])
    assert (s["avg_llm_ttft_ms"], s["avg_tts_ttfb_ms"], s["avg_end_of_utterance_ms"]) == (300, 200, 100)


def test_opening_line() -> None:
    from modes.prompt_mode import OUTBOUND_GREETING, opening

    assert opening(_cfg(first_message=" Hi there ")) == ("say", "Hi there")
    # Placed calls must never open in silence: the person who answers waits for the caller.
    assert opening(_cfg(first_message="", direction="OUTBOUND")) == ("generate", OUTBOUND_GREETING)
    assert opening(_cfg(first_message="", direction="WEB")) is None
    assert opening(_cfg(first_message="", direction="INBOUND")) is None


def test_tools_are_built_from_config() -> None:
    from unittest.mock import MagicMock

    from tools import build_tools, extra_instructions

    cfg = _cfg(
        has_knowledge=True,
        tools=[
            {
                "type": "webhook",
                "name": "check_order",
                "description": "Look up an order",
                "parameters": [{"name": "order_id", "description": "Order number", "type": "string", "required": True}],
            },
            {"type": "transfer", "name": "to_human", "description": "Hand over", "phone": "+919876543210"},
            {"type": "end_call", "name": "hang_up", "description": "End the call"},
        ],
    )
    tools = build_tools(cfg, MagicMock(), report=lambda *_: None, hangup=MagicMock(), speech_done=MagicMock())
    assert [t.name for t in tools] == ["search_knowledge", "check_order", "to_human", "hang_up"]
    assert tools[1].parameters["required"] == ["order_id"]
    assert tools[1].schema()["function"]["name"] == "check_order"
    assert "search_knowledge" in extra_instructions(cfg)


async def test_transfer_tool_asks_the_platform() -> None:
    from tools import build_tools

    asked: list[tuple[str, str]] = []

    class Api:
        async def transfer(self, call_id: str, to: str) -> None:
            asked.append((call_id, to))

    async def noop() -> None:
        return None

    phone = _cfg(direction="OUTBOUND", tools=[{"type": "transfer", "name": "t", "description": "d", "phone": "+91999"}])
    [tool] = build_tools(phone, Api(), report=lambda *_: None, hangup=noop, speech_done=noop)  # type: ignore[arg-type]
    assert "hold" in (await tool.handler({}) or "")
    assert asked == [(str(phone.call_id), "+91999")]
    web = _cfg(direction="WEB", tools=[{"type": "transfer", "name": "t", "description": "d", "phone": "+91999"}])
    [tool] = build_tools(web, Api(), report=lambda *_: None, hangup=noop, speech_done=noop)  # type: ignore[arg-type]
    assert "phone calls only" in (await tool.handler({}) or "")


# --- audio ----------------------------------------------------------------------------------------------------------


def test_frames_and_resampling() -> None:
    buf = FrameBuffer(320)
    assert buf.push(b"\x01" * 500) == [b"\x01" * 320]
    assert len(buf.push(b"\x02" * 200)) == 1
    up = Resampler(8000, 16000)
    out = up(b"\x00\x10" * 800) + up(b"", last=True)
    assert abs(len(out) - 3200) <= 64
    assert Resampler(16000, 16000)(b"abcd") == b"abcd"


def _voice(rate: int) -> bytes:
    with wave.open(str(VOICE_SAMPLE)) as w:
        pcm = w.readframes(w.getframerate() * 4)
        src = w.getframerate()
    return Resampler(src, rate)(pcm, last=True)


@pytest.mark.parametrize("rate", [8000, 16000])
def test_vad_hears_speech_and_not_silence(rate: int) -> None:
    session = load_session()
    vad = Vad(session, rate)
    assert vad.push(b"\x00\x00" * rate) == []  # a second of silence
    events = []
    for i in range(0, len(_voice(rate)), rate // 25):  # 20 ms frames
        events += vad.push(_voice(rate)[i : i + rate // 25])
    events += vad.push(b"\x00\x00" * rate)
    kinds = [e.kind for e in events]
    assert kinds[:1] == ["start"] and kinds[-1:] == ["end"]


# --- transports and the runtime's front doors -----------------------------------------------------------------------


async def test_audiosocket_messages() -> None:
    reader = asyncio.StreamReader()
    call_id = uuid.uuid4()
    reader.feed_data(message(KIND_UUID, call_id.bytes) + message(KIND_AUDIO, b"\x00" * 320) + message(KIND_HANGUP))
    assert await read_call_id(reader) == call_id
    assert await read_message(reader) == (KIND_AUDIO, b"\x00" * 320)
    assert await read_message(reader) == (KIND_HANGUP, b"")

    bad = asyncio.StreamReader()
    bad.feed_data(message(KIND_AUDIO, b"\x00" * 320))
    with pytest.raises(ValueError):
        await read_call_id(bad)


@pytest.fixture
def runtime(monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    import main
    from runtime.config import get_settings

    monkeypatch.setattr(get_settings(), "agent_secret", "s3cret-for-tests")
    started: list[tuple[str, str]] = []

    async def fake_run_call(call_id: str, transport, vad) -> None:  # noqa: ANN001
        started.append((call_id, type(transport).__name__))
        transport.start()
        transport.play(b"\x00\x00" * 160)
        await asyncio.sleep(0.1)
        await transport.close("agent_hangup")

    monkeypatch.setattr(main, "run_call", fake_run_call)
    rt = main.Runtime()
    rt.started = started  # type: ignore[attr-defined]
    return rt


async def test_phone_audio_starts_the_call_it_names(runtime) -> None:  # noqa: ANN001
    server = await asyncio.start_server(runtime.on_phone, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    call_id = uuid.uuid4()
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(message(KIND_UUID, call_id.bytes))
    await writer.drain()
    kinds = []
    while True:
        kind, _ = await asyncio.wait_for(read_message(reader), 5)
        kinds.append(kind)
        if kind == KIND_HANGUP:
            break
    assert runtime.started == [(str(call_id), "PhoneTransport")]
    assert KIND_AUDIO in kinds  # the agent's audio, then the hang-up
    writer.close()
    server.close()


async def test_browser_needs_a_valid_call_token(runtime) -> None:  # noqa: ANN001
    from websockets.asyncio.server import serve

    async with serve(runtime.on_browser, "127.0.0.1", 0, process_request=runtime.health) as server:
        port = server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}/ws"
        call_id = str(uuid.uuid4())

        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"token": "not-a-token"}))
            with pytest.raises(websockets.ConnectionClosed) as closed:
                await ws.recv()
            assert closed.value.rcvd is not None and closed.value.rcvd.code == 4401

        token = jwt.encode({"aud": "vap-media", "call_id": call_id, "exp": 9_999_999_999}, "s3cret-for-tests")
        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"token": token}))
            got_audio, ended = False, None
            async for msg in ws:
                if isinstance(msg, bytes):
                    got_audio = True
                elif json.loads(msg).get("type") == "ended":
                    ended = json.loads(msg)
            assert got_audio and ended == {"type": "ended", "reason": "agent_hangup"}
        assert runtime.started == [(call_id, "BrowserTransport")]

        async with httpx.AsyncClient() as http:
            r = await http.get(f"http://127.0.0.1:{port}/healthz")
            assert r.status_code == 200 and r.text.startswith("ok")
