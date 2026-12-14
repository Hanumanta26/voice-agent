# agent

Our voice runtime. It talks on two kinds of calls:

- **Phone calls.** Asterisk rings the number (the API and the call controller drive it). When the phone answers,
  Asterisk opens an AudioSocket connection to us (TCP, port 9092), sends the call id, then streams 8 kHz audio
  both ways.
- **Browser test calls.** The console opens a WebSocket to `/ws` (port 8765), sends the call token the API gave
  it, then streams 16 kHz audio both ways. Text messages carry state and transcripts for the UI.

For each call the runtime loads the agent version from the API (`GET /v1/internal/calls/{id}/config`), runs the
conversation, and posts the timeline back (`POST /v1/internal/calls/{id}/events`): one `transcript` per line,
`step` / `tool` / `transfer` events, and `metrics` (reply time per turn). Browser calls also post `answered` and
`ended`; for phone calls the call controller records those from Asterisk.

```
main.py                 the two front doors: AudioSocket (phone) and WebSocket (browser)
runtime/session.py      one call: config, conversation, time limit, following the platform's end of the call
runtime/transport.py    AudioSocket and WebSocket audio, real-time paced playout that barge-in can cut short
runtime/api_client.py   internal API client + ordered event reporter
runtime/latency.py      per-turn latency summary
voice/conversation.py   STT -> LLM -> TTS: turn-taking, barge-in, sentence-by-sentence speech, tool calls
voice/realtime.py       speech-to-speech agents (OpenAI Realtime)
voice/vad.py            Silero VAD (ONNX model in voice/models)
providers/              Deepgram (STT), Groq/OpenAI (LLM), Cartesia (TTS), and the builders
modes/                  prompt mode, flow mode (flow_engine.py is the pure state machine)
tools/                  knowledge search, webhook/database tools (run on the API), transfer, end call
```

## Run locally

```bash
uv sync
uv run python main.py
```

Reads the repo-root `.env`: `API_URL`, `AGENT_SECRET`, and the provider keys (`DEEPGRAM_API_KEY`, `GROQ_API_KEY`,
`CARTESIA_API_KEY`, `OPENAI_API_KEY` for speech-to-speech agents). Ports: `AUDIOSOCKET_PORT` (9092) and
`MEDIA_WS_PORT` (8765). The API's `MEDIA_PUBLIC_URL` must point browsers at `ws://<this host>:8765/ws`, and
`MEDIA_AUDIOSOCKET_ADDR` must be `<this host as Asterisk reaches it>:9092`.

Health: `GET http://<host>:8765/healthz`.
