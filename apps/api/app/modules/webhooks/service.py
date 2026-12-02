"""Signed webhooks with retries.

Every request carries:
    X-VAP-Event:      e.g. call.completed
    X-VAP-Delivery:   delivery id (the same on every retry, so receivers can de-duplicate)
    X-VAP-Signature:  t=<unix seconds>,v1=<hex HMAC-SHA256(org signing secret, "<t>.<raw body>")>
"""

import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.core.netsafe import UnsafeUrl, assert_public_url
from app.modules.tenancy.models import Organization, User
from app.modules.tenancy.service import audit
from app.modules.webhooks.models import DeliveryStatus, Webhook, WebhookDelivery
from app.modules.webhooks.schemas import WebhookCreate

logger = logging.getLogger(__name__)

# Wait before attempt 2, 3, ...; after the last one the delivery is marked FAILED (about 7.5 hours in total).
RETRY_DELAYS_S = [30, 120, 600, 3600, 6 * 3600]


# --- signing ------------------------------------------------------------------------------------------


def sign(secret: str, body: bytes, timestamp: int) -> str:
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify(secret: str, body: bytes, header: str, tolerance_s: int = 300, now: int | None = None) -> bool:
    """Reference check for receivers (also used by our tests and docs)."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        timestamp = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs((now or int(time.time())) - timestamp) > tolerance_s:
        return False
    return hmac.compare_digest(sign(secret, body, timestamp), f"t={timestamp},v1={parts.get('v1', '')}")


async def signing_secret(session: AsyncSession, org: Organization) -> str:
    if not org.webhook_secret:
        org.webhook_secret = "whsec_" + secrets.token_urlsafe(32)
        await session.commit()
    return org.webhook_secret


async def rotate_secret(session: AsyncSession, org: Organization, actor: User) -> str:
    org.webhook_secret = "whsec_" + secrets.token_urlsafe(32)
    audit(session, action="webhook.secret_rotated", actor=actor, org_id=org.id)
    await session.commit()
    return org.webhook_secret


# --- endpoints ----------------------------------------------------------------------------------------


async def list_webhooks(session: AsyncSession, org_id: uuid.UUID) -> list[Webhook]:
    return list(await session.scalars(select(Webhook).where(Webhook.org_id == org_id).order_by(Webhook.created_at)))


async def create_webhook(session: AsyncSession, org: Organization, body: WebhookCreate, actor: User) -> Webhook:
    try:
        await assert_public_url(str(body.url))
    except UnsafeUrl as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    hook = Webhook(org_id=org.id, url=str(body.url), description=body.description, events=list(body.events))
    session.add(hook)
    audit(session, action="webhook.create", actor=actor, org_id=org.id, target=str(body.url))
    await session.commit()
    return hook


async def get_webhook(session: AsyncSession, org_id: uuid.UUID, webhook_id: uuid.UUID) -> Webhook:
    hook = await session.scalar(select(Webhook).where(Webhook.id == webhook_id, Webhook.org_id == org_id))
    if hook is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webhook not found")
    return hook


async def delete_webhook(session: AsyncSession, hook: Webhook, actor: User) -> None:
    audit(session, action="webhook.delete", actor=actor, org_id=hook.org_id, target=hook.url)
    await session.delete(hook)
    await session.commit()


async def list_deliveries(session: AsyncSession, org_id: uuid.UUID, limit: int) -> list[WebhookDelivery]:
    return list(
        await session.scalars(
            select(WebhookDelivery)
            .where(WebhookDelivery.org_id == org_id)
            .order_by(WebhookDelivery.created_at.desc())
            .limit(limit)
        )
    )


async def get_delivery(session: AsyncSession, org_id: uuid.UUID, delivery_id: uuid.UUID) -> WebhookDelivery:
    d = await session.scalar(
        select(WebhookDelivery).where(WebhookDelivery.id == delivery_id, WebhookDelivery.org_id == org_id)
    )
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Delivery not found")
    return d


# --- queueing and sending -----------------------------------------------------------------------------


def envelope(event: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"event": event, "created_at": utcnow().isoformat(), "data": data}


async def enqueue(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    event: str,
    data: dict[str, Any],
    call_id: uuid.UUID | None = None,
    extra_url: str | None = None,
    only_webhook: Webhook | None = None,
) -> list[WebhookDelivery]:
    """Queue `event` for every active endpoint of the org subscribed to it, plus `extra_url` (a call's own
    webhook_url). Caller commits."""
    targets: list[tuple[uuid.UUID | None, str]] = []
    if only_webhook is not None:
        targets.append((only_webhook.id, only_webhook.url))
    else:
        for hook in await list_webhooks(session, org_id):
            if hook.active and event in hook.events:
                targets.append((hook.id, hook.url))
        if extra_url and extra_url not in {url for _, url in targets}:
            targets.append((None, extra_url))
    payload = envelope(event, data)
    deliveries = [
        WebhookDelivery(org_id=org_id, webhook_id=wid, call_id=call_id, url=url, event=event, payload=payload)
        for wid, url in targets
    ]
    session.add_all(deliveries)
    return deliveries


async def attempt(session: AsyncSession, delivery: WebhookDelivery, client: httpx.AsyncClient) -> None:
    """Send one delivery once and record the result (caller commits)."""
    org = await session.get(Organization, delivery.org_id)
    if org is None:
        delivery.status = DeliveryStatus.FAILED
        return
    secret = await signing_secret(session, org)
    body = json.dumps(delivery.payload, separators=(",", ":"), default=str).encode()
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "VoiceAgentPlatform-Webhooks/1",
        "X-VAP-Event": delivery.event,
        "X-VAP-Delivery": str(delivery.id),
        "X-VAP-Signature": sign(secret, body, int(time.time())),
    }
    delivery.attempts += 1
    try:
        await assert_public_url(delivery.url)
    except UnsafeUrl as exc:
        delivery.status = DeliveryStatus.FAILED  # retrying will not make a private address public
        delivery.last_error = str(exc)[:500]
        return
    try:
        r = await client.post(delivery.url, content=body, headers=headers)
        delivery.last_status_code = r.status_code
        ok = 200 <= r.status_code < 300
        delivery.last_error = "" if ok else r.text[:500]
    except httpx.HTTPError as exc:
        ok = False
        delivery.last_status_code = None
        delivery.last_error = f"{type(exc).__name__}: {exc}"[:500]
    if ok:
        delivery.status = DeliveryStatus.DELIVERED
        delivery.delivered_at = utcnow()
    elif delivery.attempts > len(RETRY_DELAYS_S):
        delivery.status = DeliveryStatus.FAILED
        logger.warning("webhook %s to %s failed for good: %s", delivery.id, delivery.url, delivery.last_error)
    else:
        delivery.next_attempt_at = utcnow() + timedelta(seconds=RETRY_DELAYS_S[delivery.attempts - 1])


async def deliver_due(session: AsyncSession, client: httpx.AsyncClient | None = None, limit: int = 20) -> int:
    """Send deliveries whose time has come. Rows are locked (SKIP LOCKED) so several API processes can run this."""
    due = list(
        await session.scalars(
            select(WebhookDelivery)
            .where(WebhookDelivery.status == DeliveryStatus.PENDING, WebhookDelivery.next_attempt_at <= utcnow())
            .order_by(WebhookDelivery.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    if not due:
        return 0
    own = client is None
    client = client or httpx.AsyncClient(timeout=get_settings().webhook_timeout_s, follow_redirects=False)
    try:
        for delivery in due:
            await attempt(session, delivery, client)
        await session.commit()
    finally:
        if own:
            await client.aclose()
    return len(due)
