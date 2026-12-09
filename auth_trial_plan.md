# Google login, free trial and playground: implementation plan

**Implementation status, 2026-12-09.** The API, voice runtime, worker and web console implement all five phases. Public sign-up and anonymous calls default to off. The rollout and live-provider checks in section 11 are pending.

| Area | Verification |
|---|---|
| Automated checks | 121 API tests, 21 agent tests and 10 Playwright tests passed. The API suite included PostgreSQL and Redis. Frontend lint, type checking and the production build passed. |
| Migrations and limits | Applied 0012 through 0014 on a restored copy of the local PostgreSQL database. Its existing workspace became a customer. Ten concurrent admissions from one trial created one call. |
| Voice sessions | Two isolated LiveKit calls used a 30-second trial limit. The normal session and a session with its agent process killed each settled at 30 seconds. Ended calls refused their old runtime configuration. |
| Identity and demo | API tests cover Google account decisions, password linking, signed token validation, trial isolation, shared admission, quota settlement, expiry, administrative actions and demo verification failures. Browser tests cover callback state and the public and authenticated screens. |
| Voice selection | The playground includes ten locally served recordings across five Cartesia voices. Katie is the existing default. Siya, Kabir, Aarav and Skylar are provisional selections for listening review. |
| Launch dependencies | Supply the live domain and Google project owner, configure separate local and live OAuth clients, configure Turnstile and complete the real-account desktop and Android acceptance run. Confirm production provider capacity, legal pages, backup and restore before opening access. |

For a deployment, run `uv run alembic upgrade head` in `backend/api` and deploy the API, worker, agent and web console together. The API reads credentials from the settings in section 10. Local Next.js uses `frontend/.env.local` for the client ID and callback URL. Administrators can manage persisted switches at `/admin/trials`. Pausing trial and demo calls blocks new admissions and closes active public rooms. The worker retries room shutdown if LiveKit is unavailable.

### Code review, 2026-12-09

The implementation matches this plan. Three small fixes were made during the review:

| Fix | File |
|---|---|
| When the agent refuses an ended call's config, it now also closes the room. An old token could otherwise leave a visitor in an empty LiveKit room. | `backend/agent/runtime/session.py` |
| The trial end time is relabelled as UTC only when the database returns it without a time zone. | `backend/api/app/services/entitlements.py` |
| The call-limit job now writes a worker heartbeat, like the other jobs. | `backend/api/app/workers/jobs.py` |

**Changes existing customers will notice.** Tell them before deploying:
- Browser test calls and inbound phone calls now end after 20 minutes (`SIP_MAX_CALL_S`). Outbound calls already did.
- A call the agent never joins is failed after 60 seconds. One stuck in ringing is failed after `SIP_RING_TIMEOUT_S` plus 60 seconds.

### Second check, 2026-12-09: running app

| Found | Fixed |
|---|---|
| The local database (port 5432) was still at migration 0011, so `/v1/public/options`, the login page's sign-up state and every trial endpoint returned 500. | Backed up, then ran `alembic upgrade head` (now 0014). |
| Google was not configured anywhere, and the web console needed its own copy of the client ID and redirect URL, which could drift from the API's. | The API now publishes `google_client_id` and `google_redirect_url` in `/v1/public/options` once all three Google settings are set. The web console uses them, with `frontend/.env.local` only as an override. The Google button is hidden until Google is configured. Google now always shows the account chooser. |
| The demo page offered "15 free minutes" while sign-up was closed. | The link shows only when sign-up is open and Google is configured. |
| The Arq worker was not running locally, so call limits, stuck-call cleanup and trial expiry never ran. The agent had been started before the time-limit code. | Not code: start the worker and restart the agent (see below). |

Checks: 120 API tests (including the Postgres admission and Google race tests, and the Redis rate-limit tests), ruff, mypy, frontend lint and typecheck, 10 Playwright tests.

