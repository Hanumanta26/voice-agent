"""Hearing the caller: noise suppression, the 8 <-> 16 kHz resampler, the end-of-turn model, and how the
conversation uses the model to tell a pause from the end of a turn."""

import asyncio
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from modes.prompt_mode import PromptAgent
from providers.deepgram import Transcript
from runtime.latency import LatencyTracker
from tests.test_conversation import FakeLLM, FakeStt, FakeTransport, FakeTts, cfg, finish, transcripts
from voice import denoise, smart_turn
from voice.audio import Resampler, Resampler2x
from voice.conversation import Conversation
from voice.vad import Vad, load_session

VOICE_SAMPLE = Path(__file__).resolve().parents[3] / "frontend" / "public" / "voices" / "default-en-IN.wav"


def voice(rate: int) -> np.ndarray:
    """About 2.6 s of a finished sentence, as int16 samples."""
    with wave.open(str(VOICE_SAMPLE)) as w:
        pcm = w.readframes(w.getframerate() * 4)
        src = w.getframerate()
    return np.frombuffer(Resampler(src, rate)(pcm, last=True), dtype=np.int16)


def db(x: np.ndarray) -> float:
    return float(10 * np.log10(np.mean(x.astype(np.float64) ** 2) + 1e-9))


@pytest.mark.parametrize("freq", [300, 1000, 3000])
def test_resampler_2x_round_trip_keeps_the_phone_band(freq: int) -> None:
    x = (8000 * np.sin(2 * np.pi * freq * np.arange(8000) / 8000)).astype(np.int16)
    up, down = Resampler2x(8000, 16000), Resampler2x(16000, 8000)
    wide = b"".join(up(x[i : i + 160].tobytes()) for i in range(0, len(x), 160))
    assert len(wide) == 2 * x.nbytes
    back = np.frombuffer(b"".join(down(wide[i : i + 514]) for i in range(0, len(wide), 514)), dtype=np.int16)
    assert len(back) == len(x)
    delay = 23  # 47-tap filters: 23 samples at 16 kHz each way
    error = back[1000 + delay : 7000 + delay].astype(np.float64) - x[1000:7000]
    assert db(error) - db(x[1000:7000]) < -40


