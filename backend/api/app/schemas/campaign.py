import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.campaign import CampaignStatus, ContactStatus
from app.schemas.tenancy import ORM

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    agent_id: uuid.UUID
    timezone: str = "Asia/Kolkata"
    window_start: str = Field(default="09:00", description="HH:MM, earliest time to dial")
    window_end: str = Field(default="21:00", description="HH:MM, dialling stops at this time")
    max_concurrency: int = Field(default=2, ge=1, le=50, description="Calls at once for this campaign")
    max_attempts: int = Field(default=3, ge=1, le=10)
    retry_delay_min: int = Field(default=30, ge=1, le=1440, description="Minutes before retrying busy / no answer")

    @field_validator("window_start", "window_end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("use HH:MM, e.g. 09:00")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("unknown timezone, e.g. Asia/Kolkata") from exc
        return v

    @model_validator(mode="after")
    def _order(self) -> "CampaignCreate":
        if self.window_start >= self.window_end:
            raise ValueError("window_end must be after window_start")
        return self


class CampaignUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    max_concurrency: int | None = Field(default=None, ge=1, le=50)
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    retry_delay_min: int | None = Field(default=None, ge=1, le=1440)
    window_start: str | None = None
    window_end: str | None = None

    @field_validator("window_start", "window_end")
    @classmethod
    def _hhmm(cls, v: str | None) -> str | None:
        if v is not None and not _HHMM.match(v):
            raise ValueError("use HH:MM, e.g. 09:00")
        return v


class CampaignProgress(BaseModel):
    total: int = 0
    pending: int = 0
    calling: int = 0
    done: int = 0
    exhausted: int = 0
    dnd: int = 0
    skipped: int = 0
    # Next actions of answered contacts
    hand_to_sales: int = 0
    call_back: int = 0
    do_not_call: int = 0


class CampaignOut(ORM):
    id: uuid.UUID
    name: str
    agent_id: uuid.UUID
    status: CampaignStatus
    timezone: str
    window_start: str
    window_end: str
    max_concurrency: int
    max_attempts: int
    retry_delay_min: int
    created_at: datetime
    started_at: datetime | None
    progress: CampaignProgress


class ContactImport(BaseModel):
    csv: str = Field(min_length=1, max_length=5_000_000, description="CSV text with a header row")
    consent_confirmed: bool = Field(
        default=False,
        description="You confirm that every contact without a `consent` value agreed to be called. Without this, a "
        "CSV needs a `consent` column, and rows where it is empty are skipped.",
    )


class ContactIn(BaseModel):
    phone: str = Field(min_length=5, max_length=32)
    name: str = Field(default="", max_length=120)
    variables: dict[str, str] = Field(default_factory=dict)
    consent: bool = True


class ImportResult(BaseModel):
    added: int
    duplicates: int
    dnd: int
    no_consent: int = Field(default=0, description="Added, but never called: no consent")
    rejected: list[str] = Field(description="Rows that could not be used, with the reason")


class ContactOut(ORM):
    id: uuid.UUID
    phone: str
    name: str
    variables: dict[str, object]
    consent: bool
    status: ContactStatus
    attempts: int
    next_attempt_at: datetime | None
    last_call_id: uuid.UUID | None
    last_result: str
    next_action: str = Field(
        default="",
        description="After an answered call: call_back, hand_to_sales, do_not_call, closed or review. Empty until "
        "the call has been analysed, or if the person was never reached.",
    )
    callbacks: int = 0


class DndIn(BaseModel):
    phones: list[str] = Field(min_length=1, max_length=10_000)
    reason: str = Field(default="", max_length=200)


class DndOut(ORM):
    id: uuid.UUID
    phone: str
    reason: str
    created_at: datetime