**To make Google sign-in work locally**
1. In Google Cloud, create an OAuth client of type **Web application** with redirect URL `http://localhost:3000/api/auth/google/callback`.
2. Put `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REDIRECT_URL` in the root `.env`, then restart the API (settings are read once at start).
3. Keep Redis running: each Google sign-in is checked once through Redis.
4. To let new Google users in, turn on sign-up at `/admin/trials`. Existing users can link Google with sign-up closed.
5. Run the worker: `cd backend/api && uv run python -m app.workers`. Restart the agent so it loads the call time limit.

**Google setup, 2026-12-09:** the local client is configured and the API publishes it. While the app is in Testing, only listed test users can sign in with Google. Before launch, add the home, privacy and terms links on the Branding page, create the live client with the live redirect URL, and publish the app.

### Visitor tour and sign-up, 2026-12-09

- Sign-up is switched on locally (audit log `trial.controls`).
- `/demo` is now a public tour with three tabs: a sample **Dashboard**, the starter **Agents**, and a **Playground** where visitors pick an agent, language and voice and hear the voice sample. "Start call" asks them to sign up with Google. The one-minute demo call stays available there when the demo switch and Turnstile are on.
- `/v1/agent-templates` and `/v1/agent-templates/voices` no longer need a login; they hold only starter prompts and voice names. `/v1/public/options` also returns `trial_minutes`.
- The landing page's main button is "Explore the platform". The Google button shows only while sign-up is open.
- `/admin/trials` shows minutes used against each user's credit. "Add credit and days" gives a user more minutes; "Approve as customer" unlocks phone calls and every other feature.
- Google stays in **Testing** until the live domain has a home page and privacy policy: only listed test users (up to 100) can sign in with Google until then.

**Still open:** the Google Cloud setup (step 2.1), D5 (live domain), D6 (final voices) and the unticked items in section 11.
The Postgres-only API tests are skipped without a Postgres database, so run them in CI or against the local database before launch.

Today only people we add by hand can use the app. After this work, anyone can try a short demo, sign in with Google and
test agents in a playground, within strict limits. Existing customers keep working exactly as they do now.

Build the steps in order and tick each box only when its "Done when" line is true. **Public access stays switched off
until the launch checklist (section 11) is complete.**

| Phase | Result | Estimate | Needs |
|---|---|---|---|
| 1. Limits | Trial accounts cannot overspend or reach risky features | 4 days | – |
| 2. Google login | Self-signup with an automatic trial workspace | 3 days | Phase 1, Google credentials |
| 3. Playground | Pick an agent and voice, talk, see performance | 5 days | Phase 1 |
| 4. Public demo | Landing page and a demo without login | 3 days | Phases 1 and 3, Turnstile keys |
| 5. Admin | See, extend, block and approve trials | 2 days | Phase 2 |

Invited testers can start after phase 3. The public can start after phase 5.

---

## 1. What changes in the auth system

| | Now | After |
|---|---|---|
| **Who can join** | People added by an admin or org owner | The same, plus anyone with a Google account |
| **Sign-in** | Email and password | Google, or email and password |
| **New user's workspace** | Admin creates it | Created automatically as a trial |
| **`/` without login** | Redirects to `/login` | Landing page |
| **Identity** | Email | Google's permanent user ID (`sub`) for Google; email for passwords |
| **Password** | Every user has one | Google-only users have none |
| **Platform admins** | Password | Password only; Google is refused |
| **Feature access** | Role | Role **and** plan (trial or customer) |
| **Browser test calls** | No time or count limit | Trial: limited. Customer: 20-minute cap |

**What stays the same:** our own JWTs, the httpOnly `vap_access` and `vap_refresh` cookies, 15-minute access tokens, token
versions, account lockout, roles and the sign-in log. Google only proves who the person is; we then issue our normal tokens.
We do not store any Google tokens.

### Three access levels

