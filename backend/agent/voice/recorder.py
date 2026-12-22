"""Records one call, both sides, as a stereo WAV: left the caller, right the agent.

Both sides arrive in real time (the caller's frames from the line, the agent's from the paced playout), so each
frame is placed where the call's clock says it belongs: a side that was quiet gets silence, and the two stay in step
without either needing timestamps.
"""

import array
import io
import time
import wave
from collections.abc import Callable

# A recording never grows past the longest call (plus a margin): a stuck call must not fill the disk.
MAX_SECONDS = 3600


class CallRecorder:
    def __init__(
        self, sample_rate: int, max_seconds: int = MAX_SECONDS, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.sample_rate = sample_rate
        self._clock = clock
        self._start = clock()
        self._max_bytes = max_seconds * sample_rate * 2
        self._caller = bytearray()
        self._agent = bytearray()

    def caller(self, pcm: bytes) -> None:
        self._place(self._caller, pcm)

    def agent(self, pcm: bytes) -> None:
        self._place(self._agent, pcm)

    def _place(self, track: bytearray, pcm: bytes) -> None:
        if not pcm:
            return
        due = int((self._clock() - self._start) * self.sample_rate) * 2
        # Frames arrive at (or slightly after) the time they cover: pad a gap with silence, never overwrite.
        if due > len(track):
            track.extend(b"\x00" * min(due - len(track), self._max_bytes - len(track)))
        room = self._max_bytes - len(track)
        if room > 0:
            track.extend(pcm[: room - room % 2])

    @property
    def seconds(self) -> float:
        return max(len(self._caller), len(self._agent)) / (self.sample_rate * 2)

    def wav(self) -> bytes:
        """The call so far as a 16-bit stereo WAV."""
        n = max(len(self._caller), len(self._agent)) // 2
        left = array.array("h", bytes(self._caller) + b"\x00" * (n * 2 - len(self._caller)))
        right = array.array("h", bytes(self._agent) + b"\x00" * (n * 2 - len(self._agent)))
        both = array.array("h", bytes(n * 4))
        both[0::2] = left
        both[1::2] = right
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(self.sample_rate)
            w.writeframes(both.tobytes())
        return out.getvalue()
