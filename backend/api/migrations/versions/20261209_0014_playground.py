"""Store per-call voice and language."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.add_column("calls", sa.Column("config_overrides", sa.JSON()))


def downgrade() -> None:
    op.drop_column("calls", "config_overrides")
