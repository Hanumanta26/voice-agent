"""Speech-to-speech agents: an engine per agent version, and the realtime model's settings."""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.add_column("agent_versions", sa.Column("engine", sa.String(16), nullable=False, server_default="pipeline"))
    op.add_column("agent_versions", sa.Column("realtime", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("agent_versions", "realtime")
    op.drop_column("agent_versions", "engine")
