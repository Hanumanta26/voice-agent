from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from runtime.config import AgentRuntimeConfig
from tools import extra_instructions

if TYPE_CHECKING:
    from voice.conversation import Conversation, Tool

# Added to every prompt: the customer writes the business behaviour, we add what a phone voice needs.
VOICE_RULES = """

# How to speak
You are on a live voice call. Keep each reply to one or two short sentences. Ask one question, then stop and wait
for the answer: never answer for the caller or go on as if they had replied.
Say only facts you were given. If you are asked something you were not told, such as a price, say the team will
confirm it.
Never use markdown, lists, emojis or special characters: everything you write is spoken aloud.
Say numbers, dates and amounts the way a person would say them."""

# The prompt is usually written in English, so the LLM must be told which language to answer in. The voice reads
# Devanagari as Hindi, so Hindi words are written in Devanagari and English words in Latin script.
MISHEARD = """
What the caller says reaches you through speech recognition, which makes mistakes. If it looks like another language
or makes no sense, it was misheard: ask them to say it again."""
LANGUAGE_RULES = {
    "hi": """

# Language
Speak only in simple, natural Hindi, the way people talk on the phone. Write every word in Devanagari script.
Keep brand names, numbers and common English terms (like "payment" or "appointment") as people say them."""
    + MISHEARD,
    "multi": """

# Language
Speak only Hindi, English, or natural Hinglish: everyday Hindi mixed with the English words people in Indian cities
use. Never answer in any other language.
If the caller speaks or asks for Hindi, switch to Hindi and stay in it; if they speak or ask for English, use English.
You can always speak both: never say you cannot.
Write Hindi words in Devanagari script and English words in Latin script."""
    + MISHEARD,
}


IST = timezone(timedelta(hours=5, minutes=30))  # fixed offset: needs no time zone database


def now_rule(now: datetime | None = None) -> str:
    """The real date: prompts are written once, and one that says "today is ..." is wrong from the next day on."""
    now = (now or datetime.now(IST)).astimezone(IST)
    return (
        f"\n\n# Today\nIt is {now:%A, %d %B %Y, %I:%M %p} in India. This is the real date and time: if another "
        "date is given as today's above, ignore it."
    )


def voice_rules(cfg: AgentRuntimeConfig) -> str:
    return VOICE_RULES + LANGUAGE_RULES.get(cfg.language, "") + now_rule()


# Used when an agent places a call but has no first message: the person who answers waits for the caller to speak.
OUTBOUND_GREETING = "The person you called just answered. Greet them and say in one short sentence why you are calling."


def instructions_for(cfg: AgentRuntimeConfig) -> str:
    return cfg.prompt.strip() + voice_rules(cfg) + extra_instructions(cfg)


def opening(cfg: AgentRuntimeConfig) -> tuple[str, str] | None:
    """How the agent opens the call: ("say", text) word for word, ("generate", instructions), or None to listen."""
    if cfg.first_message.strip():
        if cfg.engine == "realtime":
            # A speech-to-speech model has no separate voice to read text aloud: it says the line itself.
            return (
                "generate",
                f'Start the call by saying exactly this, in this language: "{cfg.first_message.strip()}"',
            )
        return ("say", cfg.first_message.strip())
    if cfg.direction == "OUTBOUND":
        return ("generate", OUTBOUND_GREETING)
    return None


class PromptAgent:
    """Prompt mode: the customer's prompt drives the whole conversation."""

    def __init__(self, cfg: AgentRuntimeConfig, tools: "list[Tool] | None" = None) -> None:
        self.instructions = instructions_for(cfg)
        self.tools = tools or []
        self._opening = opening(cfg)
        # A verification code is read out to the end, even if the person says "hello" over it.
        self._interruptible = not cfg.announce_only

    async def on_enter(self, conv: "Conversation") -> None:
        if self._opening is None:
            return
        kind, text = self._opening
        if kind == "say":
            # Spoken word for word, so the opening line is exactly what the customer wrote.
            conv.say(text, allow_interruptions=self._interruptible)
        else:
            conv.generate_reply(instructions=text, allow_interruptions=self._interruptible)

    async def on_user_turn(self, conv: "Conversation", text: str) -> bool:
        return False
