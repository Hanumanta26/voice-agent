"""Knowledge search on real Postgres + pgvector (the rest of the suite runs on SQLite).

Runs only when TEST_POSTGRES_URL points at a throwaway database with the pgvector extension available, e.g.
postgresql+asyncpg://vap:vap@localhost:5432/vap (CI sets it). Its tables are dropped and recreated.
"""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.db import Base
from app.schemas.knowledge import KbCreate
from app.schemas.tenancy import OrgCreate
from app.services import knowledge as kb_service
from app.services.embeddings import EMBEDDING_DIM
from app.services.tenancy import create_org, create_platform_admin

PG_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not PG_URL, reason="set TEST_POSTGRES_URL to run the pgvector tests")

FAQ = (
    "Our office is open Monday to Saturday, from 9 AM to 6 PM. We are closed on Sundays.\n\n"
    "Home loans start at 8.5 percent interest per year with a tenure up to 30 years.\n\n"
    "To apply you need an Aadhaar card, a PAN card and the last three salary slips."
)


@pytest.fixture
async def pg() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(PG_URL)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


async def test_search_runs_in_pgvector(pg: AsyncSession) -> None:
    admin = await create_platform_admin(pg, email="admin@example.com", password="admin-password-1", full_name="A")
    org = await create_org(
        pg, OrgCreate(name="Acme", slug="acme", owner_email="o@acme.example.com", owner_password="owner-pass-1"), admin
    )
    other = await create_org(
        pg,
        OrgCreate(name="Other", slug="other", owner_email="o@other.example.com", owner_password="owner-pass-1"),
        admin,
    )
    kb = await kb_service.create_kb(pg, org, KbCreate(name="FAQ"), admin)
    other_kb = await kb_service.create_kb(pg, other, KbCreate(name="Other FAQ"), admin)
    await kb_service.add_text(pg, kb, "faq.txt", FAQ.replace("\n\n", "\n\n" + "filler words here. " * 30), admin)
    await kb_service.add_text(pg, other_kb, "secret.txt", "To apply you need an Aadhaar card and a PAN card.", admin)

    column = await pg.scalar(
        text(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute"
            " WHERE attrelid = 'kb_chunks'::regclass AND attname = 'embedding'"
        )
    )
    assert column == f"vector({EMBEDDING_DIM})"
    stored = await pg.scalar(text("SELECT vector_dims(embedding) FROM kb_chunks LIMIT 1"))
    assert stored == EMBEDDING_DIM

    hits = await kb_service.search(pg, org.id, [kb.id], "what documents do I need to apply")
    assert hits and "Aadhaar" in hits[0].text
    assert all(h.source == "faq.txt" for h in hits)  # never another org's chunks
    assert hits == sorted(hits, key=lambda h: -h.score)
    assert await kb_service.search(pg, org.id, [kb.id], "zzzz qqqq") == []
    # A base id from another org is ignored, not searched.
    assert await kb_service.search(pg, org.id, [other_kb.id], "aadhaar pan card") == []

    chunks = await pg.scalar(text("SELECT count(*) FROM kb_chunks WHERE kb_id = :k"), {"k": kb.id})
    assert chunks and chunks > 1
