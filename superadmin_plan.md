# Super Admin Plan: Voice Agent Platform

> Status (2026-12-03): **Phases A and B are built** (see "Build status" at the end). Billing (C–E) waits on the
> decisions in section 10.
> Scope: the platform owner's console for monitoring the calling service and running subscription billing.
> Reference: the Industry Insights super admin (`D:\Global_Analystics\Industry_Insights`). We reuse its patterns (health,
> Org 360, sessions, impersonation, audit, LLM usage) and add what a calling business needs: live call
> operations, call quality, telephony health, provider costs, and plans, wallets and invoices.

---

## 1. Who the super admin is and what they need to answer

The super admin runs the business, not one customer's agents. Each screen below exists to answer one of
these questions quickly:

| # | Question | Screen |
|---|---|---|
| 1 | Is the platform up right now? Are calls connecting? | Command Center, Health |
| 2 | Who is on a call right now, and is anyone stuck or abusing capacity? | Live Calls |
| 3 | Do the calls sound good (fast replies, no dead air, no drops)? | Call Quality |
| 4 | Is the trunk or carrier healthy? Are our numbers being flagged as spam? | Telephony |
| 5 | Is a provider (STT, LLM or TTS) down, slow or costing too much? | Providers |
| 6 | Which customers are growing, at risk, or over their limits? | Tenants, Org 360 |
| 7 | How much money do we make, and what margin do we keep per minute? | Revenue, Usage & Margin |
| 8 | Who owes us money, and whose payment failed? | Billing (Invoices, Payments, Dunning) |
| 9 | Is anyone breaking calling rules (DND, calling hours, fraud)? | Compliance & Abuse |
| 10 | Who changed what? | Audit log |

---

## 2. What we already have to build on

| Existing piece | Where | Used for |
|---|---|---|
| `User.is_platform_admin` and the `PlatformAdmin` dependency | `backend/api/app/api/deps.py` | Guard for every `/v1/admin/*` route |
| Org status, concurrency limit, retention | `models/tenancy.py` | Tenant controls |
| `AuditLog` (`org_id` may be null for platform actions) | `models/tenancy.py` | Platform audit viewer |
| `Call` statuses (QUEUED, RINGING, IN_PROGRESS, COMPLETED, CALL_ENDED, FAILED), `end_reason`, `duration_s` | `models/call.py` | Live calls, connect rate, failure reasons |
| `CallEvent` (the agent sends a `metrics` event: EOU, LLM TTFT, TTS TTFB, average reply ms) | `agent/runtime/latency.py` | Call quality, for the first time across orgs |
| `UsageRecord` (minutes, STT, LLM, TTS and telephony cost per call) | `models/usage.py` | Our cost, and the minutes we bill from |
| Cost rates in settings (`cost_*_per_min`) | `core/config.py` | Move into the database (section 7) |
| `/metrics` (live calls, calls stuck in queue, unfinalized calls, job heartbeat) and Prometheus rules | `core/metrics.py`, `infra/alerts` | Health and alerts |
| Phone number pool (admin) | `endpoints/phone_numbers.py` | Telephony screen |
| Campaigns and contacts | `models/campaign.py` | Campaign view across orgs |
| Webhook deliveries | `models/webhook.py` | Integration health |

