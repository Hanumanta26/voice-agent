"""Tokens for our voice runtime: a browser test call presents one when it opens the runtime's WebSocket."""

import uuid
from datetime import timedelta

import jwt
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.db import utcnow

AUDIENCE = "vap-media"


def ensure_media_configured() -> None:
    if not get_settings().media_configured:
        detail = "The voice runtime is not configured (set MEDIA_PUBLIC_URL and AGENT_SECRET)"
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail)


def media_token(call_id: uuid.UUID, ttl: timedelta) -> str:
    """Lets the holder talk on one call, for a short while. Signed with AGENT_SECRET, which the runtime also has."""
    now = utcnow()
    claims = {"aud": AUDIENCE, "call_id": str(call_id), "iat": now, "exp": now + ttl}
    return jwt.encode(claims, get_settings().agent_secret, algorithm="HS256")
