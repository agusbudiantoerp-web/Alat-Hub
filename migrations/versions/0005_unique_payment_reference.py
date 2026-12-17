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
ACTIVE_ORDER_INDEX = "uq_payment_record_active_order"


def _index_names(bind, table_name):
    """Return index names, including SQLite expression indexes.

    SQLAlchemy's SQLite inspector may omit expression-based indexes. Query the
    catalog directly so rerunning a partially applied migration is idempotent.
    """
    names = {
        item["name"]
        for item in sa.inspect(bind).get_indexes(table_name)
        if item.get("name")
    }
    dialect = bind.dialect.name
    if dialect == "sqlite":
        rows = bind.execute(
            sa.text(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'index' AND tbl_name = :table_name"
            ),
            {"table_name": table_name},
        ).fetchall()
        names.update(row[0] for row in rows)
    elif dialect == "postgresql":
        rows = bind.execute(
            sa.text(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = current_schema() AND tablename = :table_name"
            ),
            {"table_name": table_name},
        ).fetchall()
        names.update(row[0] for row in rows)
    return names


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

    existing = _index_names(bind, "payment_record")
    if INDEX_NAME not in existing:
        op.create_index(
            INDEX_NAME,
            "payment_record",
            [sa.text("lower(trim(transaction_reference))")],
            unique=True,
        )

    active_duplicates = bind.execute(sa.text("""
        SELECT order_id, count(*) AS row_count
        FROM payment_record
        WHERE status IN ('submitted', 'verified')
        GROUP BY order_id
        HAVING count(*) > 1
        LIMIT 10
    """)).fetchall()
    if active_duplicates:
        examples = ", ".join(str(row[0]) for row in active_duplicates)
        raise RuntimeError(
            "Cannot enforce one active payment per order: duplicate active payments exist "
            "for order IDs " + examples + ". Reconcile records manually before retrying."
        )
    if ACTIVE_ORDER_INDEX not in existing:
        op.create_index(
            ACTIVE_ORDER_INDEX,
            "payment_record",
            ["order_id"],
            unique=True,
            sqlite_where=sa.text("status IN ('submitted', 'verified')"),
            postgresql_where=sa.text("status IN ('submitted', 'verified')"),
        )


def downgrade():
    # These indexes are payment-ledger integrity guards, not disposable
    # migration artifacts. Existing installations may already rely on them,
    # and dropping them would permit duplicate transaction references or
    # multiple active payments for one order after rollback.
    # Keep both guards; removal requires a separately reviewed data migration.
    pass
