"""The AI agent designer: a business describes the calling agent it needs in plain words, and we build it.

The model returns a draft in a fixed JSON shape. We turn the draft into an AgentConfig and check it with the same
rules as a hand-made agent (validate_plan), so the designer can never produce something a person could not save.
Nothing is saved here: the console shows the draft, and the person creates the agent or the new version from it.

Providers speak the OpenAI chat API: OpenAI by default, Groq as an option. Add others in `_complete`.
"""

import json
import logging
from typing import Any, Literal

import httpx
from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings
from app.models.tenancy import Organization, Plan
from app.schemas.agent import AgentConfig, AgentVersionOut
from app.schemas.agent_tools import ToolConfig
from app.schemas.playground import VOICES
from app.services.agents import validate_plan

logger = logging.getLogger(__name__)

ENDPOINTS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}
DEFAULT_MODELS = {"openai": "gpt-5.4-mini", "groq": "openai/gpt-oss-120b"}
TRIAL_PROMPT_CHARS = 4000
CUSTOMER_PROMPT_CHARS = 12000
LANGUAGES: list[str] = ["en-IN", "en-US", "hi", "multi"]


class DraftField(BaseModel):
    name: str
    description: str
    type: Literal["string", "number", "boolean", "enum"]
    options: list[str]


class Draft(BaseModel):
    """What the model returns. Mirrors DRAFT_SCHEMA."""

    name: str
    summary: str
    changes: list[str]
    questions: list[str]
    language: Literal["en-IN", "en-US", "hi", "multi"]
    voice: str
    first_message: str
    prompt: str
    analysis_fields: list[DraftField]
    can_end_call: bool


class DesignOut(BaseModel):
    """A draft agent for the person to review. `config` saves as is through the normal agent endpoints."""

    name: str
    summary: str = Field(description="What the agent will do, in plain words")
    changes: list[str] = Field(default_factory=list, description="Redesign only: what changed")
    questions: list[str] = Field(default_factory=list, description="Answer these to get a better agent")
    config: AgentConfig


def _draft_schema() -> dict[str, Any]:
    """JSON schema for the model's answer, in the strict form OpenAI structured outputs require."""
    field = {
        "type": "object",
        "additionalProperties": False,
        "required": ["name", "description", "type", "options"],
        "properties": {
            "name": {"type": "string", "description": "snake_case key, e.g. visit_date"},
            "description": {"type": "string", "description": "What to look for in the call, one sentence"},
            "type": {"type": "string", "enum": ["string", "number", "boolean", "enum"]},
            "options": {"type": "array", "items": {"type": "string"}, "description": "Allowed values for enum"},
        },
    }
    props: dict[str, Any] = {
        "name": {"type": "string", "description": "Short agent name, e.g. 'Site visit booking'"},
        "summary": {"type": "string", "description": "Two or three plain sentences for the business owner"},
        "changes": {"type": "array", "items": {"type": "string"}, "description": "Redesign: each change made"},
        "questions": {"type": "array", "items": {"type": "string"}, "description": "At most 3 missing facts"},
        "language": {"type": "string", "enum": LANGUAGES},
        "voice": {"type": "string", "enum": sorted({v.name for v in VOICES})},
        "first_message": {"type": "string"},
        "prompt": {"type": "string"},
        "analysis_fields": {"type": "array", "items": field},
        "can_end_call": {"type": "boolean"},
    }
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def _voice_guide() -> str:
    return "\n".join(f"- {v.name} ({v.gender}): {', '.join(v.languages)}" for v in VOICES)


