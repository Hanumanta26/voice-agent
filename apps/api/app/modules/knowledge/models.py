import uuid

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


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

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(300))  # file name or title
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # Unit-length vector. Stored as JSON and compared in Python: fine for the few thousand chunks an agent searches.
    embedding: Mapped[list[float]] = mapped_column(JSON)
