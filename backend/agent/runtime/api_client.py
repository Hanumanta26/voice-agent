import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from runtime.config import AgentRuntimeConfig, Settings

logger = logging.getLogger("vap.agent.api")


class PlatformApi:
    """Talks to the FastAPI backend's /v1/internal endpoints."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(
            base_url=settings.api_url.rstrip("/"),
            headers={"X-Agent-Secret": settings.agent_secret},
            timeout=httpx.Timeout(10.0),
        )

    async def get_config(self, call_id: str) -> AgentRuntimeConfig:
        for last in (False, False, True):  # someone is already on the line: a short network blip must not end it
            try:
                r = await self._client.get(f"/v1/internal/calls/{call_id}/config", timeout=4.0)
                break
            except httpx.TransportError:
                if last:
                    raise
                await asyncio.sleep(0.3)
        r.raise_for_status()
        return AgentRuntimeConfig.model_validate(r.json())

    async def status(self, call_id: str) -> str:
        """The call's status on the platform (QUEUED ... COMPLETED / CALL_ENDED / FAILED)."""
        r = await self._client.get(f"/v1/internal/calls/{call_id}/status")
        r.raise_for_status()
        return str(r.json()["status"])

    async def transfer(self, call_id: str, to_number: str) -> None:
        """Ask the platform to ring a person; the phone switch joins them to the caller and drops our audio."""
        r = await self._client.post(f"/v1/internal/calls/{call_id}/transfer", json={"to_number": to_number})
        r.raise_for_status()

    async def search_knowledge(self, call_id: str, query: str) -> str:
        r = await self._client.post(f"/v1/internal/calls/{call_id}/knowledge/search", json={"query": query})
        r.raise_for_status()
        return str(r.json()["result"])

    async def run_tool(self, call_id: str, name: str, args: dict[str, Any]) -> str:
        # Webhook tools may take a few seconds; the default 10 s client timeout covers the API's own 8 s limit.
        r = await self._client.post(f"/v1/internal/calls/{call_id}/tools/{name}", json={"args": args})
        r.raise_for_status()
        return str(r.json()["result"])

    async def post_event(self, call_id: str, type_: str, payload: dict[str, Any], at: datetime) -> None:
        r = await self._client.post(
            f"/v1/internal/calls/{call_id}/events", json={"type": type_, "payload": payload, "at": at.isoformat()}
        )
        r.raise_for_status()

    async def upload_recording(self, call_id: str, wav: bytes) -> None:
        r = await self._client.post(
            f"/v1/internal/calls/{call_id}/recording",
            content=wav,
            headers={"Content-Type": "audio/wav"},
            timeout=httpx.Timeout(60.0),
        )
        r.raise_for_status()

    async def aclose(self) -> None:
        await self._client.aclose()


class CallReporter:
    """Sends call events to the API in order, from sync callbacks, without blocking the audio loop."""

    def __init__(self, api: PlatformApi, call_id: str) -> None:
        self._api = api
        self._call_id = call_id
        self._queue: asyncio.Queue[tuple[str, dict[str, Any], datetime] | None] = asyncio.Queue()
        self._task = asyncio.create_task(self._run())

    @staticmethod
    async def send_once(api: PlatformApi, call_id: str, type_: str, payload: dict[str, Any]) -> None:
        """One event outside a running call (e.g. the config could not even be loaded). Best effort."""
        try:
            await api.post_event(call_id, type_, payload, datetime.now(UTC))
        except httpx.HTTPError as exc:
            logger.warning("call %s: posting %s failed: %s", call_id, type_, exc)

    def send(self, type_: str, payload: dict[str, Any] | None = None) -> None:
        self._queue.put_nowait((type_, payload or {}, datetime.now(UTC)))

    async def _run(self) -> None:
        while (item := await self._queue.get()) is not None:
            type_, payload, at = item
            for attempt in range(3):
                try:
                    await self._api.post_event(self._call_id, type_, payload, at)
                    break
                except httpx.HTTPError as exc:
                    logger.warning("call %s: posting %s failed (try %d): %s", self._call_id, type_, attempt + 1, exc)
                    await asyncio.sleep(0.5 * (attempt + 1))

    async def aclose(self) -> None:
        """Flush what is queued, then stop."""
        self._queue.put_nowait(None)
        try:
            await asyncio.wait_for(self._task, timeout=10)
        except TimeoutError:
            logger.error("call %s: gave up flushing call events", self._call_id)
            self._task.cancel()