SYSTEM = """You design AI phone agents for Indian businesses that have no technical staff. From the owner's
description (and their call script or notes, if given) you write the complete agent: how it introduces itself,
what it says and asks, what it must never do, and which answers to record from every call.

# The prompt you write
Write it as instructions to the agent, in English, with these sections:
Role (who it is and which business it speaks for), Goal (what a good call achieves),
Conversation (the steps, in order, one question at a time), Facts (only what the owner gave you: hours, prices,
addresses, offers), Rules, and Ending (when and how to end the call).
- Never invent facts, prices, offers or policies. If the owner did not give a fact, the agent says the team will
  confirm it, and you add a question for the owner.
- If the owner gave a call script, follow its order and wording closely.
- Rules always include: be polite and patient; never threaten, pressure or shame anyone (payment reminders
  included); if asked whether it is a human, say it is an AI assistant of the business; if the person asks not to
  be called again, apologise, say it will be noted, and end the call.
- Use placeholders in curly braces for details that change per call, such as {name} for the person's name, and
  only where they are truly needed. The business name is written out, not a placeholder.
- Do not add rules about formatting, short sentences or language: the platform adds those itself.
- Keep the prompt under {max_chars} characters.

# Other parts
- first_message: what the agent says first, one or two short sentences, in the agent's language. Outbound calls
  greet the person by {name} and say who is calling and why.
- language: "multi" (Hinglish: Hindi mixed with English, the default for Indian businesses unless the owner asks
  otherwise), "hi" (pure Hindi), "en-IN" (Indian English) or "en-US".
- voice: pick one that speaks the chosen language:
{voices}
- analysis_fields: 2 to 6 answers the owner will want in a report or spreadsheet, as snake_case names.
  Prefer boolean or enum for yes/no and fixed choices; enum needs options.
- can_end_call: true unless the owner wants the caller to hang up themselves.
- questions: at most 3 short questions about facts the owner did not give that would clearly improve the agent.
  Empty when nothing important is missing.
- summary: two or three plain sentences telling the owner what the agent will do.
- changes: when you are updating an existing agent, list each change in a few words; otherwise empty."""


def _system(org: Organization) -> str:
    max_chars = CUSTOMER_PROMPT_CHARS if org.plan == Plan.CUSTOMER else TRIAL_PROMPT_CHARS
    return SYSTEM.replace("{max_chars}", str(max_chars - 300)).replace("{voices}", _voice_guide())


async def _complete(messages: list[dict[str, str]], client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    settings = get_settings()
    provider = settings.designer_provider
    key = settings.openai_api_key if provider == "openai" else settings.groq_api_key
    if not key:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "DESIGNER_OFF", "message": "The AI agent designer is not set up on this platform yet."},
        )
    body: dict[str, Any] = {
        "model": settings.designer_model or DEFAULT_MODELS[provider],
        "messages": messages,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "agent_draft", "strict": True, "schema": _draft_schema()},
        },
    }
    owned = client is None
    client = client or httpx.AsyncClient(timeout=90)
    try:
        r = await client.post(ENDPOINTS[provider], json=body, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The AI designer could not be reached. Try again.") from exc
    finally:
        if owned:
            await client.aclose()
    if r.status_code != 200:
        logger.warning("designer %s returned %s: %s", provider, r.status_code, r.text[:500])
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The AI designer is not available right now. Try again.")
    try:
        content = r.json()["choices"][0]["message"]["content"]
        result: dict[str, Any] = json.loads(content)
        return result
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The AI designer gave an answer we could not read.") from exc


def _voice_id(name: str, language: str) -> str:
    fits = [v for v in VOICES if language in v.languages]
    chosen = next((v for v in fits if v.name == name), fits[0])
    return chosen.id


def to_config(draft: Draft, base: AgentConfig | None) -> AgentConfig:
    """The draft as an agent config. A redesign keeps what the designer does not touch (knowledge, other tools,
    models), so changing the wording never drops a customer's integrations."""
    others = [t for t in (base.tools if base else []) if t.type != "end_call"]
    end_call = (
        [ToolConfig(type="end_call", name="finish_conversation", description="End the call after saying goodbye.")]
        if draft.can_end_call
        else []
    )
    fields = []
    for f in draft.analysis_fields[:30]:
        fields.append(
            {
                "name": f.name,
                "description": f.description,
                "type": f.type if f.type != "enum" or f.options else "string",
                "options": f.options[:20] if f.type == "enum" else [],
            }
        )
    data: dict[str, Any] = (base.model_dump() if base else {}) | {
        "mode": "PROMPT",
        "flow_graph": None,
        "prompt": draft.prompt.strip(),
        "first_message": draft.first_message.strip(),
        "language": draft.language,
        "analysis_fields": fields,
        "tools": [t.model_dump() for t in others + end_call],
    }
    config = AgentConfig.model_validate(data)
    config.tts.voice = _voice_id(draft.voice, draft.language)
    return config


async def _design(org: Organization, messages: list[dict[str, str]], base: AgentConfig | None) -> DesignOut:
    """Ask the model; if its draft breaks a rule, show it the problem and ask once more."""
    for attempt in range(2):
        raw = await _complete(messages)
        try:
            draft = Draft.model_validate(raw)
            config = to_config(draft, base)
            validate_plan(org, config)
        except (ValidationError, ValueError, HTTPException) as exc:
            problem = exc.detail if isinstance(exc, HTTPException) else str(exc)
            logger.info("designer draft rejected (attempt %s): %s", attempt + 1, str(problem)[:300])
            if attempt == 1:
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY, "The AI designer could not build a valid agent. Try rewording."
                ) from exc
            limit = CUSTOMER_PROMPT_CHARS if org.plan == Plan.CUSTOMER else TRIAL_PROMPT_CHARS
            messages = [
                *messages,
                {"role": "assistant", "content": json.dumps(raw)},
                {
                    "role": "user",
                    "content": f"That draft cannot be saved: {problem}. Fix it. The prompt must stay under "
                    f"{limit - 300} characters and analysis field names must be snake_case.",
                },
            ]
            continue
        return DesignOut(
            name=draft.name.strip()[:120] or "My agent",
            summary=draft.summary.strip(),
            changes=[c.strip() for c in draft.changes if c.strip()][:10],
            questions=[q.strip() for q in draft.questions if q.strip()][:3],
            config=config,
        )
    raise AssertionError("unreachable")


