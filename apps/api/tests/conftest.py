import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

# Point the app at a throwaway SQLite file before anything imports the settings.
_DB_FILE = Path(tempfile.gettempdir()) / f"vap_test_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_DB_FILE.as_posix()}"
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-chars-long"
os.environ["LIVEKIT_API_KEY"] = "test-livekit-key"
os.environ["LIVEKIT_API_SECRET"] = "test-livekit-secret-that-is-32-chars-long"
os.environ["AGENT_SECRET"] = "test-agent-secret"
os.environ["JOBS_ENABLED"] = "false"
os.environ["ALLOW_PRIVATE_URLS"] = "true"
os.environ["LIVEKIT_SIP_TRUNK_ID"] = "ST_test"
os.environ["LIVEKIT_SIP_CALLER_NUMBER"] = "+912200000000"

from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.modules.agents.models  # noqa: E402,F401
import app.modules.calls.models  # noqa: E402,F401
import app.modules.campaigns.models  # noqa: E402,F401
import app.modules.knowledge.models  # noqa: E402,F401
import app.modules.numbers.models  # noqa: E402,F401
import app.modules.tenancy.models  # noqa: E402,F401
import app.modules.usage.models  # noqa: E402,F401
import app.modules.webhooks.models  # noqa: E402,F401
from app.core.db import Base, get_engine, get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.tenancy.service import create_platform_admin  # noqa: E402

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "admin-password-1"


@pytest.fixture(autouse=True)
async def fresh_db() -> AsyncIterator[None]:
    from app.core import ratelimit

    ratelimit.reset()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with get_sessionmaker()() as session:
        await create_platform_admin(session, email=ADMIN_EMAIL, password=ADMIN_PASSWORD, full_name="Admin")
    yield


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    r = await client.post("/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def admin_headers(client: AsyncClient) -> dict[str, str]:
    return await login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


@pytest.fixture
async def org(client: AsyncClient, admin_headers: dict[str, str]) -> dict:
    r = await client.post(
        "/v1/orgs",
        headers=admin_headers,
        json={
            "name": "Acme Loans",
            "slug": "acme-loans",
            "owner_email": "owner@acme.example.com",
            "owner_password": "owner-password-1",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def owner_headers(client: AsyncClient, org: dict) -> dict[str, str]:
    return await login(client, "owner@acme.example.com", "owner-password-1")
