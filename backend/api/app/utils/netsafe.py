"""Guard for URLs the platform calls on a customer's behalf (webhook tools): no private networks."""

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

from app.core.config import get_settings


class UnsafeUrl(ValueError):
    pass


async def assert_public_url(url: str) -> None:
    """Raise UnsafeUrl unless the URL is http(s) and every address its host resolves to is public."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeUrl("Only http and https URLs are allowed")
    if get_settings().allow_private_urls:
        return
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM
        )
    except socket.gaierror as exc:
        raise UnsafeUrl(f"Cannot resolve {parsed.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeUrl("URLs that point to a private network are not allowed")


async def assert_public_host(host: str, port: int) -> None:
    """Raise UnsafeUrl unless every address `host` resolves to is public (a customer's SIP provider must not point
    our phone gateway at our own private network)."""
    if get_settings().allow_private_urls:
        return
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port)
    except socket.gaierror as exc:
        raise UnsafeUrl(f"Cannot resolve {host}") from exc
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise UnsafeUrl("Addresses on a private network are not allowed")
