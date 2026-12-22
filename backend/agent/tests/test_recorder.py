import array
import asyncio
import io
import wave

import httpx

from runtime.api_client import PlatformApi
from runtime.config import Settings
from runtime.session import _upload_recording
from runtime.transport import Transport
from voice.recorder import CallRecorder

RATE = 8000
FRAME = b"\x10\x00" * 160  # 20 ms at 8 kHz


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def _read(wav_bytes: bytes) -> tuple[tuple[int, int, int], array.array]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        return (w.getnchannels(), w.getsampwidth(), w.getframerate()), array.array("h", w.readframes(w.getnframes()))


def test_both_sides_land_on_their_own_channel_in_step() -> None:
    clock = Clock()
    rec = CallRecorder(RATE, clock=clock)
    rec.caller(FRAME)  # caller talks at 0 s
    clock.t += 1.0
    rec.agent(b"\x20\x00" * 160)  # agent answers at 1 s

    fmt, s = _read(rec.wav())
    assert fmt == (2, 2, RATE)
    left, right = s[0::2], s[1::2]
    assert left[0] == 16 and right[0] == 0
    # The agent's frame starts one second in, not at the start of its own track.
    assert right[RATE - 1] == 0 and right[RATE] == 32
    assert rec.seconds == (RATE + 160) / RATE


def test_late_frames_are_appended_not_overwritten() -> None:
    clock = Clock()
    rec = CallRecorder(RATE, clock=clock)
    rec.caller(FRAME)
    rec.caller(FRAME)  # a burst: both frames arrive at the same instant
    _, s = _read(rec.wav())
    assert len(s) // 2 == 320


def test_recording_stops_growing_at_the_limit() -> None:
    clock = Clock()
    rec = CallRecorder(RATE, max_seconds=1, clock=clock)
    for _ in range(100):  # 2 s of audio
        rec.caller(FRAME)
    clock.t += 30  # and a long gap
    rec.agent(FRAME)
    assert rec.seconds == 1.0


class Silent(Transport):
    sample_rate = RATE

    async def _send_audio(self, frame: bytes) -> None:
        pass

    async def _close(self) -> None:
        pass


def test_upload_sends_the_wav_once_and_clears_the_recorder() -> None:
    seen: list[tuple[str, str, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers["content-type"], request.content))
        return httpx.Response(204)

    async def go() -> None:
        api = PlatformApi(
            Settings(api_url="http://api", agent_secret="s"),
            httpx.AsyncClient(base_url="http://api", transport=httpx.MockTransport(handler)),
        )
        t = Silent()
        clock = Clock()
        t.recorder = CallRecorder(RATE, clock=clock)
        for _ in range(50):
            t.recorder.caller(FRAME)
        await _upload_recording(api, "c1", t)
        await _upload_recording(api, "c1", t)  # nothing left to send
        await api.aclose()
        assert t.recorder is None

    asyncio.run(go())
    assert len(seen) == 1
    path, ctype, body = seen[0]
    assert path == "/v1/internal/calls/c1/recording" and ctype == "audio/wav"
    assert body[:4] == b"RIFF" and body[8:12] == b"WAVE"


def test_a_call_with_almost_no_audio_is_not_uploaded() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(204)

    async def go() -> None:
        api = PlatformApi(
            Settings(api_url="http://api", agent_secret="s"),
            httpx.AsyncClient(base_url="http://api", transport=httpx.MockTransport(handler)),
        )
        t = Silent()
        t.recorder = CallRecorder(RATE, clock=Clock())
        t.recorder.caller(FRAME)
        await _upload_recording(api, "c1", t)
        await api.aclose()

    asyncio.run(go())
    assert calls == []
