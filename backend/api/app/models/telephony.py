"""Phone lines and money: SIP trunks (ours or a customer's), the price list, and each org's prepaid balance.

Money is stored in paise (1 rupee = 100 paise) as integers, so sums never drift.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class TrunkKind(enum.StrEnum):
    PLATFORM = "PLATFORM"  # our Jio line: every org may use it and pays per minute
    CUSTOMER = "CUSTOMER"  # the org's own SIP provider: only that org uses it; its carrier bills it


class TrunkStatus(enum.StrEnum):
    PENDING = "PENDING"  # saved, not yet pushed to Asterisk
    ACTIVE = "ACTIVE"
    FAILED = "FAILED"  # Asterisk refused it; see last_error
    DISABLED = "DISABLED"


class SipTrunk(IdMixin, TimestampMixin, Base):
    """A SIP connection Asterisk dials out through and takes calls in from.

    The platform trunk is configured by hand on the gateway (the Jio line is a private circuit at the office); only its
    endpoint name and channel count live here. Customer trunks are created from the console and pushed to Asterisk
    over ARI (app.telephony.provisioning).
    """

    __tablename__ = "sip_trunks"

    org_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True
    )
    kind: Mapped[TrunkKind] = mapped_column(str_enum(TrunkKind))
    name: Mapped[str] = mapped_column(String(120))
    # The PJSIP endpoint Asterisk dials: "jio" for ours, "vap-<id>" for a customer's.
    endpoint: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[TrunkStatus] = mapped_column(str_enum(TrunkStatus), default=TrunkStatus.PENDING)
    last_error: Mapped[str] = mapped_column(Text, default="", server_default="")
    # How many calls the line carries at once. Ours: the 10 Jio channels, shared by every org.
    max_channels: Mapped[int] = mapped_column(Integer, default=10)
    # Customer trunks only: where and how to reach their provider.
    host: Mapped[str] = mapped_column(String(255), default="", server_default="")
    port: Mapped[int] = mapped_column(Integer, default=5060, server_default="5060")
    transport: Mapped[str] = mapped_column(String(8), default="udp", server_default="udp")  # udp | tcp | tls
    auth_mode: Mapped[str] = mapped_column(String(16), default="password", server_default="password")  # password | ip
    username: Mapped[str] = mapped_column(String(120), default="", server_default="")
    password_enc: Mapped[str] = mapped_column(String(500), default="", server_default="")
    # Register with the provider (most hosted PBX / VoIP providers want this for inbound calls).
    registration: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # How the provider wants the dialled number: e164 (+919876543210), national (09876543210) or plain (9876543210).
    number_format: Mapped[str] = mapped_column(String(16), default="e164", server_default="e164")
    provisioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RateCard(Base):
    """The price list (one row, id=1). Null fields fall back to the defaults in settings."""

    __tablename__ = "rate_card"

    id: Mapped[int] = mapped_column(primary_key=True)
    # What customers pay per started minute ("pulse") on our phone line, on top of AI.
    phone_minute_paise: Mapped[int | None] = mapped_column(Integer)
    # What customers pay per started minute of AI (speech-to-text, LLM, voice) on every call, any line.
    ai_minute_paise: Mapped[int | None] = mapped_column(Integer)
    # Monthly rent of one of our numbers given to an org.
    number_month_paise: Mapped[int | None] = mapped_column(Integer)
    # Billing step in seconds: 60 = every started minute counts as a full minute, as telcos bill.
    pulse_s: Mapped[int | None] = mapped_column(Integer)
    # What Jio charges us per minute. Admin-only: lets the console show our margin.
    carrier_minute_paise: Mapped[int | None] = mapped_column(Integer)


class CreditKind(enum.StrEnum):
    TOPUP = "TOPUP"  # money in (admin records a payment)
    CALL = "CALL"  # a call's charge
    NUMBER_RENT = "NUMBER_RENT"
    ADJUSTMENT = "ADJUSTMENT"  # refunds, corrections (either sign)


class CreditTransaction(IdMixin, TimestampMixin, Base):
    """One movement on an org's prepaid balance. The balance on the org is the running sum of these."""

    __tablename__ = "credit_transactions"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[CreditKind] = mapped_column(str_enum(CreditKind))
    amount_paise: Mapped[int] = mapped_column(Integer)  # + adds to the balance, - takes from it
    balance_after_paise: Mapped[int] = mapped_column(Integer)
    call_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("calls.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
