from datetime import datetime, timezone

import app as alathub
from app import app as flask_app, db


def csrf(client, path="/login"):
    client.get(path)
    with client.session_transaction() as session:
        return session["_csrf"]


def register(client, email, company, role):
    return client.post("/register", data={
        "_csrf": csrf(client, "/register"),
        "email": email,
        "company": company,
        "phone": "+6281234567890",
        "role": role,
        "password": "StrongPass123!",
    }, follow_redirects=True)


def login(client, email):
    return client.post("/login", data={
        "_csrf": csrf(client),
        "email": email,
        "password": "StrongPass123!",
    }, follow_redirects=True)


def test_delivery_requires_goods_receipt_before_order_completion(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "order_delivery.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="delivery-test-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        supplier = flask_app.test_client()
        register(buyer, "buyer-delivery@example.com", "PT Buyer Delivery", "buyer")
        register(supplier, "supplier-delivery@example.com", "PT Supplier Delivery", "supplier")
        with flask_app.app_context():
            buyer_id = db().execute("SELECT id FROM users WHERE email=?", ("buyer-delivery@example.com",)).fetchone()["id"]
            supplier_id = db().execute("SELECT id FROM users WHERE email=?", ("supplier-delivery@example.com",)).fetchone()["id"]
            now = datetime.now(timezone.utc).isoformat()
            rfq_id = db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id, "RFQ delivery test", "parts", "sale", "Filter", "OEM",
                 2, "pcs", "Bekasi", now),
            ).lastrowid
            quote_id = db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id, supplier_id, 100000, "total", "3 days", "2030-01-01", "", now, now),
            ).lastrowid
            order_id = db().execute(
                """INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,accepted_snapshot,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (rfq_id, quote_id, buyer_id, supplier_id, "in_progress", "{}", now, now),
            ).lastrowid
            db().commit()

        login(supplier, "supplier-delivery@example.com")
        delivery_url = f"/order/{order_id}/delivery"
        blocked_complete = supplier.post(
            f"/order/{order_id}/transition/complete",
            data={"_csrf": csrf(supplier), "reason": ""},
            follow_redirects=True,
        )
        assert blocked_complete.status_code == 200
        with flask_app.app_context():
            assert db().execute("SELECT status FROM orders WHERE id=?", (order_id,)).fetchone()["status"] == "in_progress"

        created = supplier.post(delivery_url, data={
            "_csrf": csrf(supplier, delivery_url),
            "action": "create_delivery",
            "carrier": "PT Logistik Nusantara",
            "tracking_reference": "TRK-ALH-001",
            "estimated_arrival": "2030-01-02T10:00",
        }, follow_redirects=True)
        assert created.status_code == 200
        with flask_app.app_context():
            delivery_id = db().execute(
                "SELECT id FROM order_deliveries WHERE order_id=?", (order_id,)
            ).fetchone()["id"]

        dispatched = supplier.post(delivery_url, data={
            "_csrf": csrf(supplier, delivery_url),
            "action": "dispatch",
            "delivery_id": str(delivery_id),
        }, follow_redirects=True)
        assert dispatched.status_code == 200
        arrived = supplier.post(delivery_url, data={
            "_csrf": csrf(supplier, delivery_url),
            "action": "mark_delivered",
            "delivery_id": str(delivery_id),
            "note": "Barang tiba di lokasi penerimaan buyer.",
        }, follow_redirects=True)
        assert arrived.status_code == 200

        login(buyer, "buyer-delivery@example.com")
        receipt = buyer.post(delivery_url, data={
            "_csrf": csrf(buyer, delivery_url),
            "action": "receive_goods",
            "delivery_id": str(delivery_id),
            "receipt_status": "accepted",
            "receipt_notes": "Jumlah dan kondisi barang telah diperiksa dan diterima sesuai.",
        }, follow_redirects=True)
        assert receipt.status_code == 200
        with flask_app.app_context():
            assert db().execute(
                "SELECT receipt_status FROM goods_receipts WHERE delivery_id=?", (delivery_id,)
            ).fetchone()["receipt_status"] == "accepted"

        login(supplier, "supplier-delivery@example.com")
        completed = supplier.post(
            f"/order/{order_id}/transition/complete",
            data={"_csrf": csrf(supplier), "reason": ""},
            follow_redirects=True,
        )
        assert completed.status_code == 200
        with flask_app.app_context():
            assert db().execute("SELECT status FROM orders WHERE id=?", (order_id,)).fetchone()["status"] == "completed"
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)
