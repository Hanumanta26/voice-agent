"""Voice activity detection with the Silero VAD model (ONNX, runs on CPU in well under a millisecond per window).

The model file (voice/models/silero_vad.onnx) is Silero VAD v5, MIT licensed: https://github.com/snakers4/silero-vad
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime

from voice.audio import to_float

MODEL_PATH = Path(__file__).parent / "models" / "silero_vad.onnx"

# Per sample rate: (window, context) in samples, as the v5 model expects.
WINDOWS = {8000: (256, 32), 16000: (512, 64)}


def load_session() -> onnxruntime.InferenceSession:
    """One model per process, shared by every call (each call keeps its own recurrent state)."""
    opts = onnxruntime.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    opts.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    return onnxruntime.InferenceSession(str(MODEL_PATH), sess_options=opts, providers=["CPUExecutionProvider"])


@dataclass
class VadEvent:
    kind: str  # "start" | "end"
    at_sample: int  # position in the call's audio where speech started or ended


class Vad:
    """Turns audio into speech start / end events.

    Speech starts after `min_speech_ms` of voice above `activation`, and ends after `min_silence_ms` below
    `deactivation`, so a cough does not count as speech and a short pause does not end it.
    """

    def __init__(
        self,
        session: onnxruntime.InferenceSession,
        sample_rate: int,
        *,
        activation: float = 0.5,
        deactivation: float = 0.35,
        min_speech_ms: int = 120,
        min_silence_ms: int = 450,
    ) -> None:
        if sample_rate not in WINDOWS:
            raise ValueError("Silero VAD runs at 8 or 16 kHz")
        self._sess = session
        self.sample_rate = sample_rate
        self._window, self._context_size = WINDOWS[sample_rate]
        self._sr = np.array(sample_rate, dtype=np.int64)
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, self._context_size), dtype=np.float32)
        self._pending = np.zeros(0, dtype=np.float32)
        self._activation, self._deactivation = activation, deactivation
        self._min_speech = sample_rate * min_speech_ms // 1000
        self._min_silence = sample_rate * min_silence_ms // 1000
        self.speaking = False
        self.probability = 0.0
        self._samples = 0  # samples processed so far
        self._run = 0  # samples in the current run above (or below) the threshold
        self._run_start = 0

    def _infer(self, window: np.ndarray) -> float:
        x = np.concatenate([self._context, window.reshape(1, -1)], axis=1)
        out, self._state = self._sess.run(None, {"input": x, "state": self._state, "sr": self._sr})
        self._context = x[:, -self._context_size :]
        return float(out.item())

    def push(self, pcm: bytes) -> list[VadEvent]:
        events: list[VadEvent] = []
        self._pending = np.concatenate([self._pending, to_float(pcm)])
        while len(self._pending) >= self._window:
            window, self._pending = self._pending[: self._window], self._pending[self._window :]
            p = self.probability = self._infer(window)
            start = self._samples
            self._samples += self._window
            if not self.speaking:
                if p >= self._activation:
                    if self._run == 0:
                        self._run_start = start
                    self._run += self._window
                    if self._run >= self._min_speech:
                        self.speaking, self._run = True, 0
                        events.append(VadEvent("start", self._run_start))
                else:
                    self._run = 0
            else:
                if p < self._deactivation:
                    if self._run == 0:
                        self._run_start = start
                    self._run += self._window
                    if self._run >= self._min_silence:
                        self.speaking, self._run = False, 0
                        events.append(VadEvent("end", self._run_start))
                else:
                    self._run = 0
        return events
