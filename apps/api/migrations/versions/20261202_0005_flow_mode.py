"""flow mode columns on agent versions

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_versions", sa.Column("flow_graph", sa.JSON(), nullable=True))
    op.add_column(
        "agent_versions",
        sa.Column("call_flow", sa.String(length=16), server_default="ivr_ai", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("agent_versions", "call_flow")
    op.drop_column("agent_versions", "flow_graph")
