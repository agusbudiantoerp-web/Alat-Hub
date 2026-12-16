"""Read-only PostgreSQL schema acceptance check after Alembic migrations.

This script intentionally does not create, alter, or delete application data.
Run only against the dedicated CI database (or a reviewed staging database).
"""
import os
import sys

from sqlalchemy import create_engine, inspect, text


url = os.environ.get("DATABASE_URL", "").strip()
if not url.startswith(("postgresql://", "postgresql+psycopg://")):
    raise SystemExit("DATABASE_URL must point to the dedicated PostgreSQL test database.")

engine = create_engine(url, pool_pre_ping=True)
required_tables = {
    "company",
    "user",
    "rfq",
    "listing",
    "payment_record",
    "payment_provider_adjustment",
    "payment_refund",
    "payment_gateway_event",
    "email_outbox",
    "order_inventory_reservation",
    "inventory_adjustment",
    "dispute_message",
    "delivery_evidence", "rental_evidence",
    "company_invitation",
    "rental_booking",
    "rfq_site_visit",
    "commission_ledger",
    "password_reset_token",
    "alembic_version",
}
required_user_columns = {"company_role", "company_member_active", "auth_version"}
required_provider_adjustment_columns = {"payment_id", "provider_event_key", "provider_status", "amount", "currency", "status", "provider_reference", "reconciliation_note", "reviewed_by_user_id", "reviewed_at", "updated_at"}
required_listing_columns = {"business_type", "unit_year"}
required_payment_columns = {"provider_order_id", "provider_redirect_url", "provider_mode", "paid_at", "provider_checked_at", "proof_document_id"}
required_inventory_reservation_columns = {"order_id", "quote_item_id", "listing_id", "quantity", "status", "created_at", "released_at", "expires_at"}
required_quote_item_columns = {"listing_id"}
required_email_outbox_columns = {"idempotency_key", "recipient_email", "subject", "body", "status", "attempt_count", "next_attempt_at", "sent_at", "last_error", "created_at"}
required_gateway_event_columns = {"event_key", "payment_id", "provider_order_id", "provider_status", "processing_result", "received_at", "processed_at"}
required_rental_columns = {"daily_rate", "pricing_period", "cancellation_reason", "mobilization_fee", "demobilization_fee", "operator_included", "fuel_included", "contract_terms", "handover_at", "handover_notes", "returned_at", "return_notes"}
required_dispute_message_columns = {"dispute_id", "author_user_id", "author_company_id", "body", "created_at"}
required_indexes = {
    "payment_refund": {"uq_payment_refund_transaction_reference_normalized"},
    "payment_provider_adjustment": {"ix_payment_provider_adjustment_payment_id"},
    "payment_record": {"ix_payment_record_provider_order_id", "uq_payment_record_active_order", "uq_payment_record_transaction_reference_normalized", "ix_payment_record_midtrans_reconcile_queue"},
    "email_outbox": {"ix_email_outbox_idempotency_key", "ix_email_outbox_due"},
    "quote_item": {"ix_quote_item_listing_id"},
    "order_inventory_reservation": {"ix_order_inventory_reservation_order_id", "ix_order_inventory_reservation_quote_item_id", "ix_order_inventory_reservation_listing_id", "ix_order_inventory_reservation_expires_at"},
    "inventory_adjustment": {"ix_inventory_adjustment_listing_id", "ix_inventory_adjustment_company_id"},
    "dispute_message": {"ix_dispute_message_dispute_id", "ix_dispute_message_author_company_id"},
    "delivery_evidence": {"ix_delivery_evidence_delivery_id", "ix_delivery_evidence_order_id"},
    "rental_evidence": {"ix_rental_evidence_rental_booking_id"},
    "payment_gateway_event": {"ix_payment_gateway_event_event_key", "ix_payment_gateway_event_payment_id", "ix_payment_gateway_event_provider_order_id"},
    "company_invitation": {
        "uq_company_invitation_token_hash",
        "uq_company_invitation_pending_email",
    },
    "rental_booking": {"ix_rental_booking_listing_dates_status"},
    "rfq_site_visit": {"ix_rfq_site_visit_rfq_id", "ix_rfq_site_visit_buyer_company_id", "ix_rfq_site_visit_supplier_company_id"},
    "commission_ledger": {"uq_commission_paid_reference_normalized"},
    "password_reset_token": {"ix_password_reset_token_user_id", "ix_password_reset_token_token_hash", "ix_password_reset_token_expires_at", "ix_password_reset_user_active"},
}

