import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class CampaignStatus(enum.StrEnum):
    DRAFT = "DRAFT"  # contacts can be added; nothing is dialled
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"  # every contact is finished
    CANCELLED = "CANCELLED"


class ContactStatus(enum.StrEnum):
    PENDING = "PENDING"  # waiting for its turn (or its retry time)
    CALLING = "CALLING"  # a call is in flight
    DONE = "DONE"  # reached: the call connected
    EXHAUSTED = "EXHAUSTED"  # never reached after max attempts
    DND = "DND"  # on the do-not-call list, never dialled
    SKIPPED = "SKIPPED"  # no consent, or a detail the agent needs is missing (see last_result)


class Campaign(IdMixin, TimestampMixin, Base):
    __tablename__ = "campaigns"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    agent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="CASCADE"))
    status: Mapped[CampaignStatus] = mapped_column(str_enum(CampaignStatus), default=CampaignStatus.DRAFT, index=True)
    # Calling-hours window in the campaign's timezone. TRAI allows 09:00-21:00 for promotional calls.
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    window_start: Mapped[str] = mapped_column(String(5), default="09:00")
    window_end: Mapped[str] = mapped_column(String(5), default="21:00")
    max_concurrency: Mapped[int] = mapped_column(Integer, default=2)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    retry_delay_min: Mapped[int] = mapped_column(Integer, default=30)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Contact(IdMixin, TimestampMixin, Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("campaign_id", "phone", name="uq_contacts_campaign_phone"),)

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    phone: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120), default="")
    variables: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    consent: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[ContactStatus] = mapped_column(str_enum(ContactStatus), default=ContactStatus.PENDING, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_call_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    last_result: Mapped[str] = mapped_column(String(80), default="")
    # What happens next with this person, from the outcome of the last answered call (see campaigns.follow_up):
    # "" (not decided yet), call_back, hand_to_sales, do_not_call, closed, review.
    next_action: Mapped[str] = mapped_column(String(30), default="", server_default="")
    callbacks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class DndEntry(IdMixin, TimestampMixin, Base):
    """A number the org must never call. Checked by every campaign."""

    __tablename__ = "dnd_entries"
    __table_args__ = (UniqueConstraint("org_id", "phone", name="uq_dnd_entries_org_phone"),)

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    phone: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(200), default="")
