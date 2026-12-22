# Voice Agents console redesign

[See the implemented screens](docs/ui-review/README.md) · [Jump to validation](#validation)

## Study scope

I reviewed the public documentation and product pages below, including published screenshots of the Vapi call table, Vapi recording inspector and ElevenLabs analytics view. For Retell and Bolna I used their descriptions and annotated screenshot captions. I did not access private competitor accounts or run user interviews. The comparison identifies design hypotheses. Measuring time saved would require usability testing.

## What to take from each product

| Product and evidence | Layout and interaction | Friction in our baseline | Decision for this app |
| --- | --- | --- | --- |
| [ElevenLabs analytics](https://elevenlabs.io/docs/eleven-agents/dashboard) | Scope controls sit above a metric strip. Selecting a metric changes a shared plot. A link leads into matching history. | Four separate cards push recent calls down. The period affects charts but there is no agent scope or path from a point to a call. | Use a single trend panel. Change the series in place and carry agent and UTC day into the call list. Keep live activity separate from historical totals. |
| [Retell history](https://docs.retellai.com/features/session-history) | Table filters are reflected in the URL. Reviewers can move through results within the detail panel. | A reviewer leaves the list to open a call, then has to reconstruct a search to compare the next one. | Open a side panel over the same filtered list. Keep next and previous controls and a full-page link. Keep typed queries in memory to avoid sending phone numbers into history URLs. |
| [Vapi call logs](https://docs.vapi.ai/observability/logs/call-logs) | The log table exposes end reasons. A recording sits above task-specific views. Transcript offsets link speech to the audio. | End reasons are hidden on detail pages. Time labels are passive. A long transcript separates a reviewer from playback. | Put reason in the desktop log, group essential facts, keep playback reachable and let users seek from transcript times. Separate technical events from the conversation. |
| [Bolna call overview](https://www.bolna.ai/docs/troubleshooting/debugging/call-overview) | Identity and termination details sit near playback. Technical detail is progressively disclosed. | Failure investigation takes a long scroll. The recording proxy drops byte-range headers. | Show termination and errors up front. Support seeking with the existing authorized recording endpoint. Show speed, position and download only for recorded calls. |
| [Retell editor](https://docs.retellai.com/test/manual-testing) | Testing is accessible from the editor, alongside the conversation configuration. | AI editing sits above the test controls. On narrow screens the test can be below a lengthy prompt. | Give testing a prominent anchor, place the saved version in context and separate test, history and version tasks. Our API tests the saved agent and saving makes a version live. Never imply draft playback. |
| [Retell](https://www.retellai.com/), [Bolna](https://www.bolna.ai/) and [Vapi](https://vapi.ai/) public pages | Each surfaces an example of a call or a specific job near the entry point. Bolna emphasizes language choice. | A large decorative object dominates the fold. Sample selection is hidden in a name dropdown, while the demo table is passive. | Lead with playable local voices and expose languages directly. Show use cases with clearly labeled sample conversations and outcomes. Keep real microphone access separate. |

## Implementation plan

1. Use a single graphite and jade visual system. Keep text contrast high, reserve status colors for state, reduce nested cards and make sidebar navigation fit a laptop. Use the same brand and interaction patterns across public, customer and admin pages.
2. Connect the public experience to the product. Offer voice playback, a scenario selector and a sample workspace. Separate examples from customer data and avoid fabricated production activity.
3. Rebuild the overview around the operator's question. Which agent, which time period, what changed, and which calls explain it? Use daily counts, connections and connection rate from the summary endpoint. Represent missing denominators honestly. Keep summary totals distinct from the recent-call window.
4. Make history a review workspace. Keep type, date, agent and status filters in the URL. Open results without losing list state, allow adjacent review and retain direct detail links. Use the same recording, transcript, analysis and timeline components in both places.
5. Reduce the distance between authoring and testing. Surface saved-version testing, a compact agent list, history and version shortcuts. Retain trial and role restrictions.
6. Validate with the production build, TypeScript, lint and Playwright. Check mobile, laptop, wide and dark layouts with fixtures. Exercise agent scoping, date navigation, review sequence, keyboard access, timestamp seeking, empty states and existing flows.

## Constraints and trade-offs

The summary endpoint counts phone calls over a rolling interval. It groups by UTC calendar day, so the first and last days can be partial. History returns at most 500 records per request, optionally filtered by agent. The UI must identify that bound. A browser test is distinct from a phone call. A successful connection does not prove that a business goal was met. No cross-workspace search, sentiment prediction or automatic remediation is implied. Recording timestamps are approximate because transcript events and the recording can start at different instants.

## Validation

The production build, TypeScript checks and lint passed. All 31 Playwright tests passed across desktop and mobile. The [workspace tests](e2e/workspace-ux.spec.ts) cover voice samples, agent search, reporting filters, call review and transcript controls.

| Check | Result |
| --- | --- |
| Responsive layout | No horizontal page overflow on ten workspace routes at 360, 768, 1024 and 1280 CSS pixels. |
| Chart to history | Selecting a day preserves agent scope and takes the reviewer to the corresponding UTC date in phone history. |
| Reviewing multiple calls | Moving between results and closing the panel preserves the typed search. Reviewers can also open a dedicated call page. |
| Audio seeking | The production frontend forwarded the range and test authorization to a local mock service. Requesting bytes 50 through 99 returned HTTP 206 with the exact 50 bytes and matching Content-Range. |

The checks used test accounts and simulated API responses. No live customer calls or real provider connections were used. The [screen gallery](docs/ui-review/README.md) includes the wide layout at 1440 × 970 and the phone layout at 390 × 860.
