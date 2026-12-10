import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_env_file() -> Path | None:
    """The repo-root .env shared by the API and the agent; absent in a Docker image."""
    parents = Path(__file__).resolve().parents  # runtime, agent, apps, <repo root>
    return parents[3] / ".env" if len(parents) > 3 else None


ENV_FILE = _repo_env_file()


class Settings(BaseSettings):
    """Runtime settings. LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET are read by LiveKit itself."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    api_url: str = "http://localhost:8100"
    agent_secret: str = ""
    # Must match LIVEKIT_AGENT_NAME on the API: rooms dispatch this agent by name.
    agent_name: str = "vap-agent"


@lru_cache
def get_settings() -> Settings:
    return Settings()


class ToolSpec(BaseModel):
    """A tool the AI may call. Webhook URLs, headers and database details stay on the API."""

    type: str
    name: str
    description: str
    parameters: list[dict[str, Any]] = []
    phone: str | None = None


class AgentRuntimeConfig(BaseModel):
    """One call's agent config, from GET /v1/internal/calls/{id}/config.

    Mirrors AgentRuntimeConfig in backend/api/app/schemas/call.py. Provider blocks stay dicts here
    so the API can add provider options without breaking older runtimes.
    """

    call_id: uuid.UUID
    org_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: uuid.UUID
    direction: str
    to_number: str | None = None
    from_number: str | None = None
    sip_trunk_id: str | None = None
    ring_timeout_s: int = 40
    max_call_s: int = 1200
    mode: str
    prompt: str
    flow_graph: dict[str, Any] | None = None
    call_flow: str = "ivr_ai"
    has_knowledge: bool = False
    tools: list[ToolSpec] = []
    first_message: str
    language: str
    stt: dict[str, Any]
    llm: dict[str, Any]
    tts: dict[str, Any]
    # "pipeline": STT -> LLM -> TTS. "realtime": one speech-to-speech model, settings in `realtime`.
    engine: str = "pipeline"
    realtime: dict[str, Any] = {}
    # Say the first message, then hang up without listening (phone verification codes).
    announce_only: bool = False
