# Models

All three run on CPU through onnxruntime. Each is loaded once per process and shared by every call.

| File | What it does | Source | Licence |
|---|---|---|---|
| `silero_vad.onnx` | Voice activity: is the caller making speech sounds | Silero VAD v5, https://github.com/snakers4/silero-vad | MIT |
| `gtcrn.onnx` | Noise suppression on the caller's audio (`voice/denoise.py`) | GTCRN trained on DNS3, `stream/onnx_models/gtcrn_simple.onnx` from https://github.com/Xiaobin-Rong/gtcrn | MIT |
| `smart-turn-v3.2-cpu.onnx` | End of turn: has the caller finished (`voice/smart_turn.py`) | Smart Turn v3.2 (CPU, int8), https://huggingface.co/pipecat-ai/smart-turn-v3 | BSD 2-Clause, Copyright (c) 2024-2025 Daily |

SHA-256:

```
b4718df6228e7bdf1a8a435cf98f838636eb2fd331acabf86ba87c5192ebcb87  gtcrn.onnx
2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f  smart-turn-v3.2-cpu.onnx
```