with engine.connect() as connection:
    inspector = inspect(connection)
    database_identity = connection.execute(text("SELECT current_database(), current_schema()")).one()
    tables = set(inspector.get_table_names())
    missing_tables = sorted(required_tables - tables)
    if missing_tables:
        raise SystemExit(
            "Missing required PostgreSQL tables after migration: "
            f"{missing_tables}; connected database/schema={database_identity}; "
            f"visible tables={sorted(tables)}"
        )


    provider_adjustment_columns = {column["name"] for column in inspector.get_columns("payment_provider_adjustment")}
    missing_adjustment_columns = sorted(required_provider_adjustment_columns - provider_adjustment_columns)
    if missing_adjustment_columns:
        raise SystemExit(f"Missing Midtrans provider-adjustment columns: {missing_adjustment_columns}")
    provider_adjustment_checks = {item["name"] for item in inspector.get_check_constraints("payment_provider_adjustment")}
    if not {"ck_payment_provider_adjustment_status", "ck_payment_provider_adjustment_amount"}.issubset(provider_adjustment_checks):
        raise SystemExit("Missing Midtrans provider-adjustment status/amount constraints.")
    provider_adjustment_fks = inspector.get_foreign_keys("payment_provider_adjustment")
    if not any(item.get("referred_table") == "payment_record" and item.get("constrained_columns") == ["payment_id"] for item in provider_adjustment_fks):
        raise SystemExit("Missing provider-adjustment to payment foreign key.")
    if not any(item.get("referred_table") == "user" and item.get("constrained_columns") == ["reviewed_by_user_id"] for item in provider_adjustment_fks):
        raise SystemExit("Missing provider-adjustment reviewer foreign key.")
    provider_adjustment_index = connection.execute(text("""
        SELECT i.indisunique, pg_get_indexdef(i.indexrelid)
        FROM pg_index AS i
        JOIN pg_class AS index_class ON index_class.oid = i.indexrelid
        JOIN pg_class AS table_class ON table_class.oid = i.indrelid
        JOIN pg_namespace AS namespace ON namespace.oid = table_class.relnamespace
        WHERE namespace.nspname = current_schema()
          AND table_class.relname = 'payment_provider_adjustment'
          AND index_class.relname = 'ix_payment_provider_adjustment_payment_id'
    """)).one_or_none()
    if provider_adjustment_index is None or not provider_adjustment_index[0] or "(payment_id)" not in provider_adjustment_index[1].lower():
        raise SystemExit("Provider adjustment payment_id index must be unique and target payment_id.")

    listing_columns = {column["name"] for column in inspector.get_columns("listing")}
    missing_listing_columns = sorted(required_listing_columns - listing_columns)
    if missing_listing_columns:
        raise SystemExit(f"Missing listing business classification columns: {missing_listing_columns}")

    user_columns = {column["name"] for column in inspector.get_columns("user")}
    missing_columns = sorted(required_user_columns - user_columns)
    if missing_columns:
        raise SystemExit(f"Missing migrated user columns: {missing_columns}")

    payment_record_columns = {column["name"] for column in inspector.get_columns("payment_record")}
    missing_payment_columns = sorted(required_payment_columns - payment_record_columns)
    if missing_payment_columns:
        raise SystemExit(f"Missing migrated payment columns: {missing_payment_columns}")
    payment_foreign_keys = inspector.get_foreign_keys("payment_record")
    if not any(
        item.get("referred_table") == "order_document"
        and item.get("constrained_columns") == ["proof_document_id"]
        for item in payment_foreign_keys
    ):
        raise SystemExit("Missing payment-to-transfer-proof foreign key.")

    payment_record_checks = {item["name"] for item in inspector.get_check_constraints("payment_record")}
    if "ck_payment_record_amount_positive" not in payment_record_checks:
        raise SystemExit("Missing positive payment amount constraint.")

    # Verify the guard semantics, not just its name: historical verified
    # receipts must coexist with a newer submitted retry after late settlement.
    active_attempt_index = connection.execute(
        text("""
            SELECT i.indisunique, pg_get_expr(i.indpred, i.indrelid) AS predicate
            FROM pg_index AS i
            JOIN pg_class AS index_class ON index_class.oid = i.indexrelid
            JOIN pg_class AS table_class ON table_class.oid = i.indrelid
            JOIN pg_namespace AS namespace ON namespace.oid = table_class.relnamespace
            WHERE namespace.nspname = current_schema()
              AND table_class.relname = 'payment_record'
              AND index_class.relname = 'uq_payment_record_active_order'
        """)
    ).one_or_none()
    if active_attempt_index is None:
        raise SystemExit("Missing submitted-payment partial unique index.")
    is_unique, predicate = active_attempt_index
    normalized_predicate = (predicate or "").lower().replace("::text", "")
    normalized_predicate = "".join(normalized_predicate.replace("(", "").replace(")", "").split())
    if not is_unique or normalized_predicate != "status='submitted'":
        raise SystemExit(
            "Payment attempt guard must be UNIQUE on payment_record(order_id) "
            "WHERE status = 'submitted'; "
            f"actual unique={is_unique!r}, predicate={predicate!r}"
        )

    payment_refund_checks = {item["name"] for item in inspector.get_check_constraints("payment_refund")}
    if "ck_payment_refund_amount_positive" not in payment_refund_checks:
        raise SystemExit("Missing positive refund amount constraint.")

    payment_columns = {column["name"] for column in inspector.get_columns("payment_record")}
    missing_payment_columns = sorted(required_payment_columns - payment_columns)
    if missing_payment_columns:
        raise SystemExit(f"Missing Midtrans payment columns: {missing_payment_columns}")

    quote_item_columns = {column["name"] for column in inspector.get_columns("quote_item")}
    missing_quote_item_columns = sorted(required_quote_item_columns - quote_item_columns)
    if missing_quote_item_columns:
        raise SystemExit(f"Missing quote inventory link columns: {missing_quote_item_columns}")

    reservation_columns = {column["name"] for column in inspector.get_columns("order_inventory_reservation")}
    missing_reservation_columns = sorted(required_inventory_reservation_columns - reservation_columns)
    if missing_reservation_columns:
        raise SystemExit(f"Missing inventory reservation columns: {missing_reservation_columns}")

    email_columns = {column["name"] for column in inspector.get_columns("email_outbox")}
    missing_email_columns = sorted(required_email_outbox_columns - email_columns)
    if missing_email_columns:
        raise SystemExit(f"Missing transactional email outbox columns: {missing_email_columns}")

    gateway_event_columns = {column["name"] for column in inspector.get_columns("payment_gateway_event")}
    missing_gateway_event_columns = sorted(required_gateway_event_columns - gateway_event_columns)
    if missing_gateway_event_columns:
        raise SystemExit(f"Missing payment gateway event columns: {missing_gateway_event_columns}")

    rental_columns = {column["name"] for column in inspector.get_columns("rental_booking")}
    missing_rental_columns = sorted(required_rental_columns - rental_columns)
    if missing_rental_columns:
        raise SystemExit(f"Missing rental contract/handover columns: {missing_rental_columns}")

    dispute_message_columns = {column["name"] for column in inspector.get_columns("dispute_message")}
    missing_dispute_message_columns = sorted(required_dispute_message_columns - dispute_message_columns)
    if missing_dispute_message_columns:
        raise SystemExit(f"Missing dispute message columns: {missing_dispute_message_columns}")
    dispute_message_checks = {item["name"] for item in inspector.get_check_constraints("dispute_message")}
    if "ck_dispute_message_body_nonempty" not in dispute_message_checks:
        raise SystemExit("Missing non-empty dispute message check constraint.")

    for table, expected in required_indexes.items():
        actual = {index["name"] for index in inspector.get_indexes(table)}
        actual.update(item["name"] for item in inspector.get_unique_constraints(table))
        missing = sorted(expected - actual)
        if missing:
            raise SystemExit(f"Missing indexes on {table}: {missing}")
    # Financial idempotency guards must be unique indexes with the intended
    # columns/expressions, not merely objects carrying the expected names.
    def index_catalog_row(table_name, index_name):
        return connection.execute(
            text("""
                SELECT i.indisunique, pg_get_indexdef(i.indexrelid)
                FROM pg_index AS i
                JOIN pg_class AS index_class ON index_class.oid = i.indexrelid
                JOIN pg_class AS table_class ON table_class.oid = i.indrelid
                JOIN pg_namespace AS namespace ON namespace.oid = table_class.relnamespace
                WHERE namespace.nspname = current_schema()
                  AND table_class.relname = :table_name
                  AND index_class.relname = :index_name
            """),
            {"table_name": table_name, "index_name": index_name},
        ).one_or_none()

    for table_name, index_name in (
        ("payment_record", "uq_payment_record_transaction_reference_normalized"),
        ("payment_record", "ix_payment_record_provider_order_id"),
        ("payment_refund", "uq_payment_refund_transaction_reference_normalized"),
        ("payment_gateway_event", "ix_payment_gateway_event_event_key"),
        ("commission_ledger", "uq_commission_paid_reference_normalized"),
    ):
        row = index_catalog_row(table_name, index_name)
        if row is None or not row[0]:
            raise SystemExit(f"Missing or non-unique financial idempotency index: {table_name}.{index_name}")

    for table_name, index_name, column_name in (
        ("payment_record", "ix_payment_record_provider_order_id", "provider_order_id"),
        ("payment_gateway_event", "ix_payment_gateway_event_event_key", "event_key"),
    ):
        definition = index_catalog_row(table_name, index_name)[1].lower()
        if column_name not in definition:
            raise SystemExit(f"{table_name}.{index_name} does not index {column_name}.")

    for table_name, index_name, column_name in (
        ("payment_record", "uq_payment_record_transaction_reference_normalized", "transaction_reference"),
        ("payment_refund", "uq_payment_refund_transaction_reference_normalized", "transaction_reference"),
    ):
        definition = index_catalog_row(table_name, index_name)[1].lower()
        if "lower" not in definition or "trim" not in definition or column_name not in definition:
            raise SystemExit(f"{table_name}.{index_name} must enforce case/whitespace-normalized uniqueness.")

    commission_definition = index_catalog_row(
        "commission_ledger", "uq_commission_paid_reference_normalized"
    )[1].lower()
    if (
        "lower" not in commission_definition
        or "trim" not in commission_definition
        or "payment_reference" not in commission_definition
        or "paid" not in commission_definition
    ):
        raise SystemExit("Paid commission receipt index is missing its normalized paid-only predicate.")

    evidence_columns = {column["name"] for column in inspector.get_columns("delivery_evidence")}
    required_evidence_columns = {"delivery_id", "order_id", "uploaded_by_user_id", "evidence_type", "storage_name", "original_name", "content_type", "size_bytes", "created_at"}
    if not required_evidence_columns.issubset(evidence_columns):
        raise SystemExit(f"Missing delivery evidence columns: {sorted(required_evidence_columns - evidence_columns)}")
    evidence_checks = {item["name"] for item in inspector.get_check_constraints("delivery_evidence")}
    if not {"ck_delivery_evidence_type", "ck_delivery_evidence_size"}.issubset(evidence_checks):
        raise SystemExit("Missing delivery evidence constraints.")

    rental_evidence_columns = {column["name"] for column in inspector.get_columns("rental_evidence")}
    required_rental_evidence_columns = {"rental_booking_id", "uploaded_by_user_id", "evidence_type", "storage_name", "original_name", "content_type", "size_bytes", "created_at"}
    if not required_rental_evidence_columns.issubset(rental_evidence_columns):
        raise SystemExit(f"Missing rental evidence columns: {sorted(required_rental_evidence_columns - rental_evidence_columns)}")
    rental_evidence_checks = {item["name"] for item in inspector.get_check_constraints("rental_evidence")}
    if not {"ck_rental_evidence_type", "ck_rental_evidence_size"}.issubset(rental_evidence_checks):
        raise SystemExit("Missing rental evidence constraints.")

    rental_checks = {item["name"] for item in inspector.get_check_constraints("rental_booking")}
    if "ck_rental_booking_pricing_period" not in rental_checks:
        raise SystemExit("Missing rental pricing-period constraint.")
    if "ck_rental_booking_confirmed_rate_required" not in rental_checks:
        raise SystemExit("Missing confirmed-rental agreed-rate constraint.")

    site_visit_columns = {column["name"] for column in inspector.get_columns("rfq_site_visit")}
    required_site_visit_columns = {"rfq_id", "buyer_company_id", "supplier_company_id", "requested_by_user_id", "visit_at", "location", "agenda", "status", "supplier_response", "created_at"}
    if not required_site_visit_columns.issubset(site_visit_columns):
        raise SystemExit(f"Missing RFQ site visit columns: {sorted(required_site_visit_columns - site_visit_columns)}")
    site_visit_checks = {item["name"] for item in inspector.get_check_constraints("rfq_site_visit")}
    if not {"ck_rfq_site_visit_status", "ck_rfq_site_visit_distinct_companies"}.issubset(site_visit_checks):
        raise SystemExit("Missing RFQ site visit integrity constraints.")

    reconcile_index = connection.execute(text("""
        SELECT
            i.indisunique,
            pg_get_indexdef(i.indexrelid) AS index_definition,
            pg_get_expr(i.indpred, i.indrelid) AS predicate
        FROM pg_index AS i
        JOIN pg_class AS index_class ON index_class.oid = i.indexrelid
        JOIN pg_class AS table_class ON table_class.oid = i.indrelid
        JOIN pg_namespace AS namespace ON namespace.oid = table_class.relnamespace
        WHERE namespace.nspname = current_schema()
          AND table_class.relname = 'payment_record'
          AND index_class.relname = 'ix_payment_record_midtrans_reconcile_queue'
    """)).one_or_none()
    if reconcile_index is None:
        raise SystemExit("Missing Midtrans reconciliation queue index.")
    reconcile_unique, reconcile_definition, reconcile_predicate = reconcile_index
    normalized_reconcile_definition = " ".join((reconcile_definition or "").lower().split())
    normalized_reconcile_predicate = " ".join((reconcile_predicate or "").lower().split())
    expected_reconcile_columns = "(method, status, provider_checked_at, created_at)"
    if reconcile_unique or expected_reconcile_columns not in normalized_reconcile_definition:
        raise SystemExit(
            "Midtrans reconciliation queue index must be non-unique and ordered on "
            "method, status, provider_checked_at, created_at; "
            f"actual definition={reconcile_definition!r}"
        )
    if not all(token in normalized_reconcile_predicate for token in (
        "method", "midtrans_snap", "status", "submitted", "rejected", "verified"
    )):
        raise SystemExit(
            "Midtrans reconciliation queue predicate must include Midtrans submitted, "
            "rejected, and verified receipts; "
            f"actual predicate={reconcile_predicate!r}"
        )

    revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    if revision != "0038_listing_unit_year_business_type":
        raise SystemExit(f"Unexpected Alembic revision: {revision!r}")

print("PostgreSQL migration schema check: PASS")
print(f"Alembic revision: {revision}")
print(f"Verified tables: {', '.join(sorted(required_tables - {'alembic_version'}))}")
print("Verified company-member, rental contract/handover, pricing periods and confirmed-rate integrity, Midtrans payment/webhook, recent verified-receipt reversal monitoring, provider-adjustment ledger integrity, listing unit-year/business-type metadata, and payment-specific transfer-proof linkage, transactional email outbox, single-use password recovery tokens and session versioning, positive payment/refund amount constraints, spare-part reservations, stock-adjustment ledger, dispute discussion, private delivery and rental evidence, and unique paid commission receipt references, plus required indexes, including the single-submitted-attempt-per-order payment guard.")
