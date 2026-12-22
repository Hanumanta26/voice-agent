"""Follow-up from the call's outcome: a callback time on call results, a next action on campaign contacts."""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    op.add_column("call_results", sa.Column("callback_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("contacts", sa.Column("next_action", sa.String(30), nullable=False, server_default=""))
    op.add_column("contacts", sa.Column("callbacks", sa.Integer(), nullable=False, server_default="0"))
    # Contacts reached before this change keep their outcome as it was: nothing left to decide.
    op.execute("UPDATE contacts SET next_action = 'review' WHERE status = 'DONE'")


def downgrade() -> None:
    op.drop_column("contacts", "callbacks")
    op.drop_column("contacts", "next_action")
    op.drop_column("call_results", "callback_at")
