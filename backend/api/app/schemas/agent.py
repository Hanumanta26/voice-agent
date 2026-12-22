import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.agent import AgentMode
from app.schemas.agent_flow import CallFlow, FlowGraph
from app.schemas.agent_tools import ToolConfig, ToolsOutMixin, validate_tools
from app.schemas.tenancy import ORM

# Languages the default stack (Deepgram nova-3 + Cartesia sonic-3) handles well.
# "multi" is Deepgram's code-switching mode, used for Hinglish.
Language = Literal["en-IN", "en-US", "hi", "multi"]


class SttConfig(BaseModel):
    provider: Literal["deepgram"] = "deepgram"
    model: str = Field(default="nova-3", max_length=80)


class LlmConfig(BaseModel):
    provider: Literal["groq"] = "groq"
    model: str = Field(default="openai/gpt-oss-120b", max_length=120)
    temperature: float = Field(default=0.6, ge=0, le=2)


class TtsConfig(BaseModel):
    provider: Literal["cartesia"] = "cartesia"
    model: str = Field(default="sonic-3", max_length=80)
    voice: str = Field(default="f786b574-daa5-4673-aa0c-cbe3e8534c02", max_length=80, description="Cartesia voice id")


# OpenAI Realtime voices offered for speech-to-speech agents (a subset that suits phone calls).
RealtimeVoice = Literal["marin", "cedar", "coral", "ash"]
Engine = Literal["pipeline", "realtime"]


class RealtimeConfig(BaseModel):
    """Speech-to-speech: one model hears the caller and speaks back, with no separate STT or TTS."""

    provider: Literal["openai"] = "openai"
    model: str = Field(default="gpt-realtime", max_length=80)
    voice: RealtimeVoice = "marin"


class VoicemailConfig(BaseModel):
    """Outbound calls answered by a machine: a voicemail greeting, an operator announcement ("switched off", "not
    reachable") or a recorded menu. The call ends with the reason "voicemail", and campaigns call the contact again."""

    detect: bool = Field(default=True, description="Listen for a machine in the first 30 seconds of outbound calls")
    action: Literal["hangup", "leave_message"] = Field(
        default="hangup", description="hangup: end the call at once. leave_message: wait for the beep, say `message`"
    )
    message: str = Field(default="", max_length=500, description="Left on voicemail; {name} placeholders work")

    @model_validator(mode="after")
    def _message(self) -> "VoicemailConfig":
        if self.action == "leave_message" and not self.message.strip():
            raise ValueError("write the message to leave on voicemail")
        return self


class AnalysisField(BaseModel):
    """One value to pull out of every call, e.g. "budget" (number) or "interested" (boolean)."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$", description="snake_case key in the results")
    description: str = Field(min_length=1, max_length=300, description="What the LLM should look for")
    type: Literal["string", "number", "boolean", "enum"] = "string"
    options: list[str] = Field(default_factory=list, max_length=20, description="Allowed values when type is enum")


class AgentConfig(BaseModel):
    """Everything that changes how an agent behaves. Saving it creates a new version."""

    mode: AgentMode = AgentMode.PROMPT
    prompt: str = Field(
        default="", max_length=20_000, description="Prompt mode: the whole behaviour. Flow mode: optional tone notes."
    )
    flow_graph: FlowGraph | None = Field(default=None, description="Flow mode only")
    call_flow: CallFlow = CallFlow.IVR_AI
    first_message: str = Field(default="", max_length=1_000, description="Spoken first. Empty = wait for the caller.")
    language: Language = "en-IN"
    stt: SttConfig = Field(default_factory=SttConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)
    tts: TtsConfig = Field(default_factory=TtsConfig)
    engine: Engine = Field(default="pipeline", description="pipeline: STT, LLM and TTS. realtime: speech-to-speech")
    realtime: RealtimeConfig = Field(default_factory=RealtimeConfig)
    voicemail: VoicemailConfig = Field(default_factory=VoicemailConfig)
    analysis_fields: list[AnalysisField] = Field(default_factory=list, max_length=30)
    kb_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10, description="Knowledge bases to search")
    tools: list[ToolConfig] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def _tools(self) -> "AgentConfig":
        validate_tools(self.tools)
        return self

    @model_validator(mode="after")
    def _mode_fields(self) -> "AgentConfig":
        if self.mode == AgentMode.PROMPT and not self.prompt.strip():
            raise ValueError("prompt is required in prompt mode")
        if self.mode == AgentMode.FLOW and self.flow_graph is None:
            raise ValueError("flow_graph is required in flow mode")
        if self.mode == AgentMode.FLOW and self.engine == "realtime":
            raise ValueError("speech-to-speech works with prompt mode only")
        if self.mode == AgentMode.PROMPT:
            self.flow_graph = None
        return self


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    use_case: str = Field(default="custom", max_length=40)
    config: AgentConfig


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    use_case: str | None = Field(default=None, max_length=40)


class AgentVersionOut(ToolsOutMixin, ORM):
    id: uuid.UUID
    version: int
    mode: AgentMode
    prompt: str
    flow_graph: FlowGraph | None
    call_flow: CallFlow
    first_message: str
    language: str
    stt: SttConfig
    llm: LlmConfig
    tts: TtsConfig
    engine: Engine = "pipeline"
    realtime: RealtimeConfig = Field(default_factory=RealtimeConfig)
    voicemail: VoicemailConfig = Field(default_factory=VoicemailConfig)
    analysis_fields: list[AnalysisField]
    kb_ids: list[uuid.UUID]
    tools: list[ToolConfig]
    created_at: datetime


class AgentOut(ORM):
    id: uuid.UUID
    name: str
    use_case: str
    created_at: datetime
    current_version: AgentVersionOut | None


class TestCallOut(BaseModel):
    max_duration_s: int = 1200
    call_id: uuid.UUID
    room_name: str
    # The browser opens a WebSocket to media_url and sends this token first; audio flows both ways on that socket.
    media_url: str
    token: str
