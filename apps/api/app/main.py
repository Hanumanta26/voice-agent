import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.core.deps import SessionDep
from app.modules.agents.router import router as agents_router
from app.modules.calls.router import internal_router as calls_internal_router
from app.modules.calls.router import router as calls_router
from app.modules.numbers.router import admin_router as numbers_admin_router
from app.modules.numbers.router import org_router as numbers_org_router
from app.modules.tenancy.router import auth_router, orgs_router, public_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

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
    app.include_router(calls_router)
    app.include_router(calls_internal_router)
    app.include_router(numbers_admin_router)
    app.include_router(numbers_org_router)
    return app


app = create_app()
