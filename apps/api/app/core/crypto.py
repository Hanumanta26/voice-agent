"""Encrypt secrets (tool headers, database URLs) before they are stored. The key is derived from JWT_SECRET."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

PREFIX = "enc:"
MASK = "********"


def _fernet() -> Fernet:
    digest = hashlib.sha256(("vap-secrets:" + get_settings().jwt_secret).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    if not value.startswith(PREFIX):
        return value
    try:
        return _fernet().decrypt(value[len(PREFIX) :].encode()).decode()
    except InvalidToken as exc:
        raise ValueError("secret cannot be decrypted (was JWT_SECRET changed?)") from exc
