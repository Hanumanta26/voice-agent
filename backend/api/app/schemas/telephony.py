import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.telephony import CreditKind, TrunkKind, TrunkStatus
from app.schemas.phone_number import E164
from app.schemas.tenancy import ORM

HOST = r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,253}[A-Za-z0-9])?$"  # a hostname or IPv4 address, no scheme or port


class TrunkBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    host: str = Field(pattern=HOST, description="Your provider's SIP server, e.g. sip.exotel.com")
    port: int = Field(default=5060, ge=1, le=65535)
    transport: Literal["udp", "tcp", "tls"] = "udp"
    auth_mode: Literal["password", "ip"] = Field(
        default="password",
        description="password: we log in with a username and password. ip: the provider allows our IP",
    )
    username: str = Field(default="", max_length=120)
    registration: bool = Field(
        default=False, description="Register with the provider (needed by most for incoming calls)"
    )
    number_format: Literal["e164", "national", "plain"] = Field(
        default="e164", description="How the provider wants numbers: +919876543210, 09876543210 or 9876543210"
    )
    max_channels: int = Field(default=2, ge=1, le=500, description="Calls your line carries at once")


class TrunkCreate(TrunkBase):
    password: str = Field(default="", max_length=200)
    numbers: list[str] = Field(default=[], max_length=50, description="Your numbers on this line, in +E.164 form")

    @model_validator(mode="after")
    def _check(self) -> "TrunkCreate":
        for n in self.numbers:
            if not re.match(E164, n):
                raise ValueError(f"{n} is not a phone number in +E.164 form")
        if self.auth_mode == "password" and not (self.username and self.password):
            raise ValueError("Give the username and password your provider issued, or choose IP authentication")
        return self


class TrunkUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    host: str | None = Field(default=None, pattern=HOST)
    port: int | None = Field(default=None, ge=1, le=65535)
    transport: Literal["udp", "tcp", "tls"] | None = None
    auth_mode: Literal["password", "ip"] | None = None
    username: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, max_length=200, description="Leave out to keep the current one")
    registration: bool | None = None
    number_format: Literal["e164", "national", "plain"] | None = None
    max_channels: int | None = Field(default=None, ge=1, le=500)


class TrunkOut(ORM):
    id: uuid.UUID
    kind: TrunkKind
    name: str
    status: TrunkStatus
    last_error: str
    host: str
    port: int
    transport: str
    auth_mode: str
    username: str
    has_password: bool
    registration: bool
    number_format: str
    max_channels: int
    provisioned_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, trunk: object) -> "TrunkOut":
        data = {k: getattr(trunk, k) for k in cls.model_fields if k != "has_password"}
        return cls(**data, has_password=bool(getattr(trunk, "password_enc", "")))


class OwnNumberIn(BaseModel):
    e164: str = Field(pattern=E164)


class DefaultNumberIn(BaseModel):
    number_id: uuid.UUID | None = Field(description="The number outbound calls show; null = our shared caller ID")


# --- money ----------------------------------------------------------------------------------------------------------


class PricesOut(BaseModel):
    """What customers pay, in paise (100 paise = ₹1)."""

    phone_minute_paise: int
    ai_minute_paise: int
    number_month_paise: int
    pulse_s: int


class AdminRates(PricesOut):
    carrier_minute_paise: int


class AdminRatesIn(BaseModel):
    """Null = back to the server default."""

    phone_minute_paise: int | None = Field(default=None, ge=0, le=100_000)
    ai_minute_paise: int | None = Field(default=None, ge=0, le=100_000)
    number_month_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    pulse_s: int | None = Field(default=None, ge=1, le=60)
    carrier_minute_paise: int | None = Field(default=None, ge=0, le=100_000)


class CreditIn(BaseModel):
    amount_paise: int = Field(ge=-100_000_000, le=100_000_000)
    kind: Literal["TOPUP", "ADJUSTMENT"] = "TOPUP"
    note: str = Field(default="", max_length=300)


class CreditTransactionOut(ORM):
    id: uuid.UUID
    kind: CreditKind
    amount_paise: int
    balance_after_paise: int
    call_id: uuid.UUID | None
    note: str
    created_at: datetime


class BillingOut(BaseModel):
    plan: str
    pays: bool  # false for trial and demo workspaces: they use free trial minutes
    balance_paise: int
    prices: PricesOut
    default_number_id: uuid.UUID | None
    transactions: list[CreditTransactionOut]
