"""A small Asterisk REST Interface (ARI) client: what our call control needs and nothing more.

Asterisk is our phone switch. It holds the SIP lines (our Jio trunk and customers' own trunks), rings numbers,
and streams each answered call's audio to our voice runtime over AudioSocket (a plain TCP stream of 8 kHz PCM).
"""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
import websockets

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class AriError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"ARI {status_code}: {message}")
        self.status_code = status_code


def ari_configured() -> bool:
    s = get_settings()
    return bool(s.ari_url and s.ari_user and s.ari_password)


class Ari:
    """One HTTP client per use; ARI calls are few per call (originate, bridge, hang up)."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        s = get_settings()
        self._client = client or httpx.AsyncClient(
            base_url=s.ari_url.rstrip("/"), auth=(s.ari_user, s.ari_password), timeout=httpx.Timeout(10.0)
        )

    async def __aenter__(self) -> "Ari":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def _call(
        self, method: str, path: str, params: dict[str, Any] | None = None, body: dict[str, Any] | None = None
    ) -> Any:
        try:
            r = await self._client.request(
                method, path, params={k: v for k, v in (params or {}).items() if v is not None}, json=body
            )
        except httpx.HTTPError as exc:
            raise AriError(0, f"cannot reach Asterisk: {exc}") from exc
        if r.status_code >= 400:
            try:
                message = r.json().get("message", r.text)
            except ValueError:
                message = r.text
            raise AriError(r.status_code, str(message))
        return r.json() if r.content else None

    # --- channels -----------------------------------------------------------------------------------------------

    async def originate(
        self,
        *,
        endpoint: str,
        channel_id: str,
        app: str,
        app_args: str,
        caller_id: str,
        timeout_s: int,
        variables: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Ring `endpoint` (e.g. PJSIP/+919876543210@jio). The channel joins our Stasis app once answered; until then
        its state changes and its end reach the app because it was created for it."""
        return await self._call(
            "POST",
            "/channels",
            params={
                "endpoint": endpoint,
                "app": app,
                "appArgs": app_args,
                "callerId": caller_id,
                "timeout": timeout_s,
                "channelId": channel_id,
            },
            body={"variables": variables or {}},
        )

    async def answer(self, channel_id: str) -> None:
        await self._call("POST", f"/channels/{channel_id}/answer")

    async def hangup(self, channel_id: str, reason: str = "normal") -> None:
        """Hang up; a channel that is already gone is not an error."""
        try:
            await self._call("DELETE", f"/channels/{channel_id}", params={"reason": reason})
        except AriError as exc:
            if exc.status_code != 404:
                raise

    async def set_variable(self, channel_id: str, name: str, value: str) -> None:
        await self._call("POST", f"/channels/{channel_id}/variable", params={"variable": name, "value": value})

    async def external_media(self, *, channel_id: str, app: str, host: str, call_id: str) -> dict[str, Any]:
        """A channel that streams audio both ways to our voice runtime at `host` (AudioSocket over TCP). Asterisk
        sends `call_id` first, so the runtime knows which call the stream belongs to."""
        return await self._call(
            "POST",
            "/channels/externalMedia",
            params={
                "channelId": channel_id,
                "app": app,
                "external_host": host,
                "encapsulation": "audiosocket",
                "transport": "tcp",
                "format": "slin",
                "data": call_id,
            },
        )

    # --- bridges ------------------------------------------------------------------------------------------------

    async def create_bridge(self, bridge_id: str) -> None:
        await self._call("POST", "/bridges", params={"type": "mixing", "bridgeId": bridge_id, "name": bridge_id})

    async def add_to_bridge(self, bridge_id: str, *channel_ids: str) -> None:
        await self._call("POST", f"/bridges/{bridge_id}/addChannel", params={"channel": ",".join(channel_ids)})

    async def destroy_bridge(self, bridge_id: str) -> None:
        try:
            await self._call("DELETE", f"/bridges/{bridge_id}")
        except AriError as exc:
            if exc.status_code != 404:
                raise

    # --- dynamic PJSIP config (customers' own SIP lines) --------------------------------------------------------

    async def put_object(self, object_type: str, object_id: str, fields: dict[str, str]) -> None:
        """Create or replace a PJSIP object (endpoint, aor, auth, registration, identify) without a reload. Needs a
        writable sorcery backend for that type on the Asterisk side (deploy/asterisk/sorcery.conf)."""
        await self._call(
            "PUT",
            f"/asterisk/config/dynamic/res_pjsip/{object_type}/{object_id}",
            body={"fields": [{"attribute": k, "value": v} for k, v in fields.items()]},
        )

    async def delete_object(self, object_type: str, object_id: str) -> None:
        try:
            await self._call("DELETE", f"/asterisk/config/dynamic/res_pjsip/{object_type}/{object_id}")
        except AriError as exc:
            if exc.status_code != 404:
                raise

    async def endpoint_state(self, resource: str) -> str:
        """ "online", "offline" or "unknown" for a PJSIP endpoint (from Asterisk's qualify checks)."""
        try:
            data = await self._call("GET", f"/endpoints/PJSIP/{resource}")
        except AriError as exc:
            if exc.status_code == 404:
                return "missing"
            raise
        return str((data or {}).get("state", "unknown"))

    async def info(self) -> dict[str, Any]:
        return await self._call("GET", "/asterisk/info", params={"only": "system"})


def events_url() -> str:
    """The ARI events WebSocket for our app (ws:// or wss:// to match the ARI URL's scheme)."""
    s = get_settings()
    parsed = urlparse(s.ari_url.rstrip("/"))
    scheme = "wss" if parsed.scheme == "https" else "ws"
    query = urlencode({"app": s.ari_app, "api_key": f"{s.ari_user}:{s.ari_password}", "subscribeAll": "false"})
    return f"{scheme}://{parsed.netloc}{parsed.path}/events?{query}"


@asynccontextmanager
async def events() -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
    """Stream ARI events (StasisStart, ChannelStateChange, ChannelDestroyed...) for our app."""
    async with websockets.connect(events_url(), ping_interval=20, ping_timeout=20, max_size=2**22) as ws:

        async def stream() -> AsyncIterator[dict[str, Any]]:
            async for raw in ws:
                try:
                    yield json.loads(raw)
                except ValueError:
                    logger.warning("ARI sent a non-JSON event")

        yield stream()
