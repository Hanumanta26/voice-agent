import re
import uuid
from datetime import timedelta
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints import trials
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker, utcnow
from app.main import app
from app.models.call import Call
from app.models.tenancy import AuditLog, Organization, Plan, User
from app.services import google_auth
from app.services.admin_accounts import purge_deleted_orgs
from app.workers import jobs


async def trial_workspace(org):
    async with get_sessionmaker()() as s:
        workspace = await s.get(Organization, uuid.UUID(org["id"]))
        workspace.plan = Plan.TRIAL
        workspace.trial_ends_at = utcnow() + timedelta(days=14)
        workspace.trial_seconds_limit = 900
        await s.commit()


async def test_trial_route_guards(client, org, owner_headers):
    await trial_workspace(org)
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith("/v1/orgs/{org_id}/") or not re.search(
            r"/(members|api-keys|phone-call|knowledge-bases|phone-numbers|campaigns|dnd|webhooks)(/|$)", path
        ):
            continue
        url = re.sub(r"\{\w+\}", str(uuid.uuid4()), path.replace("{org_id}", org["id"]))
        for method in methods:
            response = await client.request(method, url, headers=owner_headers)
            assert response.status_code == 403, (method, path, response.text)
            assert response.json()["detail"]["code"] == "PLAN_FEATURE"
            checked += 1
    assert checked > 30


async def test_reservation_settlement_and_overrides(client, org, owner_headers, monkeypatch):
    async def delete_room(_):
        pass

    monkeypatch.setattr(jobs.calls, "delete_room", delete_room)
    await trial_workspace(org)
    base = "/v1/orgs/" + org["id"]
    body = {"name": "First", "config": {"prompt": "Hi {name}"}}
    agent = (await client.post(base + "/agents", json=body, headers=owner_headers)).json()
    path = base + "/agents/" + agent["id"]
    assert (await client.post(base + "/agents", json=body, headers=owner_headers)).status_code == 201
    assert (await client.post(base + "/agents", json=body, headers=owner_headers)).status_code == 403
    assert (await client.put(path + "/config", json={"prompt": "x" * 4001}, headers=owner_headers)).status_code == 403
    response = await client.post(path + "/test-call", json={"language": "hi"}, headers=owner_headers)
    assert response.status_code == 201, response.text
    data = response.json()
    token = jwt.decode(data["token"], options={"verify_signature": False})
    assert token["exp"] - token["nbf"] <= 121
    assert (await client.post(path + "/test-call", headers=owner_headers)).json()["detail"][
        "code"
    ] == "CALL_ALREADY_RUNNING"
    internal = "/v1/internal/calls/" + data["call_id"]
    headers = {"X-Agent-Secret": "test-agent-secret"}
    config = (await client.get(internal + "/config", headers=headers)).json()
    assert (config["language"], config["max_call_s"], config["prompt"]) == ("hi", 180, "Hi Alex")
    assert (await client.get(path, headers=owner_headers)).json()["current_version"]["language"] == "en-IN"
    start = utcnow()
    for kind, seconds in [("answered", 0), ("ended", 7), ("ended", 14)]:
        assert (
            await client.post(
                internal + "/events",
                headers=headers,
                json={"type": kind, "at": (start + timedelta(seconds=seconds)).isoformat()},
            )
        ).status_code == 204
    assert (await client.get(internal + "/config", headers=headers)).status_code == 409
    assert (await client.get(base, headers=owner_headers)).json()["trial_seconds_left"] == 888
    new = (await client.post(path + "/test-call", headers=owner_headers)).json()
    await client.post(base + "/calls/" + new["call_id"] + "/hangup", headers=owner_headers)
    assert (await client.get(base, headers=owner_headers)).json()["trial_seconds_left"] == 888


@pytest.fixture
def shared_counter(monkeypatch):
    async def local(key, *, limit, window_s, shared=False):
        ratelimit._check_local(key, limit, window_s)

    monkeypatch.setattr(ratelimit, "check", local)


@pytest.fixture
def google_login(client, monkeypatch, shared_counter):
    async def submit(email="new@example.com", sub="persistent-sub"):
        async def exchange(_):
            return google_auth.GoogleProfile(
                sub=sub,
                email=email,
                name="New Person",
                given_name="New",
                picture="https://lh3.googleusercontent.com/a/photo",
            )

        monkeypatch.setattr(google_auth, "exchange", exchange)
        return await client.post(
            "/v1/auth/google", json={"code": "test-code", "verifier": "a" * 43, "nonce": uuid.uuid4().hex}
        )

    return submit


