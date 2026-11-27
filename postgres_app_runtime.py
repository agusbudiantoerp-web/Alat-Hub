"""Initialize a fresh or SQLite-imported PostgreSQL AlatHub database."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from postgres_migrations import Migration, apply_migrations


APPLICATION_MIGRATIONS = (
    (1, "initial marketplace schema"),
    (2, "listing and RFQ additive fields"),
    (3, "multiple order attempts per RFQ"),
    (4, "private supplier company verification documents"),
    (5, "manual supplier plan assignment and listing entitlements"),
    (6, "listing reports and admin moderation"),
    (7, "structured commercial terms for quotations"),
    (8, "accepted order commercial snapshot and disputes"),
    (9, "invoice records and append-only billing status events"),
    (10, "manual invoice payment ledger and reconciliation records"),
    (11, "append-only full payment reversals"),
    (12, "platform commission policy and accepted-order snapshots"),
    (13, "commission accrual review ledger"),
    (14, "commission accrual invoice issuance links"),
    (15, "append-only quotation revision history"),
    (16, "company accounts, memberships, invitations and audit foundation"),
    (17, "RFQ- and order-scoped buyer-supplier conversations and contact moderation"),
    (18, "transaction-scoped site visit scheduling and append-only visit events"),
    (19, "one quotation claim per supplier organization per RFQ"),
    (20, "order delivery tracking, append-only events and goods receipts"),
    (21, "warranty claims and append-only claim event history"),
    (22, "supplier commercial invoices and buyer acknowledgement events"),
    (23, "cross-workflow contact moderation metadata audit"),
    (24, "private immutable transaction evidence attachments"),
    (25, "contact moderation appeals and append-only review decisions"),
)


def initialize_postgres_database(
    connection: Any,
    *,
    schema_sql_path: str | Path | None = None,
) -> list[int]:
    """Apply the reviewed initial schema and baseline the app's legacy ledger.

    SQLite-imported databases record the initial PostgreSQL schema checksum
    during import. Fresh PostgreSQL databases apply the same migration here.
    The application-specific schema_migrations table is then seeded with the
    historical 1-14 migration labels for compatibility with db-status output.
    """
    path = Path(schema_sql_path) if schema_sql_path else (
        Path(__file__).resolve().parent
        / "migrations"
        / "postgres"
        / "0001_initial_schema.sql"
    )
    migration = Migration(1, "AlatHub initial schema", path.read_text(encoding="utf-8"))
    active_disputes_migration = Migration(
        2,
        "one active dispute per order",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_order_disputes_one_active_per_order "
        "ON order_disputes(order_id) WHERE status IN ('open','investigating');",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT to_regclass('alathub_schema_migrations') AS ledger_relation"
        )
        ledger_row = cursor.fetchone()
        ledger_value = ledger_row["ledger_relation"] if isinstance(ledger_row, dict) else ledger_row[0]
        ledger_exists = ledger_value is not None
        cursor.execute(
            "SELECT count(*) AS table_count FROM information_schema.tables "
            "WHERE table_schema=current_schema() AND table_type='BASE TABLE'"
        )
        count_row = cursor.fetchone()
        existing_tables = count_row["table_count"] if isinstance(count_row, dict) else count_row[0]
        if not ledger_exists and existing_tables:
            raise RuntimeError(
                "Refusing to initialize a non-empty PostgreSQL schema without "
                "the AlatHub migration ledger. Use a dedicated empty schema or "
                "complete the verified SQLite importer first."
            )
        if ledger_exists:
            cursor.execute(
                "SELECT checksum FROM alathub_schema_migrations WHERE version=1"
            )
            baseline = cursor.fetchone()
            if existing_tables and baseline is None:
                raise RuntimeError(
                    "PostgreSQL schema has tables but no initial AlatHub baseline record."
                )
    quote_history_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0003_quote_revision_history.sql"
    quote_history_migration=Migration(
        3,
        "append-only quotation revision history",
        quote_history_path.read_text(encoding="utf-8"),
    )
    company_accounts_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0004_company_accounts.sql"
    company_accounts_migration=Migration(
        4,
        "company accounts, memberships, invitations and audit foundation",
        company_accounts_path.read_text(encoding="utf-8"),
    )
    conversations_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0005_conversations.sql"
    conversations_migration=Migration(
        5,
        "RFQ- and order-scoped buyer-supplier conversations and contact moderation",
        conversations_path.read_text(encoding="utf-8"),
    )
    site_visits_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0006_site_visits.sql"
    site_visits_migration=Migration(
        6,
        "transaction-scoped site visit scheduling and append-only visit events",
        site_visits_path.read_text(encoding="utf-8"),
    )
    company_quote_claims_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0007_company_rfq_quote_claims.sql"
    company_quote_claims_migration=Migration(
        7,
        "one quotation claim per supplier organization per RFQ",
        company_quote_claims_path.read_text(encoding="utf-8"),
    )
    order_deliveries_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0008_order_deliveries_goods_receipts.sql"
    order_deliveries_migration=Migration(
        8,
        "order delivery tracking, append-only events and goods receipts",
        order_deliveries_path.read_text(encoding="utf-8"),
    )
    warranty_claims_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0009_warranty_claims.sql"
    warranty_claims_migration=Migration(
        9,
        "warranty claims and append-only claim event history",
        warranty_claims_path.read_text(encoding="utf-8"),
    )
    commercial_invoices_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0010_order_commercial_invoices.sql"
    commercial_invoices_migration=Migration(
        10,
        "supplier commercial invoices and buyer acknowledgement events",
        commercial_invoices_path.read_text(encoding="utf-8"),
    )
    contact_moderation_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0011_contact_moderation_audit.sql"
    contact_moderation_migration=Migration(
        11,
        "cross-workflow contact moderation metadata audit",
        contact_moderation_path.read_text(encoding="utf-8"),
    )
    transaction_attachments_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0012_transaction_attachments.sql"
    transaction_attachments_migration=Migration(
        12,
        "private immutable transaction evidence attachments",
        transaction_attachments_path.read_text(encoding="utf-8"),
    )
    contact_appeals_path=Path(__file__).resolve().parent / "migrations" / "postgres" / "0013_contact_moderation_appeals.sql"
    contact_appeals_migration=Migration(
        13,
        "contact moderation appeals and append-only review decisions",
        contact_appeals_path.read_text(encoding="utf-8"),
    )
    applied = apply_migrations(
        connection,
        [migration, active_disputes_migration, quote_history_migration, company_accounts_migration, conversations_migration, site_visits_migration, company_quote_claims_migration, order_deliveries_migration, warranty_claims_migration, commercial_invoices_migration, contact_moderation_migration, transaction_attachments_migration, contact_appeals_migration],
    )

    timestamp = datetime.now(timezone.utc).isoformat()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO schema_migrations(version,name,applied_at) "
                "VALUES(%s,%s,%s) ON CONFLICT(version) DO NOTHING",
                [
                    (version, name, timestamp)
                    for version, name in APPLICATION_MIGRATIONS
                ],
            )
    return applied
