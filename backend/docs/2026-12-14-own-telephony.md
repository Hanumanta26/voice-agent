# 2026-12-14: LiveKit removed; our own telephony, voice runtime and billing

Branch: `feat/own-telephony` (about 120 files, +9,500 / −3,900 lines). Not merged, not pushed.

## Why

- **LiveKit is a competitor.** It sells voice agents and phone numbers, and it sat in the middle of every call:
  SIP bridge, rooms, agent dispatch, and a hosted turn detector billed per use.
- **The carrier was already ours.** Calls went API → LiveKit Cloud → office Asterisk → Jio. LiveKit only bridged
  audio, and it billed per SIP minute on top of Jio.
- **Our line was free to customers.** Calls on our Jio line were recorded at a cost of 0, but the company pays Jio
  for every minute.
- **Customers had no way to use their own carrier.**

## Before and after

```
BEFORE  browser ──WebRTC──► LiveKit Cloud ◄── livekit-agents runtime
        API ──dispatch──► LiveKit ──SIP──► office Asterisk ──► Jio ──► phone

AFTER   (laptop / app server)                 (office server, next to the Jio line)
        web console ─► API ◄──HTTP (tunnel)─── call controller ◄─ARI events─┐
              │         │                      voice runtime ◄─AudioSocket──┤ Asterisk ──► Jio ──► phone
              │         └────── ARI: ring / hang up / transfer ────────────►┘          └─► customer's own SIP line
              └─WebSocket─► voice runtime (browser test calls)
```

## LiveKit dependencies removed

| Where | Removed | Replaced by |
|---|---|---|
| API | `livekit-api`, `services/livekit.py`, `sip_setup.py`, LiveKit tokens and dispatch | `app/telephony/` (ARI client, call controller, customer line provisioning), signed media tokens |
| Voice runtime | `livekit-agents` and its plugins (deepgram, groq, cartesia, silero), LiveKit hosted turn detector | our own runtime in `backend/agent` (below) |
| Browser | `livekit-client`, `@livekit/components-react` | `src/lib/voice/` (WebSocket + AudioWorklets) |
| Infra | `livekit` service, `infra/livekit/livekit.yaml`, `LIVEKIT_*` settings | `telephony` service, `infra/asterisk/`, `infra/edge/` |
| Docs | `runbooks/inbound-calls.md` (LiveKit SIP) | `runbooks/telephony.md`, `adr/0002-own-telephony.md` |

No LiveKit package or import is left in the code. Older planning notes (`auth_trial_plan.md`, `superadmin_plan.md`,
the Phase 1 history in `PLAN.md`) still mention it as history.

## What we built

### 1. Call control on Asterisk (API, `backend/api/app/telephony/`)

- **`ari.py`**: a small Asterisk REST Interface client. It rings numbers, hangs up, builds bridges, opens
  AudioSocket media legs, and pushes PJSIP config at runtime.
- **`__init__.py`**: ring, hang up and transfer. Legs are named after the call (`vap-<id>` phone, `vapm-<id>`
  media, `vapb-<id>` bridge, `vapt-<id>` transfer), so nothing needs to be remembered between restarts. Our Jio line
  dials Indian numbers only (`+91` and 10 digits starting 2–9).
- **`controller.py`** (`python -m app.telephony`): follows Asterisk's events.
  - When a call is answered, it bridges the phone to the voice runtime.
  - It records ringing, answered and ended: busy, no answer or dial failed from the carrier's cause code;
    user_hangup; and `media_closed` as a fallback.
  - It handles incoming calls and transfers.
  - It needs no database: it reports to the API over HTTP (`/v1/internal/telephony/*`) and sends a heartbeat.
- **`provisioning.py`**: pushes a customer's own SIP line into Asterisk (auth, AOR, endpoint, registration, IP
  match), with no reload.

### 2. Our own voice runtime (`backend/agent`)

- **Front doors (`main.py`):**
  - AudioSocket on TCP 9092 for phone audio from Asterisk (8 kHz).
  - WebSocket `/ws` on 8765 for browser test calls (16 kHz), with a short-lived signed token.
  - `/healthz` for health checks.
- **`runtime/transport.py`**: real-time paced playout in 20 ms frames, with a 60 ms lead. It can pause and resume
  (for barge-in) and drops unplayed audio when interrupted.
- **`voice/conversation.py`**: speech-to-text → LLM → text-to-speech.
  - **Turn-taking:** the VAD hears silence, then Deepgram is asked to finalize right away.
  - **Speech:** each sentence is spoken as soon as it is complete, and the next is synthesized while the current
    one plays.
  - **Barge-in:** a sound over the agent only pauses it. Words stop it for good; if there are no words within
    1.5 s, it carries on.
  - **Tool calls** run between LLM rounds.
  - **Live transcript:** caller words while they speak, agent words as they are heard.
  - **Reported end reason:** `agent_hangup`, `time_limit`, `media_lost` or `runtime_error`.
- **`voice/realtime.py`**: speech-to-speech agents on OpenAI Realtime, called directly.
- **`voice/vad.py`**: Silero VAD (ONNX model vendored in `voice/models`, MIT licence).
- **`providers/`**: our own clients for Deepgram (streaming STT), Groq/OpenAI (streaming chat with tools) and
  Cartesia (TTS).
- **Kept as they were:** prompt and flow modes, and tools (knowledge, webhooks, database, transfer, end call).

### 3. Money: our line is paid

