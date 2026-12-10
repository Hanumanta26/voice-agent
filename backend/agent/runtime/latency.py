from statistics import mean

from livekit.agents import metrics

MAX_SAMPLES = 300


class LatencyTracker:
    """Collects per-turn latency so each call shows where the time went (Phase 1 gate: replies in ~1 s).

    The reply time of a turn is measured by the SDK: from the caller going quiet to the agent starting to speak.
    The LLM starts before the turn is confirmed (preemptive generation), so the stages overlap and their sum
    overstates the wait; the stage averages still show which one is slow. Calls without measured replies fall back
    to the sum.
    """

    def __init__(self) -> None:
        self.eou: list[float] = []
        self.llm_ttft: list[float] = []
        self.tts_ttfb: list[float] = []
        self.replies: list[float] = []

    def add_reply(self, seconds: object) -> None:
        """The measured wait before one agent reply (a ChatMessage's e2e_latency)."""
        if isinstance(seconds, int | float) and 0 <= seconds < 120 and len(self.replies) < MAX_SAMPLES:
            self.replies.append(float(seconds))

    def add(self, m: object) -> None:
        if isinstance(m, metrics.EOUMetrics):
            self.eou.append(m.end_of_utterance_delay)
        elif isinstance(m, metrics.LLMMetrics) and not m.cancelled and m.ttft >= 0:
            self.llm_ttft.append(m.ttft)
        elif isinstance(m, metrics.TTSMetrics) and not m.cancelled and m.ttfb >= 0:
            self.tts_ttfb.append(m.ttfb)

    def turn_reply_ms(self) -> list[float]:
        """Reply time of each turn: as measured, or else the i-th LLM first token plus the i-th TTS first byte and
        end-of-utterance delay.

        Metrics arrive per component, so turns are matched by order. Turns without an LLM call (e.g. a fixed greeting)
        are not counted. Capped so one very long call cannot flood the event.
        """
        if self.replies:
            return [round(r * 1000) for r in self.replies]
        samples: list[float] = []
        for i, ttft in enumerate(self.llm_ttft[:MAX_SAMPLES]):
            total = ttft
            if i < len(self.tts_ttfb):
                total += self.tts_ttfb[i]
            if i < len(self.eou):
                total += self.eou[i]
            samples.append(round(total * 1000))
        return samples

    def summary(self) -> dict[str, object]:
        def avg_ms(values: list[float]) -> float | None:
            return round(mean(values) * 1000) if values else None

        parts = [avg_ms(self.eou), avg_ms(self.llm_ttft), avg_ms(self.tts_ttfb)]
        summed = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
        return {
            "turns": len(self.replies) or len(self.llm_ttft),
            "avg_end_of_utterance_ms": parts[0],
            "avg_llm_ttft_ms": parts[1],
            "avg_tts_ttfb_ms": parts[2],
            "avg_reply_ms": avg_ms(self.replies) if self.replies else summed,
            "reply_measured": bool(self.replies),
            "reply_samples_ms": self.turn_reply_ms(),
        }
