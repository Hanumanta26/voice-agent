from httpx import AsyncClient

from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD


async def test_health(client: AsyncClient) -> None:
    assert (await client.get("/healthz")).json() == {"status": "ok"}
    assert (await client.get("/readyz")).json() == {"status": "ready"}


async def test_login_and_me(client: AsyncClient, admin_headers: dict[str, str]) -> None:
    r = await client.get("/v1/auth/me", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == ADMIN_EMAIL
    assert body["is_platform_admin"] is True


async def test_login_is_case_insensitive_on_email(client: AsyncClient) -> None:
    r = await client.post("/v1/auth/login", json={"email": ADMIN_EMAIL.upper(), "password": ADMIN_PASSWORD})
    assert r.status_code == 200


async def test_wrong_password(client: AsyncClient) -> None:
    r = await client.post("/v1/auth/login", json={"email": ADMIN_EMAIL, "password": "nope"})
    assert r.status_code == 401


async def test_no_token(client: AsyncClient) -> None:
    assert (await client.get("/v1/auth/me")).status_code == 401


async def test_refresh_gives_new_tokens(client: AsyncClient) -> None:
    tokens = (await client.post("/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})).json()
    r = await client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["access_token"]


async def test_access_token_is_not_a_refresh_token(client: AsyncClient) -> None:
    tokens = (await client.post("/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})).json()
    r = await client.post("/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401
