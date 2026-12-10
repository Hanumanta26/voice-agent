"""Verified phone numbers: trial users can have their agent call their own phone."""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.add_column("users", sa.Column("verified_phone", sa.String(32), nullable=False, server_default=""))
    op.add_column("users", sa.Column("phone_verified_at", sa.DateTime(timezone=True)))
    op.create_table(
        "phone_verifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("code", sa.String(12), nullable=False, server_default=""),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("call_id", sa.Uuid()),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_phone_verifications_user_id", "phone_verifications", ["user_id"])
    op.create_index("ix_phone_verifications_call_id", "phone_verifications", ["call_id"])


def downgrade() -> None:
    op.drop_index("ix_phone_verifications_call_id", "phone_verifications")
    op.drop_index("ix_phone_verifications_user_id", "phone_verifications")
    op.drop_table("phone_verifications")
    op.drop_column("users", "phone_verified_at")
    op.drop_column("users", "verified_phone")
