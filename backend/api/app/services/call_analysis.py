"""Post-call analysis: a summary, an outcome label and the agent's own fields, read from the transcript by an LLM."""

import json
import logging
from datetime import datetime, timedelta
from typing import Any

import httpx

from app.core.config import get_settings
from app.prompts.call_analysis import IST, OUTCOMES, build_system_prompt

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


# Calls that never became a conversation get their outcome from how they ended, without an LLM call.
END_REASON_OUTCOMES = {
    "busy": "busy",
    "no_answer": "no_answer",
    "dial_failed": "failed",
    "dispatch_failed": "failed",
    "agent_did_not_join": "failed",
    "error": "failed",
    "cancelled": "cancelled",
    "voicemail": "voicemail",
    "technical_error": "failed",
    "runtime_error": "failed",
}

# Ended this way, whatever was said came from a recording: nothing to analyse.
MACHINE_END_REASONS = {"voicemail"}

# The call connected but the person was not served: a campaign calls them again.
RETRY_END_REASONS = MACHINE_END_REASONS | {"technical_error", "runtime_error", "no_response"}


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


# A callback further out than this is not a plan the dialer should keep.
MAX_CALLBACK_DAYS = 30


def parse_callback(value: Any, now: datetime) -> datetime | None:
    """The LLM's callback time, if it is a real time with an offset, in the future and within MAX_CALLBACK_DAYS."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        at = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if at.tzinfo is None or not now < at <= now + timedelta(days=MAX_CALLBACK_DAYS):
        return None
    return at


async def analyze(
    transcript: list[dict[str, Any]],
    fields: list[dict[str, Any]],
    client: httpx.AsyncClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Returns {"summary", "outcome", "extracted", "callback_at"}. Raises on API or parse errors (the caller
    decides)."""
    settings = get_settings()
    now = now or datetime.now(IST)
    body: dict[str, Any] = {
        "model": settings.analysis_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": build_system_prompt(fields, now)},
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
        "callback_at": parse_callback(parsed.get("callback_at"), now),
    }
