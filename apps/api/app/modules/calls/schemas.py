import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.agents.schemas import LlmConfig, SttConfig, TtsConfig
from app.modules.calls.models import CallDirection, CallStatus
from app.modules.tenancy.schemas import ORM

# --- console ------------------------------------------------------------------------------------------


class CallOut(ORM):
    id: uuid.UUID
    agent_id: uuid.UUID | None
    agent_version_id: uuid.UUID | None
    direction: CallDirection
    status: CallStatus
    from_number: str | None
    to_number: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    duration_s: float | None
    end_reason: str


class TranscriptLine(BaseModel):
    role: Literal["agent", "user"]
    text: str
    at: datetime


class CallEventOut(ORM):
    id: uuid.UUID
    type: str
    payload: dict[str, Any]
    at: datetime


class CallResultOut(ORM):
    transcript: list[TranscriptLine]
    recording_url: str | None
    summary: str
    extracted: dict[str, Any]
    outcome: str


class CallDetail(CallOut):
    agent_name: str | None
    events: list[CallEventOut]
    # Built from transcript events while the call runs; from call_results once it has ended.
    transcript: list[TranscriptLine]
    result: CallResultOut | None


class PhoneCallCreate(BaseModel):
    # The office gateway only dials Indian mobiles; reject anything else before it costs a channel.
    to_number: str = Field(pattern=r"^\+91[6-9]\d{9}$", description="Indian mobile in E.164, e.g. +919876543210")


# --- agent runtime (internal) -------------------------------------------------------------------------


class AgentRuntimeConfig(BaseModel):
    """What the agent runtime needs to run one call. Mirrored in apps/agent/runtime/config.py."""

    call_id: uuid.UUID
    org_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: uuid.UUID
    direction: CallDirection
    # Phone calls: dial to_number through sip_trunk_id, showing from_number. None for browser calls.
    to_number: str | None = None
    from_number: str | None = None
    sip_trunk_id: str | None = None
    ring_timeout_s: int = 40
    max_call_s: int = 1200
    mode: str
    prompt: str
    first_message: str
    language: str
    stt: SttConfig
    llm: LlmConfig
    tts: TtsConfig


class InboundCallIn(BaseModel):
    """Sent by the agent runtime when a phone call arrives on one of our DIDs."""

    room_name: str = Field(min_length=1, max_length=120)
    to_number: str = Field(min_length=3, max_length=32, description="The DID that was called")
    from_number: str = Field(default="", max_length=32, description="The caller, if the carrier sent it")


EventType = Literal["ringing", "answered", "transcript", "ended", "error", "metrics"]


class CallEventIn(BaseModel):
    type: EventType
    payload: dict[str, Any] = Field(default_factory=dict)
    at: datetime | None = None
