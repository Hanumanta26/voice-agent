import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AnyHttpUrl, BaseModel, Field

from app.modules.tenancy.schemas import ORM
from app.modules.webhooks.models import DeliveryStatus

WebhookEvent = Literal["call.completed"]


class WebhookCreate(BaseModel):
    url: AnyHttpUrl
    description: str = Field(default="", max_length=200)
    events: list[WebhookEvent] = Field(default=["call.completed"], min_length=1)


class WebhookOut(ORM):
    id: uuid.UUID
    url: str
    description: str
    events: list[str]
    active: bool
    created_at: datetime


class SigningSecretOut(BaseModel):
    secret: str = Field(description="HMAC-SHA256 key for the X-VAP-Signature header of every webhook we send you")


class DeliveryOut(ORM):
    id: uuid.UUID
    webhook_id: uuid.UUID | None
    call_id: uuid.UUID | None
    url: str
    event: str
    status: DeliveryStatus
    attempts: int
    last_status_code: int | None
    last_error: str
    next_attempt_at: datetime
    delivered_at: datetime | None
    created_at: datetime


class DeliveryDetail(DeliveryOut):
    payload: dict[str, Any]
