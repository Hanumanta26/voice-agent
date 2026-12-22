# ADR 0002: Our own phone switch and voice runtime, no LiveKit

Date: 2026-12-14. Status: accepted.

## Context

Calls went API → LiveKit Cloud (SIP bridge, rooms, agent dispatch, a hosted turn detector) → office Asterisk → Jio.
The carrier was already ours: LiveKit only bridged audio, but it is a competitor (it sells voice agents and phone
numbers) and billed per SIP minute on top of Jio. Calls on our Jio line were recorded at zero cost, though the
company pays for them.

## Decision

- **Asterisk is the phone switch.** It already terminates the Jio circuit at the office. The API drives it over ARI
  (ring, hang up, transfer); a single call controller process follows its events and bridges each answered call
  with an AudioSocket leg to our voice runtime. Legs are named after the call, so the controller is stateless.
- **The voice runtime is ours.** Phone audio arrives over AudioSocket (8 kHz), browser audio over a WebSocket
  (16 kHz). Silero VAD (ONNX), Deepgram streaming STT, an OpenAI-compatible streaming LLM, Cartesia TTS, and OpenAI
  Realtime for speech-to-speech agents. Barge-in drops unplayed audio; only what the caller heard stays in the chat.
- **Our line is paid.** Prepaid balance per org in paise. Our Jio line: price per started minute (outbound). AI: price
  per started minute on every call. Our numbers: monthly rent. A call's length is capped to the balance; the charge
  is taken once at the end. Trials keep their free minutes.
- **Customers may bring their own SIP line.** Pushed into Asterisk over ARI dynamic config (sorcery astdb), no reload.
  No phone charge from us on those calls; their channels are theirs.

## Consequences

- We operate Asterisk and the WireGuard tunnel ourselves; ARI must never be reachable from the internet.
- The screening service still uses LiveKit on the same Asterisk and Jio channels until it moves over.
- Recording moves from LiveKit Egress to Asterisk (MixMonitor), still to build.
- Browser calls use a plain WebSocket, not WebRTC: fine for test calls on normal networks, more sensitive to packet
  loss than WebRTC. Echo cancellation comes from the browser's microphone processing.
