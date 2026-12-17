"""Index eligible repair releases in the same order as the retry worker."""

import sqlalchemy as sa

from alembic import op

revision = "0012_pending_repair_release"
down_revision = "0011_local_mail_and_checkin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_m3_pending_release_due",
        "m3_ticket_workflow",
        ["release_due", "ticket_id"],
        postgresql_where=sa.text("release_state = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_index("ix_m3_pending_release_due", table_name="m3_ticket_workflow")
