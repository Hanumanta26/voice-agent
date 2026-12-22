# Public API

Place phone calls with your agents from your own systems and get the results back by webhook.

- Base URL: your API host, e.g. `https://api.example.com`
- Auth: an API key from **Developers** in the console, sent as `X-API-Key: vap_…`
- Scopes: `calls:write` to place and cancel calls, `calls:read` to read them (new keys get both)

## Place a call

```bash
curl -X POST $API/v1/calls \
  -H "X-API-Key: $KEY" \
  -H "Idempotency-Key: lead-1042" \
  -H "Content-Type: application/json" \
  -d '{
    "agent_id": "8c1f…",
    "to_number": "+919876543210",
    "variables": {"name": "Rohit", "amount": "5,000"},
    "metadata": {"lead_id": 1042},
    "webhook_url": "https://crm.example.com/voice-webhook"
  }'
```

| Field | |
| --- | --- |
| `agent_id` | The agent to use. Its live version at this moment is used for the whole call. |
| `to_number` | Indian mobile in E.164 (`+91` and 10 digits starting 6–9). |
| `variables` | Fill `{name}`-style placeholders in the agent's prompt and first message. |
| `metadata` | Anything you want back: returned unchanged in `GET /v1/calls/{id}` and in webhooks. |
| `webhook_url` | Optional. Results for this call also go here, on top of your registered webhooks. |

**`Idempotency-Key`** (header, optional, up to 200 characters): if a request times out, send it again with the
same key. You get the call that was already created (HTTP 200) instead of a second call (HTTP 201).

Responses: `201` created · `200` same idempotency key · `403` key lacks `calls:write` · `404` unknown agent ·
`409` agent has no saved config · `422` invalid number or body · `429` your organization already has as many phone
calls running as its limit allows · `502` / `503` our voice service is unavailable, retry later with the same key.

## Flow agents

An agent in `FLOW` mode follows a fixed script instead of a free prompt. Place calls with it exactly as above:
`{variables}` in the questions are filled from the call's `variables`.

Each step has `id`, `question`, `pre_id` (the step before) and `pre_tag` (the answers of that step that lead here).
The first step has `pre_id: null` and `pre_tag: ["start"]`. Steps with `hangup: true` end the call. A step tagged
`default` is taken when the answer is not understood twice. Add `keywords` to a step to map words to tags in `ivr` mode.
A tag of `answered` matches any reply to an open question.

`call_flow` picks how the call runs: `ivr_ai` (default: questions word for word, AI reads answers), `ivr` (no AI,
keyword matching, fastest) or `ai` (AI also rewords the questions). Each answered step is stored as a `step` call event.

## Read calls

```bash
curl -H "X-API-Key: $KEY" $API/v1/calls/<call id>
curl -H "X-API-Key: $KEY" "$API/v1/calls?status=COMPLETED&limit=50"
```

A call:

```json
{
  "id": "4d2e…",
  "agent_id": "8c1f…",
  "direction": "OUTBOUND",
  "status": "CALL_ENDED",
  "to_number": "+919876543210",
  "from_number": "+912235346103",
  "started_at": "2026-11-18T09:43:58Z",
  "ended_at": "2026-11-18T09:44:27Z",
  "duration_s": 29.3,
  "end_reason": "participant_disconnected",
  "variables": {"name": "Rohit", "amount": "5,000"},
  "metadata": {"lead_id": 1042},
  "transcript": [
    {"role": "agent", "text": "Hello Rohit! …", "at": "2026-11-18T09:43:59Z"},
    {"role": "user", "text": "I will pay on Friday.", "at": "2026-11-18T09:44:05Z"}
  ],
  "summary": "Rohit agreed to pay the EMI on Friday.",
  "outcome": "goal_met",
  "extracted": {"will_pay": true, "pay_date": "Friday"},
  "recording_url": null,
  "analyzed": true
}
```

- `status`: `QUEUED` → `RINGING` → `IN_PROGRESS` → `COMPLETED` | `CALL_ENDED` (the person hung up) | `FAILED`.
- `end_reason` for calls that never connected: `busy`, `no_answer`, `dial_failed`, `cancelled`. `voicemail`: the call
  was answered by a machine (voicemail, an operator announcement such as "switched off", a recorded menu); the agent
  hung up, or left its voicemail message first.