| | Visitor | Trial | Customer |
|---|---|---|---|
| **Login** | None | Google | Google or password |
| **Browser calls** | 2 a day, 1 min each | 15 min total over 14 days, 3 min each | By agreement |
| **Calls at once** | 1 | 1 | Org limit for phone calls |
| **Agents** | 3 demos | 5 templates, 2 of their own | Unlimited |
| **Dashboard** | Sample data | Own data | Own data |
| **Own prompt** | No | Yes, up to 4,000 characters | Yes |
| **Flow mode, knowledge** | No | No | Yes |
| **Tools** | None | `end_call` only | All |
| **Phone calls, numbers, campaigns** | No | No | Yes |
| **API keys, webhooks, team** | No | No | Yes |

---

## 2. Decisions

Defaults are used unless changed here.

| # | Question | Default | Needed by |
|---|---|---|---|
| D1 | Trial size | 15 minutes, 14 days, 3 minutes a call | Phase 1 |
| D2 | Phone calls in the trial | Blocked: strangers could spam from our Jio number | Phase 1 |
| D3 | Daily cap for all trial and demo calls | 150 minutes, about $5.40 at our $0.036/min estimate | Phase 1 |
| D4 | LiveKit project | Share the current one, with at most 2 trial and demo calls at once | Phase 1 |
| D5 | Live domain and owner of the Google credentials | **Needs an answer** | Phase 2 |
| D6 | Voices to offer | **Needs an answer:** 4–6 Cartesia voices, chosen by listening | Phase 3 |