async def test_google_account_decisions(client, google_login, org, admin_headers):
    assert (await google_login()).json()["detail"]["code"] == "SIGNUP_CLOSED"
    assert (await google_login("admin@example.com")).json()["detail"]["code"] == "ADMIN_PASSWORD"
    link = (await google_login("owner@acme.example.com")).json()["detail"]
    assert link["code"] == "LINK_REQUIRED"
    assert (
        await client.get("/v1/auth/me", headers={"Authorization": "Bearer " + link["link_token"]})
    ).status_code == 401
    password = {"link_token": link["link_token"], "password": "wrong"}
    assert (await client.post("/v1/auth/google/link", json=password)).status_code == 401
    password["password"] = "owner-password-1"
    assert (await client.post("/v1/auth/google/link", json=password)).status_code == 200
    assert (await google_login("different@example.com")).status_code == 200
    async with get_sessionmaker()() as s:
        u = await s.scalar(select(User).where(User.email == "owner@acme.example.com"))
        u.is_active = False
        await s.commit()
    assert (await google_login()).json()["detail"]["code"] == "DISABLED"
    async with get_sessionmaker()() as s:
        u = await s.scalar(select(User).where(User.email == "owner@acme.example.com"))
        u.is_active = True
        u.is_platform_admin = True
        await s.commit()
    assert (await google_login()).json()["detail"]["code"] == "ADMIN_PASSWORD"
    assert (
        await client.patch(
            "/v1/admin/trials/controls", headers=admin_headers, json={"signup_enabled": True, "reason": "Testing"}
        )
    ).status_code == 204
    r = await google_login(sub="new-sub")
    assert r.status_code == 200, r.text
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    me = (await client.get("/v1/auth/me", headers=h)).json()
    trial = me["memberships"][0]["org"]
    assert trial["plan"] == "TRIAL" and "@" not in trial["slug"] and trial["needs_onboarding"]
    assert me["has_password"] is False
    assert trial["name"] == "New's workspace" and me["full_name"] == "New Person"
    assert me["avatar_url"] == "https://lh3.googleusercontent.com/a/photo"
    overview = (await client.get("/v1/admin/trials", headers=admin_headers)).json()
    row = overview["trials"][0]
    assert row["google"] and row["name"] == "New Person" and row["seconds_limit"] == 900
    assert len((await client.get(f"/v1/orgs/{trial['id']}/agents", headers=h)).json()) == 1
    assert (await client.get(f"/v1/orgs/{org['id']}", headers=h)).status_code == 404
    assert (
        await client.post("/v1/auth/login", json={"email": "new@example.com", "password": "wrong"})
    ).status_code == 401
    async with get_sessionmaker()() as s:
        u = await s.get(User, uuid.UUID(me["id"]))
        assert u.password_hash is None and u.failed_logins == 0
        assert await s.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "user.google_linked")) == 1


def test_google_id_token_validation(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        google_auth,
        "google_keys",
        lambda: SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key())),
    )
    monkeypatch.setattr(get_settings(), "google_client_id", "web-client")
    claims = {
        "iss": "accounts.google.com",
        "aud": "web-client",
        "sub": "subject",
        "nonce": "expected",
        "email_verified": True,
        "iat": utcnow(),
        "exp": utcnow() + timedelta(minutes=2),
        "email": "a@example.com",
    }

    def verify(data, signer=key):
        return google_auth.verify_id(jwt.encode(data, signer, algorithm="RS256"), "expected")

    assert verify(claims).sub == "subject"
    for field, value in [
        ("nonce", "other"),
        ("aud", "wrong-client"),
        ("iss", "other"),
        ("exp", 0),
        ("email_verified", False),
    ]:
        with pytest.raises(jwt.InvalidTokenError):
            verify({**claims, field: value})
    with pytest.raises(jwt.InvalidTokenError):
        verify(claims, rsa.generate_private_key(public_exponent=65537, key_size=2048))


async def test_admin_sets_free_credit_for_new_signups(client, google_login, admin_headers):
    body = {"signup_enabled": True, "signup_seconds": 1800, "signup_days": 7, "reason": "Launch offer"}
    assert (await client.patch("/v1/admin/trials/controls", headers=admin_headers, json=body)).status_code == 204
    assert (await client.get("/v1/public/options")).json()["trial_minutes"] == 30
    tokens = (await google_login()).json()
    me = (await client.get("/v1/auth/me", headers={"Authorization": "Bearer " + tokens["access_token"]})).json()
    org = me["memberships"][0]["org"]
    async with get_sessionmaker()() as s:
        workspace = await s.get(Organization, uuid.UUID(org["id"]))
        assert workspace.trial_seconds_limit == 1800
        ends = workspace.trial_ends_at.replace(tzinfo=None)
        assert timedelta(days=6) < ends - utcnow().replace(tzinfo=None) <= timedelta(days=7)
    overview = (await client.get("/v1/admin/trials", headers=admin_headers)).json()
    assert overview["free_minutes"] == 30 and overview["free_days"] == 7


