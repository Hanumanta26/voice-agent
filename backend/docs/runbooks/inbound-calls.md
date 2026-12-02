# Inbound calls on our Jio DIDs

Status (2026-11-18): the platform side is built and tested; the office gateway does not forward calls yet.

```
caller ──► Jio SBC ──► office gateway (Asterisk, [from-jio]) ──► LiveKit Cloud SIP (inbound trunk "vap-inbound")
                                                                   │ dispatch rule "vap-inbound-to-agent"
                                                                   ▼
                                       room call-in-…  +  agent "vap-agent"  ──► API POST /v1/internal/calls/inbound
                                                                                 (DID → org → inbound agent)
```

The agent reads the dialled DID (`sip.trunkPhoneNumber`) and the caller (`sip.phoneNumber`) from the SIP participant
and asks the API which agent answers. Unknown or unassigned numbers, numbers with no agent picked, and orgs at their
concurrency limit are hung up straight away.

## 1. Console

1. **Admin → Phone numbers**: add each DID that should reach the platform (E.164, e.g. `+912235346110`) and assign
   it to an organization. Only add numbers no other service answers (the office IVR and the screening caller ID
   `+912235346103` use numbers in the same block).
2. **Org → Phone numbers**: pick the agent that answers each number.

## 2. LiveKit (once per project)

From `backend/api`, with the LiveKit Cloud credentials in the repo-root `.env`:

```bash
uv run python -m app.sip_setup list
uv run python -m app.sip_setup create --gateway-ip 182.70.115.202 --numbers +912235346110 +912235346111
```

This creates an inbound trunk that accepts calls only from the gateway's public IP, for those numbers, and a
dispatch rule that puts each call in its own `call-in-…` room with `vap-agent`. Undo with
`uv run python -m app.sip_setup delete <ST_… / SDR_… ids>`.

## 3. Office gateway (wow-intellect-ai-services/deploy/sip-gateway)

Open questions to settle on the box first:

- Which Asterisk receives inbound Jio calls today: this gateway (port 5070) or the office IVR container (5060)?
  If the IVR gets them, the IVR's dialplan has to hand our DIDs to the gateway (or to LiveKit) instead.
- The DID format Jio sends in the request URI (10 digits, `91…` or `+91…`).

Then add a LiveKit target and route our DIDs to it. Sketch (adapt names to the templates):

```ini
; pjsip.conf: LiveKit Cloud as a destination (SIP URI from LiveKit Cloud → Settings → Project → SIP URI)
[livekit-in]
type=endpoint
transport=transport-livekit
aors=livekit-in
disallow=all
allow=ulaw,alaw
direct_media=no
rtp_symmetric=yes
force_rport=yes

[livekit-in]
type=aor
contact=sip:${LIVEKIT_SIP_HOST};transport=tcp
```

```ini
; extensions.conf: [from-jio]
; Platform DIDs go to LiveKit as +91XXXXXXXXXX. Keep the ConfBridge mix from outbound calls: Jio sends no RTP while
; the caller is silent, and LiveKit hangs up after ~15 s without audio.
exten => _X.,1,NoOp(Inbound call to ${EXTEN} from ${CALLERID(num)})
 same => n,Set(__MIX_ROOM=mix-${UNIQUEID})
 same => n,Dial(PJSIP/+91${EXTEN:-10}@livekit-in,30,G(call-mix^s^1))
 same => n,Hangup(${HANGUPCAUSE})
```

Restrict the `_X.` pattern to the DIDs that belong to the platform, so other numbers keep their current handling.

## 4. Test

Call one of the numbers from a mobile. Expect: the agent's first message, a live transcript in **Calls**, and the
call marked *Inbound* with the caller's number. If nothing happens, check in order: Asterisk console
(`asterisk -rvvv`) for the INVITE from Jio and the Dial to LiveKit, LiveKit Cloud → SIP → Calls for a rejected call
(wrong number or source IP), then the agent worker log for `inbound call … rejected`.
