from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_env_file() -> Path | None:
    """The repo-root .env shared by the API and the agent; absent in a Docker image."""
    parents = Path(__file__).resolve().parents  # core, app, api, apps, <repo root>
    return parents[4] / ".env" if len(parents) > 4 else None


class Settings(BaseSettings):
    """Runtime configuration: environment variables, then the repo-root .env (local runs only)."""

    model_config = SettingsConfigDict(env_file=_repo_env_file(), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Voice Agent Platform API"
    environment: str = "local"  # local | dev | prod

    database_url: str = "postgresql+asyncpg://vap:vap@localhost:5432/vap"

    jwt_secret: str = Field(default="change-me-local-only-not-for-production", min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    # Optional: made (or kept) a platform admin at startup. The password is only used if the account is new.
    super_admin_email: str = ""
    super_admin_password: str = ""

    # Proxies in front of the API (Caddy, the web console's server, Docker networks). X-Forwarded-For is believed only
    # when the request comes from one of these, so clients cannot pick the IP that rate limits and audit logs see.
    trusted_proxies: str = "127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"

    # Comma-separated origins allowed to call the API from a browser.
    cors_origins: str = "http://localhost:3000"

    # LiveKit: the browser and the agent runtime both connect to livekit_url.
    livekit_url: str = "ws://localhost:7880"
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    # Name the agent runtime registers with; rooms dispatch this agent explicitly.
    livekit_agent_name: str = "vap-agent"
    # Shared secret the agent runtime sends in X-Agent-Secret to the /v1/internal endpoints.
    agent_secret: str = ""

    # Outbound phone calls: a LiveKit SIP outbound trunk (-> office Jio gateway) and the caller ID it may use.
    livekit_sip_trunk_id: str = ""
    livekit_sip_caller_number: str = ""
    sip_ring_timeout_s: int = 40
    sip_max_call_s: int = 1200

    # Post-call analysis (summary, outcome, per-agent fields) through Groq's OpenAI-compatible API.
    groq_api_key: str = ""
    analysis_model: str = "openai/gpt-oss-20b"
    # Background jobs (dialer, post-call analysis, webhook delivery) run in the Arq worker: `python -m app.workers`.
    # Redis is its queue; the API reads the worker's heartbeats from it. Empty = no worker (tests).
    redis_url: str = "redis://127.0.0.1:6379/0"
    trial_seconds: int = Field(900, ge=0)
    trial_days: int = Field(14, ge=1)
    trial_max_call_s: int = Field(180, ge=30)
    trial_max_live_calls: int = Field(2, ge=0)
    trial_daily_minutes_cap: int = Field(150, ge=0)
    signup_enabled: bool = False
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_url: str = ""
    demo_enabled: bool = False
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""
    jobs_interval_s: int = 3
    webhook_timeout_s: float = 10.0

    # AI agent designer: builds an agent from a plain-language description. "openai" uses OPENAI_API_KEY, "groq"
    # uses GROQ_API_KEY. DESIGNER_MODEL empty = the provider's default below.
    designer_provider: Literal["openai", "groq"] = "openai"
    designer_model: str = ""

    # Knowledge base embeddings: OpenAI when a key is set, otherwise a local hashed bag-of-words.
    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    # If set, GET /metrics needs `Authorization: Bearer <token>`. Empty = open (keep it off the public internet).
    metrics_token: str = ""
    # Lets tools call private-network URLs. Only for local development and tests.
    allow_private_urls: bool = False

    # Estimated cost per connected minute in USD, for the usage page. Provider invoices are the truth.
    cost_stt_per_min: float = 0.0043  # Deepgram nova-3 streaming
    cost_llm_per_min: float = 0.002
    cost_tts_per_min: float = 0.03
    cost_telephony_per_min: float = 0.0  # our own Jio trunk: no per-minute carrier markup

    @model_validator(mode="after")
    def _production_safety(self) -> "Settings":
        """In prod, refuse to start with the placeholder secret, a missing agent secret or open private-URL tools."""
        if self.environment != "prod":
            return self
        problems = []
        if self.jwt_secret.startswith("change-me"):
            problems.append("JWT_SECRET is still the placeholder")
        if len(self.agent_secret) < 24:
            problems.append("AGENT_SECRET must be set to at least 24 characters")
        if self.allow_private_urls:
            problems.append("ALLOW_PRIVATE_URLS must be false")
        if not self.redis_url:
            problems.append("REDIS_URL must be set (the job worker needs it)")
        if problems:
            raise ValueError("unsafe production settings: " + "; ".join(problems))
        return self

    @property
    def phone_calls_configured(self) -> bool:
        return self.livekit_configured and bool(self.livekit_sip_trunk_id and self.livekit_sip_caller_number)

    @property
    def livekit_configured(self) -> bool:
        return bool(self.livekit_api_key and self.livekit_api_secret)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
