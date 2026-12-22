"""{placeholders} in an agent's texts: which ones a call needs, and what to say when one has no value.

A caller must never hear "am I speaking with {name}?". Outbound calls are refused until every placeholder has a value.
Where we cannot ask (someone calls us, or an older call), the sentence with the blank is left out instead.
"""

import re
from typing import Any

from fastapi import HTTPException

from app.models.agent import AgentVersion

VAR = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
SENTENCE = re.compile(r"(?<=[.!?।])\s+")


class MissingDetails(HTTPException):
    """The call cannot be placed: these placeholders have no value."""

    def __init__(self, names: list[str]) -> None:
        self.names = names
        super().__init__(
            422,
            {
                "code": "MISSING_DETAILS",
                "message": f"This agent needs these details before it can call: {', '.join(names)}",
                "fields": names,
            },
        )


def used(version: AgentVersion) -> list[str]:
    """Placeholders in everything this version may say or be told, in order of appearance."""
    texts = [version.first_message or "", version.prompt or "", str((version.voicemail or {}).get("message", ""))]
    for step in (version.flow_graph or {}).get("flow", []):
        texts += [str(step.get("question", "")), str(step.get("fallback_question", ""))]
    return list(dict.fromkeys(m.group(1) for t in texts for m in VAR.finditer(t)))


def require(version: AgentVersion, variables: dict[str, Any]) -> None:
    missing = [n for n in used(version) if not str(variables.get(n) if variables.get(n) is not None else "").strip()]
    if missing:
        raise MissingDetails(missing)


def spoken(text: str) -> str:
    """Text to read aloud, without the sentences that still have a blank."""
    if not VAR.search(text):
        return text
    return " ".join(s for s in SENTENCE.split(text) if not VAR.search(s)).strip()


def for_prompt(text: str) -> str:
    """Instructions for the LLM: a blank becomes something it will not repeat to the caller."""
    return VAR.sub("(not known)", text)
