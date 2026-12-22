# Competitor gaps and the difference we make

Research notes, 14 December 2026, branch `feat/own-telephony`. Competitor features come from their public docs
and third-party comparisons. We have not tested competitor products ourselves. Prices are rough, because the sources disagree.

## 1. Who we compete with

| Group | Platforms | Relation to us |
|---|---|---|
| Open-source frameworks | LiveKit Agents, Pipecat | Building blocks only. We replaced LiveKit with our own runtime. |
| Global API platforms | Vapi, Retell, Deepgram Voice Agent | Same product shape (API + console), US-focused, priced in USD |
| No-code / managed | Synthflow, Bland, ElevenLabs Agents, PolyAI | Ready-made agents, visual flows, agency sub-accounts |
| **India-focused (direct rivals)** | **Bolna, Sarvam, Exotel, Edesy**, Ozonetel | Indian languages, Indian phone lines, INR pricing, CRM and WhatsApp follow-up |

Reference prices per minute: Vapi about $0.05 platform fee (about $0.10–0.20 all-in) · Retell about $0.07–0.31 ·
Bland about $0.11–0.14 · Sarvam ₹3.00–3.50 plus telephony · Bolna about ₹5.5 self-serve, ₹1.75–2 enterprise ·
Edesy ₹4–6 plus telephony.

## 2. Gaps: what competitors have and we don't

Status: ❌ not built · ⚠️ partly built · 🔧 planned or listed as open in our notes.

### A. Call quality: callers notice these first

| # | Gap | Who has it | Where we stand |
|---|---|---|---|
| A1 | **Noise cancellation** on caller audio | LiveKit (Krisp), Retell, Vapi | ⚠️ Built (GTCRN, `backend/agent/voice/denoise.py`). Not yet tested on real Jio calls |
| A2 | **Smart end-of-turn detection** (a model, not just silence) | LiveKit turn detector, Pipecat smart-turn, Retell | ⚠️ Built (Smart Turn v3.2, `backend/agent/voice/smart_turn.py`). Not yet tested on real Jio calls |
| A3 | **Voicemail / answering-machine detection** | Vapi, Retell, Bland, Synthflow | ⚠️ Built (`backend/agent/voice/voicemail.py`): phrases in English and Hindi, the beep, an LLM tool; hang up or leave a message; campaigns retry. Not yet tested on real Jio calls |
| A4 | **Call recording + playback** | All major platforms | 🔧 `Call.recording_url` column exists, but nothing writes to it. MixMonitor → S3 is open |
| A5 | **Indian languages beyond Hindi** (Tamil, Telugu, Marathi, Bengali, Kannada…) | Sarvam, Bolna (10+ languages) | ❌ Only en-IN, en-US, hi / Hinglish |
| A6 | **Indian-tuned STT/TTS voices** | Sarvam (own models), Bolna | ⚠️ Deepgram / Cartesia / OpenAI, not tuned for Indian phone audio. Accuracy not measured |

### B. Telephony and scale

| # | Gap | Who has it | Where we stand |
|---|---|---|---|
| B1 | **Capacity for campaigns** (hundreds of concurrent calls) | Vapi, Retell, Bolna, LiveKit Cloud | ❌ One office Asterisk, Jio line with **10 channels** |
| B2 | **Buy a number in the console** | Vapi, Retell, Sarvam, Twilio-based platforms | ❌ Only the shared Jio line or the customer's own SIP |
| B3 | **Incoming calls on our numbers** | All | 🔧 `[from-jio]` → `vap-inbound` not wired yet |
| B4 | **Warm transfer** (agent briefs a human, then hands over) | Retell, Vapi, LiveKit | ⚠️ Cold transfer exists. No warm handoff |
| B5 | **DTMF / keypad input** during the call (IVR menus, PIN entry) | Vapi, Retell, Exotel | ⚠️ Only the SIP DTMF mode is set (`provisioning.py`). The agent can't use the keypad |
| B6 | **Web / app calling at production quality** (WebRTC) | LiveKit, Vapi, Retell web SDKs | ⚠️ WebSocket audio only, fine for tests |
| B7 | **Secure, redundant hosting** | Managed platforms | 🔧 Gateway security issues (SSH password, open ports) and an SSH tunnel to the laptop. All listed as open |

