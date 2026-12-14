# Asterisk: our phone switch

Config for the Asterisk that carries the platform's phone calls. It is **additive**: it adds to the office gateway's
existing config and leaves the screening service's LiveKit path (`[livekit]`, `[from-livekit]`, `[call-mix]`)
alone until that service moves over.

| File | Goes to | What it adds |
|---|---|---|
| `http.conf` | `/etc/asterisk/http.conf` | ARI over HTTP, bound to the WireGuard address only |
| `ari.conf` | `/etc/asterisk/ari.conf` | the `vap` ARI user (replace the sample `user` / `secret`) |
| `sorcery.conf` | `/etc/asterisk/sorcery.conf` | customers' SIP lines in astdb, so the API can add them without a reload |
| `pjsip-vap.conf` | `/etc/asterisk/pjsip-vap.conf`, `#include` it from `pjsip.conf` | transports for customers' SIP lines |
| `extensions-vap.conf` | `/etc/asterisk/extensions-vap.conf`, `#include` it from `extensions.conf` | incoming calls to the platform |
| `wg0.conf.example` | `/etc/wireguard/wg0.conf` | the private tunnel between Asterisk and the platform server |

Full steps, checks and rollback: `backend/docs/runbooks/telephony.md`.
