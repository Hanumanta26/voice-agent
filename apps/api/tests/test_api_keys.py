from httpx import AsyncClient

from tests.conftest import login


async def test_create_use_and_revoke_key(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    base = f"/v1/orgs/{org['id']}/api-keys"
    r = await client.post(base, headers=owner_headers, json={"name": "CRM integration"})
    assert r.status_code == 201, r.text
    created = r.json()
    full_key = created["key"]
    assert full_key.startswith("vap_")

    # The key works on the public API and is never shown again in listings.
    who = await client.get("/v1/whoami", headers={"X-API-Key": full_key})
    assert who.status_code == 200
    assert who.json()["org_id"] == org["id"]
    listed = (await client.get(base, headers=owner_headers)).json()
    assert "key" not in listed[0]
    assert listed[0]["last_used_at"] is not None

    r = await client.delete(f"{base}/{created['id']}", headers=owner_headers)
    assert r.json()["revoked_at"] is not None
    assert (await client.get("/v1/whoami", headers={"X-API-Key": full_key})).status_code == 401


async def test_bad_keys_rejected(client: AsyncClient) -> None:
    assert (await client.get("/v1/whoami")).status_code == 401
    assert (await client.get("/v1/whoami", headers={"X-API-Key": "nonsense"})).status_code == 401
    fake = "vap_deadbeef_" + "x" * 43
    assert (await client.get("/v1/whoami", headers={"X-API-Key": fake})).status_code == 401


async def test_tampered_key_rejected(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    key = (await client.post(f"/v1/orgs/{org['id']}/api-keys", headers=owner_headers, json={"name": "k"})).json()["key"]
    tampered = key[:-1] + ("A" if key[-1] != "A" else "B")
    assert (await client.get("/v1/whoami", headers={"X-API-Key": tampered})).status_code == 401


async def test_viewer_cannot_manage_keys(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "v@acme.example.com", "role": "VIEWER", "password": "password-123"},
    )
    viewer = await login(client, "v@acme.example.com", "password-123")
    assert (await client.get(f"/v1/orgs/{org['id']}/api-keys", headers=viewer)).status_code == 403
