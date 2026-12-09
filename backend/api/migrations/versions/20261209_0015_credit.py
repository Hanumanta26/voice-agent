"""Admin-set free credit for new sign-ups and the Google profile photo."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.add_column("trial_controls", sa.Column("signup_seconds", sa.Integer()))
    op.add_column("trial_controls", sa.Column("signup_days", sa.Integer()))
    op.add_column("users", sa.Column("avatar_url", sa.String(500), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("users", "avatar_url")
    op.drop_column("trial_controls", "signup_days")
    op.drop_column("trial_controls", "signup_seconds")
