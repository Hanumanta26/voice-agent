import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum, utcnow


class CallDirection(enum.StrEnum):
    WEB = "WEB"  # browser test call from the console
    OUTBOUND = "OUTBOUND"
    INBOUND = "INBOUND"


class CallStatus(enum.StrEnum):
    QUEUED = "QUEUED"
    RINGING = "RINGING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CALL_ENDED = "CALL_ENDED"  # ended early, e.g. the caller hung up before the agent finished
    FAILED = "FAILED"


FINAL_STATUSES = {CallStatus.COMPLETED, CallStatus.CALL_ENDED, CallStatus.FAILED}


class Call(IdMixin, TimestampMixin, Base):
    __tablename__ = "calls"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="uq_calls_org_idempotency_key"),
        Index("ix_calls_created_at", "created_at"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True, nullable=True
    )
    agent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agent_versions.id", ondelete="SET NULL"), nullable=True
    )
    direction: Mapped[CallDirection] = mapped_column(str_enum(CallDirection))
    status: Mapped[CallStatus] = mapped_column(str_enum(CallStatus), default=CallStatus.QUEUED, index=True)
    max_duration_s: Mapped[int | None] = mapped_column(Integer)
    config_overrides: Mapped[dict[str, str] | None] = mapped_column(JSON)
    reserved_s: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    billed_s: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The line the call used (phone calls). Null on browser calls.
    trunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sip_trunks.id", ondelete="SET NULL"), nullable=True
    )
    # What the org paid for this call, in paise, and the per-minute prices used (kept so a later price change
    # does not rewrite history).
    charge_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    phone_rate_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ai_rate_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    charged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    room_name: Mapped[str] = mapped_column(String(120), unique=True)
    from_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    end_reason: Mapped[str] = mapped_column(String(80), default="")
    # Public API: {placeholders} filled into the prompt, metadata echoed back in webhooks, a per-call webhook,
    # and the caller's Idempotency-Key so a retried request never dials twice.
    variables: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    webhook_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    # Set when a campaign placed the call.
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    # Set when the retention job erased this call's personal content.
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CallEvent(IdMixin, Base):
    """Timeline of a call: answered, each transcript line, tool calls, ended, errors."""

    __tablename__ = "call_events"

    call_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CallResult(IdMixin, TimestampMixin, Base):
    """What came out of a call. Written when the call ends."""

    __tablename__ = "call_results"

    call_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("calls.id", ondelete="CASCADE"), unique=True)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    # [{"role": "agent" | "user", "text": "...", "at": "<iso>"}]
    transcript: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    recording_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    extracted: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    outcome: Mapped[str] = mapped_column(String(80), default="")
    # When the person asked to be called back (outcome callback_requested), if they named a time.
    callback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CallMetrics(IdMixin, TimestampMixin, Base):
    """Voice quality of one call, from the agent runtime's "metrics" event: how fast the agent replied, per turn.

    One row per call, so the platform console can compute percentiles across all calls without reading events.
    """

    __tablename__ = "call_metrics"
    __table_args__ = (Index("ix_call_metrics_created_at", "created_at"),)

    call_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("calls.id", ondelete="CASCADE"), unique=True)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    turns: Mapped[int] = mapped_column(Integer, default=0)
    avg_reply_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    p95_reply_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_eou_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_llm_ttft_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tts_ttfb_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Reply time of each turn in ms (capped), so platform percentiles are over turns, not over call averages.
    reply_samples: Mapped[list[float]] = mapped_column(JSON, default=list)
    interruptions: Mapped[int] = mapped_column(Integer, default=0)