**About D4:** a separate LiveKit project isolates customers better, but the API and agent would need to handle two sets of
credentials. The shared cap is enough to start. First check our LiveKit plan: the free one stops at 5 agent sessions at once and
1,000 agent minutes ([limits](https://docs.livekit.io/deploy/admin/quotas-and-limits/)). On that plan, upgrade or split before launch.

---

## 3. Problems found in today's code

These are harmless while we choose every user. They are not once strangers can sign up.

| # | Problem | Where | Fixed in |
|---|---|---|---|
| P1 | Browser calls have no time, count or concurrency limit | `services/calls.py` `start_test_call` | 1.2 |
| P2 | The call time limit only reaches outbound phone calls | `agent/runtime/dialing.py` | 1.3 |
| P3 | A call's LiveKit token lasts 30 minutes and starts an agent whenever its room is created. Rejoining after a hang-up can start the agent again for free, because `runtime_config` never checks that the call has ended | `services/livekit.py`, `services/calls.py` | 1.3 |
| P4 | An org owner can create a user with anyone's email and a password the owner knows. If that person later signs in with Google and we link by email, the owner can still get in | `services/tenancy.py` `add_member` | 1.4, 2.3 |
| P5 | An org owner can use webhook, database and transfer tools | `schemas/agent_tools.py` | 1.4 |
| P6 | Model names are free text, so a trial user could pick an expensive model | `schemas/agent.py` | 1.4 |
| P7 | If Redis fails, rate limits are counted per process, which is too weak for an anonymous endpoint | `core/ratelimit.py` | 4.2 |

---

## 4. Database changes

Three migrations, one per phase. Existing organizations become `CUSTOMER`, so nothing changes for them.

### 0012: plans and limits (phase 1)

| Table | Column | Notes |
|---|---|---|
| `organizations` | `plan` | `TRIAL`, `CUSTOMER` or `DEMO`; default `CUSTOMER` |
| | `trial_ends_at` | Null for customers |
| | `trial_seconds_limit` | 900 for a trial |
| | `trial_seconds_used` | Includes seconds reserved by a running call |
| `calls` | `max_duration_s` | Time limit for this call |
| | `reserved_s` | Seconds taken from the balance at the start |
| | `settled_at` | When unused seconds were returned; makes that happen only once |

### 0013: Google identities (phase 2)

| Table | Column | Notes |
|---|---|---|
| `user_identities` (new) | `user_id` | The user |
| | `provider`, `subject` | `google` and Google's `sub`; unique together |
| | `email` | Email at sign-in, for support only |
| | `trial_started_at` | One trial per Google account, even if its workspace is deleted |
| `users` | `password_hash` | Becomes nullable |

### 0014: playground (phase 3)

| Table | Column | Notes |
|---|---|---|
| `calls` | `config_overrides` | JSON: the voice and language chosen for this call |

---

## 5. Phase 1: limits

### Step 1.1: plan fields and settings
- [x] Add migration 0012 and update `models/tenancy.py` and `models/call.py`.
- [x] Add the settings from section 10 to `core/config.py` and `.env.example`.
- [x] Return `plan`, `trial_ends_at` and seconds left from the org endpoint, and `plan` in `/auth/me`.

**Done when:** the migration runs on a copy of real data and every existing org is `CUSTOMER`.

### Step 1.2: one check before every call
Create `services/entitlements.py` with `check_can_start_call(session, org, direction)`. Call it from `start_test_call`,
`start_phone_call` (also used by campaigns and the public API) and `start_inbound_call`.

For `TRIAL`, in one database transaction:
- [x] Refuse phone directions.
- [x] Refuse if the trial has expired.
- [x] Lock the org row, so two tabs cannot pass together.
- [x] Refuse if the org already has a live call.
- [x] Refuse if the total trial and demo calls, or today's minutes, are at the cap.
- [x] Reserve `min(180, seconds left)`; refuse if that is under 30.
- [x] Save the call with `reserved_s` and `max_duration_s`.

For `CUSTOMER`: keep current behaviour, and set a 20-minute limit on browser calls.

Errors contain a code and a message: `TRIAL_EXPIRED`, `TRIAL_MINUTES_USED`, `CALL_ALREADY_RUNNING`,
`TRIAL_BUSY`, `DAILY_CAP` or `PLAN_FEATURE`.

**Done when:** ten simultaneous requests from one trial start exactly one call. Test on Postgres, because SQLite ignores row locks.

### Step 1.3: end calls on time and return unused seconds
- [x] **Agent:** hang up at `max_call_s`, counted from when the call was answered. Say a short goodbye 10 seconds before.
- [x] **API:** `runtime_config` sends the call's own limit and returns 409 if the call has ended (P3).
- [x] **API:** issue 2-minute join tokens for trial and demo calls.
- [x] **API:** add `settle_call()`, which returns unused seconds and sets `settled_at`. Call it wherever a call ends:
      `_finish`, `cancel_call` and `end_from_console`. Bill in 6-second steps, as usage does now; a call that never connected is free.
- [x] **Worker:** every 30 seconds, end calls past their limit and fail calls still queued after 60 seconds. This covers an agent crash.

**Done when:** a call ends on time even if the agent process is killed, an old token cannot restart it, and reporting the
end twice returns the seconds once.

### Step 1.4: block features by plan
- [x] Add a `require_customer` dependency in `api/deps.py`. Apply it to phone calls, campaigns, numbers, knowledge, API keys,
      webhooks and adding members. Refuse trial orgs in `require_api_key` too.
- [x] Validate trial agents when they are saved **and** activated: prompt mode only, `end_call` only, no knowledge bases, allowlisted
      models and voices, 4,000-character prompt, at most 2 agents.
- [x] When a member is created with a password, set `must_change_password` (part of P4).

**Done when:** a test calls every blocked endpoint as a trial owner and gets 403 `PLAN_FEATURE`. Hidden buttons do not count.

---

## 6. Phase 2: Google login

### Step 2.1: Google setup (done by us, not code)
- [x] Create a Google Cloud project and OAuth consent screen: type **External**. (Project `voice-agents-platform`, app name "Voice Agents", publishing status Testing.)
- [x] Request only `openid`, `email` and `profile`.
- [ ] Add the home page, privacy policy and terms links.
- [ ] Create a **Web application** client with these redirect URLs:
  - `http://localhost:3000/api/auth/google/callback`
  - `https://<live domain>/api/auth/google/callback`
- [x] Put the ID and secret in `.env` only. Use separate clients for local and live. (Local client "Voice Agents local" is in the root `.env`; the live client waits for D5.)

### Step 2.2: sign-in flow

```text
Browser            Next.js                          FastAPI                  Google
   | click Google     |                                |                       |
   |----------------->| /api/auth/google/start         |                       |
   |                  | make state, nonce, PKCE;       |                       |
   |                  | keep in 10-min httpOnly cookie |                       |
   |<-----------------| redirect                       |                       |
   |-------------------------- choose account -------------------------------->|
   |<------------------------- code + state -----------------------------------|
   |----------------->| /api/auth/google/callback      |                       |
   |                  | check state, clear cookie      |                       |
   |                  |-- code, verifier, nonce ------>|                       |
   |                  |                                |-- exchange code ----->|
   |                  |                                |<-- ID token ----------|
   |                  |                                | verify, find or       |
   |                  |                                | create the user       |
   |                  |<-- our normal tokens ----------|                       |
   |<-----------------| set cookies, go to the app     |                       |
```

- [x] **Web:** add `app/api/auth/google/start/route.ts` and `callback/route.ts`.
- [x] **API:** add `POST /v1/auth/google` and `services/google_auth.py`.
- [x] Verify the ID token: Google's signature (RS256 only), issuer, audience, expiry, nonce and `email_verified`.
- [x] Take the redirect URL from settings, never from the request.
- [x] Rate-limit by IP and write every attempt to `auth_events`. Never log codes or tokens.

PyJWT and `cryptography` are already installed and can verify the token. Load Google's keys off the async event loop and cache them.

### Step 2.3: who gets signed in

Check in this order; the first match wins.

| Situation | Result |
|---|---|
| `sub` is known, account is active | Sign in |
| `sub` is known, account is disabled or a platform admin | Refuse |
| `sub` is new, email belongs to a platform admin | Refuse; use the password |
| `sub` is new, email belongs to an existing user | **Do not sign in.** Ask for the password once, then link (step 2.4) |
| `sub` and email are new, `SIGNUP_ENABLED` is true | Create user, identity and trial |
| `sub` and email are new, `SIGNUP_ENABLED` is false | "Sign-up is not open yet" |

- [x] Create the user, identity, org, owner membership and first agent in **one transaction**.
- [x] If two callbacks race, the unique `provider` + `subject` rule lets one win; the other signs in to the same account.
- [x] Give the org a random slug. Do not put the email in it.
- [x] Limit new trials to 10 per IP per day. Keep it loose: Indian mobile users often share an IP.

### Step 2.4: link an existing password account
- [x] The API returns `LINK_REQUIRED` and a signed 10-minute link token. Next.js keeps it in an httpOnly cookie.
- [x] A `/login/link` page asks for the password and calls `POST /v1/auth/google/link`.
- [x] Use the existing password check, so rate limits and lockout apply.
- [x] If `must_change_password` is set, the user must first sign in and change it.
- [x] Record `user.google_linked` in the audit log.

The link token has its own type, so it cannot be used as an access token.

### Step 2.5: handle users without a password
- [x] `sign_in`: show the same "Wrong email or password" and do not count it towards lockout.
- [x] `change_password` and admin reset: explain that the account uses Google.
- [x] Show "Google" or "Password" on the admin user page.

### Step 2.6: login page
- [x] Add "Continue with Google" above the password form.
- [x] Replace "Ask the owner to invite you" with trial text when sign-up is open.
- [x] Show clear messages for: cancelled, expired, disabled, sign-up closed.
- [x] Link to the privacy policy and terms.

**Phase 2 done when:** every row in step 2.3 has a test, existing password users can still sign in, and the flow works with a
real Google account.

---

## 7. Phase 3: playground

### Step 3.1: voices
- [x] Add a voice list in the API: id, name, gender, languages and sample URL. The D6 voices go here.
- [x] Record one short sample per voice and language, saved as static files. Listening then costs nothing.
- [x] Replace the pasted voice ID in `agent-form.tsx` with a picker. Customers can still enter a custom ID.

### Step 3.2: call with a chosen voice
- [x] Add migration 0014.
- [x] Let the test-call endpoint accept an optional voice and language, checked against the list.
- [x] Apply them in `runtime_config` for that call only. The saved agent does not change.

### Step 3.3: `/orgs/[orgId]/playground` page

```text
+----------------------------------------------------------------+
| Playground                              11:24 min left, 9 days |
+----------------------+-----------------------------------------+
| Agent    [Sales    v]|            ((( talking )))              |
| Language [Hinglish v]|       01:12 of 03:00   [End call]       |
| Voice                |-----------------------------------------|
|  > Voice A   (o)     | Agent: Hi, am I speaking with...        |
|  > Voice B   ( )     | You:   Yes, tell me.                    |
|                      |-----------------------------------------|
| [Start call]         | Reply 840 ms | LLM 310 ms | Voice 190 ms|
+----------------------+-----------------------------------------+
```

- [x] Reuse the call code in `components/agents/test-call.tsx`.
- [x] After the call, show reply time (average and 95th percentile), interruptions, transcript and summary. The `CallMetrics` table already stores the numbers.
- [x] Compare the last two calls side by side, with a 1–5 star rating kept in the browser.
- [x] Fill template placeholders such as `{name}` and `{company}` with sample values.
- [x] Handle: microphone refused, no minutes, trial expired, system busy, agent did not join.
- [x] Show a notice before the first call: speech is processed by AI providers and a transcript is saved.

### Step 3.4: trial dashboard
- [x] Show minutes left, days left and "Contact us to upgrade".
- [x] Add Playground to the menu. Mark blocked pages with a lock and an upgrade message.
- [x] Change the dashboard's "Invite your team" step to "Try the playground" for trials.

**Phase 3 done when:** a new Google user reaches their first conversation in under 2 minutes, on desktop and on an Android phone.

---

## 8. Phase 4: public demo

### Step 4.1: public pages
- [x] Change `frontend/src/proxy.ts`: `/`, `/demo`, `/login`, `/privacy`, `/terms` and their assets need no session.
- [x] Landing page: what it does, "Try the demo" and "Continue with Google". Signed-in users still go to their workspace.
- [x] Sample dashboard at `/demo`, built from fixed data in the web code and labelled "Sample data". It never calls customer APIs.

Read the Next.js guide in `node_modules/next/dist/docs/` first; `frontend/AGENTS.md` says this version differs from older ones.

### Step 4.2: demo call
- [x] Add a `DEMO` org with 3 fixed agents and 1-day retention.
- [x] Add `POST /v1/public/demo-calls`, accepting only an agent ID and a Cloudflare Turnstile token.
- [x] Verify Turnstile on the server.
- [x] Limit to 2 calls a day per visitor cookie and 10 per IP. Each call is 1 minute.
- [x] Apply the same concurrency and daily caps as trials.
- [x] **If Redis or Turnstile is down, refuse the call** (P7).
- [x] Afterwards show "Continue with Google for 15 free minutes". Visitors cannot read stored calls.

**Phase 4 done when:** a script without a valid Turnstile token cannot start a call, and clearing cookies does not bypass the IP limit.

---

## 9. Phase 5: admin

- [x] `/admin/trials`: user, sign-up date, minutes used, days left, last call.
- [x] Actions, each with a reason in the audit log: extend, block, **approve as customer**.
- [x] Switches for sign-up and the demo that work without a restart.
- [x] Today's trial and demo minutes against the cap, with an alert at 80%.
- [x] Funnel: demo call → sign-up → first call → approved.
- [x] Delete expired trials 30 days after they end, using the existing soft-delete job. Keep the identity, so the trial cannot be repeated.

**Phase 5 done when:** an admin can stop all public calls in one click.

---

## 10. Settings

| Setting | Default | Phase |
|---|---|---|
| `TRIAL_SECONDS` | 900 | 1 |
| `TRIAL_DAYS` | 14 | 1 |
| `TRIAL_MAX_CALL_S` | 180 | 1 |
| `TRIAL_MAX_LIVE_CALLS` (trial and demo together) | 2 | 1 |
| `TRIAL_DAILY_MINUTES_CAP` (trial and demo together) | 150 | 1 |
| `SIGNUP_ENABLED` | **false** | 2 |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URL` | empty | 2 |
| `DEMO_ENABLED` | **false** | 4 |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | empty | 4 |

Next.js also needs the Google client ID and redirect URL. The Google and Turnstile secrets stay in the API.

---

## 11. Launch checklist

### After every phase
- [x] `cd backend/api && uv run ruff check . && uv run mypy app && uv run pytest -q`
- [x] Agent tests pass if the agent changed.
- [x] `openapi.json` and the web types are regenerated.
- [x] `cd frontend && npm run lint && npm run typecheck && npm run build`
- [x] Playwright tests pass.

### Before opening to the public
- [ ] Password login, customer browser calls, phone calls, campaigns and the API still work.
- [x] A forged, expired, wrong-audience or wrong-nonce Google token is refused.
- [x] A callback with a missing or reused `state` is refused.
- [x] Google login cannot take over an existing password account or an admin.
- [x] A trial user cannot read another org's data or use a blocked feature.
- [ ] Minutes stay correct after a refresh, a closed tab, two tabs and an agent crash.
- [x] Both daily cap and off switch stop new calls.
- [ ] Our LiveKit, Deepgram, Groq and Cartesia plans can carry 150 extra minutes a day.
- [ ] Privacy policy and terms are live.
- [ ] Database backup taken and restore tested.

### Rollout
1. Deploy with both switches off. Check existing customers.
2. On staging, open sign-up to 5–10 invited testers.
3. Turn on `SIGNUP_ENABLED` on live. Watch cost for 3 days.
4. Turn on `DEMO_ENABLED`.

**If something goes wrong:** turn both switches off. That stops new sign-ups and demo calls; block existing trials from the
admin page, or set `TRIAL_MAX_LIVE_CALLS=0`. Do not reverse migration 0013 once Google users exist, because they have no password.

---

## 12. Not in this plan

Online payments and paid plans (see `superadmin_plan.md`; its 60-minute trial is replaced by 15 here), trial phone calls, other
logins (Microsoft, OTP), email invitations and automatic upgrades.


## Free credit and admin controls, 2026-12-09

- [x] Free credit for new sign-ups is set on /admin/trials (minutes and days); `trial_controls.signup_seconds/signup_days` override `TRIAL_SECONDS`/`TRIAL_DAYS` (migration 0015). Existing workspaces keep what they were given.
- [x] Google sign-up keeps the name and photo (`users.avatar_url`), names the workspace "<first name>'s workspace", and records the credit given in the `trial.started` audit row.
- [x] Admin actions per user: add or take back minutes and days (`credit`; `extend` still accepted), block (ends live calls), unblock, approve as customer. Credit cannot go below minutes used.
- [x] `GET /v1/admin/trials/{org_id}/history` lists sign-up, credit, block, unblock and approve, with who did it and why.
- [x] Trials table: name, email, Google badge, credit bar, days left, calls, last sign-in, status, search.
- [x] Users see "Free credit: m:ss of N minutes left" with days left, and a clear message when it runs out.
- Later: subscriptions and self-serve top-up (not in scope now).
