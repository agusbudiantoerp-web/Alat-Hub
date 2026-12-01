"""Prevent reuse of normalized bank references for paid commission receipts.

Revision ID: 0025_commission_receipt_reference_guard
Revises: 0024_rental_evidence
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa


revision = "0025_commission_receipt_reference_guard"
down_revision = "0024_rental_evidence"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_commission_paid_reference_normalized"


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
    if not inspector.has_table("commission_ledger"):
        raise RuntimeError(
            "commission_ledger table is missing; run the baseline migration before revision 0025."
        )

    if _index_exists(bind, "commission_ledger"):
        return

    duplicates = bind.execute(sa.text("""
        SELECT lower(trim(payment_reference)) AS normalized_reference,
               count(*) AS duplicate_count
        FROM commission_ledger
        WHERE status = 'paid'
          AND payment_reference IS NOT NULL
          AND trim(payment_reference) <> ''
        GROUP BY lower(trim(payment_reference))
        HAVING count(*) > 1
        LIMIT 1
    """)).first()
    if duplicates:
        raise RuntimeError(
            "Cannot add paid commission-reference uniqueness: existing "
            "commission_ledger rows contain case/whitespace-equivalent references. "
            "Reconcile those records before retrying migration 0025."
        )

    op.create_index(
        INDEX_NAME,
        "commission_ledger",
        [sa.text("lower(trim(payment_reference))")],
        unique=True,
        sqlite_where=sa.text(
            "status = 'paid' AND payment_reference IS NOT NULL AND trim(payment_reference) <> ''"
        ),
        postgresql_where=sa.text(
            "status = 'paid' AND payment_reference IS NOT NULL AND trim(payment_reference) <> ''"
        ),
    )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("commission_ledger"):
        existing_indexes = {
            item["name"] for item in inspector.get_indexes("commission_ledger")
        }
        if INDEX_NAME in existing_indexes:
            op.drop_index(INDEX_NAME, table_name="commission_ledger")
