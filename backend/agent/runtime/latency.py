from statistics import mean

from livekit.agents import metrics

MAX_SAMPLES = 300


class LatencyTracker:
    """Collects per-turn latency so each call shows where the time went (Phase 1 gate: replies in ~1 s).

    Reply latency per turn ~= end-of-utterance delay + LLM time to first token + TTS time to first byte.
    """

    def __init__(self) -> None:
        self.eou: list[float] = []
        self.llm_ttft: list[float] = []
        self.tts_ttfb: list[float] = []

    def add(self, m: object) -> None:
        if isinstance(m, metrics.EOUMetrics):
            self.eou.append(m.end_of_utterance_delay)
        elif isinstance(m, metrics.LLMMetrics) and not m.cancelled and m.ttft >= 0:
            self.llm_ttft.append(m.ttft)
        elif isinstance(m, metrics.TTSMetrics) and not m.cancelled and m.ttfb >= 0:
            self.tts_ttfb.append(m.ttfb)

    def turn_reply_ms(self) -> list[float]:
        """Reply time of each turn: the i-th LLM first token plus the i-th TTS first byte and end-of-utterance delay.

        Metrics arrive per component, so turns are matched by order. Turns without an LLM call (e.g. a fixed greeting)
        are not counted. Capped so one very long call cannot flood the event.
        """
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
        return {
            "turns": len(self.llm_ttft),
            "avg_end_of_utterance_ms": parts[0],
            "avg_llm_ttft_ms": parts[1],
            "avg_tts_ttfb_ms": parts[2],
            "avg_reply_ms": sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None,
            "reply_samples_ms": self.turn_reply_ms(),
        }
