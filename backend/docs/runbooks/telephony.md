# Telephony: our phone switch, our Jio line, customers' own lines

Status (2026-12-14): built and tested in code (fake Asterisk in the API tests, real STT/LLM/TTS providers in a smoke
test). Not yet switched on at the office gateway: sections 2–4 are the steps, and they need a maintenance window
because the screening service uses the same Asterisk and the same 10 Jio channels.

## 1. How a call flows

```
                          ┌─────────────── platform server ───────────────┐
 console / API / campaign │  api ──ARI (HTTP)──┐        agent (runtime)     │
                          │  telephony ◄─ARI events─┐   :9092 AudioSocket ◄─┼──┐ call audio
                          └─────────────────────────┼───────────────────────┘  │
                                       WireGuard 10.20.0.0/24                   │
                          ┌─────────────────────────┼─────── office gateway ───┼┐
                          │  Asterisk 18  :8088 ARI ┘    externalMedia ────────┘│
                          │   [jio] ── private circuit ── Jio SBC 100.64.216.4  │
                          │   vap-<line> ── internet ── customer's SIP provider │
                          └──────────────────────────────────────────────────────┘
```

Outbound: the API rings `PJSIP/+91…@jio` (or a customer's line) over ARI, with the org's caller ID and an absolute
timeout. When the phone answers, the channel enters our Stasis app `vap`; the call controller
(`python -m app.telephony`) bridges it with an AudioSocket leg to the voice runtime, which runs the agent. A leg
hanging up ends the others; the controller records `ringing`, `answered`, `ended` (busy / no_answer / dial_failed
from the Q.850 cause before an answer; `user_hangup` / `agent_hangup` after).

Inbound: the dialplan sends the call to `Stasis(vap,inbound,<dialled number>)`; the controller finds the org that owns
the number, answers, and bridges it the same way. Unknown numbers, numbers with no agent, and orgs at their limit
are hung up.

Transfer: the agent's transfer tool asks the API, which rings the person on the same line; when they answer the
controller adds them to the caller's bridge and drops the agent.

Legs are named after the call (`vap-<id>` phone, `vapm-<id>` media, `vapb-<id>` bridge, `vapt-<id>` transfer), so
the controller keeps no state and can restart mid-call.

## 2. One-time setup

### Platform server

1. WireGuard: `infra/asterisk/wg0.conf.example` (server side), address `10.20.0.2`.
2. `.env`:
   ```
   ARI_URL=http://10.20.0.1:8088/ari
   ARI_USER=vap
   ARI_PASSWORD=<the password in the gateway's ari.conf>
   MEDIA_AUDIOSOCKET_ADDR=10.20.0.2:9092
   AUDIOSOCKET_BIND=10.20.0.2
   MEDIA_PUBLIC_URL=wss://voice-media.<domain>/ws      # Caddy: infra/caddy/Caddyfile.example
   PLATFORM_SIP_ENDPOINT=jio
   PLATFORM_SIP_CHANNELS=10
   PLATFORM_CALLER_NUMBER=+912235346103
   ```
3. `docker compose -f infra/docker-compose.yml --env-file .env up -d --build` (adds the `telephony` service).
4. Admin → System health: "Phone switch (Asterisk)" and "Call controller" should be green.

### Office gateway (182.70.115.202)

Harden it before it carries customer calls (found 2026-12-14): SSH accepts a password login for `wow` from the
internet with a weak password and `wow` has passwordless sudo; the firewall allows Postgres (5432), Ollama (11434)
and RDP (3389/3390) from anywhere. Use SSH keys only (`PasswordAuthentication no`), a strong password, and close
those ports to the internet.

Back up first: `sudo tar czf ~/asterisk-backup-$(date +%F).tgz /etc/asterisk`.

1. WireGuard: `infra/asterisk/wg0.conf.example` (gateway side), address `10.20.0.1`. Allow UDP 51820 in.
2. Copy `http.conf`, `ari.conf` (set the password), `sorcery.conf` into `/etc/asterisk/`.
3. Copy `pjsip-vap.conf` and `extensions-vap.conf`; add `#include "pjsip-vap.conf"` at the end of `pjsip.conf` and
   `#include "extensions-vap.conf"` at the end of `extensions.conf`.
4. `[jio]` in `pjsip.conf`: remove `callerid=` and `from_user=` so each call can carry its org's number (see the
   comment in `pjsip-vap.conf` if Jio rejects that).
