import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.deps import SessionDep
from app.api.v1.router import api_router
from app.core import metrics
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.services.tenancy import bootstrap_platform_admin
from app.workers import jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if get_settings().super_admin_email:
        try:
            async with get_sessionmaker()() as session:
                await bootstrap_platform_admin(session)
        except Exception:  # never block startup on this (e.g. migrations not run yet)
            logging.getLogger(__name__).exception("platform admin bootstrap failed")
    task = asyncio.create_task(jobs.run_forever()) if get_settings().jobs_enabled else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", tags=["health"], include_in_schema=False)
    async def metrics_endpoint(request: Request, session: SessionDep) -> Response:
        token = settings.metrics_token
        if token and request.headers.get("authorization") != f"Bearer {token}":
            raise HTTPException(401, "metrics token required")
        return Response(await metrics.render(session), media_type="text/plain; version=0.0.4")

    @app.get("/readyz", tags=["health"])
    async def readyz(session: SessionDep) -> dict[str, str]:
        try:
            await session.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(503, "database unreachable") from exc
        return {"status": "ready"}

    app.include_router(api_router)
    return app


app = create_app()
