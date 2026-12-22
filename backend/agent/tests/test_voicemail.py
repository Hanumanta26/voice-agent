"""Answering-machine detection: phrases, the beep, and what the agent does once it knows."""

import asyncio
from typing import Any

import numpy as np
import pytest

from modes.prompt_mode import PromptAgent
from providers.deepgram import Transcript
from tests.test_conversation import FakeLLM, cfg, finish, start, transcripts
from tests.test_listening import voice
from voice import voicemail
from voice.vad import load_session
from voice.voicemail import BeepDetector, VoicemailWatch, is_machine_phrase


@pytest.mark.parametrize(
    "text",
    [
        "The number you are calling is switched off. Please try again later.",
        "The subscriber you have dialled is not reachable",
        "Hi, you've reached Ravi. Please leave a message after the tone.",
        "Your call has been forwarded to an automatic voice message system",
        "आप जिस नंबर पर कॉल कर रहे हैं वह अभी स्विच ऑफ है",
        "कृपया थोड़ी देर बाद प्रयास करें",
        "बीप की आवाज़ के बाद अपना संदेश रिकॉर्ड करें",
        "आप जिस नंबर को डायल कर रहे हैं वह पहुंच से बाहर है",
        "aap jis number par call kar rahe hain",
    ],
)
def test_recorded_wording_is_a_machine(text: str) -> None:
    assert is_machine_phrase(text)


@pytest.mark.parametrize(
    "text",
    [
        "Hello?",
        "Hello, who is this?",
        "I'm busy right now, call me later.",
        "He is not available, he went out.",
        "हां बोलिए, कौन?",
        "अभी बिज़ी हूं, बाद में कॉल करना",
        "haan ji boliye",
    ],
)
def test_what_people_say_is_not_a_machine(text: str) -> None:
    assert not is_machine_phrase(text)


def tone(freq: float, ms: int, rate: int = 8000, level: float = 0.3) -> bytes:
    t = np.arange(rate * ms // 1000) / rate
    return (level * 32767 * np.sin(2 * np.pi * freq * t)).astype(np.int16).tobytes()


@pytest.mark.parametrize("freq", [440, 1000, 1400])
def test_a_voicemail_beep_is_heard(freq: float) -> None:
    beeps = BeepDetector(8000)
    assert any(beeps.push(chunk) for chunk in _chunks(tone(freq, 300)))


def test_speech_noise_and_short_tones_are_not_a_beep() -> None:
    beeps = BeepDetector(8000)
    assert not any(beeps.push(chunk) for chunk in _chunks(voice(8000).tobytes()))
    noise = (np.random.default_rng(2).normal(0, 3000, 8000)).astype(np.int16).tobytes()
    assert not any(beeps.push(chunk) for chunk in _chunks(noise))
    assert not any(beeps.push(chunk) for chunk in _chunks(tone(1000, 80) + b"\x00\x00" * 800 + tone(1000, 80)))


def _chunks(pcm: bytes, size: int = 320) -> list[bytes]:
    return [pcm[i : i + size] for i in range(0, len(pcm), size)]


# --- in a call ---------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def vad_session() -> Any:
    return load_session()


async def outbound(vad_session: Any, **settings: Any):  # noqa: ANN201
    config = cfg(direction="OUTBOUND", first_message="Hello, this is Priya from Acme.", voicemail=settings)
    conv, transport, reports, task = await start(FakeLLM(), PromptAgent(config), vad_session)
    watch = VoicemailWatch(config, conv, lambda kind, payload: reports.append((kind, payload)), 8000)
    watch.attach()
    return conv, transport, reports, task, watch


def events(reports: list, kind: str) -> list[dict[str, Any]]:
    return [p for k, p in reports if k == kind]


async def test_an_announcement_ends_the_call(vad_session: Any) -> None:
    conv, transport, reports, task, _ = await outbound(vad_session)
    await conv.on_transcript(Transcript("Hello", is_final=False, speech_final=False))
    assert events(reports, "voicemail") == []
    # Caught while the words are still coming in, before the turn ends.
    await conv.on_transcript(Transcript("The number you are calling is switched", is_final=False, speech_final=False))
    await asyncio.wait_for(task, 2)
    assert transport.close_reason == "voicemail"
    assert events(reports, "voicemail")[0]["via"] == "phrase"
    assert not [t for role, t in transcripts(reports) if role == "agent" and "Acme" not in t]  # no reply to it
    await conv.aclose()


async def test_leaves_the_message_after_the_beep(vad_session: Any) -> None:
    conv, transport, reports, task, _ = await outbound(
        vad_session, action="leave_message", message="Hi, this is Priya from Acme. Please call us back."
    )
    await conv.on_transcript(Transcript("Please leave a message after the tone.", is_final=True, speech_final=True))
    await asyncio.sleep(0.2)
    assert not transport.closed  # waiting for the greeting to end
    for chunk in _chunks(tone(1000, 400)):
        transport.inbox.put_nowait(chunk)
    await asyncio.wait_for(task, 5)
    assert transport.close_reason == "voicemail"
    said = [t for role, t in transcripts(reports) if role == "agent"]
    assert said[-1] == "Hi, this is Priya from Acme. Please call us back."
    assert events(reports, "voicemail")[0]["action"] == "leave_message"
    await conv.aclose()


async def test_leaves_the_message_after_a_pause_without_beep(vad_session: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voicemail, "GREETING_DONE_S", 0.3)
    conv, transport, reports, task, _ = await outbound(vad_session, action="leave_message", message="Call us back.")
    await conv.on_transcript(Transcript("You've reached my voicemail", is_final=True, speech_final=True))
    await asyncio.wait_for(task, 5)
    assert [t for role, t in transcripts(reports) if role == "agent"][-1] == "Call us back."
    await conv.aclose()


async def test_a_person_is_not_hung_up_on(vad_session: Any) -> None:
    conv, transport, reports, task, _ = await outbound(vad_session)
    await conv.on_transcript(Transcript("Hello? I'm busy, call me later.", is_final=True, speech_final=True))
    await asyncio.sleep(0.2)
    assert not transport.closed and events(reports, "voicemail") == []
    await finish(conv, task)


async def test_after_the_first_seconds_nothing_counts(vad_session: Any) -> None:
    conv, transport, reports, task, watch = await outbound(vad_session)
    watch.started -= voicemail.WINDOW_S + 1
    await conv.on_transcript(Transcript("please try again later", is_final=True, speech_final=True))
    for chunk in _chunks(tone(1000, 400)):
        transport.inbox.put_nowait(chunk)
    await asyncio.sleep(0.2)
    assert not transport.closed
    assert await watch.tool().handler({}) == "A person is on the call: carry on talking with them."
    await finish(conv, task)


async def test_the_llm_can_say_it_is_a_machine(vad_session: Any) -> None:
    conv, transport, reports, task, watch = await outbound(vad_session)
    assert await watch.tool().handler({}) is None
    await asyncio.wait_for(task, 2)
    assert transport.close_reason == "voicemail" and events(reports, "voicemail")[0]["via"] == "agent"
    await conv.aclose()


def test_only_outbound_calls_with_detection_on_are_watched() -> None:
    assert VoicemailWatch.wanted(cfg(direction="OUTBOUND"))
    assert not VoicemailWatch.wanted(cfg(direction="OUTBOUND", voicemail={"detect": False}))
    assert not VoicemailWatch.wanted(cfg(direction="INBOUND"))
    assert not VoicemailWatch.wanted(cfg(direction="WEB"))
    assert not VoicemailWatch.wanted(cfg(direction="OUTBOUND", announce_only=True))
