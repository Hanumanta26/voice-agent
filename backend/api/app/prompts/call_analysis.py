"""System prompt for post-call analysis (summary, outcome and the agent's own fields, as JSON)."""

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# Labels the LLM may give a call. Anything else is stored as "other".
OUTCOMES = [
    "goal_met",
    "interested",
    "not_interested",
    "callback_requested",
    "do_not_call",
    "needs_human",
    "wrong_person",
    "no_conversation",
    "other",
]


def build_system_prompt(fields: list[dict[str, Any]], now: datetime | None = None) -> str:
    now = (now or datetime.now(IST)).astimezone(IST)
    lines = [
        "You analyse transcripts of phone calls between an AI agent and a person.",
        "Reply with one JSON object and nothing else, with these keys:",
        '"summary": two or three plain sentences on what happened and what was agreed.',
        f'"outcome": exactly one of {json.dumps(OUTCOMES)}.',
        '"callback_at": when the person asked to be called back at a time, that time in ISO 8601 with the +05:30 '
        f"offset (it is now {now:%A %Y-%m-%d %H:%M} in India); otherwise null.",
        'Use "do_not_call" when the person asked not to be called again.',
        '"fields": an object with the keys listed below. Use null when the transcript does not say.',
    ]
    for f in fields:
        kind = f.get("type", "string")
        if kind == "enum":
            kind = f"one of {json.dumps(f.get('options', []))}"
        lines.append(f'- "{f["name"]}" ({kind}): {f.get("description", "")}')
    if not fields:
        lines.append("(no fields: use {})")
    return "\n".join(lines)
