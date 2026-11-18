"""Post-call analysis: a summary, an outcome label and the agent's own fields, read from the transcript by an LLM."""

import json
import logging
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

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

# Calls that never became a conversation get their outcome from how they ended, without an LLM call.
END_REASON_OUTCOMES = {
    "busy": "busy",
    "no_answer": "no_answer",
    "dial_failed": "failed",
    "dispatch_failed": "failed",
    "agent_did_not_join": "failed",
    "error": "failed",
    "cancelled": "cancelled",
}


def _system_prompt(fields: list[dict[str, Any]]) -> str:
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


def _transcript_text(transcript: list[dict[str, Any]]) -> str:
    return "\n".join(f"{'Agent' if t.get('role') == 'agent' else 'Person'}: {t.get('text', '')}" for t in transcript)


def coerce_fields(raw: Any, fields: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep only the declared fields, with the declared types; anything else becomes null."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {}
    for f in fields:
        value = raw.get(f["name"])
        kind = f.get("type", "string")
        if value is None:
            out[f["name"]] = None
        elif kind == "number":
            try:
                out[f["name"]] = float(str(value).replace(",", ""))
            except ValueError:
                out[f["name"]] = None
        elif kind == "boolean":
            out[f["name"]] = value if isinstance(value, bool) else str(value).strip().lower() in ("true", "yes", "1")
        elif kind == "enum":
            out[f["name"]] = value if value in f.get("options", []) else None
        else:
            out[f["name"]] = str(value)
    return out


async def analyze(
    transcript: list[dict[str, Any]], fields: list[dict[str, Any]], client: httpx.AsyncClient | None = None
) -> dict[str, Any]:
    """Returns {"summary", "outcome", "extracted"}. Raises on API or parse errors (the caller decides)."""
    settings = get_settings()
    body: dict[str, Any] = {
        "model": settings.analysis_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _system_prompt(fields)},
            {"role": "user", "content": _transcript_text(transcript)},
        ],
    }
    if settings.analysis_model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
    own = client is None
    client = client or httpx.AsyncClient(timeout=60)
    try:
        r = await client.post(GROQ_URL, json=body, headers={"Authorization": f"Bearer {settings.groq_api_key}"})
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
    finally:
        if own:
            await client.aclose()
    parsed = json.loads(content)
    outcome = parsed.get("outcome")
    return {
        "summary": str(parsed.get("summary") or "").strip(),
        "outcome": outcome if outcome in OUTCOMES else "other",
        "extracted": coerce_fields(parsed.get("fields"), fields),
    }
