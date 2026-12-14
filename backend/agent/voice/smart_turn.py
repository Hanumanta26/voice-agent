"""End-of-turn detection with Pipecat's Smart Turn v3.2 model: has the caller finished, or only paused?

Silence alone cannot tell "My number is 98450... [pause] ...12345" from a finished answer. The model listens to the
last few seconds of the caller's voice (intonation, the shape of the sentence, fillers such as "umm") and gives the
probability that the turn is complete. It was trained on 23 languages, Hindi and Marathi among them.

It runs on CPU in a worker thread (about 10-60 ms depending on the machine), once each time the VAD hears the caller
pause.

The model file (voice/models/smart-turn-v3.2-cpu.onnx) is BSD 2-Clause licensed, Copyright (c) 2024-2025 Daily:
https://huggingface.co/pipecat-ai/smart-turn-v3. Its input features follow Whisper's log-mel spectrogram; the math
below mirrors transformers.WhisperFeatureExtractor (Apache-2.0, as vendored in Pipecat's _whisper_features.py).
"""

import asyncio
from pathlib import Path

import numpy as np
import onnxruntime
from numpy.lib.stride_tricks import sliding_window_view

from voice.audio import low_latency_resampler

MODEL_PATH = Path(__file__).parent / "models" / "smart-turn-v3.2-cpu.onnx"
RATE = 16000
WINDOW_S = 8  # the model hears at most the last 8 seconds
PRE_SPEECH_S = 0.5  # and starts a little before the caller's first sound
WINDOW_SAMPLES = RATE * WINDOW_S

# --- Whisper log-mel features (80 mel bins, 25 ms windows every 10 ms -> 80 x 800 for 8 s) ---------------------------

N_FFT = 400
HOP = 160
N_MELS = 80


def _hz_to_mel(freq: np.ndarray) -> np.ndarray:
    """Slaney mel scale: linear below 1 kHz, logarithmic above."""
    mels = 3.0 * freq / 200.0
    high = freq >= 1000.0
    mels[high] = 15.0 + np.log(freq[high] / 1000.0) * (27.0 / np.log(6.4))
    return mels


def _mel_to_hz(mels: np.ndarray) -> np.ndarray:
    freq = 200.0 * mels / 3.0
    high = mels >= 15.0
    freq[high] = 1000.0 * np.exp(np.log(6.4) / 27.0 * (mels[high] - 15.0))
    return freq


def _mel_filters() -> np.ndarray:
    """Triangular, area-normalized (Slaney) filters, shape (N_FFT // 2 + 1, N_MELS)."""
    edges = np.array([0.0, RATE / 2], dtype=np.float64)
    lo, hi = _hz_to_mel(edges)
    centers = _mel_to_hz(np.linspace(lo, hi, N_MELS + 2))
    bins = np.linspace(0, RATE // 2, N_FFT // 2 + 1)
    slopes = centers[None, :] - bins[:, None]
    widths = np.diff(centers)
    down = -slopes[:, :-2] / widths[:-1]
    up = slopes[:, 2:] / widths[1:]
    filters = np.maximum(0.0, np.minimum(down, up))
    return filters * (2.0 / (centers[2:] - centers[:-2]))[None, :]


MEL_FILTERS = _mel_filters()
HANN = np.hanning(N_FFT + 1)[:-1]  # periodic, as torch.hann_window


def log_mel(audio: np.ndarray) -> np.ndarray:
    """Whisper input features for exactly 8 s of 16 kHz audio: float32 (80, 800), roughly in [-1, 1]."""
    x = audio.astype(np.float32)
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)  # zero mean, unit variance, as do_normalize=True
    padded = np.pad(x.astype(np.float64), (N_FFT // 2, N_FFT // 2), mode="reflect")
    frames = sliding_window_view(padded, N_FFT)[::HOP]
    power = np.abs(np.fft.rfft(frames * HANN, axis=-1)) ** 2  # (frames, bins)
    mel = np.log10(np.maximum(1e-10, MEL_FILTERS.T @ power.T))[:, :-1]  # Whisper drops the last frame
    mel = np.maximum(mel, mel.max() - 8.0)
    return ((mel + 4.0) / 4.0).astype(np.float32)


def load_session() -> onnxruntime.InferenceSession:
    """One model per process, shared by every call (the model keeps no state between predictions)."""
    opts = onnxruntime.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    opts.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    opts.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_ALL
    return onnxruntime.InferenceSession(str(MODEL_PATH), sess_options=opts, providers=["CPUExecutionProvider"])


def predict(session: onnxruntime.InferenceSession, audio: np.ndarray) -> float:
    """Probability (0-1) that the speaker has finished, from up to 8 s of 16 kHz float audio ending now."""
    audio = audio[-WINDOW_SAMPLES:]
    audio = np.pad(audio, (WINDOW_SAMPLES - len(audio), 0))  # shorter clips are padded with silence at the front
    out = session.run(None, {"input_features": log_mel(audio)[None]})[0]
    return float(np.asarray(out).reshape(-1)[0])


class TurnDetector:
    """One call's end-of-turn detector: keeps the caller's recent audio and judges each pause."""

    def __init__(self, session: onnxruntime.InferenceSession, sample_rate: int, *, threshold: float = 0.5) -> None:
        self._sess = session
        self.sample_rate = sample_rate
        self.threshold = threshold
        self._resample = low_latency_resampler(sample_rate, RATE)
        keep = int(RATE * (WINDOW_S + PRE_SPEECH_S + 2))
        self._buffer = np.zeros(keep, dtype=np.float32)  # ring of the most recent audio at 16 kHz
        self._total = 0  # 16 kHz samples received so far
        self._turn_start: int | None = None  # where the caller's current turn started (16 kHz samples)

    def push(self, pcm: bytes) -> None:
        samples = np.frombuffer(self._resample(pcm), dtype=np.int16).astype(np.float32) / 32768.0
        n = len(samples)
        if not n:
            return
        if n >= len(self._buffer):
            self._buffer[:] = samples[-len(self._buffer) :]
        else:
            self._buffer = np.roll(self._buffer, -n)
            self._buffer[-n:] = samples
        self._total += n

    def speech_started(self, at_sample: int) -> None:
        """The VAD heard the caller start (at this sample of the call's audio, at the transport's rate). The first
        start of a turn marks where the model starts listening; later ones are pauses inside the same turn."""
        if self._turn_start is None:
            at = at_sample * RATE // self.sample_rate
            self._turn_start = max(0, at - int(PRE_SPEECH_S * RATE))

    def turn_ended(self) -> None:
        self._turn_start = None

    def _segment(self) -> np.ndarray:
        start = self._turn_start if self._turn_start is not None else self._total - WINDOW_SAMPLES
        held = min(self._total, len(self._buffer))
        length = min(self._total - max(start, 0), WINDOW_SAMPLES, held)
        return self._buffer[len(self._buffer) - length :].copy() if length > 0 else np.zeros(0, np.float32)

    async def probability(self) -> float:
        """Probability that the caller has finished their turn, judged on what they said since it started."""
        segment = self._segment()
        if not len(segment):
            return 1.0
        return await asyncio.to_thread(predict, self._sess, segment)
