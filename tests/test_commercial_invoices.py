from datetime import datetime, timezone, timedelta
import json

from werkzeug.security import generate_password_hash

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


def test_supplier_invoice_and_buyer_acknowledgement(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "commercial_invoice.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="commercial-invoice-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        supplier = flask_app.test_client()
        _register(buyer, "buyer-invoice@example.com", "PT Buyer Invoice", "buyer")
        _register(supplier, "supplier-invoice@example.com", "PT Supplier Invoice", "supplier")
        with flask_app.app_context():
            buyer_id = db().execute("SELECT id FROM users WHERE email=?", ("buyer-invoice@example.com",)).fetchone()["id"]
            supplier_id = db().execute("SELECT id FROM users WHERE email=?", ("supplier-invoice@example.com",)).fetchone()["id"]
            company_id = db().execute("SELECT company_id FROM company_memberships WHERE user_id=?", (supplier_id,)).fetchone()["company_id"]
            now = datetime.now(timezone.utc).isoformat()
            snapshot = {"price": 100000, "commercial_terms": {}}
            rfq_id = db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id, "RFQ invoice test", "parts", "sale", "Filter", "OEM",
                 1, "pcs", "Bekasi", now),
            ).lastrowid
            quote_id = db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id, supplier_id, 100000, "total", "3 days", "2030-01-01", "", now, now),
            ).lastrowid
            order_id = db().execute(
                """INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,accepted_snapshot,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (rfq_id, quote_id, buyer_id, supplier_id, "in_progress", json.dumps(snapshot), now, now),
            ).lastrowid
            db().commit()

        url = f"/order/{order_id}/invoices"
        due = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
        _login(supplier, "supplier-invoice@example.com")
        issued = supplier.post(url, data={
            "_csrf": _csrf(supplier, url),
            "action": "issue_invoice",
            "invoice_number": "INV-ALH-2026-0001",
            "subtotal_amount": "90000",
            "tax_amount": "10000",
            "due_at": due,
        }, follow_redirects=True)
        assert issued.status_code == 200
        with flask_app.app_context():
            invoice = db().execute(
                "SELECT * FROM order_commercial_invoices WHERE order_id=?", (order_id,)
            ).fetchone()
            assert invoice["total_amount"] == 100000
            assert invoice["company_id"] == company_id
            invoice_id = invoice["id"]

        _login(buyer, "buyer-invoice@example.com")
        acknowledged = buyer.post(url, data={
            "_csrf": _csrf(buyer, url),
            "action": "buyer_decision",
            "invoice_id": str(invoice_id),
            "decision": "acknowledged",
            "buyer_note": "Rincian invoice sesuai dengan nilai PO yang telah disepakati.",
        }, follow_redirects=True)
        assert acknowledged.status_code == 200
        with flask_app.app_context():
            assert db().execute(
                "SELECT status FROM order_commercial_invoices WHERE id=?", (invoice_id,)
            ).fetchone()["status"] == "acknowledged"
            assert db().execute(
                "SELECT COUNT(*) FROM order_commercial_invoice_events WHERE invoice_id=?", (invoice_id,)
            ).fetchone()[0] == 2
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)


def test_admin_can_mediate_disputed_commercial_invoice(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "commercial_invoice_mediation.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="commercial-invoice-mediation-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        supplier = flask_app.test_client()
        admin = flask_app.test_client()
        _register(buyer, "buyer-invoice-med@example.com", "PT Buyer Med", "buyer")
        _register(supplier, "supplier-invoice-med@example.com", "PT Supplier Med", "supplier")
        with flask_app.app_context():
            buyer_id=db().execute("SELECT id FROM users WHERE email=?",("buyer-invoice-med@example.com",)).fetchone()["id"]
            supplier_id=db().execute("SELECT id FROM users WHERE email=?",("supplier-invoice-med@example.com",)).fetchone()["id"]
            now=datetime.now(timezone.utc).isoformat()
            db().execute(
                "INSERT INTO users(email,password_hash,role,company,phone,created_at) VALUES(?,?,?,?,?,?)",
                ("admin-invoice-med@example.com",generate_password_hash("StrongPass123!"),"admin","AlatHub Admin","+6281234567890",now),
            )
            rfq_id=db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id,"RFQ invoice mediation","parts","sale","Filter","OEM",1,"pcs","Bekasi",now),
            ).lastrowid
            quote_id=db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id,supplier_id,100000,"total","3 days","2030-01-01","",now,now),
            ).lastrowid
            order_id=db().execute(
                """INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,accepted_snapshot,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (rfq_id,quote_id,buyer_id,supplier_id,"in_progress",json.dumps({"price":100000}),now,now),
            ).lastrowid
            db().commit()

        url=f"/order/{order_id}/invoices"
        due=(datetime.now(timezone.utc).date()+timedelta(days=30)).isoformat()
        _login(supplier,"supplier-invoice-med@example.com")
        supplier.post(url,data={
            "_csrf":_csrf(supplier,url),"action":"issue_invoice",
            "invoice_number":"INV-MED-0001","subtotal_amount":"90000",
            "tax_amount":"10000","due_at":due,
        },follow_redirects=True)
        with flask_app.app_context():
            invoice_id=db().execute(
                "SELECT id FROM order_commercial_invoices WHERE order_id=?",(order_id,)
            ).fetchone()["id"]

        _login(buyer,"buyer-invoice-med@example.com")
        buyer.post(url,data={
            "_csrf":_csrf(buyer,url),"action":"buyer_decision",
            "invoice_id":str(invoice_id),"decision":"disputed",
            "buyer_note":"Nilai pajak pada invoice perlu diklarifikasi terhadap dokumen transaksi.",
        },follow_redirects=True)

        _login(admin,"admin-invoice-med@example.com")
        mediated=admin.post("/admin/commercial-invoices",data={
            "_csrf":_csrf(admin,"/admin/commercial-invoices"),
            "invoice_id":str(invoice_id),"decision":"acknowledged",
            "resolution":"Setelah pemeriksaan dokumen, nilai invoice dinyatakan sesuai dengan rincian PO.",
        },follow_redirects=True)
        assert mediated.status_code==200
        with flask_app.app_context():
            assert db().execute(
                "SELECT status FROM order_commercial_invoices WHERE id=?",(invoice_id,)
            ).fetchone()["status"]=="acknowledged"
            assert db().execute(
                "SELECT COUNT(*) FROM order_commercial_invoice_events WHERE invoice_id=?",(invoice_id,)
            ).fetchone()[0]==3
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)
