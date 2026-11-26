"""End-to-end marketplace smoke test against PostgreSQL runtime mode."""
import os
import uuid

import pytest

from app import app as flask_app, db

DATABASE_URL = os.environ.get("ALATHUB_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="ALATHUB_TEST_DATABASE_URL is not configured",
)


@pytest.fixture
def postgres_marketplace_clients(tmp_path):
    import psycopg

    schema = "alathub_app_smoke_" + uuid.uuid4().hex
    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f'CREATE SCHEMA "{schema}"')

    old_config = dict(flask_app.config)
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="postgres-runtime-smoke-secret",
        DATABASE_BACKEND="postgresql",
        DATABASE_URL=DATABASE_URL,
        DATABASE_SCHEMA=schema,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    try:
        yield flask_app.test_client(), flask_app.test_client()
    finally:
        # Flask's teardown_appcontext closes the facade, but clear any cached
        # initialization key so each isolated test schema is initialized.
        flask_app.config.update(old_config)
        from app import _initialized_databases
        _initialized_databases.discard(
            f"postgresql:{DATABASE_URL}:{schema}"
        )
        with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def _csrf(client):
    client.get("/")
    with client.session_transaction() as session:
        return session["_csrf"]


def _register(client, company, email, role, phone):
    return client.post(
        "/register",
        data={
            "_csrf": _csrf(client),
            "company": company,
            "email": email,
            "role": role,
            "password": "StrongPass123!",
            "phone": phone,
        },
        follow_redirects=True,
    )


def _login(client, email):
    return client.post(
        "/login",
        data={
            "_csrf": _csrf(client),
            "email": email,
            "password": "StrongPass123!",
        },
        follow_redirects=True,
    )


def test_postgresql_runtime_supports_buyer_supplier_quote_and_order_flow(
    postgres_marketplace_clients,
):
    supplier, buyer = postgres_marketplace_clients
    health = supplier.get("/health")
    assert health.status_code == 200
    assert health.get_json()["database"] == "postgresql"
    assert _register(
        supplier, "PG Supplier", "pg-supplier@example.test", "supplier", "+628123456700"
    ).status_code == 200
    assert _register(
        buyer, "PG Buyer", "pg-buyer@example.test", "buyer", "+628123456701"
    ).status_code == 200
    duplicate_supplier = _register(
        supplier, "PG Supplier Duplicate", "pg-supplier@example.test", "supplier", "+628123456700"
    )
    assert duplicate_supplier.status_code == 200
    assert b"Email sudah terdaftar" in duplicate_supplier.data

    with flask_app.app_context():
        supplier_row = db().execute(
            "SELECT id FROM users WHERE email=?",
            ("pg-supplier@example.test",),
        ).fetchone()
        listing = db().execute(
            "INSERT INTO listings(supplier_id,kind,deal_type,title,description,category,brand,model,"
            "location,price,price_unit,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                supplier_row["id"], "equipment", "sale", "PG Excavator",
                "PostgreSQL runtime smoke unit", "Excavator", "Brand", "Model",
                "Bekasi, Jawa Barat", 2500000, "per unit", "approved", "2026-11-26T00:00:00",
            ),
        )
        assert listing.lastrowid
        listing.close()
        db().commit()

    assert _login(buyer, "pg-buyer@example.test").status_code == 200
    rfq_response = buyer.post(
        "/rfq/new",
        data={
            "_csrf": _csrf(buyer),
            "title": "PG smoke RFQ",
            "kind": "equipment",
            "category": "Excavator",
            "deal_type": "sale",
            "quantity": "1",
            "unit": "unit",
            "location": "Bekasi, Jawa Barat",
            "specification": "20 ton",
        },
        follow_redirects=True,
    )
    assert rfq_response.status_code == 200

    with flask_app.app_context():
        rfq_id = db().execute(
            "SELECT id FROM rfqs WHERE title=?",
            ("PG smoke RFQ",),
        ).fetchone()["id"]

    assert _login(supplier, "pg-supplier@example.test").status_code == 200
    quote_response = supplier.post(
        f"/quote/{rfq_id}",
        data={
            "_csrf": _csrf(supplier),
            "price": "2400000",
            "price_unit": "total",
            "lead_time": "5 hari",
            "valid_until": "2099-12-31",
            "notes": "PostgreSQL integration quote",
        },
        follow_redirects=True,
    )
    assert quote_response.status_code == 200

    with flask_app.app_context():
        quote_id = db().execute(
            "SELECT id FROM quotes WHERE rfq_id=?",
            (rfq_id,),
        ).fetchone()["id"]

    decision = buyer.post(
        f"/quote/{quote_id}/decision/accepted",
        data={"_csrf": _csrf(buyer)},
        follow_redirects=True,
    )
    assert decision.status_code == 200

    with flask_app.app_context():
        order = db().execute(
            "SELECT status FROM orders WHERE quote_id=?",
            (quote_id,),
        ).fetchone()
        assert order["status"] == "awaiting_supplier_confirmation"
        app_versions = db().execute(
            "SELECT COUNT(*) AS count_value FROM schema_migrations"
        ).fetchone()["count_value"]
        assert app_versions == 14
        assert db().execute(
            "SELECT COUNT(*) AS count_value FROM order_events WHERE order_id=(SELECT id FROM orders WHERE quote_id=?)",
            (quote_id,),
        ).fetchone()["count_value"] >= 1
        db().commit()
