# Load test and alerts

## Load test

`backend/scripts/loadtest.py` drives the public API like a customer would. It needs only `httpx`:

```bash
# 1. Cheap check of the API and database under load, no phone calls
uv run --project backend/api python backend/scripts/loadtest.py --base-url https://api.example.com \
  --api-key vap_xxx --dry-run --calls 500 --concurrency 50

# 2. Real calls to your own test phones, at the number of channels Jio gave you
uv run --project backend/api python backend/scripts/loadtest.py --base-url https://api.example.com \
  --api-key vap_xxx --agent-id <uuid> --to +919876543210 --calls 30 --concurrency 5
```

Step 2 places real calls and spends trunk channels, speech and AI credits: use test numbers you control. Everyone
dialled is the same phone, so use `--concurrency 1` unless that phone can take several calls (or add several
numbers by running the script once per number).

What to look at, and what is acceptable for the Phase 5 gate:

| Measure | Where | Target |
| --- | --- | --- |
| API accept time (p95) | script output | under 500 ms |
| Calls that connected | script output | all but real busy / no-answer |
| First reply after the caller stops | call page, "latency" | about 1 s (Phase 1 gate) |
| Ended calls waiting for analysis | `vap_calls_unfinalized` | back to 0 within a minute of the last call |
| Errors | script `HTTP errors` line | none; a 429 means the org limit or rate limit (300 requests a minute per key) was hit |

Run it again after changing providers, models or the server. Keep the output in the pull request.

## Alerts

The API serves Prometheus metrics at `GET /metrics`. Set `METRICS_TOKEN` and keep the endpoint off the public
internet (Caddy should not proxy it). Scrape it as job `vap-api` and load `infra/alerts/prometheus-rules.yml`.

| Alert | Means | First thing to check |
| --- | --- | --- |
| ApiDown | Prometheus cannot reach the API | `docker compose ps`, API logs |
| BackgroundJobsStalled | A job in the worker stopped finishing (`job` label) | Worker logs (`docker compose logs worker`): an exception loop, the database is down, or the worker is not running |
| RedisDown | The API cannot reach Redis | `docker compose ps redis`; the worker cannot run without it |
| CallsStuckQueued | Calls never got past the queue | Browser calls: voice runtime running and `MEDIA_PUBLIC_URL` reachable? Phone calls: Asterisk and the `telephony` controller up (System health)? `AGENT_SECRET` the same on api and agent? |
| CallsNotFinalized | Calls end but are not analysed | `GROQ_API_KEY`, Groq status |
| WebhooksFailingForGood | A customer endpoint rejects or is down | Console, Developers, deliveries |
| WebhookBacklog | Deliveries piling up | Slow customer endpoint, or the worker is behind |
| CampaignStuck | A campaign is running but nothing is dialled | Calling hours, org call limit, SIP trunk |

Page for the first three, ticket for the rest. Tune the thresholds after the first pilot week.
