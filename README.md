# Voice Agent Platform

Multi-tenant platform for AI phone agents (sales, support, reminders, booking, screening).
Next.js console + FastAPI backend + our own voice runtime + our own phone switch (Asterisk) on our Jio SIP trunk.

The full plan and roadmap is in [PLAN.md](PLAN.md). **Current state: Phase 5 (hardening) done.**

## What works

- **Foundation:** JWT login, organizations, six org roles, API keys, audit log, org switcher.
- **Calls:** browser test calls (WebSocket audio) and outbound/inbound phone calls through Asterisk: on our Jio line
  (paid per minute from a prepaid balance) or on a customer's own SIP line.
- **Agents:** prompt and flow modes, templates, versions with rollback, tools, knowledge base (RAG).
- **Campaigns:** CSV contacts, calling hours, retries, DND, pause/resume, dialer.
- **After the call:** post-call analysis, call analytics, signed webhooks, public calls API, usage page.
- **Hardening:** rate limits, SSRF guard, data retention, metrics, backups, load test, security review.

## Layout

```text
backend/            Everything server-side, configured by the repo-root .env
  api/              FastAPI + SQLAlchemy 2 + Alembic
    app/api/        deps.py, v1/router.py, v1/endpoints/
    app/core/       config (reads the repo-root .env), db, security, rate limits, metrics
    app/models/     SQLAlchemy tables          app/schemas/  Pydantic requests/responses
    app/services/   business logic             app/prompts/  LLM prompts, agent templates
    app/utils/      helpers                    app/workers/  background jobs
    app/telephony/  call control on Asterisk (ARI client, call controller, customers' SIP lines)
  agent/            voice runtime: AudioSocket (phone) and WebSocket (browser) audio, STT -> LLM -> TTS
  docs/             API guide, runbooks, security review, architecture decisions (adr/)
  scripts/          loadtest.py
frontend/           Next.js 16 console, configured by frontend/.env.local
infra/              docker-compose.yml, Caddy example, asterisk/ (phone switch config)
```

## Run with Docker

```bash
cp .env.example .env            # set POSTGRES_PASSWORD, JWT_SECRET, AGENT_SECRET, ARI_*, MEDIA_* and provider keys
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
docker compose -f infra/docker-compose.yml --env-file .env exec api \
  python -m app.cli create-admin --email you@company.com --password 'a-long-password'
```

Open http://localhost:3000 and sign in. API docs: http://localhost:8100/docs.

## Run for development

Needs Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node 24, Postgres and Redis
(the compose services are enough: `docker compose -f infra/docker-compose.yml --env-file .env up -d postgres redis`).

Configuration is two files: the repo-root `.env` for the whole backend (compose, API and agent all
read it) and `frontend/.env.local` for the console.

```bash
cp .env.example .env            # repo root: secrets, provider keys; DATABASE_URL must match POSTGRES_*

# API  (http://localhost:8100)
cd backend/api
uv sync
uv run alembic upgrade head
uv run python -m app.cli create-admin --email you@company.com --password 'a-long-password'
uv run uvicorn app.main:app --reload --port 8100

# Job worker (another terminal): campaign dialler, post-call analysis, webhooks, retention
cd backend/api
uv run python -m app.workers

# Voice runtime (browser calls on ws://localhost:8765/ws, phone audio from Asterisk on :9092)
cd backend/agent
uv sync
uv run python main.py

# Call controller (only with an Asterisk to talk to: ARI_URL / ARI_USER / ARI_PASSWORD)
cd backend/api
uv run python -m app.telephony

# Web  (http://localhost:3000)
cd frontend
cp .env.example .env.local      # API_URL=http://localhost:8100
npm install
npm run dev
```

### pgvector

Knowledge base vectors live in a pgvector column, so Postgres needs the `vector` extension. The Docker image
(`pgvector/pgvector:pg16`) has it. On a Postgres installed directly, install pgvector
(https://github.com/pgvector/pgvector#installation), then create it once in the database as a superuser:

```bash
psql -U postgres -d vap -c "CREATE EXTENSION IF NOT EXISTS vector"
```

API tests run on SQLite; `TEST_POSTGRES_URL=postgresql+asyncpg://...` also runs the pgvector search test against a
throwaway Postgres database (its tables are dropped).

Port 8100 is used for the API because 8000 is often taken by the interview service on dev machines.

## Checks

```bash
cd backend/api && uv run ruff check . && uv run mypy app && uv run pytest -q
cd frontend && npm run lint && npm run typecheck && npm run build
```

API tests use a temporary SQLite file, so they need no database. CI (`.github/workflows/ci.yml`) also
applies the migrations on a real Postgres and fails if the web client types are out of date.

## Changing the API

1. Edit models → `uv run alembic revision --autogenerate -m "..."` → review the file → `uv run alembic upgrade head`.
2. Regenerate the web client:
   `uv run python -m app.cli export-openapi > ../../frontend/src/lib/api/openapi.json` then, in `frontend`, `npm run gen:api`.

## Docs

- `PLAN.md`: roadmap
- `backend/docs/api.md`: public API and webhooks for customer developers
- `backend/docs/runbooks/telephony.md`: our phone switch, the Jio line, customers' own SIP lines, prices
- `backend/docs/2026-12-14-own-telephony.md`: what changed when LiveKit was removed (summary of 2026-12-14)
- `backend/docs/adr/`: architecture decisions