### C. Business workflow: what sales and support teams buy

| # | Gap | Who has it | Where we stand |
|---|---|---|---|
| C1 | **Native CRM integration** (Zoho, HubSpot, Salesforce, LeadSquared) | Retell (Zoho, HubSpot), Sarvam, Exotel, Bolna | ❌ Webhooks and API only |
| C2 | **Calendar booking** (Google / Outlook / Cal.com) | Retell, Synthflow, Vapi, Exotel | ❌ The booking template only captures a preferred time |
| C3 | **WhatsApp / SMS follow-up** after the call | Bolna, Exotel, Sarvam | ❌ SMS is used only for phone verification |
| C4 | **Follow-up based on the call outcome** (callback → schedule; qualified → notify the sales rep) | Bolna workflows | ⚠️ The dialer retries unanswered calls only |
| C5 | **Visual flow editor** | Retell Conversation Flow, Synthflow, Bland Pathways | ⚠️ Flow mode exists, but advanced flows are edited as JSON |
| C6 | **Ready-made agents that finish a task** (not just a prompt) | Bolna, Exotel vertical bots, Synthflow | ⚠️ 6 starter templates (prompt + extraction) |

### D. Quality, testing and observability

| # | Gap | Who has it | Where we stand |
|---|---|---|---|
| D1 | **Simulated test calls / batch scenario testing** | Retell, LiveKit, Sarvam (paid simulations) | ❌ Manual playground only |
| D2 | **Per-call debug view** (audio + transcript + latency + tool calls on one timeline) | LiveKit Cloud, Vapi | ⚠️ Transcript, events and latency yes. No audio |
| D3 | **Quality scoring / QA on live calls** | Retell, PolyAI | ⚠️ Post-call analysis exists. No scoring against goals |

### E. Commercial and partners

| # | Gap | Who has it | Where we stand |
|---|---|---|---|
| E1 | **Self-serve top-up** (Razorpay/UPI) + GST invoices | Bolna, Sarvam, Synthflow | ❌ Admin records top-ups by hand. Razorpay is only mentioned on the admin page |
| E2 | **Agency / white-label sub-accounts** | Synthflow, Vapi, Retell | ❌ |
| E3 | **Published per-minute pricing** | Everyone | 🔧 Jio rate unknown. Our line is priced at ₹0 today |
| E4 | **Compliance pages** (DPDP, TRAI DND, consent records) | Exotel, Sarvam (enterprise) | ⚠️ DND + retention exist. CSV import assumes consent when the field is missing |

## 3. Where we already match or lead

- Multi-tenant console: orgs, 6 roles, API keys, audit log, platform admin console.
- Campaigns: CSV, calling hours, retries, DND, pause/resume.
- Knowledge base (RAG on pgvector), tools, versions with rollback, prompt + flow modes.
- AI agent designer: create an agent from a plain description.
- Signed webhooks, public calls API, post-call extraction, analytics.
- **Our own telephony: Asterisk on our Jio line, plus the customer's own SIP line, in one console.**
- **Our own voice runtime: no per-minute fee to LiveKit, Vapi or Retell.**
- Prepaid INR ledger.

## 4. The difference we make

Matching every feature in section 2 makes us another Bolna, but later. Our edge comes from what we own: the line,
the runtime, the servers, INR billing.

### 4.1 Lowest all-in rupee cost per minute, and per result
We pay no platform middleman: no LiveKit SIP minutes, no Vapi/Retell orchestration fee. If the Jio rate allows it,
we can sit at or below Bolna's ₹5.5 self-serve rate and show **₹ per qualified lead**, not just ₹ per minute.
*First prove it: get the Jio rate from the bill and measure the all-in cost (STT + LLM + TTS + carrier).*

### 4.2 Calls and data stay in India, on infrastructure we control
Audio, transcripts and recordings stay on our servers in India. Customers can also use their own carrier. That
sells to BFSI, NBFCs, insurers, healthcare and government-linked buyers under DPDP. Global platforms route audio
through US/EU clouds by default. A later step is an **on-premise / private deployment** option. Few competitors
offer it.

