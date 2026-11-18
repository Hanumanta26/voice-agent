import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.agents.models import AgentMode
from app.modules.tenancy.schemas import ORM

# Languages the default stack (Deepgram nova-3 + Cartesia sonic-3) handles well.
# "multi" is Deepgram's code-switching mode, used for Hinglish.
Language = Literal["en-IN", "en-US", "hi", "multi"]


class SttConfig(BaseModel):
    provider: Literal["deepgram"] = "deepgram"
    model: str = Field(default="nova-3", max_length=80)


class LlmConfig(BaseModel):
    provider: Literal["groq"] = "groq"
    model: str = Field(default="openai/gpt-oss-20b", max_length=120)
    temperature: float = Field(default=0.6, ge=0, le=2)


class TtsConfig(BaseModel):
    provider: Literal["cartesia"] = "cartesia"
    model: str = Field(default="sonic-3", max_length=80)
    voice: str = Field(default="f786b574-daa5-4673-aa0c-cbe3e8534c02", max_length=80, description="Cartesia voice id")


class AgentConfig(BaseModel):
    """Everything that changes how an agent behaves. Saving it creates a new version."""

    mode: Literal[AgentMode.PROMPT] = AgentMode.PROMPT
    prompt: str = Field(min_length=1, max_length=20_000)
    first_message: str = Field(default="", max_length=1_000, description="Spoken first. Empty = wait for the caller.")
    language: Language = "en-IN"
    stt: SttConfig = Field(default_factory=SttConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)
    tts: TtsConfig = Field(default_factory=TtsConfig)


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    use_case: str = Field(default="custom", max_length=40)
    config: AgentConfig


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    use_case: str | None = Field(default=None, max_length=40)


class AgentVersionOut(ORM):
    id: uuid.UUID
    version: int
    mode: AgentMode
    prompt: str
    first_message: str
    language: str
    stt: SttConfig
    llm: LlmConfig
    tts: TtsConfig
    created_at: datetime


class AgentOut(ORM):
    id: uuid.UUID
    name: str
    use_case: str
    created_at: datetime
    current_version: AgentVersionOut | None


class TestCallOut(BaseModel):
    call_id: uuid.UUID
    room_name: str
    livekit_url: str
    token: str
