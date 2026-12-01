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

INDEX_NAME = "uq_payment_refund_transaction_reference_normalized"


def _index_exists(bind, table_name):
    inspector = sa.inspect(bind)
    if INDEX_NAME in {item["name"] for item in inspector.get_indexes(table_name)}:
        return True
    dialect = bind.dialect.name
    if dialect == "sqlite":
        return bind.execute(sa.text(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name=:name"
        ), {"name": INDEX_NAME}).first() is not None
    if dialect == "postgresql":
        return bind.execute(sa.text(
            "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname=:name"
        ), {"name": INDEX_NAME}).first() is not None
    return False



def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("payment_refund"):
        raise RuntimeError(
            "payment_refund table is missing; run the baseline migration before revision 0010."
        )

    # The metadata baseline creates current-model indexes on a fresh database.
    # On a legacy database the table may exist without this newer expression index.
    # Inspect first so both paths are safe and repeatable.
    if _index_exists(bind, "payment_refund"):
        return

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
        INDEX_NAME,
        "payment_refund",
        [sa.text("lower(trim(transaction_reference))")],
        unique=True,
    )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("payment_refund"):
        existing_indexes = {
            item["name"] for item in inspector.get_indexes("payment_refund")
        }
        if INDEX_NAME in existing_indexes:
            op.drop_index(INDEX_NAME, table_name="payment_refund")
