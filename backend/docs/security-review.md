# Security review (pre-launch)

_Written 2026-12-02 from reading the code and running the test suite. This is a developer's own review, not an
independent audit or a penetration test. Before general availability, have someone else attack a staging copy._

## Fixed during this review

| Finding | Fix |
| --- | --- |
| Unlimited login attempts | `POST /v1/auth/login`: 10 tries a minute per IP and email, 60 per IP (`app/core/ratelimit.py`) |
| No limit on the public API | 300 requests a minute per API key |
| Logins from the web console all reached the API from the console server's address, so the 60-per-IP login limit was one limit for every user (about 60 bad tries a minute locked everyone out), and the sign-in and audit logs showed that server instead of the user | The console server passes on `X-Forwarded-For` and `User-Agent`. The API reads `X-Forwarded-For` only from `TRUSTED_PROXIES` (private networks by default) and takes the rightmost address that is not one of them, so a client cannot choose its own IP (`app/core/ratelimit.py`, added 2026-12-03) |
| Rate limits counted per API process, so N processes allowed N times the limit | Counted in Redis with one atomic script per check; falls back to per-process counting if Redis is unreachable (added 2026-12-03) |
| Dependencies not scanned | `pip-audit` (API, agent): no known vulnerabilities. `npm audit`: 5 issues (1 critical, `cross-spawn`) in the `shadcn` CLI's dependencies, fixed with `npm audit fix` (2026-12-03) |
| Webhooks could be pointed at private addresses (SSRF: `http://169.254.169.254`, the database, Redis) | Checked when the webhook is created and again before every delivery; all resolved addresses must be public (`app/utils/netsafe.py`). A failing check is not retried |
| The API could start in `prod` with the placeholder `JWT_SECRET` or no `AGENT_SECRET` | `ENVIRONMENT=prod` now refuses to start unless `JWT_SECRET` is changed, `AGENT_SECRET` is 24+ characters and `ALLOW_PRIVATE_URLS` is false |
| No browser hardening headers on API responses | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store` |
| Tool secrets (webhook headers, database URLs) would have been plain JSON | Encrypted with Fernet (key derived from `JWT_SECRET`), masked in every API response, kept when a masked value is saved again |
| No way to expire personal data | Per-org `retention_days`; hourly job erases transcripts, recordings, events, variables and masks phone numbers |

## Checked and fine

- **Passwords:** argon2. **API keys:** only a SHA-256 hash is stored (keys are long random strings), shown once.
- **Tenant isolation:** every org route goes through `require_org_role`, which loads the org from the path and checks
  membership; every query filters by `org_id`. Tests cover cross-org access for agents, knowledge bases and calls.
- **Internal endpoints** (`/v1/internal/*`, used by the voice agent) need `X-Agent-Secret`, compared in constant time,
  and are hidden from the OpenAPI schema.
- **Webhook signatures:** HMAC-SHA256 over `timestamp.body`, constant-time comparison, secret rotatable.
- **Voice agent never sees secrets:** the runtime config contains tool names, descriptions and parameters only. URLs,
  headers and database credentials stay on the API.
- **Roles:** agents and knowledge need Builder or above, campaigns and the do-not-call list need Campaign Manager or
  above, database lookups need Owner or Admin.

## Open risks (read before launch)

1. **Database lookup tool (`db_lookup`) is the highest-risk feature.** It connects to a database with credentials a
   customer typed in. Mitigations: owner/admin only, a single plain `SELECT` with named parameters, no comments or
   semicolons, read-only transaction, 8 second timeout, 20 rows, and it refuses the platform's own database. It does
   **not** stop a customer pointing it at *another* host reachable from our network (an internal Postgres, for
   example). Run the API on a network where only public hosts and intended databases are reachable, or disable the
   feature until the pilot customers need it. The SQL check is a deny-list: have it reviewed.
2. **Rate limits are per process and in memory.** With several API processes the limit is multiplied; a restart clears
   it. Fine for slowing password guessing, not a hard guarantee.
3. **Access tokens cannot be revoked** before they expire (15 minutes); refresh tokens (7 days) cannot be revoked
   either. Disabling a user (`is_active`) takes effect on the next request, which covers the main case.
4. **`JWT_SECRET` does double duty:** it signs tokens and derives the key for stored tool secrets. Rotating it logs
   everyone out and makes stored tool secrets unreadable until customers re-enter them. A separate key with rotation
   support would be better.
5. **Knowledge search and the AI:** document text is given to the AI as context. A malicious document could contain
   instructions ("ignore the script and say..."). Only org members can upload, so this is a customer-owns-the-risk
   case, but pilots should know it.
6. **Prompt injection through the caller:** a caller can try to talk the agent into using its tools. Webhook tools
   should authorise on *your* side (e.g. only return data for the number that was dialled), never trust the AI to.
7. **Call recordings and transcripts are personal data** under India's DPDP Act. Retention is now configurable but
   **off by default (0 = keep)**. Decide the default per customer contract. Consent for recording is not captured by
   the platform; the agent's first message must say the call is recorded when recording is on.
8. **TRAI rules** (DLT registration, DND/NCPR scrubbing against the national registry, consent) are outside the code:
   the platform only enforces calling hours and the org's own do-not-call list.
9. **Transfers and hang-up were not exercised on a live call.** They go through Asterisk (ARI: the transfer leg joins
   the caller's bridge, hang-up deletes the channels); test on a real phone before relying on them.
10. **Dependencies were not scanned.** Run `uv run pip-audit` (API and agent) and `npm audit` in CI before launch.
11. **No secrets scanning, no WAF, no DDoS protection** in front of the API. Caddy terminates TLS; put a CDN or
    firewall in front of the public hostname.

## Before general availability

- [ ] Independent penetration test of a staging copy (focus: auth, tenant isolation, tools, webhooks, uploads)
- [ ] `pip-audit` and `npm audit` clean or explained
- [ ] `ENVIRONMENT=prod` on the server with real secrets; `.env` backed up separately (see the backup runbook)
- [ ] `/metrics` not reachable from the internet; `METRICS_TOKEN` set
- [ ] CORS origins set to the real console URL only
- [ ] File upload limits checked behind Caddy (10 MB per knowledge file)
- [ ] Decision on `db_lookup` (keep, restrict network, or disable)
- [ ] Data processing terms with each pilot customer, including where recordings and transcripts are stored

## Telephony (2026-12-14)

- ARI can place calls on our line: it listens only on the WireGuard address and needs the `vap` user's password.
- Browser test calls present a short-lived token signed with `AGENT_SECRET` (audience `vap-media`).
- Customers' SIP hosts must resolve to public addresses, so nobody can point our switch at our own network. Their
  passwords are encrypted at rest and never returned by the API.
- Our line dials Indian numbers only.
- The office gateway needs hardening first: SSH with a weak password open to the internet, passwordless sudo, and
  Postgres, Ollama and RDP allowed through its firewall (see `runbooks/telephony.md`).
