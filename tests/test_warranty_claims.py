from datetime import datetime, timezone
import json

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


def test_warranty_claim_company_access_and_supplier_resolution(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "warranty_claims.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="warranty-test-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        supplier = flask_app.test_client()
        outsider = flask_app.test_client()
        _register(buyer, "buyer-warranty@example.com", "PT Buyer Warranty", "buyer")
        _register(supplier, "supplier-warranty@example.com", "PT Supplier Warranty", "supplier")
        _register(outsider, "outsider-warranty@example.com", "PT Outsider Warranty", "buyer")
        with flask_app.app_context():
            buyer_id = db().execute("SELECT id FROM users WHERE email=?", ("buyer-warranty@example.com",)).fetchone()["id"]
            supplier_id = db().execute("SELECT id FROM users WHERE email=?", ("supplier-warranty@example.com",)).fetchone()["id"]
            now = datetime.now(timezone.utc).isoformat()
            snapshot = {"price": 25000000, "commercial_terms": {"warranty_terms": "Garansi 90 hari untuk cacat manufaktur."}}
            rfq_id = db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id, "RFQ warranty test", "parts", "sale", "Hydraulic", "OEM",
                 1, "pcs", "Bekasi", now),
            ).lastrowid
            quote_id = db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id, supplier_id, 25000000, "total", "3 days", "2030-01-01", "", now, now),
            ).lastrowid
            order_id = db().execute(
                """INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,accepted_snapshot,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (rfq_id, quote_id, buyer_id, supplier_id, "completed",
                 json.dumps(snapshot), now, now),
            ).lastrowid
            db().commit()

        _login(buyer, "buyer-warranty@example.com")
        url = f"/order/{order_id}/warranty"
        opened = buyer.post(url, data={
            "_csrf": _csrf(buyer, url),
            "action": "open_claim",
            "category": "defect",
            "description": "Seal hydraulic mengalami kebocoran setelah pemasangan dan perlu pemeriksaan garansi.",
        }, follow_redirects=True)
        assert opened.status_code == 200
        with flask_app.app_context():
            claim_id = db().execute(
                "SELECT id FROM warranty_claims WHERE order_id=?", (order_id,)
            ).fetchone()["id"]

        _login(supplier, "supplier-warranty@example.com")
        assert supplier.get(url).status_code == 200
        for status, note in [
            ("under_review", "Supplier sedang memeriksa detail klaim dan bukti kondisi barang."),
            ("approved", "Klaim disetujui dan supplier akan mengganti seal yang cacat."),
            ("resolved", "Penggantian seal telah dilakukan dan buyer mengonfirmasi hasilnya."),
        ]:
            response = supplier.post(url, data={
                "_csrf": _csrf(supplier, url),
                "action": "respond_claim",
                "claim_id": str(claim_id),
                "status": status,
                "resolution": note,
            }, follow_redirects=True)
            assert response.status_code == 200

        _login(outsider, "outsider-warranty@example.com")
        assert outsider.get(url).status_code == 404
        with flask_app.app_context():
            claim = db().execute(
                "SELECT status,resolution FROM warranty_claims WHERE id=?", (claim_id,)
            ).fetchone()
            assert claim["status"] == "resolved"
            assert "buyer mengonfirmasi" in claim["resolution"]
            assert db().execute(
                "SELECT COUNT(*) FROM warranty_claim_events WHERE claim_id=?", (claim_id,)
            ).fetchone()[0] == 4
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)
