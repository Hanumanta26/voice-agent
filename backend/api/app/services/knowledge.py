import io
import uuid
from typing import Any

from fastapi import HTTPException, status
from pypdf import PdfReader
from sqlalchemy import delete, func, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KbChunk, KnowledgeBase
from app.models.tenancy import Organization, User
from app.schemas.knowledge import DocumentOut, Hit, KbCreate, KbOut
from app.services import embeddings
from app.services.tenancy import audit

MAX_CHUNKS_PER_KB = 5_000
TOP_K = 4
MIN_SCORE = 0.1


async def get_kb(session: AsyncSession, org_id: uuid.UUID, kb_id: uuid.UUID) -> KnowledgeBase:
    kb = await session.scalar(select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.org_id == org_id))
    if kb is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Knowledge base not found")
    return kb


async def to_out(session: AsyncSession, kb: KnowledgeBase) -> KbOut:
    rows = await session.execute(
        select(KbChunk.source, func.count())
        .where(KbChunk.kb_id == kb.id)
        .group_by(KbChunk.source)
        .order_by(KbChunk.source)
    )
    return KbOut(
        id=kb.id,
        name=kb.name,
        description=kb.description,
        embedding_model=kb.embedding_model,
        documents=[DocumentOut(source=s, chunks=n) for s, n in rows],
    )


async def list_kbs(session: AsyncSession, org_id: uuid.UUID) -> list[KnowledgeBase]:
    return list(
        await session.scalars(
            select(KnowledgeBase).where(KnowledgeBase.org_id == org_id).order_by(KnowledgeBase.created_at.desc())
        )
    )


async def create_kb(session: AsyncSession, org: Organization, body: KbCreate, actor: User) -> KnowledgeBase:
    kb = KnowledgeBase(
        org_id=org.id, name=body.name.strip(), description=body.description, embedding_model=embeddings.default_model()
    )
    session.add(kb)
    audit(session, action="knowledge.create", actor=actor, org_id=org.id, target=body.name)
    await session.commit()
    return kb


async def delete_kb(session: AsyncSession, kb: KnowledgeBase, actor: User) -> None:
    audit(session, action="knowledge.delete", actor=actor, org_id=kb.org_id, target=str(kb.id))
    await session.delete(kb)
    await session.commit()


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            return "\n\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Could not read this PDF") from exc
    if name.endswith((".txt", ".md", ".csv", ".json")):
        return data.decode("utf-8", errors="replace")
    raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a PDF, .txt, .md or .csv file")


async def add_text(session: AsyncSession, kb: KnowledgeBase, source: str, text: str, actor: User) -> int:
    chunks = embeddings.chunk_text(text)
    if not chunks:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No text found in the document")
    existing = await session.scalar(select(func.count()).select_from(KbChunk).where(KbChunk.kb_id == kb.id))
    if (existing or 0) + len(chunks) > MAX_CHUNKS_PER_KB:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "This knowledge base is full")
    # Uploading the same name again replaces the old version.
    await session.execute(delete(KbChunk).where(KbChunk.kb_id == kb.id, KbChunk.source == source))
    try:
        vectors = await embeddings.embed(chunks, kb.embedding_model)
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Embedding failed: {exc}") from exc
    for i, (text_i, vec) in enumerate(zip(chunks, vectors, strict=True)):
        session.add(KbChunk(org_id=kb.org_id, kb_id=kb.id, source=source[:300], position=i, text=text_i, embedding=vec))
    audit(
        session, action="knowledge.add", actor=actor, org_id=kb.org_id, target=source, details={"chunks": len(chunks)}
    )
    await session.commit()
    return len(chunks)


async def remove_document(session: AsyncSession, kb: KnowledgeBase, source: str, actor: User) -> None:
    result = await session.execute(delete(KbChunk).where(KbChunk.kb_id == kb.id, KbChunk.source == source))
    if not result.rowcount:  # type: ignore[attr-defined]
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    audit(session, action="knowledge.remove", actor=actor, org_id=kb.org_id, target=source)
    await session.commit()


async def search(session: AsyncSession, org_id: uuid.UUID, kb_ids: list[uuid.UUID], query: str) -> list[Hit]:
    """Best chunks for `query` across the given bases (all must belong to the org).

    Each base is searched with its own embedder (vectors from different models are not comparable), then the best
    hits overall are kept. On Postgres the nearest-neighbour search runs in the database through the HNSW index.
    """
    kbs = list(
        await session.scalars(select(KnowledgeBase).where(KnowledgeBase.org_id == org_id, KnowledgeBase.id.in_(kb_ids)))
    )
    postgres = session.get_bind().dialect.name == "postgresql"
    if postgres and kbs:
        # Keep scanning the index past rows of other bases until TOP_K matches are found (pgvector >= 0.8).
        await session.execute(sql_text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    scored: list[tuple[float, KbChunk]] = []
    for kb in kbs:
        (qvec,) = await embeddings.embed([query], kb.embedding_model)
        if postgres:
            distance = KbChunk.embedding.cosine_distance(qvec)
            rows = await session.execute(
                select(KbChunk, distance).where(KbChunk.kb_id == kb.id).order_by(distance).limit(TOP_K)
            )
            scored.extend((1.0 - float(d), c) for c, d in rows)
        else:  # SQLite in tests: same scoring, done in Python.
            chunks = await session.scalars(select(KbChunk).where(KbChunk.kb_id == kb.id))
            scored.extend((embeddings.cosine(qvec, c.embedding), c) for c in chunks)
    scored.sort(key=lambda x: -x[0])
    return [Hit(source=c.source, text=c.text, score=round(s, 3)) for s, c in scored[:TOP_K] if s >= MIN_SCORE]


def format_hits(hits: list[Hit]) -> str:
    """What the agent reads back: short and without scores."""
    if not hits:
        return "No relevant information found in the knowledge base."
    return "\n\n".join(f"[{h.source}] {h.text}" for h in hits)


def kb_ids_of(version_kb_ids: Any) -> list[uuid.UUID]:
    return [uuid.UUID(str(x)) for x in (version_kb_ids or [])]
