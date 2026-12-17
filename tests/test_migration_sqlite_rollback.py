"""SQLite regression coverage for migrations using batch constraint DDL."""
import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


ROOT = Path(__file__).resolve().parents[1]


def _load_migration(filename, module_name):
    path = ROOT / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(module, connection, operation):
    module.op = Operations(MigrationContext.configure(connection))
    getattr(module, operation)()


def test_inventory_reservation_migration_up_and_down_on_sqlite():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table("listing", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    sa.Table("order", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    sa.Table("quote_item", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    metadata.create_all(engine)
    migration = _load_migration(
        "0017_spare_part_inventory_reservations.py", "migration_0017_sqlite_test"
    )

    with engine.begin() as connection:
        _run(migration, connection, "upgrade")
        inspector = sa.inspect(connection)
        assert inspector.has_table("order_inventory_reservation")
        assert "ix_quote_item_listing_id" in {
            item["name"] for item in inspector.get_indexes("quote_item")
        }
        assert "fk_quote_item_listing_id_listing" in {
            item["name"] for item in inspector.get_foreign_keys("quote_item")
        }

        _run(migration, connection, "downgrade")
        inspector = sa.inspect(connection)
        # Downgrade is intentionally non-destructive because the migration
        # may have adopted pre-existing inventory data/schema.
        assert inspector.has_table("order_inventory_reservation")
        assert "listing_id" in {
            item["name"] for item in inspector.get_columns("quote_item")
        }
        assert "fk_quote_item_listing_id_listing" in {
            item.get("name") for item in inspector.get_foreign_keys("quote_item")
        }

    engine.dispose()


def test_rental_rate_period_migration_up_and_down_on_sqlite():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table("rental_booking", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    metadata.create_all(engine)
    migration = _load_migration(
        "0022_rental_rate_periods.py", "migration_0022_sqlite_test"
    )

    with engine.begin() as connection:
        _run(migration, connection, "upgrade")
        inspector = sa.inspect(connection)
        columns = {item["name"] for item in inspector.get_columns("rental_booking")}
        assert "pricing_period" in columns
        assert "ck_rental_booking_pricing_period" in {
            item["name"] for item in inspector.get_check_constraints("rental_booking")
        }

        _run(migration, connection, "downgrade")
        inspector = sa.inspect(connection)
        columns = {item["name"] for item in inspector.get_columns("rental_booking")}
        # Retain contract pricing metadata on rollback.
        assert "pricing_period" in columns
        assert "ck_rental_booking_pricing_period" in {
            item["name"] for item in inspector.get_check_constraints("rental_booking")
        }

    engine.dispose()


def test_midtrans_adjustment_ledger_downgrade_preserves_preexisting_financial_rows():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "payment_provider_adjustment",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("provider_event_key", sa.String(64), nullable=False),
        sa.Column("provider_status", sa.String(40), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("provider_reference", sa.String(120), nullable=False),
        sa.Column("reconciliation_note", sa.String(500), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    metadata.create_all(engine)
    migration = _load_migration(
        "0037_midtrans_provider_adjustment_ledger.py",
        "migration_0037_adjustment_ledger_sqlite_test",
    )

    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO payment_provider_adjustment "
                "(id, payment_id, provider_event_key, provider_status, amount, currency, "
                "status, provider_reference, reconciliation_note, updated_at) "
                "VALUES (1, 17, 'evt-17', 'settlement', 125000, 'IDR', "
                "'pending', 'midtrans-17', '', CURRENT_TIMESTAMP)"
            )
        )
        _run(migration, connection, "upgrade")
        assert "ix_payment_provider_adjustment_payment_id" in {
            item["name"] for item in sa.inspect(connection).get_indexes("payment_provider_adjustment")
        }

        _run(migration, connection, "downgrade")
        assert sa.inspect(connection).has_table("payment_provider_adjustment")
        row = connection.execute(
            sa.text(
                "SELECT payment_id, provider_event_key, amount "
                "FROM payment_provider_adjustment WHERE id = 1"
            )
        ).one()
        assert row.payment_id == 17
        assert row.provider_event_key == "evt-17"
        assert row.amount == 125000
        assert "ix_payment_provider_adjustment_payment_id" in {
            item["name"] for item in sa.inspect(connection).get_indexes("payment_provider_adjustment")
        }

    engine.dispose()


def test_listing_metadata_downgrade_preserves_preexisting_columns_and_values():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "listing",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("listing_type", sa.String(20), nullable=False),
        sa.Column("business_type", sa.String(12), nullable=False),
        sa.Column("unit_year", sa.Integer(), nullable=True),
    )
    metadata.create_all(engine)
    migration = _load_migration(
        "0038_listing_unit_year_business_type.py",
        "migration_0038_listing_metadata_sqlite_test",
    )

    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO listing (id, listing_type, business_type, unit_year) "
                "VALUES (1, 'rental', 'sale', 2018)"
            )
        )
        _run(migration, connection, "upgrade")
        row = connection.execute(
            sa.text(
                "SELECT listing_type, business_type, unit_year FROM listing WHERE id = 1"
            )
        ).one()
        assert row.listing_type == "rental"
        assert row.business_type == "rental"
        assert row.unit_year == 2018

        _run(migration, connection, "downgrade")
        columns = {item["name"] for item in sa.inspect(connection).get_columns("listing")}
        assert {"business_type", "unit_year"}.issubset(columns)
        row = connection.execute(
            sa.text(
                "SELECT listing_type, business_type, unit_year FROM listing WHERE id = 1"
            )
        ).one()
        assert row.listing_type == "rental"
        assert row.business_type == "rental"
        assert row.unit_year == 2018

    engine.dispose()



def test_rfq_site_visit_downgrade_preserves_live_visits():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table("rfq", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    sa.Table("company", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    sa.Table("user", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    metadata.create_all(engine)
    migration = _load_migration("0032_rfq_site_visits.py", "migration_0032_site_visit_rollback_test")
    with engine.begin() as connection:
        _run(migration, connection, "upgrade")
        connection.execute(sa.text(
            "INSERT INTO rfq_site_visit "
            "(id, rfq_id, buyer_company_id, supplier_company_id, requested_by_user_id, "
            "visit_at, location, agenda, status, supplier_response, created_at) "
            "VALUES (1, 1, 1, 2, 1, CURRENT_TIMESTAMP, 'Site A', '', 'requested', '', CURRENT_TIMESTAMP)"
        ))
        _run(migration, connection, "downgrade")
        assert sa.inspect(connection).has_table("rfq_site_visit")
        assert connection.execute(sa.text("SELECT location FROM rfq_site_visit WHERE id=1")).scalar_one() == "Site A"
        assert "ix_rfq_site_visit_rfq_id" in {
            item["name"] for item in sa.inspect(connection).get_indexes("rfq_site_visit")
        }
    engine.dispose()


def test_midtrans_reconciliation_downgrade_preserves_cursor_and_index():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "payment_record", metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("method", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    metadata.create_all(engine)
    migration = _load_migration("0034_midtrans_reconciliation_fair_queue.py", "migration_0034_reconcile_rollback_test")
    with engine.begin() as connection:
        _run(migration, connection, "upgrade")
        connection.execute(sa.text(
            "INSERT INTO payment_record (id, method, status, created_at, provider_checked_at) "
            "VALUES (1, 'midtrans_snap', 'verified', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        _run(migration, connection, "downgrade")
        columns = {item["name"] for item in sa.inspect(connection).get_columns("payment_record")}
        assert "provider_checked_at" in columns
        assert connection.execute(sa.text("SELECT provider_checked_at FROM payment_record WHERE id=1")).scalar_one() is not None
        assert "ix_payment_record_midtrans_reconcile_queue" in {
            item["name"] for item in sa.inspect(connection).get_indexes("payment_record")
        }
    engine.dispose()


def test_payment_proof_link_downgrade_preserves_existing_document_link():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table("order_document", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    sa.Table(
        "payment_record", metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("proof_document_id", sa.Integer(), nullable=True),
    )
    metadata.create_all(engine)
    migration = _load_migration("0035_payment_transfer_proof_link.py", "migration_0035_proof_link_rollback_test")
    with engine.begin() as connection:
        connection.execute(sa.text("INSERT INTO order_document (id) VALUES (7)"))
        connection.execute(sa.text("INSERT INTO payment_record (id, proof_document_id) VALUES (1, 7)"))
        _run(migration, connection, "upgrade")
        _run(migration, connection, "downgrade")
        columns = {item["name"] for item in sa.inspect(connection).get_columns("payment_record")}
        assert "proof_document_id" in columns
        assert connection.execute(sa.text("SELECT proof_document_id FROM payment_record WHERE id=1")).scalar_one() == 7
    engine.dispose()

def test_unique_payment_reference_downgrade_preserves_ledger_integrity_indexes():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "payment_record",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transaction_reference", sa.String(120), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
    )
    metadata.create_all(engine)
    migration = _load_migration(
        "0005_unique_payment_reference.py",
        "migration_0005_payment_reference_rollback_test",
    )

    with engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO payment_record (id, transaction_reference, order_id, status) "
            "VALUES (1, 'PAY-001', 10, 'submitted')"
        ))
        _run(migration, connection, "upgrade")
        _run(migration, connection, "downgrade")
        indexes = {
            row[0]
            for row in connection.execute(sa.text(
                "SELECT name FROM sqlite_master "
                "WHERE type='index' AND tbl_name='payment_record'"
            )).fetchall()
        }
        assert "uq_payment_record_transaction_reference_normalized" in indexes
        assert "uq_payment_record_active_order" in indexes

    engine.dispose()
