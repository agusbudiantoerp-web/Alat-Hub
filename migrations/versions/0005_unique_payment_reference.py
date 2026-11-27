"""Enforce globally unique normalized payment transaction references.

Revision ID: 0005_unique_payment_reference
Revises: 0004_warranty_claims
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_unique_payment_reference"
down_revision = "0004_warranty_claims"
branch_labels = None
depends_on = None


INDEX_NAME = "uq_payment_record_transaction_reference_normalized"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("payment_record"):
        raise RuntimeError("payment_record table is missing; run baseline migration before this revision.")

    duplicates = bind.execute(sa.text("""
        SELECT lower(trim(transaction_reference)) AS normalized_reference, count(*) AS row_count
        FROM payment_record
        GROUP BY lower(trim(transaction_reference))
        HAVING count(*) > 1
        LIMIT 10
    """)).fetchall()
    if duplicates:
        examples = ", ".join(repr(row[0]) for row in duplicates)
        raise RuntimeError(
            "Cannot enforce unique payment references: duplicate normalized references exist. "
            "Review payment_record rows manually before retrying migration. Examples: " + examples
        )

    existing = {item["name"] for item in inspector.get_indexes("payment_record")}
    if INDEX_NAME not in existing:
        op.create_index(
            INDEX_NAME,
            "payment_record",
            [sa.text("lower(trim(transaction_reference))")],
            unique=True,
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("payment_record"):
        existing = {item["name"] for item in inspector.get_indexes("payment_record")}
        if INDEX_NAME in existing:
            op.drop_index(INDEX_NAME, table_name="payment_record")
