"""Persist the latest cumulative Midtrans refund/chargeback adjustment.

Revision ID: 0037_midtrans_provider_adjustment_ledger
Revises: 0036_midtrans_verified_reversal_monitoring
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0037_midtrans_provider_adjustment_ledger"
down_revision = "0036_midtrans_verified_reversal_monitoring"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payment_provider_adjustment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payment_record.id"), nullable=False),
        sa.Column("provider_event_key", sa.String(length=64), nullable=False),
        sa.Column("provider_status", sa.String(length=40), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="IDR"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("provider_reference", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("reconciliation_note", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending','reconciled')", name="ck_payment_provider_adjustment_status"),
        sa.CheckConstraint("amount IS NULL OR amount >= 0", name="ck_payment_provider_adjustment_amount"),
        sa.UniqueConstraint("payment_id", name="uq_payment_provider_adjustment_payment"),
    )
    op.create_index(
        "ix_payment_provider_adjustment_payment_id",
        "payment_provider_adjustment", ["payment_id"], unique=True,
    )


def downgrade():
    op.drop_index("ix_payment_provider_adjustment_payment_id", table_name="payment_provider_adjustment")
    op.drop_table("payment_provider_adjustment")