- **Prepaid balance** per organization, in paise. A ledger (`credit_transactions`) records top-ups, call charges,
  number rent and corrections.
- **Price list** (Admin → Billing): phone line per minute on our Jio line (outbound), AI per minute on every
  answered call, number rent per month, billing step (60 s), and Jio's cost (admin only, to show the margin).
- **Before a call:** its length is capped to what the balance covers (402 `INSUFFICIENT_BALANCE` if not even one
  step). **After it:** it is charged once. Unanswered calls are free. Trial workspaces keep their free minutes.
- **Monthly job** charges number rent. **Channel limit** on our line: 10 Jio channels shared by everyone,
  `LINES_BUSY` when full.

### 4. Customers' own SIP lines (bring your own carrier)

- **Console → Phone numbers → "Connect a line":** host, port, transport, username/password or IP authentication,
  registration, number format, channels, numbers.
- **Security:** hosts must be public addresses, and passwords are encrypted and never returned by the API.
- **Billing:** calls on the customer's line pay only the AI price.
- **Default number:** each org picks the number calls show, which also decides the line they use.

### 5. Console

- **Test call and demo panels:** our WebSocket audio client with live transcript lines.
- **New pages:**
  - Org **Billing**: balance, prices, charges.
  - Org **Phone numbers**: own lines and caller number.
  - Admin **Billing**: price editor.
  - Admin org page: record a payment or correction.
- **System health:** Phone switch (Asterisk), Call controller and Our phone line, which warns while the price is ₹0.

### 6. The office server (edge)

- **Edge stack** (`infra/edge/docker-compose.yml`): call controller + phone voice runtime in Docker, host
  networking, deployed in `/home/wow/vap-edge`. Call audio stays on that machine (`127.0.0.1:9092`).
- **Asterisk changes** (additive; the screening service's LiveKit setup is untouched):
  - ARI turned on, listening only on the office network address, with the user `vap`; the sample `user/secret`
    account removed.
  - Firewall: port 8088 allowed only from the laptop.
  - Backup: `/home/wow/asterisk-backup-2026-12-14-1057.tgz`.
- **Link to the app:** the laptop opens an SSH tunnel (`scripts/dev.ps1`), and the server reaches the API at
  `127.0.0.1:18001`. The tunnel key on the server is limited to that one forward.

### 7. Running it locally

```powershell
cd D:\oct_intellect_aiservices\voice-agent-platform
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

This opens five windows: API (8001), job worker, voice runtime (browser calls), web (3000), and the tunnel to the
office server. Never run `python -m app.telephony` on the laptop: the controller runs on the server.

## Problems found and fixed today

| Problem | Cause | Fix |
|---|---|---|
| Reply 1.8 s after the caller stopped | waited for Deepgram's own pause detection | VAD silence → ask Deepgram to finalize: about 1.1 s |
| Choppy agent voice (laptop) | Windows timers: 20 ms frames went out every 30 ms, in bursts | 1 ms timer resolution, 60 ms lead, browser pre-buffer |
| Call cut mid-conversation | audio link between gateway and laptop broke (`Failed to read data from AudioSocket`) | runtime moved onto the office server; end reasons now recorded properly |
| Transcript not live | lines sent only once complete | interim caller text and word-by-word agent text |
| Agent stopped for good on any noise | every sound counted as an interruption | pause first, resume after 1.5 s without words |
| No voice on calls after the move | the server could not reach the laptop API (API on 127.0.0.1, Wi-Fi marked Public) | SSH tunnel from the laptop |

## Tests

- **API:** 145 passed. Covers the controller with a fake Asterisk, billing, own lines, inbound and transfer.
- **Voice runtime:** 30 passed. Covers VAD on a real voice sample, AudioSocket and WebSocket front doors,
  barge-in, false interruptions, live transcript and tool calls.
- **Browser end-to-end:** 24 passed, including billing and own-line screens.
- **Lint and types:** ruff, mypy, ESLint and TypeScript clean. The migration upgrades and downgrades on Postgres.
- **Live:**
  - Real Deepgram, Groq, Cartesia and OpenAI Realtime calls.
  - Browser and simulated phone legs through the whole stack.
  - Real phone calls through the gateway and Jio.

## Still open

1. **Jio's rate.** Take it from the Jio bill (service 2235346101) and set the prices in Admin → Billing (₹0 today).
2. **Gateway security.** SSH accepts a weak password from the internet, the main user has passwordless sudo, and
   Postgres, Ollama and RDP are open in the firewall. Fix before customer traffic.
3. **Smoother calls:** noise suppression (GTCRN) and the Smart Turn end-of-turn model are in the runtime, on by
   default (`backend/agent/README.md`, "Hearing the caller"). Still to do: try them on real Jio calls in Hindi and
   Hinglish (reply time, cut-offs, stray barge-ins), and a live transcript on the phone call page.
4. **Incoming calls on our numbers:** point `[from-jio]` at `vap-inbound` (runbook §2).
5. **Recording:** Asterisk MixMonitor to S3 (LiveKit Egress was never switched on).
6. **Screening service:** move it onto the same edge, then retire LiveKit Cloud.
7. **Production:** the app on a server, WireGuard instead of the SSH tunnel, a cloud Asterisk for customers' lines.

## Where to read more

- `backend/docs/runbooks/telephony.md`: setup, checks, rollback, prices
- `backend/docs/adr/0002-own-telephony.md`: the decision
- `infra/asterisk/README.md`, `infra/edge/docker-compose.yml`: config
