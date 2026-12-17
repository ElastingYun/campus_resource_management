"""Persist repair integration and acceptance facts."""

import sqlalchemy as sa

from alembic import op

revision = "0010_local_repair_workflow"
down_revision = "0009_local_restriction_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m3_ticket_workflow",
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("m3_tickets.id"), primary_key=True),
        sa.Column("restriction_started_at", sa.DateTime(timezone=True)),
        sa.Column("release_state", sa.String(16)),
        sa.Column("release_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("release_due", sa.DateTime(timezone=True)),
        sa.Column("work_note", sa.Text()),
        sa.Column("review_note", sa.Text()),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("rating", sa.Integer()),
        sa.Column("rating_comment", sa.Text()),
    )


def downgrade() -> None:
    raise RuntimeError("A rollback must preserve repair acceptance and integration records")