5. Firewall: ARI (8088) only from `wg0`. For customers' lines: UDP/TCP 5062 and the RTP range (`rtp.conf`,
   12000–12099 today) open to the internet and forwarded on the office router.
6. `sudo asterisk -rx "core reload"`, then check:
   - `sudo asterisk -rx "ari show users"` lists `vap`
   - `curl -u vap:<pw> http://10.20.0.1:8088/ari/asterisk/info` from the platform server answers
   - `sudo asterisk -rx "module show like audiosocket"` shows 3 modules running

The screening service keeps working through `[livekit]` / `[from-livekit]` throughout.

## 3. First calls (test, in this order)

1. Admin → Billing: set prices (section 5). Give a test org credit on its admin page.
2. Console → an agent → "Call my phone" to your own mobile. Expect: ringing, the agent speaks, the call log shows
   ringing → in progress → completed, a charge on the org's Billing page.
3. Busy / no answer: reject the call, then let it ring out. Expect `busy` / `no_answer` and no charge.
4. Hang up from the console mid-call. Expect the phone to drop within a second or two.
5. Transfer tool to a second phone. Expect the person to join and the agent to leave.
6. Inbound (after replacing `[from-jio]`): give a DID to the org, pick an agent, dial it.

Rollback: restore the backup tarball and `core reload`; stop the `telephony` service.

## 4. Customers' own SIP lines

Console → Phone numbers → "Connect a line": SIP server, port, transport, username/password (or IP authentication),
number format, numbers. The API pushes the line into Asterisk over ARI (sorcery astdb, no reload): an auth, AOR,
endpoint (`context=vap-inbound`), registration and IP match named `vap-<id>`. "Check connection" reads Asterisk's
qualify state. Their calls never use the Jio channels and carry no phone charge.

The gateway is reachable on 182.70.115.202 only through the office router's port forwards. For many customer lines,
move this role to an Asterisk on a cloud server with a public IP (same config files, same ARI user), and keep the
office box only as the edge to the Jio circuit.

## 5. Money

All amounts in paise. Admin → Billing holds the price list (`rate_card`; empty fields fall back to `PRICE_*`
settings):

| Price | Applies to |
|---|---|
| phone line per minute | outbound calls on our Jio line |
| AI per minute | every answered call: our line, own lines, inbound, browser |
| number per month | each of our numbers given to an org, charged every 30 days in advance (job `charge_number_rent`) |
| billing step | 60 s = each started minute counts in full |
| Jio's cost per minute | admin only, shows the margin |

Before a call starts its length is capped to what the balance covers (402 `INSUFFICIENT_BALANCE` if not even one
step). The charge is taken once when the call ends (`calls.charge_paise`, a `credit_transactions` row). Unanswered
calls cost nothing. Trial and demo workspaces use their free trial minutes instead. Top-ups: Admin → Organizations →
an org → "Billing, numbers & campaigns" → record a payment.

The Jio rate is not written down anywhere we could find (server, repos, docs): take it from the Jio bill for
service 2235346101 (per minute or unlimited, pulse, channel and DID rental).

## 6. Rules we keep

- Our line dials Indian numbers only (`+91` and 10 digits starting 2–9): no international, premium or short codes on
  our bill. Customers' own lines may dial anything their provider allows.
- 10 Jio channels shared by every org (and the screening service until it moves): `LINES_BUSY` (429) when full.
- Sales calls from ordinary numbers break TRAI rules (140-series for promotional, 160-series for service calls):
  steer sales campaigns to customers' own registered lines.
