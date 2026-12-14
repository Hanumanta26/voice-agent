import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

# Point the app at a throwaway SQLite file before anything imports the settings.
_DB_FILE = Path(tempfile.gettempdir()) / f"vap_test_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_DB_FILE.as_posix()}"
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-chars-long"
os.environ["AGENT_SECRET"] = "test-agent-secret-that-is-32-chars-long"
os.environ["REDIS_URL"] = ""  # no job worker in tests; jobs are called directly
os.environ["ALLOW_PRIVATE_URLS"] = "true"
# Our phone switch: tests never reach it, every ARI call is replaced by the `rang` fixture.
os.environ["ARI_URL"] = "http://asterisk.test:8088/ari"
os.environ["ARI_USER"] = "vap"
os.environ["ARI_PASSWORD"] = "test-ari-password"
os.environ["MEDIA_AUDIOSOCKET_ADDR"] = "runtime.test:9092"
os.environ["MEDIA_PUBLIC_URL"] = "ws://runtime.test:8765/ws"
os.environ["PLATFORM_CALLER_NUMBER"] = "+912200000000"

from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.db import Base, get_engine, get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402
from app.services.tenancy import create_platform_admin  # noqa: E402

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
        from app.models.tenancy import TrialControls

        session.add(TrialControls(id=1))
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


class FakeSwitch:
    """Stands in for Asterisk: records what the API asked the phone switch to do."""

    def __init__(self) -> None:
        self.rang: list[dict] = []  # {"room": <phone leg>, "metadata": {"call_id": ...}, "endpoint", "caller_id"}
        self.ended: list[str] = []  # phone legs hung up
        self.transfers: list[tuple[str, str]] = []  # (call id, number)
        self.fail_next = False

    async def place_call(self, call, trunk) -> None:  # noqa: ANN001
        from app import telephony

        if self.fail_next:
            self.fail_next = False
            raise OSError("switch down")
        self.rang.append(
            {
                "room": call.room_name,
                "metadata": {"call_id": str(call.id)},
                "endpoint": telephony.dial_string(trunk, call.to_number),
                "caller_id": call.from_number,
            }
        )

    async def end_call(self, call) -> None:  # noqa: ANN001
        self.ended.append(call.room_name)

    async def transfer(self, call, trunk, to) -> None:  # noqa: ANN001
        self.transfers.append((str(call.id), to))


@pytest.fixture(autouse=True)
def switch(monkeypatch: pytest.MonkeyPatch) -> FakeSwitch:
    import app.telephony as telephony

    fake = FakeSwitch()
    monkeypatch.setattr(telephony, "place_call", fake.place_call)
    monkeypatch.setattr(telephony, "end_call", fake.end_call)
    monkeypatch.setattr(telephony, "transfer", fake.transfer)
    return fake


class FakeAri:
    """Stands in for app.telephony.ari.Ari inside the call controller and provisioning."""

    def __init__(self) -> None:
        self.answered: list[str] = []
        self.hung_up: list[str] = []
        self.bridges: list[str] = []
        self.bridged: list[tuple[str, tuple[str, ...]]] = []
        self.media: list[tuple[str, str]] = []  # (media channel, call id)
        self.objects: dict[tuple[str, str], dict[str, str]] = {}
        self.fail_media = False

    def __call__(self) -> "FakeAri":
        return self

    async def __aenter__(self) -> "FakeAri":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def answer(self, channel_id: str) -> None:
        self.answered.append(channel_id)

    async def hangup(self, channel_id: str, reason: str = "normal") -> None:
        self.hung_up.append(channel_id)

    async def create_bridge(self, bridge_id: str) -> None:
        self.bridges.append(bridge_id)

    async def add_to_bridge(self, bridge_id: str, *channel_ids: str) -> None:
        self.bridged.append((bridge_id, channel_ids))

    async def destroy_bridge(self, bridge_id: str) -> None:
        return None

    async def external_media(self, *, channel_id: str, app: str, host: str, call_id: str) -> dict:
        from app.telephony.ari import AriError

        if self.fail_media:
            raise AriError(500, "connection refused")
        self.media.append((channel_id, call_id))
        return {"id": channel_id}

    async def put_object(self, object_type: str, object_id: str, fields: dict[str, str]) -> None:
        self.objects[(object_type, object_id)] = fields

    async def delete_object(self, object_type: str, object_id: str) -> None:
        self.objects.pop((object_type, object_id), None)

    async def endpoint_state(self, resource: str) -> str:
        return "online"


@pytest.fixture
def fake_ari(monkeypatch: pytest.MonkeyPatch) -> FakeAri:
    import app.telephony.controller as controller
    import app.telephony.provisioning as provisioning

    fake = FakeAri()
    monkeypatch.setattr(controller, "Ari", fake)
    monkeypatch.setattr(provisioning, "Ari", fake)

    # The controller reports to the API over HTTP: point it at this app in-process.
    real_platform = controller.Platform

    def platform() -> "controller.Platform":
        client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Agent-Secret": os.environ["AGENT_SECRET"]},
        )
        return real_platform(client)

    monkeypatch.setattr(controller, "Platform", platform)
    return fake
