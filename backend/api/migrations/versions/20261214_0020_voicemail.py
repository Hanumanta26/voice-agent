"""Answering-machine detection: what an agent version does when a machine answers an outbound call."""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    op.add_column("agent_versions", sa.Column("voicemail", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("agent_versions", "voicemail")
