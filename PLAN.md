# Voice Agent Platform — Plan & Roadmap

_As of 2026-11-18; telephony and voice runtime updated 2026-12-14 (no LiveKit: see "Own telephony" at the end)_

We build a multi-tenant platform where any business gets an AI phone agent built to its needs: sales, support,
reminders, booking or screening. The goal is a working v1 in this new, clean repo: Next.js console, FastAPI backend,
our own voice runtime and phone switch (Asterisk), and our own Jio SIP trunk.

---

## 1. Goal and scope

### Who uses it

- **Platform admin (us):** onboard organizations, assign phone numbers, set plans and limits, watch health and usage.
- **Organization users (customers):** build and test agents, run campaigns, read call logs, pull results by API or webhook.
- **Developers at the customer:** start calls and receive results through a public REST API.

### v1 includes

- Agent builder with two modes: free prompt, and a step-by-step flow (VoxAI's flow graph).
- Outbound calls (single + campaigns) and inbound calls on an assigned number.
- Test a call in the browser before going live.
- Post-call results: transcript, recording, summary, and the fields each customer defines.
- Webhooks, REST API with API keys, call logs, usage per minute.

### v1 leaves out

A visual drag-and-drop flow canvas, self-serve signup and online payments, WhatsApp/SMS channels, and our own LLM
hosting. These go into later phases.

The interview screening service (`wow-intellect-ai-services`) stays as it is. Later it can become one agent template
on this platform.

---

## 2. Reference platforms

We copy proven product ideas, not code. Feature notes come from memory of these products as of 2026; recheck them
against their current docs before locking the design.

| Platform | Known for | What we take |
| --- | --- | --- |
| Vapi | Developer-first voice agent API, bring your own STT/LLM/TTS, tools by webhook | Assistant config as one JSON object; tool calls as webhooks; server events per call |
| Retell AI | Agent builder + conversation flow nodes, low latency, batch calls | Prompt mode and flow mode side by side; post-call analysis fields set per agent |
| Bland AI | Outbound at scale, "pathways" graph | Branching steps with conditions; campaign dialing with concurrency limits |
| Bolna | Open source, India focus, Indic voices | Hindi/Hinglish first; open stack we can study |
| Synthflow | No-code builder for non-technical teams | Templates by use case (sales, booking, support); simple wizard |
| ElevenLabs Agents | High-quality voices, knowledge base | Knowledge base upload with RAG; voice picker with preview |
| VoxAI (office box `~/Documents/voipcall`) | Our own prototype: orgs, roles, DIDs, flow-graph API, campaigns | Flow-graph schema, three call modes (`ivr` / `ai` / `ivr_ai`), results + webhook contract, read-only DB lookup, role model |

**Lessons from VoxAI to avoid:** data stored as one JSON blob, plain-text passwords, one 14k-line bot file, STT only
after the caller stops talking, no campaign scheduler.

---

## 3. Tech stack

One language per side: TypeScript for the console, Python for everything else.

| Layer | Choice | Why |
| --- | --- | --- |
| Console (web) | Next.js (App Router) + TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, React Hook Form + Zod | Modern React, fast admin screens, typed forms |
| API client | Generated from FastAPI's OpenAPI (openapi-typescript) | Front and back never drift apart |
| Backend API | FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic | Same skills as today's service; typed; auto docs |
| Database | PostgreSQL 16 + pgvector | Real tables per tenant; knowledge base vectors in the same DB |
| Queue / jobs | Redis + Arq (async workers) | Campaign dialer, retries, post-call jobs, webhook delivery |
| Events | Kafka (already on server-2) | Call events to other systems; optional per deployment |
| Voice runtime | Our own (Python): AudioSocket for phone audio, WebSocket for browser audio, Silero VAD, streaming STT → LLM → TTS with barge-in | No competitor in the call path; nothing billed per minute but the AI providers |
| Telephony | Asterisk on the office gateway, driven over ARI by our call controller; our Jio SIP trunk, plus customers' own SIP lines | Numbers we own; customers may bring their carrier |
| STT | faster-whisper (Hinglish model) on GPU; Deepgram as paid option | Free default, paid low-latency option per agent |
| TTS | Sarvam (Indic voices); Cartesia / ElevenLabs as paid options | Indian voices first; premium voices per agent |
| LLM | OpenAI / Groq / Claude via one adapter | Pick per agent on cost and latency |
| Recording | Asterisk MixMonitor on the bridge, uploaded to S3-compatible storage | To build (was LiveKit Egress) |
| Auth | FastAPI-issued JWT (access + refresh), argon2 password hashes, hashed API keys | No plain-text secrets; org-scoped keys |
| Deploy | Docker Compose, GHCR images, Caddy, GitHub Actions | Same pipeline as server-2 today |
| Observability | Structured logs, OpenTelemetry traces, per-call latency metrics | Find slow STT/LLM/TTS steps per call |
| Tooling | uv (Python), npm (JS), Ruff, mypy, ESLint, Vitest, Pytest, Playwright | Fast, standard tools |

---

## 4. Architecture

The FastAPI backend is the single source of truth. The agent runtime only loads an agent version and streams audio,
so voice and business logic stay separate.

```mermaid
flowchart TD
    console["Next.js console<br/>admins and org users"]
    customer["Customer systems<br/>REST + API key in, signed webhooks out"]
    api["FastAPI backend<br/>auth · orgs · agents · numbers · calls · campaigns<br/>knowledge base · webhooks · usage"]
    data["Data<br/>Postgres + pgvector, Redis, MinIO"]
    worker["Arq worker<br/>campaign dialer, retries<br/>post-call analysis, webhooks"]
    controller["Call controller<br/>follows Asterisk's events,<br/>bridges answered calls to the runtime"]
    asterisk["Asterisk (office gateway)<br/>SIP trunks, bridges, AudioSocket"]
    agent["Voice runtime (ours)<br/>prompt or flow, STT · LLM · TTS,<br/>barge-in, tools, RAG"]
    jio["Jio SIP trunk + customers' own SIP lines<br/>→ caller's phone"]
    providers["AI providers<br/>faster-whisper / Deepgram<br/>OpenAI / Groq, Sarvam / Cartesia"]

    console --> api
    customer <-->|REST in, webhooks out| api
    api --> data
    api -->|jobs| worker
    api -->|ring, hang up: ARI| asterisk
    worker -->|campaign calls: ARI| asterisk
    asterisk -->|events| controller
    controller -->|call progress| api
    asterisk <-->|AudioSocket audio| agent
    console <-->|browser test calls: WebSocket audio| agent
    agent <-->|config, events| api
    asterisk <-->|SIP / RTP| jio
    agent <-->|streaming| providers
```

### One outbound call, end to end

1. The API (single call) or the worker (campaign) checks the org's balance and the line's free channels, then asks
   Asterisk over ARI to ring the number on the org's line (our Jio line, or the org's own SIP line) with its number.
