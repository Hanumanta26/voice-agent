"""Voice runtime: talks on phone calls (audio from Asterisk) and browser test calls (audio over WebSocket).

Run locally (from backend/agent):
    uv run python main.py
"""

import asyncio
import contextlib
import json
import logging
import signal
import sys
import uuid
from collections.abc import Coroutine
from http import HTTPStatus
from typing import Any

import jwt
from dotenv import load_dotenv
from websockets.asyncio.server import ServerConnection, serve
from websockets.http11 import Request, Response

from runtime.config import ENV_FILE

# Provider clients read their API keys from the environment: load the repo-root .env into it first.
# Variables already set (as in Docker) win over the file.
if ENV_FILE is not None:
    load_dotenv(ENV_FILE)

from runtime.config import get_settings  # noqa: E402
from runtime.session import run_call  # noqa: E402
from runtime.transport import BrowserTransport, PhoneTransport, message, read_call_id  # noqa: E402
from voice.loader import load_models  # noqa: E402

logger = logging.getLogger("vap.runtime")

AUDIENCE = "vap-media"
TOKEN_WAIT_S = 10


class Runtime:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.models = load_models(self.settings)  # loaded once per process, not once per call
        self.active: set[asyncio.Task[None]] = set()

    def _full(self) -> bool:
        return len(self.active) >= self.settings.max_calls

    def _track(self, coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task: asyncio.Task[None] = asyncio.create_task(coro)
        self.active.add(task)
        task.add_done_callback(self.active.discard)
        return task

    # --- phone: Asterisk AudioSocket --------------------------------------------------------------------------------

    async def on_phone(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        try:
            call_id = await read_call_id(reader)
        except (ValueError, TimeoutError, asyncio.IncompleteReadError, OSError) as exc:
            logger.warning("AudioSocket connection from %s without a call id: %s", peer, exc)
            writer.close()
            return
        if self._full():
            logger.error("call %s refused: this runtime already has %d calls", call_id, len(self.active))
            writer.write(message(0x00))
            writer.close()
            return
        logger.info("call %s: phone audio connected from %s", call_id, peer)
        await self._track(run_call(str(call_id), PhoneTransport(reader, writer), self.models))

    # --- browser: WebSocket ---------------------------------------------------------------------------------------

    def health(self, connection: ServerConnection, request: Request) -> Response | None:
        if request.path == "/healthz":
            return connection.respond(HTTPStatus.OK, f"ok, {len(self.active)} calls\n")
        if request.path != "/ws":
            return connection.respond(HTTPStatus.NOT_FOUND, "not found\n")
        return None

    async def on_browser(self, ws: ServerConnection) -> None:
        """The browser's first message is {"token": ...} from the API's test-call response; then audio flows."""
        try:
            first = await asyncio.wait_for(ws.recv(), TOKEN_WAIT_S)
            token = json.loads(first)["token"] if isinstance(first, str) else ""
            claims = jwt.decode(token, self.settings.agent_secret, algorithms=["HS256"], audience=AUDIENCE)
            call_id = str(uuid.UUID(claims["call_id"]))
        except Exception as exc:  # noqa: BLE001 - any bad start is a refusal
            logger.info("browser connection refused: %s", type(exc).__name__)
            await ws.close(4401, "invalid or expired call token")
            return
        if self._full():
            await ws.close(1013, "busy, try again shortly")
            return
        logger.info("call %s: browser audio connected", call_id)
        await self._track(run_call(call_id, BrowserTransport(ws), self.models))

    async def serve(self) -> None:
        s = self.settings
        if not s.agent_secret:
            raise SystemExit("AGENT_SECRET is not set")
        phone = await asyncio.start_server(self.on_phone, s.audiosocket_host, s.audiosocket_port)
        browser = await serve(
            self.on_browser, s.media_ws_host, s.media_ws_port, process_request=self.health, max_size=2**20
        )
        logger.info(
            "voice runtime ready: phone audio on %s:%d, browser audio on ws://%s:%d/ws",
            s.audiosocket_host, s.audiosocket_port, s.media_ws_host, s.media_ws_port,
        )  # fmt: skip
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            # Windows has no signal handlers in asyncio: Ctrl+C raises KeyboardInterrupt instead.
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop.set)
        try:
            await stop.wait()
        finally:
            # Stop taking calls, let the ones running finish (Docker gives us its stop timeout).
            phone.close()
            browser.close()
            if self.active:
                logger.info("waiting for %d call(s) to end", len(self.active))
                await asyncio.gather(*self.active, return_exceptions=True)


def fine_timers() -> None:
    """Windows wakes sleeping tasks only every ~15.6 ms by default, so 20 ms audio frames went out every 30 ms on
    average, in bursts. Ask for 1 ms timer resolution (Linux needs nothing)."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.winmm.timeBeginPeriod(1)  # type: ignore[attr-defined]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    fine_timers()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(Runtime().serve())


if __name__ == "__main__":
    main()
