"""Audio helpers. All audio inside the runtime is 16-bit little-endian mono PCM ("s16le") at the transport's rate:
8 kHz for phone calls (what Asterisk's AudioSocket carries), 16 kHz for browser calls."""

import numpy as np
import soxr

FRAME_MS = 20


def frame_bytes(sample_rate: int, ms: int = FRAME_MS) -> int:
    return sample_rate * 2 * ms // 1000


def to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def silence(sample_rate: int, ms: int) -> bytes:
    return b"\x00\x00" * (sample_rate * ms // 1000)


class Resampler:
    """Streaming resampler (keeps filter state between chunks). Passes audio through when the rates match."""

    def __init__(self, in_rate: int, out_rate: int) -> None:
        self.in_rate, self.out_rate = in_rate, out_rate
        self._stream = None if in_rate == out_rate else soxr.ResampleStream(in_rate, out_rate, 1, dtype="int16")

    def __call__(self, pcm: bytes, last: bool = False) -> bytes:
        if self._stream is None or not pcm and not last:
            return pcm
        samples = np.frombuffer(pcm, dtype=np.int16)
        return self._stream.resample_chunk(samples, last=last).tobytes()


class FrameBuffer:
    """Collects arbitrary-sized PCM chunks and hands out fixed-size frames."""

    def __init__(self, size: int) -> None:
        self.size = size
        self._buf = bytearray()

    def push(self, pcm: bytes) -> list[bytes]:
        self._buf.extend(pcm)
        frames = []
        while len(self._buf) >= self.size:
            frames.append(bytes(self._buf[: self.size]))
            del self._buf[: self.size]
        return frames