2. When the phone answers, the call controller bridges it with an AudioSocket leg to the voice runtime.
3. The runtime loads the agent version from the API and runs STT → LLM → TTS as a stream.
4. Steps, tool calls and transfers are sent to the API as call events while the call runs.
5. On hangup, the controller closes the call, the charge is taken from the balance, and the worker runs post-call
   analysis and delivers the webhook.

---

## 5. Core concepts and data model

Every row carries `org_id`, and every query is scoped by it. Agents are versioned so a live campaign never changes
under a customer's feet.

| Table | Holds | Key fields |
| --- | --- | --- |
| organizations | A customer company | name, plan_id, status, concurrency_limit, minutes_balance |
| users / memberships | People and their role in an org | email, password_hash, role (OWNER, ADMIN, BUILDER, CAMPAIGN_MANAGER, DEVELOPER, VIEWER) |
| api_keys | Keys for the public API | prefix, key_hash, scopes, last_used_at, revoked_at |
| phone_numbers | DIDs from our trunk | e164, org_id, inbound_agent_id, status |
| agents | An agent's identity | name, use_case, current_version_id |
| agent_versions | Frozen config of one version | mode (prompt / flow), prompt, flow_graph JSON, call_flow (ivr / ai / ivr_ai), voice, language, stt, llm, tts, tools, kb_ids, analysis_schema |
| knowledge_bases / kb_chunks | Uploaded docs for RAG | file, chunk text, embedding (pgvector) |
| tools | Actions an agent can call | type (webhook, transfer, end_call, db_lookup), config, secret_ref |
| campaigns | A batch of outbound calls | agent_version_id, from_number, schedule window, max_concurrency, retry rules |
| contacts | Leads in a campaign | phone, name, variables JSON, status, attempts, next_attempt_at |
| calls | One phone call | direction, from, to, agent_version_id, campaign_id, status, started_at, duration_s, cost |
| call_events | Timeline of a call | type (ringing, answered, step, tool_call, transfer, ended), payload, at |
| call_results | What came out of it | transcript, recording_url, summary, extracted JSON, outcome |
| webhooks / webhook_deliveries | Where results go | url, secret, events; attempts, status_code |
| usage_records | Billing | org_id, call_id, minutes, stt/llm/tts cost |