Gaps: nothing aggregates across orgs, there are no billing tables, latency is stored only as one event per call (it
can't be queried in aggregate), there is no way to cancel logins early, no login audit, and no daily rollups.

---

## 3. Super admin console: screens and what each one shows

Navigation (`ADMIN_NAV`, grouped):

```
Monitor   : Command Center | Live Calls | Call Quality | Telephony | Providers | Alerts
Customers : Tenants | Users | Campaigns
Money     : Revenue | Plans | Subscriptions | Wallets | Invoices & Payments | Usage & Margin
Govern    : Compliance & Abuse | Audit log | Settings
```

### 3.1 Command Center (the home page)
Top row of KPI tiles. Each shows the value, the change against the same period last week, and a small trend line:
- **Calls now / capacity**: live calls across all orgs against the sum of concurrency limits and the trunk channel limit.
- **Calls today**, **Minutes today**, **Answer rate today** (outbound connected / dialled).
- **Failure rate (1h)**: FAILED / all finished calls.
- **p95 reply latency (1h)**: the "does it feel human" number. Target under 1.2 s.
- **MRR**, **Revenue this month**, **Gross margin % this month**.
- **Orgs at risk**: wallet nearly empty, quota above 90%, payment failed, or failure rate above 3x normal.

Below the tiles:
- A 24-hour stacked chart of calls by outcome (completed, ended early, failed, no answer).
- An incident strip: alerts firing now (from section 3.6).
- Top 10 orgs by minutes today, with a "change against usual" column, so spikes stand out.

### 3.2 Live Calls
A live table across every org (polls every 5 s, or uses SSE later):
- org, agent, direction (WEB, IN, OUT), status, from/to (masked to the last 4 digits), how long it has been in its current state, campaign, LiveKit room.
- Highlights: queued for more than 30 s (the agent never joined), in progress for more than 30 min (runaway call), and orgs at their concurrency limit.
- Actions: **Hang up** (deletes the LiveKit room; asks for a reason; written to the audit log), **Open call**, **Pause org's campaigns**.
- A side panel showing concurrency per org against its limit, and trunk channels in use.

### 3.3 Call Quality
Filters: date range, org, agent, direction, provider. Shown as p50, p95 and over-time charts:
- **Latency:** end-of-utterance delay, LLM time to first token, TTS time to first byte, total reply time. We need
  to store these per call (section 6).
- **Agent join time:** QUEUED to IN_PROGRESS for web and inbound calls.
- **Conversation health:** turns per call, interruptions (barge-ins), dead-air seconds, share of calls ended by
  the caller within 10 s (a sign of a bad opening or robotic voice), transfer success rate.
- **Outcome mix:** COMPLETED, CALL_ENDED and FAILED, failures by `end_reason`, and `CallResult.outcome` across all orgs.
- **Worst agents list:** agents with the highest p95 latency or failure rate, with a link to the agent and the org.

### 3.4 Telephony
For our own SIP trunk to the Jio gateway, and later other carriers:
- Trunk status (registered or up), channels in use against the limit, calls per second.
- **Telecom KPIs:** ASR (answer-seizure ratio), ACD (average call duration), post-dial delay, and SIP
  response codes (486 busy, 480 unavailable, 404, 503) over time. A sudden rise in 503s means a carrier problem.
- **Number health (per DID):** assigned org and agent, calls in and out over 7 days, answer rate, short-call share, and
  a "possibly spam-flagged" warning (outbound answer rate drops sharply while calls are still being dialled). Actions: rest the number, reassign it, release it.
- Pool: free, assigned and reserved counts, and assignment history.

### 3.5 Providers (STT, LLM, TTS)
One card per provider and model in use:
- Calls using it, error rate, timeouts, p95 time to first token or byte, status (green, amber, red).
- Cost per minute that we model, against the bill for the month (reconciled by hand from invoices for now).
- Which orgs use which voice and model, so we know who is affected when a provider has an incident.

### 3.6 Alerts
Built on the existing Prometheus rules, plus database rules evaluated by the job loop:
- **Platform:** job loop stopped, calls stuck in the queue, unfinalized calls, the API returning 5xx errors, LiveKit not responding.
- **Quality:** p95 reply above 2 s for 10 min, failure rate above 10% for 10 min, SIP 503 spike.
- **Business:** org wallet below its threshold, quota at 80% and at 100%, payment failed, sudden 5x spike in an org's minutes.
- An alert history with "acknowledged by" and "resolved at". Notifications by email first; Slack or WhatsApp webhook later.

### 3.7 Tenants (list) and Org 360
List: name, plan, status (trial, active, past due, suspended, cancelled), MRR, minutes this month against what the plan includes,
wallet balance, failure rate over 7 days, last call, created. Search, filter and export to CSV.

**Org 360** (`/admin/orgs/[id]`), with tabs:
- **Summary:** plan, renewal date, MRR, lifetime revenue, balance, health score (section 5.4), owner contact, internal notes.
- **Usage:** minutes per day, calls by direction, campaigns running, concurrency peaks against the limit.
- **Quality:** the same charts as 3.3, filtered to this org.
- **Billing:** subscription, invoices, payments, wallet ledger, credit notes.
- **Members**, **Agents** (version, voice and model, calls, p95), **Numbers**, **API keys and webhooks** (delivery success %).
- **Audit:** this org's audit log.
- **Actions:** change plan, add credit, set limits (concurrency, monthly minutes, retention), feature flags,
  suspend or reactivate, impersonate the owner, soft delete.

### 3.8 Users
Every user across all orgs: email, orgs and roles, platform admin, last login, active or locked.
Actions: disable or enable, reset password (temporary password that must be changed on login), unlock, force logout, grant or revoke
platform admin (blocked for the last admin and for yourself), impersonate.

### 3.9 Campaigns (across orgs)
Running, paused and scheduled campaigns: org, contacts total, dialled and remaining, answer rate, dials per minute.
Actions: pause or resume (the emergency brake for abuse or a carrier problem).

### 3.10 Revenue
- **MRR** and **ARR**, and **net new MRR** split into new, expansion, contraction and churn.
- **Usage revenue:** overage and wallet top-ups this month.
- **ARPA**, **logo churn %**, **revenue churn %**, **trial to paid conversion %**, **average days to the first live call**.
- **Accounts receivable:** money owed by age (0–30, 31–60, over 60 days) and total failed payments.
- **Prepaid liability:** the total unused wallet balance. That money is owed to customers as minutes, not yet earned.

### 3.11 Usage & Margin (unit economics)
For each org, plan and day: billable minutes, **revenue per minute**, **cost per minute** (STT, LLM, TTS,
telephony and LiveKit), **gross margin %**. Shows:
- the orgs with negative or thin margin (expensive voices or models on cheap plans),
- cost split by component (to see where it pays to switch TTS or LLM),
- web test minutes (not billed, but they cost us money). Watch for abuse.

### 3.12 Compliance & Abuse
India outbound rules (TRAI) and fraud signals:
- Calls outside allowed hours (we enforce a 09:00–21:00 local time window; the screen lists blocked attempts).
- DND (Do Not Disturb registry) checks: contacts on the DND list and calls blocked because of it.
- Opt-outs recorded during calls ("don't call me") and honoured.
- Fraud and abuse: short-call share above 60%, very high dialling rate, repeated calls to the same number, international or premium destinations
  (blocked by default), new orgs with sudden heavy usage.
- Recording and consent: orgs with recording on, and whether a consent line plays at the start of the call.
- Actions: pause campaigns, lower concurrency, suspend the org. Each requires a reason and is audited.

### 3.13 Audit log
Every platform action and org action, filtered by org, actor, action, date and impersonated (yes or no). Includes
login events (success, failure, lockout). Exports to CSV.

### 3.14 Settings
- Default STT, LLM, TTS and voice for new agents. The models and voices allowed on each plan.
- **Cost rates** (our cost per minute for each component; moved out of env into the database, with env as the fallback).
- **Price rates** (what we charge; set per plan, see section 4).
- Default limits for new orgs, trial length and trial minutes.
- Agent templates (moved into the database), calling-hours window, DND list provider.

---

## 4. Subscription billing design

### 4.1 Model: subscription with included minutes, overage charges and an optional prepaid wallet
Voice is metered, so pure flat pricing loses money on heavy users. The usual pattern in our market (Vapi,
Retell, Bland, and Indian CPaaS providers) is a **plan fee with included minutes, plus a per-minute charge after that**. In India,
**prepaid credits** are often preferred because they limit credit risk.

| Plan | Price / month | Included minutes | Overage per min | Concurrency | Numbers | Features |
|---|---|---|---|---|---|---|
| Trial | 0 for 14 days | 60 | not allowed | 1 | 0 (web calls only) | web test, 1 agent |
| Starter | e.g. INR 4,999 | 1,000 | INR 6 | 2 | 1 | inbound and outbound, knowledge |
| Growth | e.g. INR 19,999 | 5,000 | INR 5 | 10 | 5 | + campaigns, API, webhooks |
| Enterprise | custom | custom | custom | custom | custom | + SSO, dedicated trunk, SLA |

The numbers are only examples. Plans are rows in the database, editable in **Plans**, and every subscription keeps a copy of the
plan's terms as they were when it was signed, so a later price change doesn't rewrite existing contracts.

### 4.2 Billing mode per org
- **Postpaid (card or mandate):** the plan fee is charged at the start of the period, and overage is invoiced at the end.
- **Prepaid wallet:** the plan fee and overage come out of the wallet balance. Calls are blocked when the balance can't cover
  the minimum (for example 5 minutes). Auto top-up is optional.
- Enterprise: manual invoices (bank transfer), net 30.

### 4.3 How a minute is billed
1. The call ends, and `UsageRecord` is written (this already happens, with our cost).
2. **Rating:** add the price fields: `billable_minutes`, `price_per_min` (0 if the minute is within the included allowance),
   `amount`, `rated_at`, `subscription_id`, `period`. Rating happens at call finalization, so the balance updates in real time.
3. Prepaid: a debit row goes into `wallet_ledger`. Postpaid: the amount adds to the period's overage.
4. Period close (a job): an invoice for plan fee + overage, with GST at 18% (CGST and SGST, or IGST, depending on the state). The included minutes reset.
5. Rules: round up to the next 6 seconds (already done), set a minimum per connected call (optional), don't bill web test calls (but keep their cost), and
   don't bill failed or never-connected calls.

### 4.4 Limits enforced when a call starts
At the call, campaign and inbound entry points, check in this order:
1. Org status is active (not suspended, cancelled, or past due beyond the grace period).
2. Concurrency is below the plan's limit (this already exists as `concurrency_limit`; it would now come from the plan, with an admin override).
3. The plan allows the feature (outbound, campaigns, API).
4. Minutes: in the included allowance, OR overage is allowed and below the spending cap, OR the wallet balance covers the minimum.
5. Calling hours and DND (outbound only).

A refused call returns a clear reason code (`QUOTA_EXCEEDED`, `INSUFFICIENT_BALANCE`, `PLAN_FEATURE`, `OUTSIDE_HOURS`)
that is shown to the customer and counted on the super admin screens.

### 4.5 Subscription states and dunning (chasing failed payments)
```
trialing -> active -> past_due -> (grace 7 days) -> suspended -> cancelled
                 \-> cancelled (at period end)          ^ payment received -> active
```
- Payment fails: email on days 0, 3 and 6, with automatic retries. Day 7: suspend outbound (inbound keeps working, so we don't
  drop their customers' calls). Day 30: cancel, and data retention applies.
- A trial that ends without payment becomes `expired`. Calls are blocked and data is kept for 30 days.

### 4.6 Payments
- **Razorpay** for India (cards, UPI, netbanking; UPI Autopay or e-mandate for recurring charges).
  **Stripe** later for customers outside India. Both go through a `PaymentProvider` interface.
- Payment events arrive by webhook (signature checked, idempotent), and the payment-state rules live in our database. The gateway is
  only a payment channel. We own subscription state, so plans and limits work the same whichever gateway is used.
- Invoices: a GST-compliant PDF (GSTIN, HSN/SAC 998319 or 998422; to confirm with the accountant), numbered in sequence per financial year.

### 4.7 Super admin billing actions (all audited, with a reason)
Change plan (upgrade now with a pro-rated charge; downgrade at period end), add free credit or minutes, issue a credit note or refund,
extend a trial, waive an invoice, set a custom price for an org, mark a manual payment as received, pause billing.

---

## 5. Metric definitions (one definition, used on every screen)

### 5.1 Calls
- **Connected call:** reached IN_PROGRESS.
- **Answer rate (outbound)** = connected / (connected + no answer + busy + failed after dialling).
- **Failure rate** = FAILED / finished calls (excludes calls the caller hung up).
- **Early hangup** = connected calls under 10 s, ended by the caller.
- **ACD** = average `duration_s` of connected calls.

### 5.2 Latency
- **Reply latency** per turn = EOU delay + LLM time to first token + TTS time to first byte (already defined in `LatencyTracker`).
- Platform p50 and p95 are calculated over **turns**, not averages of per-call averages. We need to store turn values or histograms (section 6).

### 5.3 Money
- **MRR** = sum of active subscriptions' monthly plan fees (annual plans divided by 12). Overage is not MRR.
- **Revenue for the month** = invoiced plan fees + overage + wallet debits (counted when the minutes are used, not when the wallet is topped up).
- **Gross margin** = (revenue − provider cost) / revenue, per minute and per org.

### 5.4 Org health score (0–100)
A weighted mix of: usage trend (minutes this week against the average of the last 4 weeks), failure rate, p95 latency, payment status,
wallet runway in days, and days since the last live call. Below 50, the org appears in "Orgs at risk".

---

## 6. Data model changes

| Table | New or changed | Key columns |
|---|---|---|
| `users` | changed | `token_version`, `must_change_password`, `last_login_at`, `failed_logins`, `locked_until` |
| `organizations` | changed | `deleted_at`, `features` JSON, `notes`, `billing_mode`, `gstin`, `billing_address`, `calling_tz` |
| `audit_logs` | changed | `ip`, `impersonator_id`, `reason` |
| `auth_events` | new | user, email tried, ok/fail, ip, user agent, at |
| `call_metrics` | new | call_id, org_id, turns, reply_ms p50/p95, eou/llm/tts p50, interruptions, dead_air_s, agent_join_ms, sip_code, stt/llm/tts provider and model |
| `org_daily_stats` | new (rollup) | org, day, calls by status and direction, minutes, cost, revenue, p95 reply, failures |
| `plans` | new | code, name, price, interval, included_minutes, overage_price, concurrency, max_numbers, features, allowed models and voices, active |
| `subscriptions` | new | org, plan, terms copy, status, period start and end, trial end, cancel at period end, gateway ids |
| `wallets` / `wallet_ledger` | new | org balance; ledger rows (top-up, call debit, credit, refund, adjustment) with a running balance |
| `usage_records` | changed | `billable`, `price_per_min`, `amount`, `subscription_id`, `period`, `rated_at` |
| `invoices` / `invoice_lines` | new | number, org, period, subtotal, GST split, total, status (draft, open, paid, void), pdf url |
| `payments` | new | invoice or top-up, gateway, gateway id, amount, status, raw event |
| `billing_events` | new | incoming webhook log (idempotency key, signature verified, processed at) |
| `platform_settings` | new | key, JSON value, updated by, updated at |
| `alerts` / `alert_events` | new | rule, severity, org (optional), fired at, acknowledged by, resolved at |
| `dnd_blocks` / `opt_outs` | new | number hash, source, org, at |

Rollup: the job loop writes `org_daily_stats` every 5 minutes for today, with a final pass after midnight. All dashboards
read from the rollups, never by scanning `calls` across all orgs.

The agent change: on `metrics`, send per-turn values (or fixed histogram buckets), interruption count and dead-air time, so the API
can fill `call_metrics`. Capture the SIP code and the reason for hangup in `end_reason`.

---

## 7. API surface (all under `/v1/admin`, `PlatformAdmin` only, own rate limit)

```
GET  /overview                         Command Center tiles and charts
GET  /health                           dependency checks (DB, Redis, LiveKit, SIP trunk, STT/LLM/TTS, job loop)
GET  /live-calls                       live calls across orgs
POST /calls/{id}/hangup                force hang-up (reason)
GET  /calls                            calls across orgs (filters); GET /calls/{id} (transcript view audited)
GET  /quality                          latency, outcomes, worst agents
GET  /telephony                        trunk, SIP codes, ASR/ACD; GET /telephony/numbers/health
GET  /providers                        per-provider status, error rate, latency, cost
GET  /alerts  POST /alerts/{id}/ack
GET  /orgs    GET /orgs/{id}/overview  PATCH /orgs/{id}  POST /orgs/{id}/suspend|reactivate  DELETE /orgs/{id}
GET  /users   GET /users/{id}  POST /users/{id}/disable|enable|reset-password|unlock|logout|impersonate
PUT  /users/{id}/platform-admin
GET  /campaigns  POST /campaigns/{id}/pause|resume
GET  /revenue    GET /margin
GET|POST|PATCH /plans
GET  /subscriptions  POST /orgs/{id}/subscription (change plan)  POST /orgs/{id}/credits
GET  /invoices  POST /invoices/{id}/void|mark-paid  GET /invoices/{id}/pdf
GET  /payments
GET  /compliance
GET  /audit-logs   GET /auth-events
GET|PUT /settings
POST /v1/billing/webhooks/razorpay     (public, signature verified)
```
Org-facing additions (for customers): `/orgs/{id}/billing` (plan, usage against included minutes, wallet, invoices, upgrade, top-up).

---

## 8. Security rules for the console
- Every admin change writes to the audit log, with actor, IP, and a **reason** for sensitive actions (hang up, impersonate, view transcript,
  credit, refund, suspend, delete).
- Impersonation (as in Industry Insights): a 15-minute access token with no refresh, refused for platform admins, inactive users or
  suspended orgs, no impersonating while already impersonating, a red banner in the console, and every action tagged with `impersonator_id`.
- Phone numbers are masked in lists; transcripts open only on purpose.
- Destructive actions ask you to type the name to confirm. Money actions above a threshold need a second admin (later).
- Bootstrap: `SUPER_ADMIN_EMAIL` and a password at startup (idempotent; same as Industry Insights) as well as the CLI.
- Later: read-only `SUPPORT` and `FINANCE` admin roles. To start, there is one `SUPER_ADMIN` level.

---

## 9. Delivery phases

| Phase | Deliverable | Depends on |
|---|---|---|
| **A. Admin foundation** | Grouped admin navigation, Users (all actions), Tenants list and Org 360 (without billing), audit log and login events, `token_version` force logout, bootstrap from env | none |
| **B. Monitoring** | `call_metrics` (agent and API), `org_daily_stats` rollup job, Command Center, Live Calls with hang-up, Call Quality, Health, Campaigns across orgs | A |
| **C. Billing core** | Plans, subscriptions, rating on `UsageRecord`, limits at call start, wallet and ledger, trials, org billing page | A |
| **D. Payments & invoices** | Razorpay checkout, UPI Autopay, webhooks, GST invoices (PDF), dunning job, credit notes and refunds | C |
| **E. Business views** | Revenue (MRR, churn, receivables), Usage & Margin, health score, orgs at risk | B, C |
| **F. Telephony, providers & alerts** | Number health and spam detection, SIP code and ASR/ACD stats, provider cards, alert rules, history and notifications | B |
| **G. Compliance & settings** | Calling hours, DND and opt-out, fraud signals, platform settings (models, rates, templates), impersonation | B, C |

Each phase ships with pytest coverage for every endpoint (allowed and refused cases, following `tests/test_orgs_members.py`) and
Playwright e2e for its main flow. Money code gets extra tests: pro-rated charges, period close, grace and suspension, and repeated webhooks.

---

## 10. Decisions needed before Phase C

1. **Billing mode at launch:** prepaid wallet only, postpaid only, or both? *Recommended: both, with prepaid as the default for self-serve
   customers and postpaid for approved and enterprise customers.*
2. **Real plan prices, included minutes and overage rates** (section 4.1 numbers are only examples). These need our cost per minute; today's modelled cost is about
   $0.036/min without telephony.
3. **Gateway:** Razorpay first? Do we need international customers (Stripe) at launch?
4. **Deleting an org:** soft delete with a 30-day purge (recommended), or immediate?
5. **Transcripts:** may super admins read them (with a reason and an audit entry), or see only metadata?
6. **When the quota runs out:** block new calls (recommended for trial and prepaid customers) or allow overage up to a spending cap (postpaid)?
7. **Do web test calls use included minutes?** *Recommended: no, but limit them to 60 min/day per org.*
8. **GST details:** our GSTIN, the SAC code, and the invoice number format, to confirm with the accountant.

---

## Build status

**Built (Phases A + B)**, all under `/v1/admin/*` (platform admins only) and `/admin/*` in the console:

| Area | Backend | Console page |
|---|---|---|
| Command center | `GET /admin/overview` | `/admin` |
| Live calls + force hang-up (reason, audited) | `GET /admin/live-calls`, `POST /admin/calls/{id}/hangup` | `/admin/live` |
| Call log across orgs (numbers masked) | `GET /admin/calls` | `/admin/calls` |
| Call quality (per-turn p50/p95, outcomes, failures, worst agents) | `GET /admin/quality`, new `call_metrics` table fed by the agent's `metrics` event | `/admin/quality` |
| System health (DB, LiveKit, SIP trunk, agent runtime, jobs, analysis, webhooks, embeddings) | `GET /admin/health` | `/admin/health` |
| Organizations + Org 360, notes, limits, suspend, soft delete / restore, 30-day purge | `GET /admin/orgs`, `GET/DELETE /admin/orgs/{id}`, `POST .../restore` | `/admin/orgs`, `/admin/orgs/[id]` |
| Users: create (one-time password), reset password, sign out everywhere, unlock, disable/enable, grant/revoke platform admin | `/admin/users/*` | `/admin/users` |
| Campaigns across orgs + pause/resume | `/admin/campaigns/*` | `/admin/campaigns` |
| Audit log (reason + IP) and sign-in log | `GET /admin/audit-logs`, `GET /admin/auth-events` | `/admin/audit`, `/admin/security` |
| Account safety | token versions (instant sign-out), lock after 20 failed sign-ins, forced password change, `SUPER_ADMIN_EMAIL` bootstrap | password gate dialog |

Migration: `0011` (`users`, `organizations`, `audit_logs` columns; `auth_events`, `call_metrics` tables).

**Not built yet:** billing (Phases C–E), number health and SIP code stats (F), alert rules and notifications (F),
compliance and platform settings (G), impersonation, daily rollup table (queries use time windows for now),
audited transcript viewing (call links open the org console's call page).