class DesignRequest(BaseModel):
    description: str = Field(min_length=10, max_length=3000, description="What the agent should do, in plain words")
    script: str = Field(default="", max_length=15000, description="An existing call script or notes, if any")
    answers: str = Field(default="", max_length=3000, description="Answers to the designer's earlier questions")
    business_name: str = Field(default="", max_length=200)


class RedesignRequest(BaseModel):
    instruction: str = Field(min_length=3, max_length=2000, description="What to change, in plain words")


async def design(org: Organization, body: DesignRequest) -> DesignOut:
    parts = [f"Business name: {body.business_name.strip() or org.name}"]
    if org.business_description:
        parts.append(f"About the business: {org.business_description}")
    parts.append(f"The agent the owner wants:\n{body.description.strip()}")
    if body.script.strip():
        parts.append(f"The owner's call script or notes:\n{body.script.strip()}")
    if body.answers.strip():
        parts.append(f"The owner's answers to your earlier questions:\n{body.answers.strip()}")
    messages = [{"role": "system", "content": _system(org)}, {"role": "user", "content": "\n\n".join(parts)}]
    return await _design(org, messages, None)


async def redesign(org: Organization, name: str, current: AgentVersionOut, body: RedesignRequest) -> DesignOut:
    base = AgentConfig.model_validate(current.model_dump())
    voice = next((v.name for v in VOICES if v.id == current.tts.voice), VOICES[0].name)
    now = {
        "name": name,
        "language": current.language,
        "voice": voice,
        "first_message": current.first_message,
        "prompt": current.prompt,
        "analysis_fields": [f.model_dump() for f in current.analysis_fields],
        "can_end_call": any(t.type == "end_call" for t in current.tools),
    }
    user = (
        f"Business name: {org.name}\n\nThe agent as it is now:\n{json.dumps(now, ensure_ascii=False, indent=1)}"
        f"\n\nThe owner wants this change:\n{body.instruction.strip()}\n\n"
        "Change only what the owner asked for and keep everything else as it is. List each change in `changes`."
    )
    messages = [{"role": "system", "content": _system(org)}, {"role": "user", "content": user}]
    return await _design(org, messages, base)