### Flow graph format (kept from VoxAI)

A list of steps. Each step has `id`, `question`, `expected_answer`, `fallback_question`, `pre_id` + `pre_tag` for
branching, `hangup`, and `{variables}` filled per contact.

```json
{
  "parameters": {
    "name": "Rohit Sharma",
    "budget": { "description": "Monthly budget", "example": "50,000" }
  },
  "flow": [
    { "id": "identity", "pre_id": null, "pre_tag": ["start"],
      "question": "Hi, am I speaking with {name}?",
      "expected_answer": "A clear yes or no.",
      "fallback_question": "Sorry, just to confirm - is this {name}?",
      "hangup": false },
    { "id": "wrong_person", "pre_id": "identity", "pre_tag": ["no"],
      "question": "Sorry, wrong number. Goodbye.", "hangup": true },
    { "id": "budget", "pre_id": "identity", "pre_tag": ["yes"],
      "question": "Great. What monthly budget are you planning?", "hangup": false },
    { "id": "closing", "pre_id": "budget", "pre_tag": ["answered"],
      "question": "Thanks {name}, our team will call you back. Goodbye!", "hangup": true }
  ],
  "call_configuration": {
    "to": "+91XXXXXXXXXX",
    "call_flow": "ivr_ai",
    "webhook_url": "https://customer.example.com/voice-webhook"
  }
}
```

Call modes:

- `ivr` — no LLM; question spoken word for word, answers matched by keyword / yes-no. Fastest.
- `ai` — LLM rewords each question naturally and reads free-form answers. Most natural, slower.
- `ivr_ai` — default. Question spoken word for word, answers read by the LLM.

Call status: `queued → ringing → in_progress → completed | call_ended | failed`. Results update after every step and
are available by `GET /v1/calls/{id}` and by webhook.

---

## 6. Feature modules

Nine modules make up v1. Each is one backend package and one console section.

| Module | What it does in v1 |
| --- | --- |
| Tenancy and access | Orgs, invites, roles, login, API keys, audit log of admin actions |
| Agent builder | Create from a template or blank; prompt mode or flow mode; voice, language and model picker; versions with publish and roll back |
| Test console | Talk to the agent in the browser (WebSocket audio to our runtime) before going live; live transcript and latency |
| Phone numbers | Admin assigns Jio DIDs to orgs; org links a number to an inbound agent |
| Calls API | `POST /v1/calls` (prompt or flow), `GET /v1/calls/{id}`, list and cancel; idempotency keys |
| Campaigns | CSV upload with variables; calling-hours window; concurrency limit; retries on no-answer/busy; pause and resume; DND list |
| Post-call analysis | Transcript, recording, summary, outcome, and fields defined per agent (JSON schema) filled by the LLM |
| Knowledge and tools | Upload PDFs/FAQs for RAG; webhook tools during the call; transfer to a human number; read-only DB lookup |
| Webhooks, logs, usage | Signed webhooks with retries; call log with filters and playback; minutes and cost per org; simple analytics |

**Agent templates at launch:** sales qualifier, appointment booking, payment reminder, feedback survey, candidate
screening.

---

## 7. Repo layout

One monorepo: a backend folder (three deployable services and one shared Python package) and a frontend folder. Small files per feature; no file over ~500 lines.

