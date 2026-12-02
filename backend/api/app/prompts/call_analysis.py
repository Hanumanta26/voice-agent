"""System prompt for post-call analysis (summary, outcome and the agent's own fields, as JSON)."""

import json
from typing import Any

# Labels the LLM may give a call. Anything else is stored as "other".
OUTCOMES = [
    "goal_met",
    "interested",
    "not_interested",
    "callback_requested",
    "needs_human",
    "wrong_person",
    "no_conversation",
    "other",
]


def build_system_prompt(fields: list[dict[str, Any]]) -> str:
    lines = [
        "You analyse transcripts of phone calls between an AI agent and a person.",
        "Reply with one JSON object and nothing else, with these keys:",
        '"summary": two or three plain sentences on what happened and what was agreed.',
        f'"outcome": exactly one of {json.dumps(OUTCOMES)}.',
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
