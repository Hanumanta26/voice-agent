import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import jobs
from app.core import metrics
from app.core.config import get_settings
from app.core.deps import SessionDep
from app.modules.agents.router import router as agents_router
from app.modules.agents.router import templates_router
from app.modules.calls.public import router as public_calls_router
from app.modules.calls.router import internal_router as calls_internal_router
from app.modules.calls.router import router as calls_router
from app.modules.campaigns.router import dnd_router
from app.modules.campaigns.router import router as campaigns_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.numbers.router import admin_router as numbers_admin_router
from app.modules.numbers.router import org_router as numbers_org_router
from app.modules.tenancy.router import auth_router, orgs_router, public_router
from app.modules.usage.router import router as usage_router
from app.modules.webhooks.router import router as webhooks_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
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

    app.include_router(auth_router)
    app.include_router(orgs_router)
    app.include_router(public_router)
    app.include_router(agents_router)
    app.include_router(templates_router)
    app.include_router(calls_router)
    app.include_router(calls_internal_router)
    app.include_router(numbers_admin_router)
    app.include_router(numbers_org_router)
    app.include_router(public_calls_router)
    app.include_router(webhooks_router)
    app.include_router(campaigns_router)
    app.include_router(dnd_router)
    app.include_router(usage_router)
    app.include_router(knowledge_router)
    return app


app = create_app()
