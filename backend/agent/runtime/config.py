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
    """Runtime settings. Provider keys (DEEPGRAM_API_KEY, GROQ_API_KEY, ...) are read from the environment."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    api_url: str = "http://localhost:8100"
    # Shared with the API: authenticates our calls to /v1/internal and checks browsers' call tokens.
    agent_secret: str = ""
    # Asterisk connects here with each answered phone call (AudioSocket). Reach it only over the private tunnel.
    audiosocket_host: str = "0.0.0.0"
    audiosocket_port: int = 9092
    # Browsers connect here for test calls (WebSocket at /ws). Put it behind TLS (wss://) in production.
    media_ws_host: str = "0.0.0.0"
    media_ws_port: int = 8765
    # Calls this process takes at once; more are refused (Asterisk hangs up, the browser sees an error).
    max_calls: int = 20
    # Clean the caller's audio (GTCRN) before VAD, turn detection and speech-to-text. About 7% of one CPU core per
    # call. NOISE_SUPPRESSION_STT=false sends the original audio to speech-to-text (cleaned audio still drives
    # turn-taking), in case a provider transcribes the cleaned audio worse.
    noise_suppression: bool = True
    noise_suppression_stt: bool = True
    # Decide the end of the caller's turn with the Smart Turn model instead of silence alone. Below the threshold the
    # caller only paused: wait up to SMART_TURN_MAX_WAIT_S of silence for them to go on.
    smart_turn: bool = True
    smart_turn_threshold: float = 0.5
    smart_turn_max_wait_s: float = 2.0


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
    # Outbound calls answered by a machine: {"detect": bool, "action": "hangup" | "leave_message", "message": str}.
    voicemail: dict[str, Any] = {}
    # Record the call (both sides) and upload it when the call ends.
    record: bool = False
