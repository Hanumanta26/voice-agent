"""knowledge base vectors in pgvector

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02 20:00:00.000000

kb_chunks.embedding changes from JSON to vector(1024) with an HNSW cosine index, so search runs in Postgres.
Existing vectors are kept: local ones are already 1024 long; OpenAI text-embedding-3 ones (1536) are shortened to
their first 1024 values and re-normalised, which is how those models produce a 1024-dimension embedding.

Needs the pgvector extension installed on the server. CREATE EXTENSION needs a superuser unless the extension is
already created in this database (see README: "pgvector").
"""

import json
import math
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIM = 1024


def _fit(values: list[float]) -> str:
    vec = [float(x) for x in values[:DIM]]
    vec += [0.0] * (DIM - len(vec))
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return "[" + ",".join(repr(x / norm) for x in vec) + "]"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("kb_chunks", sa.Column("embedding_vec", sa.Text(), nullable=True))
    op.execute(f"ALTER TABLE kb_chunks ALTER COLUMN embedding_vec TYPE vector({DIM}) USING NULL")

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, embedding::text FROM kb_chunks")).all()
    for row_id, raw in rows:
        conn.execute(
            sa.text("UPDATE kb_chunks SET embedding_vec = CAST(:v AS vector) WHERE id = :id"),
            {"v": _fit(json.loads(raw)), "id": row_id},
        )

    op.drop_column("kb_chunks", "embedding")
    op.alter_column("kb_chunks", "embedding_vec", new_column_name="embedding", nullable=False)
    op.execute("CREATE INDEX ix_kb_chunks_embedding_hnsw ON kb_chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.drop_index("ix_kb_chunks_embedding_hnsw", table_name="kb_chunks")
    op.add_column("kb_chunks", sa.Column("embedding_json", sa.JSON(), nullable=True))
    # pgvector's text form "[0.1,0.2,...]" is valid JSON.
    op.execute("UPDATE kb_chunks SET embedding_json = CAST(embedding::text AS json)")
    op.drop_column("kb_chunks", "embedding")
    op.alter_column("kb_chunks", "embedding_json", new_column_name="embedding", nullable=False)
    # The extension is left installed: other databases or tools may use it.
