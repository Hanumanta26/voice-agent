from httpx import AsyncClient

from tests.conftest import login


async def test_only_platform_admin_creates_orgs(client: AsyncClient, owner_headers: dict[str, str]) -> None:
    r = await client.post(
        "/v1/orgs",
        headers=owner_headers,
        json={"name": "Other", "slug": "other", "owner_email": "x@y.example.com", "owner_password": "password-123"},
    )
    assert r.status_code == 403


async def test_duplicate_slug(client: AsyncClient, admin_headers: dict[str, str], org: dict) -> None:
    r = await client.post(
        "/v1/orgs",
        headers=admin_headers,
        json={"name": "Again", "slug": "acme-loans", "owner_email": "owner@acme.example.com"},
    )
    assert r.status_code == 409


async def test_owner_sees_own_org_in_me(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    me = (await client.get("/v1/auth/me", headers=owner_headers)).json()
    assert [(m["org"]["slug"], m["role"]) for m in me["memberships"]] == [("acme-loans", "OWNER")]


async def test_outsider_cannot_see_org(client: AsyncClient, admin_headers: dict[str, str], org: dict) -> None:
    await client.post(
        "/v1/orgs",
        headers=admin_headers,
        json={"name": "Beta", "slug": "beta", "owner_email": "b@beta.example.com", "owner_password": "password-123"},
    )
    beta = await login(client, "b@beta.example.com", "password-123")
    assert (await client.get(f"/v1/orgs/{org['id']}", headers=beta)).status_code == 404
    listed = (await client.get("/v1/orgs", headers=beta)).json()
    assert [o["slug"] for o in listed] == ["beta"]


async def test_add_member_and_role_rules(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    base = f"/v1/orgs/{org['id']}/members"
    r = await client.post(
        base,
        headers=owner_headers,
        json={"email": "adm@acme.example.com", "role": "ADMIN", "password": "password-123"},
    )
    assert r.status_code == 201, r.text
    admin = await login(client, "adm@acme.example.com", "password-123")

    # An ADMIN cannot create owners or touch the owner.
    r = await client.post(
        base, headers=admin, json={"email": "o2@acme.example.com", "role": "OWNER", "password": "password-123"}
    )
    assert r.status_code == 403
    owner_id = next(m["user_id"] for m in (await client.get(base, headers=admin)).json() if m["role"] == "OWNER")
    assert (await client.delete(f"{base}/{owner_id}", headers=admin)).status_code == 403

    # A VIEWER cannot manage members at all.
    await client.post(
        base, headers=admin, json={"email": "v@acme.example.com", "role": "VIEWER", "password": "password-123"}
    )
    viewer = await login(client, "v@acme.example.com", "password-123")
    r = await client.post(
        base, headers=viewer, json={"email": "z@acme.example.com", "role": "VIEWER", "password": "password-123"}
    )
    assert r.status_code == 403
    assert (await client.get(base, headers=viewer)).status_code == 200


async def test_last_owner_is_protected(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    base = f"/v1/orgs/{org['id']}/members"
    owner_id = (await client.get(base, headers=owner_headers)).json()[0]["user_id"]
    r = await client.patch(f"{base}/{owner_id}", headers=owner_headers, json={"role": "ADMIN"})
    assert r.status_code == 409
    assert (await client.delete(f"{base}/{owner_id}", headers=owner_headers)).status_code == 409


async def test_new_member_needs_password(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    r = await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "np@acme.example.com", "role": "VIEWER"},
    )
    assert r.status_code == 422


async def test_suspended_org_blocks_members(
    client: AsyncClient, admin_headers: dict[str, str], owner_headers: dict[str, str], org: dict
) -> None:
    r = await client.patch(f"/v1/orgs/{org['id']}", headers=admin_headers, json={"status": "SUSPENDED"})
    assert r.status_code == 200
    assert (await client.get(f"/v1/orgs/{org['id']}", headers=owner_headers)).status_code == 403


async def test_audit_log_records_changes(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    await client.post(
        f"/v1/orgs/{org['id']}/members",
        headers=owner_headers,
        json={"email": "d@acme.example.com", "role": "DEVELOPER", "password": "password-123"},
    )
    actions = [
        a["action"] for a in (await client.get(f"/v1/orgs/{org['id']}/audit-logs", headers=owner_headers)).json()
    ]
    assert actions[:2] == ["member.added", "org.created"]
