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


TABLE = "payment_provider_adjustment"
INDEX = "ix_payment_provider_adjustment_payment_id"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # Some installations created this table before Alembic recorded revision
    # 0037. Preserve it and its rows; only create objects that are absent.
    if not inspector.has_table(TABLE):
        op.create_table(
            TABLE,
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
            sa.CheckConstraint("amount IS NULL OR amount > 0", name="ck_payment_provider_adjustment_amount"),
        )
        inspector = sa.inspect(bind)

    indexes = {item["name"]: item for item in inspector.get_indexes(TABLE)}
    if INDEX not in indexes:
        op.create_index(INDEX, TABLE, ["payment_id"], unique=True)
    else:
        existing = indexes[INDEX]
        if existing.get("column_names") != ["payment_id"] or not existing.get("unique"):
            raise RuntimeError(
                f"Existing {INDEX} on {TABLE} does not match the expected unique payment_id index"
            )


def downgrade():
    # This ledger may pre-date Alembic revision 0037 on existing installations.
    # We cannot safely infer whether this revision created the table or adopted
    # a table that already contains financial reconciliation history. Retain
    # the table and its unique index on downgrade rather than risk data loss.
    # A future explicit archival migration can remove it after a reviewed backup.
    pass
