from datetime import datetime, timezone
from io import BytesIO

from PIL import Image

import app as alathub
from app import app as flask_app, db


def _csrf(client, path="/login"):
    client.get(path)
    with client.session_transaction() as session:
        return session["_csrf"]


def _register(client, email, company, role):
    return client.post("/register", data={
        "_csrf": _csrf(client, "/register"),
        "email": email,
        "company": company,
        "phone": "+6281234567890",
        "role": role,
        "password": "StrongPass123!",
    }, follow_redirects=True)


def _login(client, email):
    return client.post("/login", data={
        "_csrf": _csrf(client),
        "email": email,
        "password": "StrongPass123!",
    }, follow_redirects=True)


def _image_upload():
    image = Image.new("RGB", (32, 24), (20, 80, 120))
    stream = BytesIO()
    image.save(stream, format="JPEG")
    stream.seek(0)
    return stream


def test_private_transaction_evidence_upload_and_company_access(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "transaction_evidence.sqlite3")
    upload_path = str(tmp_path / "uploads")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="transaction-evidence-test-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=upload_path,
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        supplier = flask_app.test_client()
        outsider = flask_app.test_client()
        _register(buyer, "buyer-evidence@example.com", "PT Buyer Evidence", "buyer")
        _register(supplier, "supplier-evidence@example.com", "PT Supplier Evidence", "supplier")
        _register(outsider, "outsider-evidence@example.com", "PT Outsider Evidence", "buyer")

        with flask_app.app_context():
            buyer_id = db().execute(
                "SELECT id FROM users WHERE email=?", ("buyer-evidence@example.com",)
            ).fetchone()["id"]
            supplier_id = db().execute(
                "SELECT id FROM users WHERE email=?", ("supplier-evidence@example.com",)
            ).fetchone()["id"]
            now = datetime.now(timezone.utc).isoformat()
            rfq_id = db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id, "RFQ bukti pengiriman", "equipment", "rent", "Excavator",
                 "Excavator 20 ton", 1, "unit", "Bekasi", now),
            ).lastrowid
            quote_id = db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id, supplier_id, 25000000, "per bulan", "3 hari", "2030-01-01", "", now, now),
            ).lastrowid
            order_id = db().execute(
                """INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (rfq_id, quote_id, buyer_id, supplier_id, "confirmed", now, now),
            ).lastrowid
            delivery_id = db().execute(
                """INSERT INTO order_deliveries
                   (order_id,buyer_id,supplier_id,created_by,carrier,tracking_reference,
                    status,created_at,updated_at)
                   VALUES(?,?,?,?,?,?, 'prepared',?,?)""",
                (order_id, buyer_id, supplier_id, supplier_id, "Armada internal", "", now, now),
            ).lastrowid
            db().commit()

        _login(buyer, "buyer-evidence@example.com")
        workspace = f"/order/{order_id}/evidence"
        uploaded = buyer.post(
            workspace,
            data={
                "_csrf": _csrf(buyer, workspace),
                "scope_type": "delivery",
                "scope_id": str(delivery_id),
                "evidence": (_image_upload(), "foto-penerimaan.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert uploaded.status_code == 200
        assert b"Foto bukti berhasil disimpan" in uploaded.data

        with flask_app.app_context():
            row = db().execute(
                "SELECT * FROM transaction_attachments WHERE order_id=?", (order_id,)
            ).fetchone()
            assert row is not None
            assert row["scope_type"] == "delivery"
            assert row["scope_id"] == delivery_id
            assert row["mime_type"] == "image/jpeg"
            assert len(row["sha256"]) == 64
            attachment_id = row["id"]

        downloaded = buyer.get(f"/transaction-evidence/{attachment_id}")
        assert downloaded.status_code == 200
        assert downloaded.headers["Cache-Control"].startswith("private, no-store")
        assert downloaded.headers["X-Content-Type-Options"] == "nosniff"

        _login(supplier, "supplier-evidence@example.com")
        assert supplier.get(f"/transaction-evidence/{attachment_id}").status_code == 200

        _login(outsider, "outsider-evidence@example.com")
        assert outsider.get(workspace).status_code == 404
        assert outsider.get(f"/transaction-evidence/{attachment_id}").status_code == 404

        with flask_app.app_context():
            stored = row["stored_filename"]
            assert (tmp_path / "uploads" / "private" / "transaction-evidence" / stored).is_file()
    finally:
        flask_app.config.clear()
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)
