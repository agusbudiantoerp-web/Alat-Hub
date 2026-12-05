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
    "order_review", "order_review_report",
    "alembic_version",
}
required_user_columns = {"company_role", "company_member_active", "auth_version"}
required_payment_columns = {"provider_order_id", "provider_redirect_url", "provider_mode", "paid_at"}
required_inventory_reservation_columns = {"order_id", "quote_item_id", "listing_id", "quantity", "status", "created_at", "released_at", "expires_at"}
required_quote_item_columns = {"listing_id"}
required_email_outbox_columns = {"idempotency_key", "recipient_email", "subject", "body", "status", "attempt_count", "next_attempt_at", "sent_at", "last_error", "created_at"}
required_gateway_event_columns = {"event_key", "payment_id", "provider_order_id", "provider_status", "processing_result", "received_at", "processed_at"}
required_rental_columns = {"daily_rate", "pricing_period", "cancellation_reason", "mobilization_fee", "demobilization_fee", "operator_included", "fuel_included", "contract_terms", "handover_at", "handover_notes", "returned_at", "return_notes"}
required_dispute_message_columns = {"dispute_id", "author_user_id", "author_company_id", "body", "created_at"}
required_indexes = {
    "payment_refund": {"uq_payment_refund_transaction_reference_normalized"},
    "payment_record": {"ix_payment_record_provider_order_id"},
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
    "commission_ledger": {"uq_commission_paid_reference_normalized"},
    "password_reset_token": {"ix_password_reset_token_user_id", "ix_password_reset_token_token_hash", "ix_password_reset_token_expires_at", "ix_password_reset_user_active"},
    "order_review": {"ix_order_review_order_id", "ix_order_review_reviewer_company_id", "ix_order_review_target_company_id", "ix_order_review_order_status", "ix_order_review_target_status"},
    "order_review_report": {"ix_order_review_report_review_id", "ix_order_review_report_reporter_company_id", "ix_order_review_report_status"},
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

    user_columns = {column["name"] for column in inspector.get_columns("user")}
    missing_columns = sorted(required_user_columns - user_columns)
    if missing_columns:
        raise SystemExit(f"Missing migrated user columns: {missing_columns}")

    payment_record_checks = {item["name"] for item in inspector.get_check_constraints("payment_record")}
    if "ck_payment_record_amount_positive" not in payment_record_checks:
        raise SystemExit("Missing positive payment amount constraint.")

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
    required_indexes["rfq_site_visit"] = {"ix_rfq_site_visit_rfq_id", "ix_rfq_site_visit_buyer_company_id", "ix_rfq_site_visit_supplier_company_id"}

    review_columns = {column["name"] for column in inspector.get_columns("order_review")}
    required_review_columns = {"order_id", "reviewer_company_id", "target_company_id", "reviewer_user_id", "rating", "body", "status", "submitted_at", "moderated_by_user_id", "moderated_at", "moderation_reason"}
    if not required_review_columns.issubset(review_columns):
        raise SystemExit(f"Missing order review columns: {sorted(required_review_columns - review_columns)}")
    review_checks = {item["name"] for item in inspector.get_check_constraints("order_review")}
    if not {"ck_order_review_rating_range", "ck_order_review_distinct_companies", "ck_order_review_status", "ck_order_review_body_length"}.issubset(review_checks):
        raise SystemExit("Missing order review integrity constraints.")
    review_unique = {item.get("name") for item in inspector.get_unique_constraints("order_review")}
    if "uq_order_review_reviewer_company" not in review_unique:
        raise SystemExit("Missing one-review-per-company/order unique constraint.")
    report_columns = {column["name"] for column in inspector.get_columns("order_review_report")}
    required_report_columns = {"review_id", "reporter_user_id", "reporter_company_id", "reason", "status", "created_at"}
    if not required_report_columns.issubset(report_columns):
        raise SystemExit(f"Missing order review report columns: {sorted(required_report_columns - report_columns)}")
    report_checks = {item["name"] for item in inspector.get_check_constraints("order_review_report")}
    if not {"ck_order_review_report_status", "ck_order_review_report_reason_nonempty"}.issubset(report_checks):
        raise SystemExit("Missing order review report integrity constraints.")
    report_unique = {item.get("name") for item in inspector.get_unique_constraints("order_review_report")}
    if "uq_order_review_report_company" not in report_unique:
        raise SystemExit("Missing one-report-per-company/review unique constraint.")

    revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    if revision != "0033_order_reviews":
        raise SystemExit(f"Unexpected Alembic revision: {revision!r}")

print("PostgreSQL migration schema check: PASS")
print(f"Alembic revision: {revision}")
print(f"Verified tables: {', '.join(sorted(required_tables - {'alembic_version'}))}")
print("Verified company-member, rental contract/handover, pricing periods and confirmed-rate integrity, Midtrans payment/webhook, transactional email outbox, single-use password recovery tokens and session versioning, positive payment/refund amount constraints, spare-part reservations, stock-adjustment ledger, dispute discussion, private delivery and rental evidence, and unique paid commission receipt references, plus required indexes.")
