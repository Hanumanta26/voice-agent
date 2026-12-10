import json
import uuid

import httpx
import pytest
from livekit.agents import inference

from modes.prompt_mode import VOICE_RULES, instructions_for
from providers import LANGUAGES, build_llm, build_stt, build_tts
from runtime.api_client import CallReporter, PlatformApi
from runtime.config import AgentRuntimeConfig, Settings
from runtime.latency import LatencyTracker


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
    assert instructions_for(_cfg(language="en-IN")) == "You sell loans." + VOICE_RULES


def test_hindi_agents_are_told_their_language() -> None:
    hindi = instructions_for(_cfg(language="hi"))
    assert hindi.startswith("You sell loans." + VOICE_RULES) and "Devanagari" in hindi
    assert "Hinglish" in instructions_for(_cfg(language="multi"))
    assert "# Language" not in instructions_for(_cfg(language="en-IN"))


def test_every_api_language_is_mapped() -> None:
    # Keep in sync with Language in backend/api/app/schemas/agent.py.
    assert set(LANGUAGES) == {"en-IN", "en-US", "hi", "multi"}


def test_providers_build(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("DEEPGRAM_API_KEY", "GROQ_API_KEY", "CARTESIA_API_KEY"):
        monkeypatch.setenv(key, "test")
    cfg = _cfg()
    assert build_stt(cfg) is not None
    assert build_llm(cfg) is not None
    assert build_tts(cfg) is not None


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
    reporter.send("ended", {"reason": "participant_disconnected"})
    await reporter.aclose()

    assert [s[1] for s in seen] == ["answered", "transcript", "ended"]
    assert seen[0][0] == "/v1/internal/calls/c1/events"
    assert seen[1][2] == {"role": "agent", "text": "Hi"}


def test_latency_summary_empty() -> None:
    assert LatencyTracker().summary()["avg_reply_ms"] is None
    assert LatencyTracker().summary()["reply_samples_ms"] == []


def test_latency_turn_samples_add_up_per_turn() -> None:
    tracker = LatencyTracker()
    tracker.eou = [0.3, 0.4]
    tracker.llm_ttft = [0.5, 0.6, 0.2]  # third turn has no matching EOU/TTS metric yet
    tracker.tts_ttfb = [0.2, 0.25]
    assert tracker.summary()["reply_samples_ms"] == [1000, 1250, 200]


def test_measured_replies_replace_the_stage_sum() -> None:
    tracker = LatencyTracker()
    tracker.eou, tracker.llm_ttft, tracker.tts_ttfb = [0.5, 0.6], [0.4, 0.4], [0.2, 0.2]
    # With preemptive generation the stages overlap: the measured wait is shorter than their sum.
    for value in (0.72, 0.81, None, -1, "x", 500):
        tracker.add_reply(value)
    summary = tracker.summary()
    assert summary["reply_samples_ms"] == [720, 810] and summary["avg_reply_ms"] == 765
    assert summary["reply_measured"] is True and summary["turns"] == 2
    assert summary["avg_end_of_utterance_ms"] == 550


def test_turn_handling_is_explicit() -> None:
    from livekit.agents.language import LanguageCode

    from runtime.session import turn_handling

    options = turn_handling()
    assert options["preemptive_generation"]["enabled"] and not options["preemptive_generation"]["preemptive_tts"]
    detector = options["turn_detection"]
    assert isinstance(detector, inference.TurnDetector)
    # Hindi and Hinglish ("multi") calls get the model, not silence-only turn taking.
    for code in ("hi", "multi", "en"):
        assert detector._opts.thresholds.supports(LanguageCode(code))


async def test_announce_waits_for_the_line_then_hangs_up() -> None:
    from runtime.session import announce_and_hang_up

    order: list[str] = []

    class Speech:
        async def wait_for_playout(self) -> None:
            order.append("played")

    class Session:
        current_speech = Speech()

    class Ctx:
        async def delete_room(self) -> None:
            order.append("hung up")

        def shutdown(self, reason: str) -> None:
            order.append(reason)

    await announce_and_hang_up(Session(), Ctx())  # type: ignore[arg-type]
    assert order == ["played", "hung up", "announced"]


async def test_speech_to_speech_session_and_opening(monkeypatch: pytest.MonkeyPatch) -> None:
    from livekit.plugins import openai

    from modes.prompt_mode import opening
    from runtime.session import build_session

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    cfg = _cfg(engine="realtime", realtime={"provider": "openai", "model": "gpt-realtime", "voice": "cedar"})
    session = build_session(cfg, vad=None)
    assert isinstance(session.llm, openai.realtime.RealtimeModel) and session.tts is None and session.stt is None
    # No separate TTS: the model itself says the first line.
    kind, text = opening(cfg)  # type: ignore[misc]
    assert kind == "generate" and "Hello!" in text
    assert opening(_cfg())[0] == "say"  # type: ignore[index]


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("486", "busy"),
        ("603", "busy"),
        ("408", "no_answer"),
        ("480", "no_answer"),
        ("503", "dial_failed"),
        (None, "dial_failed"),
    ],
)
def test_sip_codes_map_to_outcomes(code: str | None, reason: str) -> None:
    from runtime.dialing import classify

    assert classify(code) == reason


async def test_dial_without_number_fails_fast() -> None:
    from runtime.dialing import dial

    failure = await dial(None, _cfg(direction="OUTBOUND"))  # type: ignore[arg-type]
    assert failure is not None and failure.reason == "dial_failed"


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
    tools = build_tools(
        cfg,
        MagicMock(),
        MagicMock(),
        room_name="r",
        phone_identity="phone",
        report=lambda *_: None,
        hangup=MagicMock(),
        speech_done=MagicMock(),
    )
    assert [t.info.name for t in tools] == ["search_knowledge", "check_order", "to_human", "hang_up"]
    assert tools[1].info.raw_schema["parameters"]["required"] == ["order_id"]
    assert "search_knowledge" in extra_instructions(cfg)
