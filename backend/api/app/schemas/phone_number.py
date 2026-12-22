import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.tenancy import ORM

E164 = r"^\+[1-9]\d{6,14}$"


class PhoneNumberCreate(BaseModel):
    e164: str = Field(pattern=E164, description="e.g. +912235346110")
    label: str = Field(default="", max_length=120)
    org_id: uuid.UUID | None = None


class PhoneNumberAdminUpdate(BaseModel):
    """Platform admin: assign to an org (or null to take it back), relabel."""

    org_id: uuid.UUID | None = None
    label: str | None = Field(default=None, max_length=120)


class PhoneNumberOrgUpdate(BaseModel):
    """Org: pick which agent answers calls to this number (null = calls are rejected)."""

    inbound_agent_id: uuid.UUID | None


class PhoneNumberOut(ORM):
    id: uuid.UUID
    e164: str
    label: str
    org_id: uuid.UUID | None
    inbound_agent_id: uuid.UUID | None
    # Null: one of our numbers (our line). Set: the org's own number on its SIP line.
    trunk_id: uuid.UUID | None = None
    rent_paid_until: datetime | None = None
    created_at: datetime
