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


def _halfband_taps(n: int = 47) -> np.ndarray:
    """Low-pass FIR at a quarter of the 16 kHz rate (the 8 kHz band edge), windowed sinc, unit DC gain."""
    t = np.arange(n) - (n - 1) / 2
    taps = np.sinc(t * 0.475) * np.kaiser(n, 8.0)
    return (taps / taps.sum()).astype(np.float32)


HALFBAND = _halfband_taps()


class Resampler2x:
    """8 <-> 16 kHz in either direction with about 1.5 ms of delay (soxr's good modes hold back 29 ms or more). For
    models that work at 16 kHz on phone audio and hand it back at 8 kHz, where every millisecond of delay is turn
    latency."""

    def __init__(self, in_rate: int, out_rate: int) -> None:
        if {in_rate, out_rate} != {8000, 16000}:
            raise ValueError("Resampler2x converts between 8 and 16 kHz")
        self.up = out_rate > in_rate
        self._history = np.zeros(len(HALFBAND) - 1, dtype=np.float32)  # filter state, at 16 kHz
        self._phase = 0  # downsampling: which 16 kHz sample the next kept one is

    def __call__(self, pcm: bytes) -> bytes:
        x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        if not len(x):
            return b""
        if self.up:
            stuffed = np.zeros(2 * len(x), dtype=np.float32)
            stuffed[::2] = x * 2.0  # zeros between samples halve the level; the filter fills them in
            x = stuffed
        padded = np.concatenate([self._history, x])
        self._history = padded[len(padded) - len(self._history) :]
        y = np.convolve(padded, HALFBAND, mode="valid")
        if not self.up:
            y = y[self._phase :: 2]
            self._phase = (self._phase + len(x)) % 2
        return np.clip(np.rint(y), -32768, 32767).astype(np.int16).tobytes()


def low_latency_resampler(in_rate: int, out_rate: int) -> "Resampler | Resampler2x":
    if {in_rate, out_rate} == {8000, 16000}:
        return Resampler2x(in_rate, out_rate)
    return Resampler(in_rate, out_rate)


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
