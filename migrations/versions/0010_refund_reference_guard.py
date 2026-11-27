"""Serialize refund references case-insensitively.

Revision ID: 0010_refund_reference_guard
Revises: 0009_rfq_multi_items
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa


revision = "0010_refund_reference_guard"
down_revision = "0009_rfq_multi_items"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    duplicates = bind.execute(sa.text("""
        SELECT lower(trim(transaction_reference)) AS normalized_reference,
               count(*) AS duplicate_count
        FROM payment_refund
        GROUP BY lower(trim(transaction_reference))
        HAVING count(*) > 1
        LIMIT 1
    """)).first()
    if duplicates:
        raise RuntimeError(
            "Cannot add normalized refund-reference uniqueness: existing "
            "payment_refund rows contain case/whitespace-equivalent references. "
            "Reconcile these records before retrying migration 0010."
        )
    op.create_index(
        "uq_payment_refund_transaction_reference_normalized",
        "payment_refund",
        [sa.text("lower(trim(transaction_reference))")],
        unique=True,
    )


def downgrade():
    op.drop_index(
        "uq_payment_refund_transaction_reference_normalized",
        table_name="payment_refund",
    )