async def test_public_options_publish_google_only_when_complete(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", "web-client")
    monkeypatch.setattr(settings, "google_redirect_url", "http://localhost:3000/api/auth/google/callback")
    monkeypatch.setattr(settings, "google_client_secret", "")
    body = (await client.get("/v1/public/options")).json()
    assert body["google_client_id"] == "" and body["google_redirect_url"] == ""
    monkeypatch.setattr(settings, "google_client_secret", "secret")
    body = (await client.get("/v1/public/options")).json()
    assert body["google_client_id"] == "web-client"
    assert body["google_redirect_url"].endswith("/api/auth/google/callback")
    assert "secret" not in str(body)


async def test_demo_fails_closed(client, admin_headers):
    body = {"agent_id": str(next(iter(trials.DEMO_AGENTS))), "turnstile_token": "test"}
    assert (await client.post("/v1/public/demo-calls", json=body)).status_code == 403
    await client.patch(
        "/v1/admin/trials/controls", headers=admin_headers, json={"demo_enabled": True, "reason": "test"}
    )
    assert (await client.post("/v1/public/demo-calls", json=body)).status_code == 503


async def test_demo_cookie_ip_and_off_switch(client, admin_headers, shared_counter, monkeypatch):
    body = {"agent_id": str(next(iter(trials.DEMO_AGENTS))), "turnstile_token": "test"}

    async def verify(token, ip):
        if token != "test":
            raise HTTPException(403, "Verification failed")

    monkeypatch.setattr(trials, "verify_challenge", verify)
    await client.patch(
        "/v1/admin/trials/controls", headers=admin_headers, json={"demo_enabled": True, "reason": "test"}
    )
    assert (await client.post("/v1/public/demo-calls", json={**body, "turnstile_token": "invalid"})).status_code == 403
    for i in range(10):
        if i >= 2:
            client.cookies.clear()
        result = await client.post("/v1/public/demo-calls", json=body)
        assert result.status_code == 201, result.text
        call = result.json()
        assert call["max_duration_s"] == 60
        assert (await client.get(f"/v1/orgs/{trials.DEMO_ID}/calls/{call['call_id']}")).status_code == 401
        await client.post(
            "/v1/internal/calls/" + call["call_id"] + "/events",
            json={"type": "ended"},
            headers={"X-Agent-Secret": "test-agent-secret"},
        )
        if i == 1:
            assert (await client.post("/v1/public/demo-calls", json=body)).status_code == 429
    client.cookies.clear()
    assert (await client.post("/v1/public/demo-calls", json=body)).status_code == 429
    await client.patch(
        "/v1/admin/trials/controls", headers=admin_headers, json={"calls_enabled": False, "reason": "stop"}
    )
    assert (await client.post("/v1/public/demo-calls", json=body)).status_code == 403


async def test_worker_recovers_crashed_web_calls(client, org, owner_headers, monkeypatch):
    await trial_workspace(org)
    base = f"/v1/orgs/{org['id']}"
    agent = (
        await client.post(base + "/agents", headers=owner_headers, json={"name": "Test", "config": {"prompt": "Hello"}})
    ).json()

    async def delete_room(_):
        pass

    monkeypatch.setattr(jobs.calls, "delete_room", delete_room)
    for connected in (False, True):
        call = (await client.post(base + "/agents/" + agent["id"] + "/test-call", headers=owner_headers)).json()
        async with get_sessionmaker()() as s:
            row = await s.get(Call, uuid.UUID(call["call_id"]))
            row.created_at = utcnow() - timedelta(minutes=5)
            if connected:
                row.started_at = row.created_at
                row.status = jobs.CallStatus.IN_PROGRESS
            await s.commit()
        assert await jobs.enforce_call_limits({}) == 1
    assert (await client.get(base, headers=owner_headers)).json()["trial_seconds_left"] == 720


async def test_daily_cap_admin_actions_and_expiry(client, org, owner_headers, admin_headers, monkeypatch):
    await trial_workspace(org)
    base = f"/v1/orgs/{org['id']}"
    action = f"/v1/admin/trials/{org['id']}"
    agent = (
        await client.post(base + "/agents", headers=owner_headers, json={"name": "Test", "config": {"prompt": "Hello"}})
    ).json()
    url = base + "/agents/" + agent["id"] + "/test-call"
    monkeypatch.setattr(get_settings(), "trial_daily_minutes_cap", 0)
    assert (await client.post(url, headers=owner_headers)).json()["detail"]["code"] == "DAILY_CAP"
    monkeypatch.setattr(get_settings(), "trial_daily_minutes_cap", 1)
    r = await client.post(url, headers=owner_headers)
    assert r.json()["max_duration_s"] == 60
    closed = []

    async def close(room):
        closed.append(room)

    monkeypatch.setattr(jobs.calls, "delete_room", close)
    result = await client.patch(
        "/v1/admin/trials/controls", headers=admin_headers, json={"reason": "Testing stop", "calls_enabled": False}
    )
    assert result.status_code == 204 and closed == [r.json()["room_name"]]
    assert (await client.post(url, headers=owner_headers)).json()["detail"]["code"] == "TRIAL_BUSY"
    assert (await client.get(base, headers=owner_headers)).json()["trial_seconds_left"] == 900
    await client.patch(
        "/v1/admin/trials/controls", headers=admin_headers, json={"reason": "Testing resume", "calls_enabled": True}
    )
    async with get_sessionmaker()() as s:
        o = await s.get(Organization, uuid.UUID(org["id"]))
        o.trial_ends_at = utcnow() - timedelta(days=1)
        await s.commit()
    assert (await client.post(url, headers=owner_headers)).json()["detail"]["code"] == "TRIAL_EXPIRED"
    assert (
        await client.post(action, headers=admin_headers, json={"reason": "Nothing to add", "action": "credit"})
    ).status_code == 422
    assert (
        await client.post(
            action, headers=admin_headers, json={"reason": "More time", "action": "credit", "days": 14, "seconds": 900}
        )
    ).status_code == 204
    workspace = (await client.get(base, headers=owner_headers)).json()
    assert workspace["trial_seconds_left"] == 1800 and workspace["trial_seconds_limit"] == 1800
    take_back = {"reason": "Too much", "action": "credit", "seconds": -3600}
    assert (await client.post(action, headers=admin_headers, json=take_back)).status_code == 400
    assert (
        await client.post(action, headers=admin_headers, json={"reason": "Account review", "action": "block"})
    ).status_code == 204
    assert (await client.post(url, headers=owner_headers)).status_code == 403
    assert (
        await client.post(action, headers=admin_headers, json={"reason": "Reviewed", "action": "unblock"})
    ).status_code == 204
    history = (await client.get(action + "/history", headers=admin_headers)).json()
    assert [h["action"] for h in history] == ["unblock", "block", "credit"]
    assert history[2]["seconds"] == 900 and history[2]["days"] == 14 and history[2]["by"] == "admin@example.com"
    assert (
        await client.post(action, headers=admin_headers, json={"reason": "Approved contract", "action": "approve"})
    ).status_code == 204
    assert (await client.get(base, headers=owner_headers)).json()["plan"] == "CUSTOMER"
    assert (await client.post(url, headers=owner_headers)).json()["max_duration_s"] == 1200
    overview = (await client.get("/v1/admin/trials", headers=admin_headers)).json()
    assert overview["approvals"] == 1 and not overview["trials"]


async def test_deleted_trial_identity_does_not_get_a_second_workspace(client, google_login, admin_headers):
    await client.patch(
        "/v1/admin/trials/controls", headers=admin_headers, json={"signup_enabled": True, "reason": "test"}
    )
    assert (await google_login()).status_code == 200
    # This test exercises PostgreSQL's ON DELETE CASCADE behavior in the lightweight SQLite fixture.
    async with get_engine().connect() as conn, AsyncSession(conn, expire_on_commit=False) as s:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        await conn.commit()
        org = await s.scalar(select(Organization).where(Organization.plan == Plan.TRIAL))
        org.trial_ends_at = utcnow() - timedelta(days=31)
        await s.commit()
        await purge_deleted_orgs(s)
        assert org.deleted_at
        org.deleted_at = utcnow() - timedelta(days=31)
        await s.commit()
        assert await purge_deleted_orgs(s) == 1
        await conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
    tokens = (await google_login()).json()
    me = (await client.get("/v1/auth/me", headers={"Authorization": "Bearer " + tokens["access_token"]})).json()
    assert not me["memberships"]


@pytest.mark.parametrize("response,expected", [(False, 403), (None, 503), (True, 200)])
async def test_turnstile_requires_verified_response(monkeypatch, response, expected):
    def answer(request):
        assert request.url.host == "challenges.cloudflare.com"
        if response is None:
            raise httpx.ConnectError("offline")
        return httpx.Response(200, json={"success": response})

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(get_settings(), "turnstile_secret_key", "test-only")
    monkeypatch.setattr(trials.httpx, "AsyncClient", lambda **kwargs: client)
    if expected == 200:
        await trials.verify_challenge("challenge", "127.0.0.1")
    else:
        with pytest.raises(HTTPException) as refused:
            await trials.verify_challenge("challenge", "127.0.0.1")
        assert refused.value.status_code == expected


async def test_onboarding_shapes_workspace_and_starter_agent(client, google_login, org, owner_headers, admin_headers):
    controls = {"signup_enabled": True, "reason": "Testing"}
    assert (await client.patch("/v1/admin/trials/controls", headers=admin_headers, json=controls)).status_code == 204
    h = {"Authorization": "Bearer " + (await google_login()).json()["access_token"]}
    trial = (await client.get("/v1/auth/me", headers=h)).json()["memberships"][0]["org"]
    url = f"/v1/orgs/{trial['id']}/onboarding"
    form = {
        "org_name": "Sharma Dental Clinic",
        "use_case": "booking",
        "language": "multi",
        "business_description": "A dental clinic in Pune, open 10 to 7, closed Sundays.",
        "company_size": "1-10",
        "phone": "+91 98765 43210",
        "accept_terms": True,
    }
    assert (await client.post(url, headers=h, json={**form, "accept_terms": False})).status_code == 422
    assert (await client.post(url, headers=h, json={**form, "phone": "call me"})).status_code == 422
    # Only the workspace's own owner: not another org's owner, not a platform admin acting as owner.
    assert (await client.post(url, headers=owner_headers, json=form)).status_code == 404
    assert (await client.post(url, headers=admin_headers, json=form)).status_code == 403

    r = await client.post(url, headers=h, json=form)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["org"]["name"] == "Sharma Dental Clinic" and not body["org"]["needs_onboarding"]
    assert body["org"]["use_case"] == "booking"
    agents = (await client.get(f"/v1/orgs/{trial['id']}/agents", headers=h)).json()
    assert [a["id"] for a in agents] == [body["agent_id"]]
    agent = agents[0]
    version = agent["current_version"]
    assert agent["use_case"] == "appointment_booking" and version["version"] == 2
    assert "Sharma Dental Clinic" in version["prompt"] and "{company}" not in version["prompt"]
    assert "closed Sundays" in version["prompt"] and "Sharma Dental Clinic" in version["first_message"]
    assert version["language"] == "multi" and version["tts"]["voice"] == "4459a9a5-69d6-4680-b970-e13dc51845b6"
    assert (await client.get("/v1/auth/me", headers=h)).json()["memberships"][0]["org"]["needs_onboarding"] is False
    assert (await client.post(url, headers=h, json=form)).json()["detail"]["code"] == "ALREADY_ONBOARDED"
    async with get_sessionmaker()() as s:
        user = await s.scalar(select(User).where(User.email == "new@example.com"))
        assert user.phone == "+91 98765 43210" and user.terms_accepted_at is not None
        workspace = await s.get(Organization, uuid.UUID(trial["id"]))
        assert workspace.company_size == "1-10" and workspace.onboarded_at is not None
    # Workspaces we create by hand never see the form.
    assert (await client.get(f"/v1/orgs/{org['id']}", headers=owner_headers)).json()["needs_onboarding"] is False


async def test_google_user_sets_a_password_once(client, google_login, admin_headers):
    controls = {"signup_enabled": True, "reason": "Testing"}
    assert (await client.patch("/v1/admin/trials/controls", headers=admin_headers, json=controls)).status_code == 204
    h = {"Authorization": "Bearer " + (await google_login()).json()["access_token"]}
    assert (await client.post("/v1/auth/set-password", headers=h, json={"new_password": "short"})).status_code == 422
    r = await client.post("/v1/auth/set-password", headers=h, json={"new_password": "a-long-password-1"})
    assert r.status_code == 200, r.text
    # Older tokens stop working; the response carries fresh ones.
    assert (await client.get("/v1/auth/me", headers=h)).status_code == 401
    fresh = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert (await client.get("/v1/auth/me", headers=fresh)).json()["has_password"] is True
    login = {"email": "new@example.com", "password": "a-long-password-1"}
    assert (await client.post("/v1/auth/login", json=login)).status_code == 200
    again = await client.post("/v1/auth/set-password", headers=fresh, json={"new_password": "another-password-2"})
    assert again.status_code == 409