- `outcome`: one of `goal_met`, `interested`, `not_interested`, `callback_requested`, `needs_human`, `wrong_person`,
  `no_conversation`, `other`; or `busy` / `no_answer` / `voicemail` / `failed` / `cancelled` when there was no
  conversation.
- `extracted`: the fields you set under **After the call** on the agent; `null` when the call did not say.
- `analyzed`: `false` while the call runs and for a few seconds after it ends.
- `recording_url`: set when your workspace records calls (**Settings → Call recording**, off by default) and the
  recording has arrived, a few seconds after the call. Fetch it with the same API key (`calls:read`):
  `curl -H "X-API-Key: $KEY" -o call.wav $API/v1/calls/<call id>/recording`. A stereo WAV: the caller on the left, the
  agent on the right. It is erased with the rest of the call's content after your retention period.

## Cancel a call

```bash
curl -X POST -H "X-API-Key: $KEY" $API/v1/calls/<call id>/cancel
```

Hangs up a queued, ringing or running call (`end_reason: "cancelled"`). Calls that already ended come back unchanged.

## Webhooks

Add endpoints under **Developers → Webhooks**. When a call ends and its results are ready we send:

```http
POST /voice-webhook
Content-Type: application/json
X-VAP-Event: call.completed
X-VAP-Delivery: 9b0c…            (same on every retry: use it to ignore duplicates)
X-VAP-Signature: t=1763459067,v1=5f2a…

{"event": "call.completed", "created_at": "…", "data": { …the call, as above… }}
```

Reply with any `2xx` within 10 seconds. Anything else is retried after 30 s, 2 min, 10 min, 1 h and 6 h, then
marked failed. **Send test** on an endpoint sends a `ping` event so you can check your receiver.

### `lead.next_action` (campaigns)

Subscribe an endpoint to `lead.next_action` to hear what happens next with each person a campaign reached, once the
call has been analysed. Use it to update the lead in your CRM or create a task:

```json
{"event": "lead.next_action", "created_at": "…", "data": {
  "campaign_id": "…", "contact_id": "…", "phone": "+919876543210", "name": "Rohit", "variables": {"city": "Pune"},
  "next_action": "call_back", "callback_at": "2026-12-23T11:30:00+00:00",
  "call_id": "…", "outcome": "callback_requested", "summary": "…", "extracted": {…}
}}
```

| `next_action` | When | What we do |
|---|---|---|
| `hand_to_sales` | `goal_met`, `interested`, `needs_human` | Nothing more: your team takes over |
| `call_back` | `callback_requested` | We call again at the time the person asked for (tomorrow if they gave none), up to 2 times. `callback_at` is set while one is scheduled |
| `do_not_call` | `do_not_call` (the person asked not to be called again) | The number goes on your do-not-call list |
| `closed` | `not_interested`, `wrong_person` | Nothing |
| `review` | anything else | Nothing: worth a look |

### Check the signature

`v1` is HMAC-SHA256 of `"<t>.<raw request body>"` with your signing secret (`whsec_…`, under **Developers →
Webhooks**). Compare it against the raw body exactly as received, and reject old timestamps.

```python
import hashlib, hmac, time

def verify(secret: str, body: bytes, header: str, tolerance_s: int = 300) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    t = int(parts["t"])
    if abs(time.time() - t) > tolerance_s:
        return False
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts.get("v1", ""))
```

```js
const crypto = require("crypto");

function verify(secret, rawBody, header, toleranceS = 300) {
  const parts = Object.fromEntries(header.split(",").map((p) => p.split("=", 2)));
  const t = Number(parts.t);
  if (Math.abs(Date.now() / 1000 - t) > toleranceS) return false;
  const expected = crypto.createHmac("sha256", secret).update(`${t}.`).update(rawBody).digest("hex");
  return Boolean(parts.v1) && parts.v1.length === expected.length &&
    crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(parts.v1));
}
```
