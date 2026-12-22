from statistics import mean

MAX_SAMPLES = 300


class LatencyTracker:
    """Per-turn latency of one call, so each call shows where the time went.

    reply: the caller stopped talking -> the agent's voice started (what the caller waits).
    end_of_utterance: the caller stopped talking -> we decided their turn was over.
    llm_ttft: request -> first token. tts_ttfb: sentence sent -> first audio.
    turn_model: time the end-of-turn model took to judge a pause; turns_held: pauses it judged as "not finished".
    """

    def __init__(self) -> None:
        self.eou: list[float] = []
        self.llm_ttft: list[float] = []
        self.tts_ttfb: list[float] = []
        self.replies: list[float] = []
        self.turn_model: list[float] = []
        self.turns_held = 0
        self.false_interruptions = 0  # the caller's sound paused the agent, then it carried on

    @staticmethod
    def _add(values: list[float], seconds: float) -> None:
        if 0 <= seconds < 120 and len(values) < MAX_SAMPLES:
            values.append(float(seconds))

    def add_eou(self, seconds: float) -> None:
        self._add(self.eou, seconds)

    def add_llm_ttft(self, seconds: float) -> None:
        self._add(self.llm_ttft, seconds)

    def add_tts_ttfb(self, seconds: float) -> None:
        self._add(self.tts_ttfb, seconds)

    def add_reply(self, seconds: float) -> None:
        self._add(self.replies, seconds)

    def add_turn_model(self, seconds: float) -> None:
        self._add(self.turn_model, seconds)

    def summary(self) -> dict[str, object]:
        def avg_ms(values: list[float]) -> float | None:
            return round(mean(values) * 1000) if values else None

        return {
            "turns": len(self.replies),
            "avg_end_of_utterance_ms": avg_ms(self.eou),
            "avg_llm_ttft_ms": avg_ms(self.llm_ttft),
            "avg_tts_ttfb_ms": avg_ms(self.tts_ttfb),
            "avg_reply_ms": avg_ms(self.replies),
            "reply_measured": bool(self.replies),
            "false_interruptions": self.false_interruptions,
            "avg_turn_model_ms": avg_ms(self.turn_model),
            "turns_held": self.turns_held,
            "reply_samples_ms": [round(r * 1000) for r in self.replies],
        }
