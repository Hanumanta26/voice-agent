import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class PhoneNumber(IdMixin, TimestampMixin, Base):
    """A phone number agents call from and answer on.

    Ours (trunk_id null = the platform Jio trunk): platform admins add it and give it to an org, which pays rent and
    per-minute charges. A customer's own (trunk_id = their SipTrunk): the org adds it with its trunk; no phone charges.
    """

    __tablename__ = "phone_numbers"

    e164: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="SET NULL"), index=True, nullable=True
    )
    inbound_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    trunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sip_trunks.id", ondelete="CASCADE"), index=True, nullable=True
    )
    # Our numbers: monthly rent is charged in advance; the next charge is due at this time.
    rent_paid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
