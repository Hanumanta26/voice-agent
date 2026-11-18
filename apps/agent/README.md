# agent

LiveKit Agents voice runtime. One job = one call: it reads `call_id` from the dispatch metadata, loads the
call's agent version from the API (`GET /v1/internal/calls/{id}/config`), runs Deepgram STT -> Groq LLM ->
Cartesia TTS as a stream, and posts the call timeline back (`POST /v1/internal/calls/{id}/events`):
`ringing` (phone calls), `answered`, one `transcript` per line, `metrics` (latency per reply), `ended` or `error`.

Outbound phone calls: the API dispatches the agent into an empty room; the agent dials `to_number` through the
LiveKit SIP trunk (`runtime/dialing.py`), waits for an answer, then talks. Busy / no answer / failures end the call
with `reason` and the carrier's `sip_status_code`.

```
main.py              AgentServer: registers as "vap-agent", prewarms Silero VAD
runtime/session.py   one call: build providers, start the session, forward events
runtime/api_client.py  internal API client + ordered event reporter
runtime/dialing.py   outbound dialling through the SIP trunk, SIP code -> outcome
runtime/latency.py   per-reply latency summary
modes/prompt_mode.py prompt mode (flow mode arrives in Phase 2)
providers/           STT / LLM / TTS builders and language mapping
```

## Run locally

```bash
cp .env.example .env     # LiveKit keys + AGENT_SECRET (same as the API), and the three provider keys
uv sync
uv run python -m livekit.agents start main.py --log-format colored
```

Needs the LiveKit server (`docker compose ... up -d livekit`) and the API running.
