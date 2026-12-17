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
        assert not inspector.has_table("order_inventory_reservation")
        assert "listing_id" not in {
            item["name"] for item in inspector.get_columns("quote_item")
        }
        assert not inspector.get_foreign_keys("quote_item")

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
        assert "pricing_period" not in columns
        assert not inspector.get_check_constraints("rental_booking")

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
