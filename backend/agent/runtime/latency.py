from statistics import mean

from livekit.agents import metrics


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

    def summary(self) -> dict[str, float | int | None]:
        def avg_ms(values: list[float]) -> float | None:
            return round(mean(values) * 1000) if values else None

        parts = [avg_ms(self.eou), avg_ms(self.llm_ttft), avg_ms(self.tts_ttfb)]
        return {
            "turns": len(self.llm_ttft),
            "avg_end_of_utterance_ms": parts[0],
            "avg_llm_ttft_ms": parts[1],
            "avg_tts_ttfb_ms": parts[2],
            "avg_reply_ms": sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None,
        }
