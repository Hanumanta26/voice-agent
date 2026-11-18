# Voice Agent Platform

Multi-tenant platform for AI phone agents (sales, support, reminders, booking, screening).
Next.js console + FastAPI backend + LiveKit voice runtime + our Jio SIP trunk.

The full plan and roadmap is in [PLAN.md](PLAN.md). **Current state: Phase 0 (Foundation).**

## What works in Phase 0

- Login with JWT in httpOnly cookies, token refresh, logout.
- Platform admin creates organizations and names their owner; can suspend and reactivate an org.
- Six org roles (OWNER, ADMIN, BUILDER, CAMPAIGN_MANAGER, DEVELOPER, VIEWER); owners and admins manage members.
- API keys per org (shown once, stored hashed, revocable), checked by `GET /v1/whoami` with `X-API-Key`.
- Audit log of admin actions.
- Console shell with an org switcher; pages for later phases show what is coming.

## Layout

```text
apps/api      FastAPI + SQLAlchemy 2 + Alembic         (working)
apps/web      Next.js 16 console                        (working)
apps/worker   Arq background jobs                       (Phase 1+)
apps/agent    LiveKit Agents voice runtime              (browser test calls)
packages/shared  Pydantic models shared by services     (Phase 1+)
infra/        docker-compose.yml, Caddy example
docs/adr/     Architecture decisions
```

## Run with Docker

```bash
cp .env.example .env            # set POSTGRES_PASSWORD, MINIO_ROOT_PASSWORD, JWT_SECRET (32+ chars)
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
docker compose -f infra/docker-compose.yml --env-file .env exec api \
  python -m app.cli create-admin --email you@company.com --password 'a-long-password'
```

Open http://localhost:3000 and sign in. API docs: http://localhost:8100/docs.

## Run for development

Needs Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node 24, and Postgres
(the compose `postgres` service is enough: `docker compose -f infra/docker-compose.yml --env-file .env up -d postgres`).

```bash
# API  (http://localhost:8100)
cd apps/api
cp .env.example .env            # DATABASE_URL, JWT_SECRET
uv sync
uv run alembic upgrade head
uv run python -m app.cli create-admin --email you@company.com --password 'a-long-password'
uv run uvicorn app.main:app --reload --port 8100

# Voice: LiveKit server (ws://localhost:7880) + agent runtime
docker compose -f infra/docker-compose.yml --env-file .env up -d livekit
cd apps/agent
cp .env.example .env            # LiveKit keys, AGENT_SECRET, DEEPGRAM / GROQ / CARTESIA keys
uv sync
uv run python -m livekit.agents start main.py --log-format colored

# Web  (http://localhost:3000)
cd apps/web
cp .env.example .env.local      # API_URL=http://localhost:8100
npm install
npm run dev
```

Port 8100 is used for the API because 8000 is often taken by the interview service on dev machines.

## Checks

```bash
cd apps/api && uv run ruff check . && uv run mypy app && uv run pytest -q
cd apps/web && npm run lint && npm run typecheck && npm run build
```

API tests use a temporary SQLite file, so they need no database. CI (`.github/workflows/ci.yml`) also
applies the migrations on a real Postgres and fails if the web client types are out of date.

## Changing the API

1. Edit models → `uv run alembic revision --autogenerate -m "..."` → review the file → `uv run alembic upgrade head`.
2. Regenerate the web client:
   `uv run python -m app.cli export-openapi > ../web/src/lib/api/openapi.json` then, in `apps/web`, `npm run gen:api`.

## Docs

- `PLAN.md`: roadmap
- `docs/api.md`: public API and webhooks for customer developers
- `docs/runbooks/inbound-calls.md`: wiring inbound calls through the office gateway
- `docs/adr/`: architecture decisions
