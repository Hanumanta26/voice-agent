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
voice/denoise.py        noise suppression on the caller's audio (GTCRN)
voice/smart_turn.py     end-of-turn model: has the caller finished, or only paused (Smart Turn v3.2)
voice/voicemail.py      answering-machine detection on outbound calls: phrases, the beep, an LLM tool
voice/loader.py         loads the three models once per process (voice/models/README.md: sources, licences)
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

## Hearing the caller

Each frame of caller audio goes through noise suppression, then to the VAD, the turn model and speech-to-text.

- **Noise suppression** (`NOISE_SUPPRESSION`, on by default) removes steady and street noise before anything listens,
  so noise neither pauses the agent nor turns into stray words. It costs about 7% of one CPU core per call and
  delays what the runtime hears by about 6 ms. `NOISE_SUPPRESSION_STT=false` sends speech-to-text the original audio
  (turn-taking still uses the cleaned audio).
- **Smart turn** (`SMART_TURN`, on by default): when the VAD hears a 300 ms pause, the model judges the last few
  seconds of the caller's voice. Finished (probability at or above `SMART_TURN_THRESHOLD`, 0.5): the turn ends as soon
  as speech-to-text has the words. Only a pause ("my number is 98450... 12345"): the agent waits up to
  `SMART_TURN_MAX_WAIT_S` (2 s) of silence for them to go on. Deepgram's own end of utterance no longer ends a turn,
  except when our VAD never heard the caller (very quiet speech) or is stuck hearing noise as speech. With it off,
  the turn ends after 450 ms of silence, as before.

The call's `metrics` event reports `avg_turn_model_ms` and `turns_held` (pauses the model judged as not finished).
Speech-to-speech agents (OpenAI Realtime) use neither: that model hears the raw audio and decides turns itself.

## Answering machines

On outbound calls (`voice/voicemail.py`, per agent: `voicemail.detect`, on by default), the first 30 seconds are
watched for a machine: recorded wording in English or Hindi ("leave a message", "switched off", "जिस नंबर पर",
"प्रयास करें"), a voicemail beep (a steady tone of 160 ms or more, heard on the original audio), or the LLM calling
its `voicemail_detected` tool. The agent stops talking and never replies to the recording; then it hangs up, or
(`action: leave_message`) waits for the beep or a 1.2 s pause, says `voicemail.message` and hangs up. The call ends
with the reason `voicemail` and a `voicemail` event (`via`: phrase, beep or agent); campaigns call the contact again.
Speech-to-speech agents are not watched yet.
