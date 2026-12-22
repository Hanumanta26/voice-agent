import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AnyHttpUrl, BaseModel, Field

from app.models.call import CallDirection, CallStatus
from app.schemas.agent import Engine, LlmConfig, RealtimeConfig, SttConfig, TtsConfig, VoicemailConfig
from app.schemas.agent_tools import RuntimeTool
from app.schemas.tenancy import ORM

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
    analyzed_at: datetime | None
    # Longest the call may run (plan limit, capped by the prepaid balance).
    max_duration_s: int | None = None
    # The line it used (null: browser call) and what it cost the org, in paise.
    trunk_id: uuid.UUID | None = None
    charge_paise: int = 0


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


class PlaygroundMetrics(ORM):
    avg_reply_ms: float | None
    p95_reply_ms: float | None
    avg_llm_ttft_ms: float | None
    avg_tts_ttfb_ms: float | None
    interruptions: int


class CallDetail(CallOut):
    metrics: PlaygroundMetrics | None = None
    agent_name: str | None
    events: list[CallEventOut]
    # Built from transcript events while the call runs; from call_results once it has ended.
    transcript: list[TranscriptLine]
    result: CallResultOut | None


PHONE = r"^\+[1-9]\d{6,14}$"


class PhoneCallCreate(BaseModel):
    # Our line dials Indian numbers only (checked when the line is chosen); an org's own SIP line may dial anywhere.
    to_number: str = Field(pattern=PHONE, description="Number in +E.164 form, e.g. +919876543210")
    from_number: str | None = Field(
        default=None, pattern=PHONE, description="One of your numbers to call from; default: your default number"
    )
    variables: dict[str, str] = Field(
        default_factory=dict,
        description="Values for the {placeholders} in the agent's texts. Required for every one it uses, except "
        "{company}, which defaults to your workspace's name",
    )


# --- agent runtime (internal) -------------------------------------------------------------------------


class AgentRuntimeConfig(BaseModel):
    """What the agent runtime needs to run one call. Mirrored in backend/agent/runtime/config.py."""

    call_id: uuid.UUID
    org_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: uuid.UUID
    direction: CallDirection
    # Phone calls: the number called and the number shown. None for browser calls. Asterisk dials; the runtime only
    # talks once the call is answered.
    to_number: str | None = None
    from_number: str | None = None
    max_call_s: int = 1200
    mode: str
    prompt: str
    flow_graph: dict[str, Any] | None = None
    call_flow: str = "ivr_ai"
    has_knowledge: bool = False
    tools: list[RuntimeTool] = Field(default_factory=list)
    first_message: str
    language: str
    stt: SttConfig
    llm: LlmConfig
    tts: TtsConfig
    engine: Engine = "pipeline"
    realtime: RealtimeConfig = Field(default_factory=RealtimeConfig)
    # Say the first message, then hang up without listening (phone verification codes).
    announce_only: bool = False
    voicemail: VoicemailConfig = Field(default_factory=VoicemailConfig)
    # Record the call and upload it to POST /v1/internal/calls/{id}/recording when it ends.
    record: bool = False


class InboundCallIn(BaseModel):
    """The call controller: someone dialled one of our numbers or an org's own (Asterisk channel `channel_id`)."""

    channel_id: str = Field(min_length=1, max_length=120)
    dialled: str = Field(min_length=1, max_length=40)
    caller: str = Field(default="", max_length=40)


class ControllerCall(BaseModel):
    """What the call controller needs to know about a call to manage its legs."""

    call_id: uuid.UUID
    phone_channel: str  # the phone leg's Asterisk channel id
    answered: bool
    ended: bool


class TransferIn(BaseModel):
    """Sent by the agent runtime when the agent hands the caller to a person."""

    to_number: str = Field(pattern=PHONE)


EventType = Literal[
    "ringing",
    "answered",
    "transcript",
    "step",
    "tool",
    "transfer",
    "ended",
    "error",
    "metrics",
    "voicemail",
    "warning",  # a provider failed and the runtime worked around it: {"part": "llm" | "tts" | "stt", "message"}
]


class CallEventIn(BaseModel):
    type: EventType
    payload: dict[str, Any] = Field(default_factory=dict)
    at: datetime | None = None


# --- public API (X-API-Key) ---------------------------------------------------------------------------


class PublicCallCreate(BaseModel):
    agent_id: uuid.UUID
    to_number: str = Field(
        pattern=PHONE, description="Number in +E.164 form. Our line calls Indian numbers only (+91 and 10 digits)"
    )
    from_number: str | None = Field(
        default=None, pattern=PHONE, description="One of your numbers to call from; default: your default number"
    )
    variables: dict[str, str | int | float | bool] = Field(
        default_factory=dict,
        description="Filled into {placeholders} in the agent's texts. The call is refused (422, "
        "MISSING_DETAILS) if one has no value; {company} defaults to your workspace's name",
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Your own data; returned as-is in results")
    webhook_url: AnyHttpUrl | None = Field(
        default=None, description="Also send this call's results here (on top of your registered webhooks)"
    )


class PublicCall(BaseModel):
    """A call as customer systems see it: in GET /v1/calls/{id} and in the call.completed webhook."""

    id: uuid.UUID
    agent_id: uuid.UUID | None
    agent_version_id: uuid.UUID | None
    direction: CallDirection
    status: CallStatus
    to_number: str | None
    from_number: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    duration_s: float | None
    end_reason: str
    variables: dict[str, Any]
    metadata: dict[str, Any]
    transcript: list[TranscriptLine]
    summary: str
    outcome: str
    extracted: dict[str, Any]
    recording_url: str | None
    analyzed: bool = Field(description="True once summary, outcome and extracted are final")


class KnowledgeQuery(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


class ToolCallIn(BaseModel):
    args: dict[str, Any] = {}


class ToolResult(BaseModel):
    ok: bool
    result: str
