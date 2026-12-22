"""Move agents that still use the old default LLM to the new one.

openai/gpt-oss-20b answered its own questions on calls ("How many years do you have? Perfect, ..."). It was the
default, never a choice made in the console for its own sake, so saved versions move with it.
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"

OLD, NEW = "openai/gpt-oss-20b", "openai/gpt-oss-120b"
versions = sa.table("agent_versions", sa.column("id", sa.Uuid()), sa.column("llm", sa.JSON()))


def upgrade() -> None:
    conn = op.get_bind()
    for row in conn.execute(sa.select(versions.c.id, versions.c.llm)).all():
        if (row.llm or {}).get("model") == OLD:
            conn.execute(versions.update().where(versions.c.id == row.id).values(llm={**row.llm, "model": NEW}))


def downgrade() -> None:
    """Nothing to undo: both models are still accepted."""
