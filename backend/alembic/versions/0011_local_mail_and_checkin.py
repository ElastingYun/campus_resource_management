"""Store notification delivery and check-in attempts."""

import sqlalchemy as sa

from alembic import op

revision = "0011_local_mail_and_checkin"
down_revision = "0010_local_repair_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m3_ticket_escalations",
        sa.Column("stage_id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("m3_tickets.id"), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_m3_ticket_escalations_ticket", "m3_ticket_escalations", ["ticket_id", "occurred_at"]
    )
    op.create_table(
        "m1_violation_corrections",
        sa.Column(
            "violation_id", sa.BigInteger(), sa.ForeignKey("m1_violations.id"), primary_key=True
        ),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "campus_mail_queue",
        sa.Column("event", sa.String(128), primary_key=True),
        sa.Column("recipient", sa.String(254), primary_key=True),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_campus_mail_due", "campus_mail_queue", ["sent_at", "due_at"])
    op.create_table(
        "m1_checkin_attempts",
        sa.Column(
            "reservation_id", sa.BigInteger(), sa.ForeignKey("m1_reservations.id"), primary_key=True
        ),
        sa.Column("minute", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    raise RuntimeError("Rollback requires a separately approved recovery plan to preserve mail")