```text
voice-agent-platform/
  frontend/              Next.js console (App Router)
    app/(admin)/         platform admin pages
    app/(org)/           agents, campaigns, calls, numbers, settings
    components/          shadcn UI
    lib/api/             generated API client
  backend/
    api/                 FastAPI service
      app/api/           deps.py, v1/router.py, v1/endpoints/ (one file per resource)
      app/core/          config (the one .env), db, security, crypto, rate limits, metrics
      app/models/        SQLAlchemy tables
      app/schemas/       Pydantic requests and responses
      app/services/      business logic, billing, trunks, embeddings
      app/telephony/     ARI client, call controller, customers' SIP lines
      app/prompts/       LLM prompts and agent templates
      app/utils/         helpers (URL safety)
      app/workers/       background jobs (analysis, webhooks, dialer, retention)
      migrations/        Alembic
      tests/
    worker/              Arq jobs: dialer, retries, post-call analysis, webhooks
    agent/               our voice runtime (AudioSocket + WebSocket audio)
      runtime/           session setup, agent config loader
      modes/             prompt_mode.py, flow_mode.py (ivr / ai / ivr_ai)
      providers/         stt/, llm/, tts/ adapters
      tools/             webhook, transfer, end_call, db_lookup, rag
    shared/              Pydantic models shared by api, worker, agent
    docs/                ADRs, API guide, runbooks
    scripts/             load test
  infra/
    docker-compose.yml   postgres, redis, livekit, sip, egress, minio
    caddy/  livekit/  sip/
  .github/workflows/     lint, test, build images to GHCR, deploy
  PLAN.md                this file
```

---

## 8. Roadmap

About 16 weeks from an empty repo to general availability, with a real phone call working by the end of Phase 1.
Week counts are planning estimates for 2–3 developers, not commitments. A phase starts only after the gate above it
passes.

### Phase 0 · Foundation — est. 2 weeks

- [x] Monorepo, CI, Docker Compose (deploy-from-main waits for the server choice)
- [x] Postgres schema with Alembic; auth, orgs, roles, hashed API keys
- [x] Next.js shell: login, org switcher, empty pages for each module
- [ ] Start the Jio conversation (channel limit, commercial calling route)

**Gate:** login works end to end, and a push to main deploys by itself.

### Phase 1 · First real call — est. 3 weeks

- [x] LiveKit SIP wired to the Jio trunk and the agent runtime (outbound; shares the screening service's
  LiveKit Cloud project, trunk and 10 Jio channels)
- [ ] Prompt-mode agent; browser test call; outbound and inbound on a DID
  (done: prompt-mode agent, browser test call with Deepgram + Groq + Cartesia, outbound calls via LiveKit Cloud
  trunk `ST_itBgqnkztmzf` → office Asterisk gateway → Jio, phone numbers per org and inbound routing DID → agent;
  open: first real outbound test, gateway forwarding for inbound, see `backend/docs/runbooks/telephony.md`)
- [ ] Calls table, transcript, recording (done: calls, call events, transcript, latency; open: recording, which
  needs an internet-reachable S3-compatible bucket because LiveKit Cloud Egress cannot reach local MinIO)
- [x] Fix the LiveKit drop ~14 s into caller silence (fixed on the office gateway: calls are bridged through a
  ConfBridge mix so LiveKit always gets audio; confirm during the 10-call gate)

**Gate:** 10 test calls in a row with no drop, replies in about 1 s.

### Phase 2 · Agent builder and public API — est. 3 weeks

- [x] Agent versions (roll back with "Make live"), starter templates, mode/language/voice fields in the builder
- [x] Flow mode with `ivr`, `ai` and `ivr_ai`, using the flow-graph format above (JSON editor in the console;
  open: try it on a real call, the visual canvas stays out of v1)
- [x] Public `/v1/calls` API, signed webhooks, post-call fields per agent (idempotency keys, `{variables}`,
  cancel, summary + outcome + per-agent fields via Groq, HMAC-signed `call.completed` with retries; guide in
  `backend/docs/api.md`. Analysis and webhook delivery run in the Arq worker)

**Gate:** an outside developer places a flow call and gets results by webhook.

### Phase 3 · Campaigns and usage — est. 3 weeks

- [x] CSV upload with variables, calling-hours window, retries, DND list (consent flag per contact; the dialer runs
  in the Arq worker, `python -m app.workers`, with Redis as its queue)
- [x] Per-org concurrency limit, pause and resume, live progress
- [x] Minutes and cost per call, usage page per org (cost is an estimate from per-minute rates in the settings)

**Gate:** a 500-contact campaign runs unattended; Jio and TRAI route confirmed.

### Phase 4 · Knowledge and tools — est. 3 weeks

- [x] Knowledge base upload with RAG (PDF/txt/md/csv, chunked, searched by the agent mid-call; vectors in pgvector
  `vector(1024)` with an HNSW cosine index; OpenAI text-embedding-3 at 1024 dimensions when `OPENAI_API_KEY` is set,
  otherwise local keyword vectors)
- [x] Webhook tools during calls, transfer to a human, end-call, read-only DB lookup (secrets encrypted; transfer and
  hang-up untested on a live call)
