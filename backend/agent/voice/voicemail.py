"""Answering-machine detection on outbound calls: a voicemail greeting, an operator announcement ("the number you are
calling is switched off") or a recorded menu answered instead of a person.

Three signals, during the first WINDOW_S seconds after the call is answered:

- **Phrases** in what the other side says, in English and Hindi: "leave a message", "after the beep", "switched
  off", "not reachable", "आप जिस नंबर पर कॉल कर रहे हैं", "कृपया थोड़ी देर बाद प्रयास करें"... Only wording that
  recordings use, not what a busy person says ("call me later" is a person).
- **A beep**: a steady single tone for at least 160 ms, as a voicemail plays before recording.
- **The LLM**: the agent gets a voicemail_detected tool for anything else that is clearly a recording (a company's
  IVR menu, an unusual greeting).

Then, per the agent's settings: hang up at once, or wait for the greeting to finish (a beep or a pause), leave the
agent's message, and hang up. Either way the call ends with the reason "voicemail", so campaigns call the contact
again later.
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np

from runtime.config import AgentRuntimeConfig

if TYPE_CHECKING:
    from voice.conversation import Conversation, Tool

logger = logging.getLogger("vap.voicemail")

WINDOW_S = 30.0  # machines speak first, right after the answer; later on it is a person
GREETING_DONE_S = 1.2  # silence after the greeting before leaving a message
GREETING_MAX_WAIT_S = 20.0  # leave the message anyway after this long
END_REASON = "voicemail"

PHRASES = re.compile(
    "|".join(
        [
            # English: voicemail
            r"voice ?mail",
            r"mail ?box",
            r"leave (?:a|your|me a) (?:message|name)",
            r"after the (?:tone|beep)",
            r"record your message",
            r"(?:automatic|automated) (?:voice )?message",
            r"not available to take (?:your|the|this) call",
            # English: operator announcements
            r"number you (?:have )?(?:dialled|dialed|called|are calling|are trying to reach)",
            r"(?:is|are) (?:currently )?switched off",
            r"not reachable|unreachable",
            r"out of (?:network )?coverage",
            r"please try (?:again )?later",
            # Hindi (Devanagari): voicemail and announcements
            r"वॉ[इय]स ?मेल",
            r"बीप (?:की आवाज़? )?के बाद",
            r"संदेश (?:रिकॉर्ड|छोड़)",
            r"जिस (?:नंबर|नम्बर) (?:पर|को)",
            r"स्विच (?:ऑफ|ऑफ़|off)",
            r"पहुं?ँ?च से बाहर",
            r"(?:कवरेज|नेटवर्क) क्षेत्र से बाहर",
            r"(?:प्रयास|कोशिश) करें",
            # Hindi in Latin script (English speech-to-text on a Hindi announcement)
            r"jis (?:number|no\.?) (?:par|pe|ko)",
            r"pahunch se bahar",
        ]
    ),
    re.IGNORECASE,
)

TOOL_HINT = (
    "\n\n# Answering machines\nThis is an outbound call. If it is answered by a voicemail greeting, an answering "
    "machine, a network announcement (number switched off, not reachable, busy) or a recorded menu instead of a "
    "person, call voicemail_detected at once and say nothing else. Never call it when a person is speaking, even if "
    "they are busy or ask you to call later."
)


def is_machine_phrase(text: str) -> bool:
    return PHRASES.search(text) is not None


class BeepDetector:
    """A steady single tone between 300 and 3400 Hz lasting at least `min_ms`: the beep before a voicemail records.
    Works on the original audio (noise suppression may remove tones)."""

    def __init__(self, sample_rate: int, *, min_ms: int = 160) -> None:
        self.rate = sample_rate
        self.frame = sample_rate // 50  # 20 ms
        self._need = max(1, min_ms // 20)
        self._buf = np.zeros(0, dtype=np.float32)
        self._run = 0
        self._freq = 0.0
        self._window = np.hanning(self.frame).astype(np.float32)
        freqs = np.fft.rfftfreq(self.frame, 1 / sample_rate)
        self._band = (freqs >= 300) & (freqs <= 3400)
        self._freqs = freqs

    def push(self, pcm: bytes) -> bool:
        self._buf = np.concatenate([self._buf, np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0])
        heard = False
        while len(self._buf) >= self.frame:
            frame, self._buf = self._buf[: self.frame], self._buf[self.frame :]
            heard = self._step(frame) or heard
        return heard

    def _step(self, frame: np.ndarray) -> bool:
        if np.sqrt(np.mean(frame**2)) < 0.01:  # quieter than about -40 dBFS: not a beep
            self._run = 0
            return False
        power = np.abs(np.fft.rfft(frame * self._window)) ** 2
        band = np.where(self._band, power, 0.0)
        peak = int(np.argmax(band))
        tone = band[max(0, peak - 1) : peak + 2].sum() / (power.sum() + 1e-12)
        freq = float(self._freqs[peak])
        if tone > 0.7 and (self._run == 0 or abs(freq - self._freq) <= 60):
            self._run += 1
            self._freq = freq
        else:
            self._run = 0
        return self._run >= self._need


class VoicemailWatch:
    """Watches the first seconds of an outbound call for a machine, and acts on it."""

    def __init__(
        self,
        cfg: AgentRuntimeConfig,
        conv: "Conversation",
        report: Callable[[str, dict[str, Any]], None],
        sample_rate: int,
    ) -> None:
        settings = cfg.voicemail
        self.action = str(settings.get("action") or "hangup")
        self.message = str(settings.get("message") or "").strip()
        if self.action == "leave_message" and not self.message:
            self.action = "hangup"
        self.conv = conv
        self.report = report
        self.started = time.monotonic()
        self.detected = False
        self._beeps = BeepDetector(sample_rate)
        self._beeped = False
        self._finals: list[str] = []
        self._task: asyncio.Task[None] | None = None

    @staticmethod
    def wanted(cfg: AgentRuntimeConfig) -> bool:
        return cfg.direction == "OUTBOUND" and bool(cfg.voicemail.get("detect", True)) and not cfg.announce_only

    def attach(self) -> None:
        self.conv.audio_taps.append(self.audio)
        self.conv.text_taps.append(self.text)

    @property
    def watching(self) -> bool:
        return not self.detected and time.monotonic() - self.started < WINDOW_S

    # --- signals ---------------------------------------------------------------------------------------------------

    def audio(self, pcm: bytes) -> None:
        if not self.watching and not (self.detected and self.action == "leave_message"):
            return
        if self._beeps.push(pcm) and not self._beeped:
            self._beeped = True
            if self.watching:
                self.trigger("beep", "")

    def text(self, text: str, final: bool) -> None:
        if not self.watching:
            return
        heard = " ".join([*self._finals, text]).strip()
        if final:
            self._finals.append(text)
        if is_machine_phrase(heard):
            self.trigger("phrase", heard)

    def tool(self) -> "Tool":
        from voice.conversation import Tool

        async def voicemail_detected(args: dict[str, Any]) -> str | None:
            if self.detected:
                return None
            if time.monotonic() - self.started >= WINDOW_S:
                return "A person is on the call: carry on talking with them."
            self.trigger("agent", " ".join(self._finals))
            return None  # the watch does the talking (or the hanging up)

        return Tool(
            name="voicemail_detected",
            description="The call was answered by a voicemail, an answering machine, a network announcement or a "
            "recorded menu, not a person.",
            parameters={"type": "object", "properties": {}, "required": []},
            handler=voicemail_detected,
        )

    # --- acting on it ----------------------------------------------------------------------------------------------

    def trigger(self, via: str, heard: str) -> None:
        if self.detected:
            return
        self.detected = True
        logger.info("answering machine (%s): %s", via, heard[:120])
        self.report("voicemail", {"via": via, "heard": heard[:300], "action": self.action})
        self.conv.hold_replies = True  # never answer the recording
        self.conv.interrupt()
        self._task = asyncio.create_task(self._act())

    async def _act(self) -> None:
        if self.action == "leave_message":
            await self._wait_for_greeting_end()
            speech = self.conv.say(self.message, allow_interruptions=False)
            await speech.wait_for_playout()
            await asyncio.sleep(0.5)
        await self.conv.hangup(END_REASON)

    async def _wait_for_greeting_end(self) -> None:
        """The beep, or a pause after the greeting, or GREETING_MAX_WAIT_S: whichever comes first."""
        deadline = time.monotonic() + GREETING_MAX_WAIT_S
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            if self._beeped:
                await asyncio.sleep(0.3)  # let the beep finish
                return
            if self.conv.vad.speaking:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= GREETING_DONE_S:
                return
            await asyncio.sleep(0.05)

    async def aclose(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
