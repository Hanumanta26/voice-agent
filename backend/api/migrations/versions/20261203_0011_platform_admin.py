"""platform admin console: account controls, sign-in log, call quality, org soft delete

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-03 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("failed_logins", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))

    op.add_column("organizations", sa.Column("notes", sa.Text(), server_default="", nullable=False))
    op.add_column("organizations", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("audit_logs", sa.Column("ip", sa.String(length=64), nullable=True))
    op.add_column("audit_logs", sa.Column("reason", sa.String(length=500), server_default="", nullable=False))
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "auth_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("failure", sa.String(length=40), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_auth_events_user_id_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_auth_events"),
    )
    op.create_index("ix_auth_events_user_id", "auth_events", ["user_id"])
    op.create_index("ix_auth_events_email", "auth_events", ["email"])
    op.create_index("ix_auth_events_created_at", "auth_events", ["created_at"])

    op.create_table(
        "call_metrics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("turns", sa.Integer(), nullable=False),
        sa.Column("avg_reply_ms", sa.Float(), nullable=True),
        sa.Column("p95_reply_ms", sa.Float(), nullable=True),
        sa.Column("avg_eou_ms", sa.Float(), nullable=True),
        sa.Column("avg_llm_ttft_ms", sa.Float(), nullable=True),
        sa.Column("avg_tts_ttfb_ms", sa.Float(), nullable=True),
        sa.Column("reply_samples", sa.JSON(), nullable=False),
        sa.Column("interruptions", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], name="fk_call_metrics_call_id_calls", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name="fk_call_metrics_org_id_organizations", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_call_metrics"),
        sa.UniqueConstraint("call_id", name="uq_call_metrics_call_id"),
    )
    op.create_index("ix_call_metrics_org_id", "call_metrics", ["org_id"])
    op.create_index("ix_call_metrics_agent_id", "call_metrics", ["agent_id"])
    op.create_index("ix_call_metrics_created_at", "call_metrics", ["created_at"])
    # The console's cross-org queries filter calls by time.
    op.create_index("ix_calls_created_at", "calls", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_calls_created_at", table_name="calls")
    op.drop_table("call_metrics")
    op.drop_table("auth_events")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_column("audit_logs", "reason")
    op.drop_column("audit_logs", "ip")
    op.drop_column("organizations", "deleted_at")
    op.drop_column("organizations", "notes")
    for column in ("locked_until", "failed_logins", "last_login_at", "must_change_password", "token_version"):
        op.drop_column("users", column)