- [x] Call analytics dashboard (connect rate, outcomes, calls per day, failure reasons)

**Gate:** the first pilot customer signs off on their agent.

### Phase 5 · Pilot and hardening — est. 2 weeks

- [ ] Two pilot customers live on real numbers (needs people and a Jio route, not code)
- [x] Load test script, alert rules, backup/restore scripts, data retention, audit log (built; **not yet run** against
  a real server: see `backend/docs/runbooks/`)
- [ ] Security review before public launch (self-review done in `backend/docs/security-review.md`, with fixes; an
  independent test is still open; dependency scan done 2026-12-03, rerun before launch)

**Gate:** general availability.

Phases 3 and 4 can run side by side with a third developer. Phase 3's gate depends on Jio, so start that conversation
in Phase 0.

---

## 9. Compliance and risks

Regulation is the biggest risk for outbound sales; settle it before campaigns go to real customers.

| Risk | Why it matters | Plan |
| --- | --- | --- |
| TRAI commercial calling rules (DLT, 140-series or approved number series, DND/NCPR, consent, calling hours) | Bulk sales calls from ordinary DIDs can get the trunk blocked and draw penalties | Talk to Jio about a commercial setup; DND scrub and consent flag per contact; calling-hours window enforced in the dialer |
| Trunk capacity | Concurrent channel limit on our Jio trunk is unknown | Ask Jio for the limit; per-org concurrency limits; global cap in the dialer |
| GPU capacity | Server-2 GPU is shared and filled up before (choppy calls) | Dedicated GPU box for STT, or paid STT for busy hours; load test before Phase 3 |
| Latency | Callers hang up if replies take over ~1 s | Streaming STT, short LLM replies, streaming TTS; measure each step per call |
| Shared Jio channels | The screening service and the platform share 10 channels on one Asterisk | Per-line channel limit (`LINES_BUSY`); move screening onto the same call control, then raise the channel count with Jio |
| Security and privacy | Recordings and phone numbers are personal data | Encrypted secrets, hashed keys, per-org isolation, retention setting, audit log |
| Cost per minute | Paid STT/TTS/LLM can exceed what customers pay | Track cost per call from day one; free stack by default |

---

## 10. Open questions (settle before Phase 0)

- [ ] Repo name, and does it live under the same GitHub org?
- [ ] Who are the first two pilot customers, and which use case do they need (sales, support, reminders)?
- [ ] Outbound or inbound first?
- [ ] Jio: concurrent channel limit, and the route for commercial calling (DLT, number series)?
- [ ] Default provider stack: free (faster-whisper + Sarvam) or paid low-latency (Deepgram + Cartesia + Groq)?
- [ ] Where does it run: server-2, the office GPU box, or a new server?
- [ ] Can we talk to the VoxAI developer about their Jio and voice tuning?
- [ ] Pricing model: per minute, per plan, or both?


---

## Own telephony (2026-12-14)

LiveKit is gone from the platform. It was a competitor in the call path (it sells agents and phone numbers) and it
billed per SIP minute on top of Jio. Now:

- **Phone switch:** Asterisk on the office gateway, which already terminates the Jio circuit. The API rings numbers
  over ARI; the call controller (`python -m app.telephony`) follows its events and bridges answered calls to the
  voice runtime over AudioSocket. Runbook: `backend/docs/runbooks/telephony.md`; config: `infra/asterisk/`.
- **Voice runtime:** ours (`backend/agent`): Silero VAD, Deepgram, Groq/OpenAI, Cartesia, OpenAI Realtime, with
  barge-in and sentence-by-sentence speech. Browser test calls use a WebSocket instead of WebRTC.
- **Our line is paid:** prepaid balance per org; price per started minute on our Jio line, AI price on every call,
  monthly rent for our numbers; prices in Admin → Billing. Trials keep their free minutes.
- **Bring your own SIP:** orgs connect their own provider in the console; calls on it carry no phone charge.

Open:
- [ ] Jio's rate and plan from the bill (service 2235346101) → set the prices
- [ ] Switch the gateway over (runbook §2–3), then 10 test calls
- [ ] Move the screening service onto the same call control; retire LiveKit Cloud
- [ ] Recording (MixMonitor on the bridge → S3)
- [ ] Online top-ups and GST invoices
- [ ] A cloud Asterisk for customers' lines (public IP, no office port forwards)
