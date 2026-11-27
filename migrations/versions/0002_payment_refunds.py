"""Add audited manual payment refund records.

Revision ID: 0002_payment_refunds
Revises: 0001_metadata_baseline
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_payment_refunds"
down_revision = "0001_metadata_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payment_refund",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payment_record.id"), nullable=False),
        sa.Column("recorded_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("transaction_reference", sa.String(length=120), nullable=False),
        sa.Column("admin_note", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("transaction_reference", name="uq_payment_refund_transaction_reference"),
    )
    op.create_index("ix_payment_refund_payment_id", "payment_refund", ["payment_id"])
    op.create_index("ix_payment_refund_transaction_reference", "payment_refund", ["transaction_reference"])


def downgrade():
    op.drop_index("ix_payment_refund_transaction_reference", table_name="payment_refund")
    op.drop_index("ix_payment_refund_payment_id", table_name="payment_refund")
    op.drop_table("payment_refund")
