"""Workspace onboarding after self-serve sign-up: what the owner tells us about their business."""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    # Existing workspaces were set up by us, so none of them needs the form.
    op.add_column("organizations", sa.Column("needs_onboarding", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("organizations", sa.Column("onboarded_at", sa.DateTime(timezone=True)))
    op.add_column("organizations", sa.Column("use_case", sa.String(40), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("business_description", sa.String(300), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("company_size", sa.String(20), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("website", sa.String(200), nullable=False, server_default=""))
    op.add_column("users", sa.Column("job_title", sa.String(100), nullable=False, server_default=""))
    op.add_column("users", sa.Column("phone", sa.String(32), nullable=False, server_default=""))
    op.add_column("users", sa.Column("terms_accepted_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for column in ("terms_accepted_at", "phone", "job_title"):
        op.drop_column("users", column)
    for column in ("website", "company_size", "business_description", "use_case", "onboarded_at", "needs_onboarding"):
        op.drop_column("organizations", column)