### 4.3 One guided flow from lead to result
Lead qualification for Indian sales teams (see `PRODUCT_GAP_ANALYSIS.md`):
connect Zoho or upload a CSV → pick a caller ID → review questions → real test call → launch → the result,
next action and callback task land in the CRM → dashboard shows ₹ per qualified lead.
Competitors sell a toolkit or a bot. We sell **a finished sales process with a cost we can explain**.

### 4.4 Carrier choice in one place
Our Jio line or the customer's existing SIP / Exotel / Knowlarity line, switchable per agent or campaign, with cost
shown separately. This makes it easy for enterprises already locked into a carrier to adopt us.

### 4.5 Speed to change
We own the whole stack, so we can fix Indian-specific problems (Hinglish code-switching, reading numbers and
addresses aloud, noisy mobile lines, DND windows) without waiting on a vendor.

## 5. What to close first (to make the difference real)

| Order | Close | Why |
|---|---|---|
| 1 | A1 noise cancellation, A2 smart turn, A4 recording | Callers judge quality. Without these, low price doesn't matter |
| 2 | A3 voicemail detection, B1 capacity, B3 inbound, B7 security | Campaigns can't run safely or at scale without them |
| 3 | E3 Jio rate + published pricing, E1 self-serve top-up | Needed to prove the cost advantage (4.1) |
| 4 | C1 Zoho + C4 outcome-based follow-up, C3 WhatsApp | The guided sales flow (4.3) |
| 5 | D1 scenario testing, A5 next language | Measured quality, plus the next market based on pilot demand |
| Later | C2 calendar, C5 visual editor, E2 white-label, B6 WebRTC | Only if pilots ask for them |

## 6. What not to compete on

- **Number of features or integrations** versus Vapi/Retell. They are ahead and well funded.
- **Our own Indian speech models** versus Sarvam. Use the best provider instead; plugging providers in is our strength.
- **Being a developer framework** versus LiveKit/Pipecat. Those are free. Consider using Pipecat (BSD) inside our
  runtime for smart-turn and noise filtering rather than rebuilding them.

## 7. Open questions

1. Main target: Indian SMB sales teams, regulated enterprises, or agencies?
2. What is the actual Jio cost per minute, and our real all-in cost?
3. Keep our own runtime, or embed Pipecat / self-hosted LiveKit Agents for turn and noise handling?
4. What is the minimum quality bar before a paid pilot?

## Sources

- [Morph: Vapi vs Retell vs Bland vs Synthflow vs ElevenLabs](https://www.morphllm.com/comparisons/vapi-vs-retell-vs-bland-vs-synthflow)
- [eesel: best AI voice agents, by who runs them](https://www.eesel.ai/blog/best-ai-voice-agents)
- [Rework: Vapi vs Retell vs Bland](https://resources.rework.com/tools/ai-agents/vapi-vs-retell-vs-bland)
- [Retell: best voice AI providers](https://retellai.com/blog/best-voice-ai-providers) (vendor-written)
- [LiveKit Cloud](https://livekit.com/cloud) · [LiveKit turn detection](https://livekit.com/blog/turn-detection-and-interruption-handling)
- [LiveKit Agents research summary](https://rywalker.com/research/livekit-agents) · [LiveKit alternatives 2026](https://futureagi.com/blog/livekit-alternatives-2026/)
- [Sarvam voice agent pricing](https://www.sarvam.ai/products/voice-agents/pricing)
- [Inc42: unit economics of India's voice AI](https://inc42.com/features/the-unit-economics-of-indias-voice-ai-boom/)
- [YourStory: Bolna](https://yourstory.com/2025/11/bengaluru-startup-bolna-ai-voice-infrastructure-enterprises-indian-languages)
- [Edesy pricing](https://www.edesy.in/ai-voice-agent/pricing)
- Competitor links in `PRODUCT_GAP_ANALYSIS.md` (Retell Zoho/HubSpot, Bolna workflows, Synthflow sub-accounts, LiveKit testing)
