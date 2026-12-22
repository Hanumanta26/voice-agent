import enum
import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class AgentMode(enum.StrEnum):
    PROMPT = "PROMPT"
    FLOW = "FLOW"


class Agent(IdMixin, TimestampMixin, Base):
    """An agent's identity. Its behaviour lives in immutable versions; current_version_id points at the live one."""

    __tablename__ = "agents"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    use_case: Mapped[str] = mapped_column(String(40), default="custom")
    # No FK on purpose: agents <-> agent_versions would be a cycle. Always set from this agent's own versions.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AgentVersion(IdMixin, TimestampMixin, Base):
    """A frozen copy of an agent's config. Calls record which version they ran, so edits never change past calls."""

    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version", name="uq_agent_versions_agent_version"),)

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[AgentMode] = mapped_column(str_enum(AgentMode), default=AgentMode.PROMPT)
    prompt: Mapped[str] = mapped_column(Text, default="")
    # Flow mode: {"flow": [steps]} (see flow.py) and how it runs: ivr / ai / ivr_ai. Unused in prompt mode.
    flow_graph: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    call_flow: Mapped[str] = mapped_column(String(16), default="ivr_ai", server_default="ivr_ai")
    # Knowledge bases the agent may search, and the tools it may call (secrets inside are encrypted).
    kb_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    first_message: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(16), default="en-IN")
    # Provider settings, e.g. {"provider": "deepgram", "model": "nova-3"}. Validated by the schemas.
    stt: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    llm: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    tts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # "pipeline": STT -> LLM -> TTS. "realtime": one speech-to-speech model (realtime settings), no STT/TTS.
    engine: Mapped[str] = mapped_column(String(16), default="pipeline", server_default="pipeline")
    realtime: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Outbound calls answered by a machine: {"detect", "action", "message"} (schemas.agent.VoicemailConfig).
    voicemail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Fields the LLM fills from the transcript after each call: [{"name", "description", "type", "options"}]
    analysis_fields: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
