import uuid

from sqlalchemy import Float, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class UsageRecord(IdMixin, TimestampMixin, Base):
    """What one connected call cost. Written once, when the call is finalized. Costs are estimates in USD
    from per-minute rates in the settings; the provider invoices are the source of truth."""

    __tablename__ = "usage_records"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    call_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("calls.id", ondelete="CASCADE"), unique=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    direction: Mapped[str] = mapped_column(String(16))
    minutes: Mapped[float] = mapped_column(Float)  # billable minutes, rounded up to the next 6 seconds
    stt_cost: Mapped[float] = mapped_column(Float, default=0)
    llm_cost: Mapped[float] = mapped_column(Float, default=0)
    tts_cost: Mapped[float] = mapped_column(Float, default=0)
    telephony_cost: Mapped[float] = mapped_column(Float, default=0)
