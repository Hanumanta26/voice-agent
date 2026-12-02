import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin
from app.services.embeddings import EMBEDDING_DIM


class KnowledgeBase(IdMixin, TimestampMixin, Base):
    """A named set of documents an agent can search during a call."""

    __tablename__ = "knowledge_bases"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")
    # Which embedder made this base's vectors. Queries must use the same one, so it is fixed at creation.
    embedding_model: Mapped[str] = mapped_column(String(80))


class KbChunk(IdMixin, TimestampMixin, Base):
    __tablename__ = "kb_chunks"
    __table_args__ = (
        # Approximate nearest-neighbour search by cosine distance (pgvector HNSW).
        Index(
            "ix_kb_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(300))  # file name or title
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # Unit-length vector: pgvector on Postgres, searched in the database. SQLite (tests only) keeps it as JSON.
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM).with_variant(JSON(), "sqlite"))