@pytest.mark.parametrize("rate", [8000, 16000])
def test_denoiser_removes_steady_noise_and_keeps_speech(rate: int) -> None:
    speech = voice(rate).astype(np.float32)
    quiet = np.zeros(rate, dtype=np.float32)
    clean = np.concatenate([quiet, speech, quiet])
    noise = np.random.default_rng(1).normal(0, 600, len(clean)).astype(np.float32)
    noisy = np.clip(clean + noise, -32768, 32767).astype(np.int16).tobytes()

    d = denoise.Denoiser(denoise.load_session(), rate)
    frame = rate // 50 * 2  # 20 ms
    out = np.frombuffer(b"".join(d.process(noisy[i : i + frame]) for i in range(0, len(noisy), frame)), np.int16)

    assert len(clean) - len(out) < rate * 0.02  # little audio held back
    assert db(out[: rate // 2]) < db(noise[: rate // 2]) - 20  # the noise alone: much quieter
    speech_out = out[rate : rate + len(speech)]
    assert abs(db(speech_out) - db(speech)) < 3  # the voice: about as loud as it was


def test_log_mel_features_have_the_models_shape() -> None:
    features = smart_turn.log_mel(np.zeros(smart_turn.WINDOW_SAMPLES, dtype=np.float32))
    assert features.shape == (80, 800) and features.dtype == np.float32


def test_turn_model_tells_a_finished_sentence_from_one_cut_short() -> None:
    session = smart_turn.load_session()
    sentence = voice(16000).astype(np.float32) / 32768
    assert smart_turn.predict(session, sentence) > 0.8
    assert smart_turn.predict(session, sentence[: int(1.2 * 16000)]) < 0.2  # stopped mid-sentence


@pytest.mark.parametrize("rate", [8000, 16000])
async def test_turn_detector_listens_from_the_start_of_the_turn(rate: int) -> None:
    turn = smart_turn.TurnDetector(smart_turn.load_session(), rate)
    turn.push(b"\x00\x00" * rate * 3)  # silence before the caller speaks
    turn.speech_started(rate * 3)
    turn.push(voice(rate).tobytes())
    segment = turn._segment()
    expected = int((smart_turn.PRE_SPEECH_S + len(voice(rate)) / rate) * 16000)
    assert abs(len(segment) - expected) < 400
    assert await turn.probability() > 0.8
    turn.turn_ended()
    turn.push(b"\x00\x00" * rate * 9)  # nothing open: the model hears the last 8 s
    assert len(turn._segment()) == smart_turn.WINDOW_SAMPLES


# --- the conversation with a turn model --------------------------------------------------------------------------


class FakeTurn:
    """Says "finished" or "only a pause", whatever the audio."""

    threshold = 0.5

    def __init__(self, probability: float) -> None:
        self.p = probability
        self.asked = 0

    def push(self, pcm: bytes) -> None: ...

    def speech_started(self, at_sample: int) -> None: ...

    def turn_ended(self) -> None: ...

    async def probability(self) -> float:
        self.asked += 1
        return self.p


@pytest.fixture(scope="module")
def vad_session() -> Any:
    return load_session()


async def start_with_turn(turn: FakeTurn, vad_session: Any, max_wait: float = 0.5):  # noqa: ANN201
    transport = FakeTransport()
    transport.start()
    reports: list[tuple[str, dict[str, Any]]] = []
    latency = LatencyTracker()
    conv = Conversation(
        transport=transport,
        vad=Vad(vad_session, 8000, min_silence_ms=300),
        llm=FakeLLM(),  # type: ignore[arg-type]
        tts=FakeTts(),  # type: ignore[arg-type]
        make_stt=lambda _: FakeStt(),  # type: ignore[arg-type,return-value]
        report=lambda kind, payload: reports.append((kind, payload)),
        latency=latency,
        turn=turn,  # type: ignore[arg-type]
        turn_max_wait_s=max_wait,
    )
    task = asyncio.create_task(conv.run(PromptAgent(cfg(first_message=""))))
    await conv.entered.wait()
    return conv, transport, reports, latency, task


async def speak_then_pause(conv: Conversation, transport: FakeTransport, text: str) -> None:
    """The caller says something (real voice for the VAD, then 0.5 s of silence) and the words come in final."""
    audio = voice(8000).tobytes() + b"\x00\x00" * 4000
    for i in range(0, len(audio), 320):
        transport.inbox.put_nowait(audio[i : i + 320])
    for _ in range(100):
        await asyncio.sleep(0.01)
        if transport.inbox.empty():
            break
    await asyncio.sleep(0.05)  # the VAD has heard the pause and the turn model has judged it
    await conv.on_transcript(Transcript(text, is_final=True, speech_final=True))


def user_lines(reports: list) -> list[str]:
    return [text for role, text in transcripts(reports) if role == "user"]


async def test_a_finished_turn_ends_without_waiting(vad_session: Any) -> None:
    turn = FakeTurn(0.9)
    conv, transport, reports, latency, task = await start_with_turn(turn, vad_session, max_wait=5)
    await speak_then_pause(conv, transport, "I want to book a table.")
    await asyncio.sleep(0.05)
    assert user_lines(reports) == ["I want to book a table."]
    assert turn.asked == 1 and latency.turns_held == 0
    await finish(conv, task)


async def test_a_pause_mid_sentence_waits_for_the_caller(vad_session: Any) -> None:
    conv, transport, reports, latency, task = await start_with_turn(FakeTurn(0.1), vad_session, max_wait=0.4)
    await speak_then_pause(conv, transport, "My number is nine eight four")
    await asyncio.sleep(0.1)
    assert user_lines(reports) == []  # Deepgram's end of utterance alone does not end the turn
    await asyncio.sleep(0.5)
    assert user_lines(reports) == ["My number is nine eight four"]  # nobody went on: the turn ends after the wait
    assert latency.turns_held == 1
    await finish(conv, task)


async def test_the_caller_going_on_keeps_one_turn(vad_session: Any) -> None:
    turn = FakeTurn(0.1)
    conv, transport, reports, _, task = await start_with_turn(turn, vad_session, max_wait=0.6)
    await speak_then_pause(conv, transport, "My number is nine eight four")
    await asyncio.sleep(0.1)
    turn.p = 0.9  # the second half sounds finished
    await speak_then_pause(conv, transport, "five zero one two three.")
    await asyncio.sleep(0.1)
    assert user_lines(reports) == ["My number is nine eight four five zero one two three."]
    await finish(conv, task)


async def test_without_the_vad_hearing_anything_deepgram_still_ends_the_turn(vad_session: Any) -> None:
    conv, _, reports, _, task = await start_with_turn(FakeTurn(0.1), vad_session)
    await conv.on_transcript(Transcript("yes", is_final=True, speech_final=True))
    assert user_lines(reports) == []
    await conv.on_utterance_end()  # a very quiet caller: the VAD never heard them
    assert user_lines(reports) == ["yes"]
    await finish(conv, task)
