import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings
from app.core.db import utcnow

_hasher = PasswordHasher()

TokenType = Literal["access", "refresh"]

API_KEY_PREFIX = "vap_"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_token(user_id: uuid.UUID, token_type: TokenType, version: int = 0) -> str:
    """A signed JWT. `version` is the user's token_version: bumping it signs the user out everywhere."""
    settings = get_settings()
    lifetime = (
        timedelta(minutes=settings.access_token_minutes)
        if token_type == "access"
        else timedelta(days=settings.refresh_token_days)
    )
    now = utcnow()
    payload = {"sub": str(user_id), "type": token_type, "tv": version, "iat": now, "exp": now + lifetime}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    version: int


def decode_token(token: str, expected_type: TokenType) -> TokenClaims | None:
    """The user id and token version inside a valid token of the expected type, else None."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    try:
        return TokenClaims(user_id=uuid.UUID(payload["sub"]), version=int(payload.get("tv", 0)))
    except (KeyError, ValueError, TypeError):
        return None


def generate_temp_password() -> str:
    """A readable one-time password an admin hands over; the user must change it at the next sign-in."""
    return "-".join(secrets.token_urlsafe(4).replace("-", "x").replace("_", "y") for _ in range(3))


def generate_api_key() -> tuple[str, str, str]:
    """Return (full_key, lookup_prefix, sha256_hash). The full key is shown to the user once only.

    API keys are long random strings, so a fast SHA-256 hash is safe here (unlike passwords).
    """
    lookup = secrets.token_hex(4)
    secret = secrets.token_urlsafe(32)
    full_key = f"{API_KEY_PREFIX}{lookup}_{secret}"
    return full_key, lookup, hash_api_key(full_key)


def hash_api_key(full_key: str) -> str:
    return hashlib.sha256(full_key.encode("utf-8")).hexdigest()


def parse_api_key_lookup(full_key: str) -> str | None:
    if not full_key.startswith(API_KEY_PREFIX):
        return None
    rest = full_key[len(API_KEY_PREFIX) :]
    lookup, sep, _ = rest.partition("_")
    return lookup if sep and len(lookup) == 8 else None
