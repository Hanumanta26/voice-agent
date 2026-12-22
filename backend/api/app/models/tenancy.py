import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class Role(enum.StrEnum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    BUILDER = "BUILDER"
    CAMPAIGN_MANAGER = "CAMPAIGN_MANAGER"
    DEVELOPER = "DEVELOPER"
    VIEWER = "VIEWER"


class OrgStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class Plan(enum.StrEnum):
    CUSTOMER = "CUSTOMER"
    TRIAL = "TRIAL"
    DEMO = "DEMO"


class TrialControls(Base):
    __tablename__ = "trial_controls"
    id: Mapped[int] = mapped_column(primary_key=True)
    signup_enabled: Mapped[bool | None] = mapped_column(Boolean)
    demo_enabled: Mapped[bool | None] = mapped_column(Boolean)
    calls_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Free credit for each new sign-up; null falls back to TRIAL_SECONDS / TRIAL_DAYS.
    signup_seconds: Mapped[int | None] = mapped_column(Integer)
    signup_days: Mapped[int | None] = mapped_column(Integer)

    @property
    def free_seconds(self) -> int:
        from app.core.config import get_settings

        return get_settings().trial_seconds if self.signup_seconds is None else self.signup_seconds

    @property
    def free_days(self) -> int:
        from app.core.config import get_settings

        return get_settings().trial_days if self.signup_days is None else self.signup_days

    @property
    def signup_open(self) -> bool:
        from app.core.config import get_settings

        return get_settings().signup_enabled if self.signup_enabled is None else self.signup_enabled

    @property
    def demo_open(self) -> bool:
        from app.core.config import get_settings

        return get_settings().demo_enabled if self.demo_enabled is None else self.demo_enabled


class Organization(IdMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    plan: Mapped[Plan] = mapped_column(str_enum(Plan), default=Plan.CUSTOMER, server_default="CUSTOMER")
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trial_seconds_limit: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    trial_seconds_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    @property
    def trial_seconds_left(self) -> int | None:
        return max(0, self.trial_seconds_limit - self.trial_seconds_used) if self.plan == Plan.TRIAL else None

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    status: Mapped[OrgStatus] = mapped_column(str_enum(OrgStatus), default=OrgStatus.ACTIVE)
    concurrency_limit: Mapped[int] = mapped_column(Integer, default=2)
    # Prepaid balance in paise. Calls on our phone line and AI minutes are taken from it (app.services.billing).
    balance_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The number outbound calls show by default (one of the org's phone_numbers). Null = our shared caller ID.
    default_number_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    # Days to keep call content (transcripts, recordings, events, numbers). 0 = keep until deleted.
    retention_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Record calls (both sides, one WAV per call). Off until the org turns it on: callers must be told.
    record_calls: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Signs every webhook we send this org (HMAC-SHA256). Created on first use; rotatable.
    webhook_secret: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # Platform-admin only: free-text notes about the customer (contract, contacts, history).
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Soft delete: hidden from members and suspended at once; the data is purged after PURGE_AFTER_DAYS.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Self-serve sign-up: the owner fills in the workspace form once before using the console.
    needs_onboarding: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # What they told us at sign-up, for the starter agent and for our sales follow-up.
    use_case: Mapped[str] = mapped_column(String(40), default="", server_default="")
    business_description: Mapped[str] = mapped_column(String(300), default="", server_default="")
    company_size: Mapped[str] = mapped_column(String(20), default="", server_default="")
    website: Mapped[str] = mapped_column(String(200), default="", server_default="")

    memberships: Mapped[list["Membership"]] = relationship(back_populates="organization")


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    avatar_url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Bumped to sign the user out everywhere: tokens carry the version they were issued with.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Set when an admin resets the password; the console asks for a new one before anything else.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    job_title: Mapped[str] = mapped_column(String(100), default="", server_default="")
    phone: Mapped[str] = mapped_column(String(32), default="", server_default="")
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # A number we have proved belongs to the user (a code read out by a call): trial agents may call only this one.
    verified_phone: Mapped[str] = mapped_column(String(32), default="", server_default="")
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")
    identities: Mapped[list["UserIdentity"]] = relationship(viewonly=True)


class UserIdentity(IdMixin, Base):
    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("provider", "subject"), UniqueConstraint("user_id", "provider"))

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="RESTRICT"))
    provider: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(320))
    trial_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PhoneVerification(IdMixin, TimestampMixin, Base):
    """One code read out to a phone. The code is kept only until it is used or expires, and is never returned
    by the API or written to the call's transcript."""

    __tablename__ = "phone_verifications"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    phone: Mapped[str] = mapped_column(String(32))
    code: Mapped[str] = mapped_column(String(12), default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    call_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Membership(IdMixin, TimestampMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "org_id", name="uq_memberships_user_org"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    role: Mapped[Role] = mapped_column(str_enum(Role))

    user: Mapped[User] = relationship(back_populates="memberships")
    organization: Mapped[Organization] = relationship(back_populates="memberships")


class AuditLog(IdMixin, TimestampMixin, Base):
    """Who changed what. Written by services; read by org admins and platform admins."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_created_at", "created_at"),)

    org_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(200), default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Why a platform admin did something sensitive (hang up a call, reset a password, delete an org).
    reason: Mapped[str] = mapped_column(String(500), default="", server_default="")


class AuthEvent(IdMixin, TimestampMixin, Base):
    """One sign-in attempt, kept for the platform audit (who tried, from where, whether it worked)."""

    __tablename__ = "auth_events"
    __table_args__ = (Index("ix_auth_events_created_at", "created_at"),)

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    email: Mapped[str] = mapped_column(String(320), index=True)
    ok: Mapped[bool] = mapped_column(Boolean)
    # wrong_password | unknown_email | locked | disabled | "" when ok
    failure: Mapped[str] = mapped_column(String(40), default="")
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str] = mapped_column(String(300), default="")


class ApiKey(IdMixin, TimestampMixin, Base):
    __tablename__ = "api_keys"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    lookup: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    key_hash: Mapped[str] = mapped_column(String(64))
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
