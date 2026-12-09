"""Run against an isolated, migrated PostgreSQL database using TRIAL_TEST_DATABASE_URL."""

import asyncio
import os
import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.db import utcnow
from app.models.agent import Agent
from app.models.tenancy import Membership, Organization, Plan, User, UserIdentity
from app.schemas.agent import AgentConfig, AgentCreate
from app.services import google_auth
from app.services.agents import stage_agent
from app.services.calls import start_test_call


@pytest.mark.skipif(not os.getenv("TRIAL_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_ten_simultaneous_admissions():
    engine = create_async_engine(os.environ["TRIAL_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        user = User(email=f"{uuid.uuid4()}@example.com", password_hash=None)
        org = Organization(
            slug=uuid.uuid4().hex,
            name="Concurrency test",
            plan=Plan.TRIAL,
            trial_seconds_limit=900,
            trial_ends_at=utcnow() + timedelta(days=1),
        )
        session.add_all([user, org])
        await session.flush()
        agent = await stage_agent(session, org, AgentCreate(name="test", config=AgentConfig(prompt="Welcome")), user)
        await session.commit()

    async def start():
        async with sessions() as session:
            a = await session.get(Agent, agent.id)
            u = await session.get(User, user.id)
            assert a and u
            try:
                return (await start_test_call(session, a, u)).max_duration_s
            except HTTPException as exc:
                return exc.detail["code"]

    try:
        results = await asyncio.gather(*(start() for _ in range(10)))
        assert results.count(180) == 1 and results.count("CALL_ALREADY_RUNNING") == 9
        async with sessions() as session:
            updated = await session.get(Organization, org.id)
            assert updated and updated.trial_seconds_used == 180
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.getenv("TRIAL_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_competing_google_signups_create_one_workspace(monkeypatch):
    engine = create_async_engine(os.environ["TRIAL_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    subject = uuid.uuid4().hex
    profile = google_auth.GoogleProfile(sub=subject, email=f"{subject}@example.com")

    async def counted(*args, **kwargs):
        pass

    monkeypatch.setattr(google_auth.ratelimit, "check", counted)
    # The environment default is applied only inside this test process.
    monkeypatch.setattr(google_auth.get_settings(), "signup_enabled", True)

    async def callback():
        async with sessions() as s:
            user = await google_auth.resolve(s, profile, "127.0.0.1")
            await s.commit()
            return user.id

    try:
        ids = await asyncio.gather(callback(), callback())
        assert ids[0] == ids[1]
        async with sessions() as s:
            assert await s.scalar(select(func.count(UserIdentity.id)).where(UserIdentity.subject == subject)) == 1
            member_org = await s.scalar(select(Membership.org_id).where(Membership.user_id == ids[0]))
            assert member_org
            assert await s.scalar(select(func.count(Agent.id)).where(Agent.org_id == member_org)) == 1
    finally:
        await engine.dispose()
