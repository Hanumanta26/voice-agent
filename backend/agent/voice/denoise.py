"""Noise suppression on the caller's audio with GTCRN (ONNX, about 1 ms of CPU per 16 ms of audio).

It runs before everything that listens: VAD, end-of-turn detection and speech-to-text. Traffic, fans, a TV or a
crowded shop then no longer pause the agent or turn into stray words.

The model works at 16 kHz on 32 ms windows that move by 16 ms (STFT, square-root Hann window). Phone audio (8 kHz) is
resampled up for the model and back down after, so the rest of the runtime keeps its rate. This adds about 35 ms of
delay to what the runtime hears; the caller hears nothing different.

The model file (voice/models/gtcrn.onnx) is GTCRN trained on DNS3, MIT licensed:
https://github.com/Xiaobin-Rong/gtcrn (stream/onnx_models/gtcrn_simple.onnx).
"""

from pathlib import Path

import numpy as np
import onnxruntime

from voice.audio import low_latency_resampler

MODEL_PATH = Path(__file__).parent / "models" / "gtcrn.onnx"
MODEL_RATE = 16000
N_FFT = 512
HOP = 256
# sqrt of a periodic Hann window, for analysis and synthesis: at 50% overlap the two together add up to exactly 1.
WINDOW = (np.hanning(N_FFT + 1)[:-1] ** 0.5).astype(np.float32)


def load_session() -> onnxruntime.InferenceSession:
    """One model per process, shared by every call (each call keeps its own recurrent caches)."""
    opts = onnxruntime.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    opts.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    return onnxruntime.InferenceSession(str(MODEL_PATH), sess_options=opts, providers=["CPUExecutionProvider"])


class Denoiser:
    """Streaming noise suppression for one call. Feed 16-bit PCM at the transport's rate, get cleaned PCM back at
    the same rate. Output comes in 16 ms steps, so one call may return nothing and the next a little more."""

    def __init__(self, session: onnxruntime.InferenceSession, sample_rate: int) -> None:
        self._sess = session
        self._up = low_latency_resampler(sample_rate, MODEL_RATE)
        self._down = low_latency_resampler(MODEL_RATE, sample_rate)
        self._conv_cache = np.zeros((2, 1, 16, 16, 33), dtype=np.float32)
        self._tra_cache = np.zeros((2, 3, 1, 1, 16), dtype=np.float32)
        self._inter_cache = np.zeros((2, 1, 33, 16), dtype=np.float32)
        self._window = np.zeros(N_FFT, dtype=np.float32)  # the last 32 ms of input
        self._overlap = np.zeros(N_FFT, dtype=np.float32)  # output still being added up
        self._pending = np.zeros(0, dtype=np.float32)  # input not yet a full hop

    def process(self, pcm: bytes) -> bytes:
        samples = np.frombuffer(self._up(pcm), dtype=np.int16).astype(np.float32) / 32768.0
        self._pending = np.concatenate([self._pending, samples])
        out: list[np.ndarray] = []
        while len(self._pending) >= HOP:
            hop, self._pending = self._pending[:HOP], self._pending[HOP:]
            out.append(self._step(hop))
        if not out:
            return b""
        clean = np.clip(np.concatenate(out), -1.0, 1.0)
        return self._down((clean * 32767.0).astype(np.int16).tobytes())

    def _step(self, hop: np.ndarray) -> np.ndarray:
        self._window = np.concatenate([self._window[HOP:], hop])
        spec = np.fft.rfft(self._window * WINDOW)
        mix = np.stack([spec.real, spec.imag], axis=-1).astype(np.float32)[None, :, None, :]  # (1, 257, 1, 2)
        caches = {"conv_cache": self._conv_cache, "tra_cache": self._tra_cache, "inter_cache": self._inter_cache}
        enh, self._conv_cache, self._tra_cache, self._inter_cache = self._sess.run(None, {"mix": mix, **caches})
        frame = np.fft.irfft(enh[0, :, 0, 0] + 1j * enh[0, :, 0, 1], N_FFT).astype(np.float32) * WINDOW
        self._overlap += frame
        done = self._overlap[:HOP].copy()
        self._overlap = np.concatenate([self._overlap[HOP:], np.zeros(HOP, dtype=np.float32)])
        return done
