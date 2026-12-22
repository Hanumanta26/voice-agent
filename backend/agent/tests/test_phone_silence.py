"""Carriers send no audio while a person is silent: the phone transport fills the gaps so that pauses are heard."""

import asyncio
import time
import wave
from typing import Any

from runtime.transport import KIND_AUDIO, KIND_HANGUP, PhoneTransport, message
from tests.test_runtime import VOICE_SAMPLE
from voice.audio import Resampler
from voice.vad import Vad, load_session

FRAME = 320  # 20 ms at 8 kHz
TONE = b"\x10\x27" * 160


class Writer:
    def write(self, data: bytes) -> None: ...
    async def drain(self) -> None: ...
    def close(self) -> None: ...


def _phone() -> tuple[asyncio.StreamReader, PhoneTransport]:
    reader = asyncio.StreamReader()
    writer: Any = Writer()
    return reader, PhoneTransport(reader, writer)


async def test_a_gap_is_filled_with_silence_in_real_time() -> None:
    reader, phone = _phone()
    reader.feed_data(message(KIND_AUDIO, TONE))
    got: list[bytes] = []

    async def listen() -> None:
        async for frame in phone.frames():
            got.append(frame)

    task = asyncio.create_task(listen())
    started = time.monotonic()
    await asyncio.sleep(0.6)
    elapsed = time.monotonic() - started
    reader.feed_data(message(KIND_HANGUP))
    await asyncio.wait_for(task, 2)
    assert got[0] == TONE and set(got[1:]) == {bytes(FRAME)}
    # Never faster than real time, and most of the gap is covered.
    assert 0.4 * elapsed / 0.02 < len(got) <= elapsed / 0.02 + 1
    assert phone.close_reason == "user_hangup"


async def test_a_message_split_across_a_gap_arrives_whole() -> None:
    reader, phone = _phone()
    data = message(KIND_AUDIO, TONE)
    got: list[bytes] = []

    async def listen() -> None:
        async for frame in phone.frames():
            got.append(frame)

    task = asyncio.create_task(listen())
    reader.feed_data(data[:100])
    await asyncio.sleep(0.2)
    reader.feed_data(data[100:] + message(KIND_HANGUP))
    await asyncio.wait_for(task, 2)
    assert got[-1] == TONE and set(got[:-1]) == {bytes(FRAME)}


async def test_the_end_of_speech_is_heard_when_the_carrier_goes_quiet() -> None:
    """The caller says something, then the line sends nothing: without the filler the turn would never end."""
    with wave.open(str(VOICE_SAMPLE), "rb") as w:
        rate, pcm = w.getframerate(), w.readframes(w.getframerate() * 2)
    pcm = Resampler(rate, 8000)(pcm) if rate != 8000 else pcm
    vad = Vad(load_session(), 8000)
    reader, phone = _phone()
    for i in range(0, len(pcm) - FRAME, FRAME):
        reader.feed_data(message(KIND_AUDIO, pcm[i : i + FRAME]))
        # Stop in the middle of a word, as the last thing the line sends.
        if vad.push(pcm[i : i + FRAME]) and vad.speaking:
            break
    assert vad.speaking

    ended = asyncio.Event()

    async def listen() -> None:
        sent = True
        async for frame in phone.frames():
            if sent and frame != bytes(FRAME):
                continue  # already given to the voice detector above
            sent = False
            if any(e.kind == "end" for e in vad.push(frame)):
                ended.set()
                return

    task = asyncio.create_task(listen())
    await asyncio.wait_for(ended.wait(), 3)
    await task
    assert not vad.speaking
