from typing import Any

from livekit.agents import Agent

from runtime.config import AgentRuntimeConfig
from tools import extra_instructions

# Added to every prompt: the customer writes the business behaviour, we add what a phone voice needs.
VOICE_RULES = """

# How to speak
You are on a live voice call. Keep each reply to one or two short sentences. Ask one question at a time.
Never use markdown, lists, emojis or special characters: everything you write is spoken aloud.
Say numbers, dates and amounts the way a person would say them."""

# Used when an agent places a call but has no first message: the person who answers waits for the caller to speak.
OUTBOUND_GREETING = "The person you called just answered. Greet them and say in one short sentence why you are calling."


def instructions_for(cfg: AgentRuntimeConfig) -> str:
    return cfg.prompt.strip() + VOICE_RULES + extra_instructions(cfg)


def opening(cfg: AgentRuntimeConfig) -> tuple[str, str] | None:
    """How the agent opens the call: ("say", text) word for word, ("generate", instructions), or None to listen."""
    if cfg.first_message.strip():
        return ("say", cfg.first_message.strip())
    if cfg.direction == "OUTBOUND":
        return ("generate", OUTBOUND_GREETING)
    return None


class PromptAgent(Agent):
    """Prompt mode: the customer's prompt drives the whole conversation."""

    def __init__(self, cfg: AgentRuntimeConfig, tools: list[Any] | None = None) -> None:
        super().__init__(instructions=instructions_for(cfg), tools=tools or [])
        self._opening = opening(cfg)

    async def on_enter(self) -> None:
        if self._opening is None:
            return
        kind, text = self._opening
        if kind == "say":
            # Spoken word for word, so the opening line is exactly what the customer wrote.
            self.session.say(text)
        else:
            self.session.generate_reply(instructions=text)
