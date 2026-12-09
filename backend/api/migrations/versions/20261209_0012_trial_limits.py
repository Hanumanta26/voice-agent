"""Workspace plans, trial reservations and shared admission switches."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.add_column("organizations", sa.Column("plan", sa.String(32), nullable=False, server_default="CUSTOMER"))
    op.add_column("organizations", sa.Column("trial_ends_at", sa.DateTime(timezone=True)))
    for column in ("trial_seconds_limit", "trial_seconds_used"):
        op.add_column("organizations", sa.Column(column, sa.Integer(), nullable=False, server_default="0"))
    op.add_column("calls", sa.Column("max_duration_s", sa.Integer()))
    for column in ("reserved_s", "billed_s"):
        op.add_column("calls", sa.Column(column, sa.Integer(), nullable=False, server_default="0"))
    op.add_column("calls", sa.Column("settled_at", sa.DateTime(timezone=True)))
    table = op.create_table(
        "trial_controls",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("signup_enabled", sa.Boolean()),
        sa.Column("demo_enabled", sa.Boolean()),
        sa.Column("calls_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.bulk_insert(table, [{"id": 1}])


def downgrade() -> None:
    op.drop_table("trial_controls")
    for column in ("max_duration_s", "reserved_s", "billed_s", "settled_at"):
        op.drop_column("calls", column)
    for column in ("plan", "trial_ends_at", "trial_seconds_limit", "trial_seconds_used"):
        op.drop_column("organizations", column)
