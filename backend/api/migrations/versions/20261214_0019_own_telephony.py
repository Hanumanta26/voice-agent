"""Own telephony and billing: SIP trunks (ours and customers'), the price list, prepaid balances and call charges."""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    op.create_table(
        "sip_trunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("endpoint", sa.String(64), nullable=False, unique=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
        sa.Column("max_channels", sa.Integer(), nullable=False),
        sa.Column("host", sa.String(255), nullable=False, server_default=""),
        sa.Column("port", sa.Integer(), nullable=False, server_default="5060"),
        sa.Column("transport", sa.String(8), nullable=False, server_default="udp"),
        sa.Column("auth_mode", sa.String(16), nullable=False, server_default="password"),
        sa.Column("username", sa.String(120), nullable=False, server_default=""),
        sa.Column("password_enc", sa.String(500), nullable=False, server_default=""),
        sa.Column("registration", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("number_format", sa.String(16), nullable=False, server_default="e164"),
        sa.Column("provisioned_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sip_trunks_org_id", "sip_trunks", ["org_id"])

    op.create_table(
        "rate_card",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone_minute_paise", sa.Integer()),
        sa.Column("ai_minute_paise", sa.Integer()),
        sa.Column("number_month_paise", sa.Integer()),
        sa.Column("pulse_s", sa.Integer()),
        sa.Column("carrier_minute_paise", sa.Integer()),
    )

    op.add_column("organizations", sa.Column("balance_paise", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("organizations", sa.Column("default_number_id", sa.Uuid(), nullable=True))

    op.add_column(
        "phone_numbers",
        sa.Column("trunk_id", sa.Uuid(), sa.ForeignKey("sip_trunks.id", ondelete="CASCADE"), nullable=True),
    )
    op.create_index("ix_phone_numbers_trunk_id", "phone_numbers", ["trunk_id"])
    op.add_column("phone_numbers", sa.Column("rent_paid_until", sa.DateTime(timezone=True), nullable=True))

    op.add_column(
        "calls", sa.Column("trunk_id", sa.Uuid(), sa.ForeignKey("sip_trunks.id", ondelete="SET NULL"), nullable=True)
    )
    op.add_column("calls", sa.Column("charge_paise", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("calls", sa.Column("phone_rate_paise", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("calls", sa.Column("ai_rate_paise", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("calls", sa.Column("charged_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "credit_transactions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("balance_after_paise", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.Uuid(), sa.ForeignKey("calls.id", ondelete="SET NULL"), nullable=True, unique=True),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_credit_transactions_org_id", "credit_transactions", ["org_id"])


def downgrade() -> None:
    op.drop_index("ix_credit_transactions_org_id", "credit_transactions")
    op.drop_table("credit_transactions")
    for column in ("charged_at", "ai_rate_paise", "phone_rate_paise", "charge_paise", "trunk_id"):
        op.drop_column("calls", column)
    op.drop_column("phone_numbers", "rent_paid_until")
    op.drop_index("ix_phone_numbers_trunk_id", "phone_numbers")
    op.drop_column("phone_numbers", "trunk_id")
    op.drop_column("organizations", "default_number_id")
    op.drop_column("organizations", "balance_paise")
    op.drop_table("rate_card")
    op.drop_index("ix_sip_trunks_org_id", "sip_trunks")
    op.drop_table("sip_trunks")
