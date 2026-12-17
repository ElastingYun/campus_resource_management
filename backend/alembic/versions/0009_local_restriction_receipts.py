"""Remember confirmed cross-module writes and early release intents."""

import sqlalchemy as sa

from alembic import op

revision = "0009_local_restriction_receipts"
down_revision = "0008_merge_c_m3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m1_restriction_receipts",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("result", sa.String(16), nullable=False),
    )
    op.create_index(
        "ix_m1_restriction_receipts_source", "m1_restriction_receipts", ["source", "source_id"]
    )


def downgrade() -> None:
    raise RuntimeError("A rollback must preserve cross-module receipts and release intents")
