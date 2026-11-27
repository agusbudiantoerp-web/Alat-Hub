import os
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from io import BytesIO
from PIL import Image
from werkzeug.security import generate_password_hash
from app import app as flask_app, db, init_db, validate_database_path, rfq_items_for_row, supplier_item_match, supplier_rfq_match_summary

@pytest.fixture()
def client(tmp_path):
    old_config = dict(flask_app.config)
    use_postgres = os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1"
    schema = None
    if use_postgres:
        import psycopg
        database_url = os.environ["ALATHUB_TEST_DATABASE_URL"]
        schema = "alathub_smoke_" + uuid.uuid4().hex
        with psycopg.connect(database_url, autocommit=True) as admin:
            admin.execute(f'CREATE SCHEMA "{schema}"')
        flask_app.config.update(
            TESTING=True, SECRET_KEY="test-secret",
            DATABASE_BACKEND="postgresql", DATABASE_URL=database_url,
            DATABASE_SCHEMA=schema, DATABASE=str(tmp_path/"test.sqlite3"),
            UPLOAD_FOLDER=str(tmp_path/"uploads"),
        )
    else:
        flask_app.config.update(
            TESTING=True, SECRET_KEY="test-secret", DATABASE_BACKEND="sqlite",
            DATABASE=str(tmp_path/"test.sqlite3"), UPLOAD_FOLDER=str(tmp_path/"uploads"),
        )
    try:
        with flask_app.test_client() as test_client:
            yield test_client
    finally:
        flask_app.config.update(old_config)
        if use_postgres:
            import psycopg
            with psycopg.connect(os.environ["ALATHUB_TEST_DATABASE_URL"], autocommit=True) as admin:
                admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')

def csrf(c):
    c.get("/")
    with c.session_transaction() as s:
        return s["_csrf"]

def register(c, company, email, role, phone="081234567890"):
    token=csrf(c)
    return c.post("/register", data={
        "_csrf":token,"company":company,"email":email,"role":role,
        "password":"StrongPass123!","phone":phone
    }, follow_redirects=True)

def login(c, email):
    token=csrf(c)
    return c.post("/login", data={
        "_csrf":token,"email":email,"password":"StrongPass123!"
    }, follow_redirects=True)

def add_admin():
    with flask_app.app_context():
        init_db()
        conn=db()
        conn.execute(
            "INSERT INTO users(email,password_hash,role,company,created_at) VALUES(?,?,?,?,?)",
            ("admin@example.com",generate_password_hash("StrongPass123!"),"admin","AlatHub Admin","2026-01-01T00:00:00")
        )
        conn.commit()

def add_listing(email, category="Excavator", kind="equipment", status="approved", deal_type="sale"):
    with flask_app.app_context():
        conn=db()
        user=conn.execute("SELECT id FROM users WHERE email=?",(email,)).fetchone()
        conn.execute("""INSERT INTO company_verification_documents
            (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
            VALUES(?,'nib',?,?,?,'approved',?)""",
            (user["id"],uuid.uuid4().hex+".pdf","test-nib.pdf","application/pdf","2026-01-01T00:00:00Z"))
        cur=conn.execute("""INSERT INTO listings
            (supplier_id,kind,deal_type,title,description,category,brand,model,location,price,price_unit,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (user["id"],kind,deal_type,"Listing "+category,"Unit / barang untuk tes",category,"Brand","Model",
             "Bekasi, Jawa Barat",1000000,"per unit",status,"2026-01-01T00:00:00"))
        conn.commit()
        return cur.lastrowid

def test_public_pages_and_csrf(client):
    assert client.get("/").status_code == 200
    assert client.get("/marketplace").status_code == 200
    assert client.post("/login", data={"email":"a","password":"b"}).status_code == 400

def test_register_login_and_role_access(client):
    register(client,"Buyer Co","buyer@example.com","buyer")
    assert login(client,"buyer@example.com").status_code == 200
    assert client.get("/listing/new").status_code == 403
    assert client.get("/rfq/new").status_code == 200

def test_pending_listing_is_not_public(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    listing_id=add_listing("supplier@example.com",status="pending")
    assert client.get(f"/listing/{listing_id}").status_code == 404
    assert b"Listing Excavator" not in client.get("/marketplace").data


def test_supplier_requires_admin_approved_nib_before_marketplace_and_quotes(client):
    register(client,"Unverified Supplier","unverified@example.com","supplier")
    listing_id=add_listing("unverified@example.com",category="Excavator",status="pending")
    with flask_app.app_context():
        supplier=db().execute("SELECT id FROM users WHERE email='unverified@example.com'").fetchone()
        db().execute("DELETE FROM company_verification_documents WHERE user_id=?",(supplier["id"],))
        buyer=db().execute("INSERT INTO users(email,password_hash,role,company,created_at) VALUES(?,?,?,?,?)",
            ("nib-gate-buyer@example.com",generate_password_hash("StrongPass123!"),"buyer","Buyer Co","2026-01-01T00:00:00Z"))
        db().execute("INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (buyer.lastrowid,"NIB gate RFQ","equipment","sale","Excavator","20 ton",1,"unit","Bekasi","2026-01-01T00:00:00Z"))
        db().commit()
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='NIB gate RFQ'").fetchone()["id"]
    login(client,"unverified@example.com")
    assert b"NIB" in client.get("/dashboard").data
    assert b"NIB gate RFQ" not in client.get("/dashboard").data
    assert client.get(f"/quote/{rfq_id}").status_code==403
    assert client.get("/marketplace").status_code==200
    assert f"/listing/{listing_id}".encode() not in client.get("/marketplace").data
    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    response=admin.post(f"/admin/listing/{listing_id}/approved",data={"_csrf":csrf(admin)},follow_redirects=True)
    assert response.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM listings WHERE id=?",(listing_id,)).fetchone()["status"]=="pending"
        supplier=db().execute("SELECT id FROM users WHERE email='unverified@example.com'").fetchone()
        db().execute("""INSERT INTO company_verification_documents
            (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
            VALUES(?,'nib',?,?,?,'approved',?)""",
            (supplier["id"],uuid.uuid4().hex+".pdf","nib.pdf","application/pdf","2026-01-01T00:00:00Z"))
        db().commit()
    admin.post(f"/admin/listing/{listing_id}/approved",data={"_csrf":csrf(admin)},follow_redirects=True)
    assert visitor.get(f"/listing/{listing_id}").status_code==200



def test_latest_pending_nib_temporarily_revokes_supplier_verified_state(client):
    register(client,"NIB Renewal Supplier","nib-renewal@example.com","supplier")
    listing_id=add_listing("nib-renewal@example.com",status="approved")
    visitor=flask_app.test_client()
    assert visitor.get(f"/listing/{listing_id}").status_code==200
    with flask_app.app_context():
        supplier=db().execute("SELECT id FROM users WHERE email='nib-renewal@example.com'").fetchone()
        cur=db().execute("""INSERT INTO company_verification_documents
            (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
            VALUES(?,'nib',?,?,?,'pending',?)""",
            (supplier["id"],uuid.uuid4().hex+".pdf","renewed-nib.pdf","application/pdf","2026-11-27T00:00:00Z"))
        db().commit()
        document_id=cur.lastrowid
    assert visitor.get(f"/listing/{listing_id}").status_code==404
    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    approved=admin.post(f"/admin/company-document/{document_id}/approved",data={"_csrf":csrf(admin)},follow_redirects=True)
    assert approved.status_code==200
    assert visitor.get(f"/listing/{listing_id}").status_code==200



def test_buyer_cannot_accept_quote_after_latest_supplier_nib_becomes_pending(client):
    register(client,"NIB Renewal Supplier","nib-quote-supplier@example.com","supplier")
    add_listing("nib-quote-supplier@example.com",category="Excavator",status="approved")
    buyer=flask_app.test_client()
    register(buyer,"NIB Renewal Buyer","nib-quote-buyer@example.com","buyer")
    login(buyer,"nib-quote-buyer@example.com")
    buyer.post("/rfq/new",data={"_csrf":csrf(buyer),"title":"NIB renewal award gate","kind":"equipment",
        "category":"Excavator","deal_type":"sale","quantity":"1","unit":"unit",
        "location":"Bekasi","specification":"20 ton"})
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='NIB renewal award gate'").fetchone()["id"]
        supplier_id=db().execute("SELECT id FROM users WHERE email='nib-quote-supplier@example.com'").fetchone()["id"]
    login(client,"nib-quote-supplier@example.com")
    client.post(f"/quote/{rfq_id}",data={"_csrf":csrf(client),"price":"1000000","price_unit":"total",
        "lead_time":"5 hari","valid_until":"2099-12-31","delivery_estimate":"Buyer pickup",
        "warranty_terms":"Tidak ada garansi","return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"})
    with flask_app.app_context():
        quote_id=db().execute("SELECT id FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()["id"]
        db().execute("""INSERT INTO company_verification_documents
            (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
            VALUES(?,'nib',?,?,?,'pending',?)""",
            (supplier_id,uuid.uuid4().hex+".pdf","new-nib.pdf","application/pdf","2026-11-27T00:00:00Z"))
        db().commit()
    denied=buyer.post(f"/quote/{quote_id}/decision/accepted",data={"_csrf":csrf(buyer)})
    assert denied.status_code==403
    with flask_app.app_context():
        assert db().execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()["status"]=="open"
        assert db().execute("SELECT status FROM quotes WHERE id=?",(quote_id,)).fetchone()["status"]=="submitted"


def test_supplier_matching_and_quote_decision(client):
    # Supplier 1 and the alternative supplier offer sale; supplier 2 has a different category.
    register(client,"Supplier One","supplier1@example.com","supplier",phone="+6281234567890")
    add_listing("supplier1@example.com","Excavator","equipment","approved")
    register(client,"Supplier Two","supplier2@example.com","supplier")
    add_listing("supplier2@example.com","Dump Truck","equipment","approved")

    buyer=flask_app.test_client()
    register(buyer,"Buyer Co","buyer@example.com","buyer",phone="+628111222333")
    login(buyer,"buyer@example.com")
    token=csrf(buyer)
    buyer.post("/rfq/new",data={
        "_csrf":token,"title":"Butuh excavator","kind":"equipment",
        "category":"Excavator","deal_type":"sale","quantity":"2","unit":"unit",
        "location":"Bekasi, Jawa Barat","specification":"20 ton"
    },follow_redirects=True)

    login(client,"supplier1@example.com")
    dashboard=client.get("/dashboard")
    assert b"Butuh excavator" in dashboard.data
    assert b"20 ton" in dashboard.data
    with flask_app.app_context():
        rfq=db().execute("SELECT id FROM rfqs WHERE title='Butuh excavator'").fetchone()
        rfq_id=rfq["id"]

    other=flask_app.test_client()
    register(other,"Supplier Two","supplier2@example.com","supplier")
    login(other,"supplier2@example.com")
    assert b"Butuh excavator" not in other.get("/dashboard").data
    assert other.get(f"/quote/{rfq_id}").status_code == 403

    rental=flask_app.test_client()
    register(rental,"Rental Supplier","rental@example.com","supplier")
    add_listing("rental@example.com","Excavator","equipment","approved","rent")
    login(rental,"rental@example.com")
    assert b"Butuh excavator" not in rental.get("/dashboard").data
    assert rental.get(f"/quote/{rfq_id}").status_code == 403

    alternative=flask_app.test_client()
    register(alternative,"Alternative Supplier","alternative@example.com","supplier",phone="+628555666777")
    add_listing("alternative@example.com","Excavator","equipment","approved")
    login(alternative,"alternative@example.com")
    assert b"Butuh excavator" in alternative.get("/dashboard").data

    # Incomplete commercial terms must not create a quotation.
    incomplete=client.post(f"/quote/{rfq_id}",data={
        "_csrf":csrf(client),"price":"2500000","price_unit":"total",
        "lead_time":"7 hari","valid_until":"2099-12-31"
    },follow_redirects=True)
    assert incomplete.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()[0]==0

    # Supplier 1 submits and revises its quotation.
    token=csrf(client)
    response=client.post(f"/quote/{rfq_id}",data={
        "_csrf":token,"price":"2500000","price_unit":"total",
        "lead_time":"7 hari","valid_until":"2099-12-31","notes":"Termasuk mobilisasi","mobilization_cost":"500000","deposit_amount":"1000000","operator_included":"yes","fuel_included":"no","delivery_estimate":"3 hari","warranty_terms":"Garansi 30 hari","return_terms":"Unit dikembalikan sesuai kondisi awal","exclusions":"Biaya BBM"
    },follow_redirects=True)
    assert response.status_code == 200
    token=csrf(client)
    revised=client.post(f"/quote/{rfq_id}",data={
        "_csrf":token,"price":"2400000","price_unit":"total",
        "lead_time":"5 hari","valid_until":"2099-12-31","notes":"Termasuk mobilisasi dan operator","mobilization_cost":"650000","deposit_amount":"1500000","operator_included":"yes","fuel_included":"yes","delivery_estimate":"2 hari","warranty_terms":"Garansi 60 hari","return_terms":"Inspeksi saat pengembalian","exclusions":"Biaya tol"
    },follow_redirects=True)
    assert revised.status_code == 200

    # Alternative supplier submits a second quotation.
    token=csrf(alternative)
    alt_quote=alternative.post(f"/quote/{rfq_id}",data={
        "_csrf":token,"price":"2600000","price_unit":"total",
        "lead_time":"6 hari","valid_until":"2099-12-31","notes":"Unit siap operasi",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Biaya pengiriman tidak termasuk"
    },follow_redirects=True)
    assert alt_quote.status_code == 200

    # Contact details remain private before selection.
    before_acceptance=buyer.get("/dashboard")
    assert b"+6281234567890" not in before_acceptance.data
    assert b"+628555666777" not in before_acceptance.data
    token=csrf(buyer)
    decision=buyer.post("/quote/1/decision/accepted",data={"_csrf":token},follow_redirects=True)
    assert decision.status_code == 200
    assert b"Supplier One" in decision.data
    assert b"+6281234567890" not in decision.data
    assert b"Nomor kontak tetap privat" in decision.data
    assert b"total" in decision.data
    assert b"Termasuk mobilisasi dan operator" in decision.data
    assert b"2,400,000" in decision.data
    # A supplier cannot revise a quotation after the buyer has accepted it.
    with flask_app.app_context():
        quote_before=db().execute("SELECT price,commercial_terms FROM quotes WHERE id=1").fetchone()
    locked_revision=client.post(f"/quote/{rfq_id}",data={
        "_csrf":csrf(client),"price":"9999999","price_unit":"total",
        "lead_time":"30 hari","valid_until":"2099-12-31",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"
    })
    assert locked_revision.status_code==403
    with flask_app.app_context():
        quote_after=db().execute("SELECT price,commercial_terms FROM quotes WHERE id=1").fetchone()
        assert quote_after["price"]==quote_before["price"]
        assert quote_after["commercial_terms"]==quote_before["commercial_terms"]

    # A competing quotation cannot be accepted after the RFQ was awarded.
    competing=buyer.post("/quote/2/decision/accepted",data={"_csrf":csrf(buyer)})
    assert competing.status_code==403
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM orders WHERE rfq_id=?",(rfq_id,)).fetchone()[0]==1

    with flask_app.app_context():
        rfq=db().execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()
        quote=db().execute("SELECT status,valid_until,lead_time,commercial_terms FROM quotes WHERE id=1").fetchone()
        assert rfq["status"] == "awarded"
        assert quote["status"] == "accepted"
        assert db().execute("SELECT COUNT(*) AS n FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()["n"] == 2
        assert quote["valid_until"] == "2099-12-31"
        revisions=db().execute("SELECT revision_number,price,price_unit,lead_time FROM quote_revision_history WHERE quote_id=1 ORDER BY revision_number").fetchall()
        assert len(revisions)==1
        assert revisions[0]["revision_number"]==1
        assert revisions[0]["price"]==2500000
        assert revisions[0]["price_unit"]=="total"
        assert revisions[0]["lead_time"]=="7 hari"
        assert quote["lead_time"] == "5 hari"
        assert '"mobilization_cost": 650000.0' in quote["commercial_terms"]
        assert '"fuel_included": true' in quote["commercial_terms"]
        assert '"warranty_terms": "Garansi 60 hari"' in quote["commercial_terms"]
        order1=db().execute("SELECT id,status,accepted_snapshot FROM orders WHERE quote_id=1").fetchone()
        assert order1["status"] == "awaiting_supplier_confirmation"
        assert '"price": 2400000.0' in order1["accepted_snapshot"]
        assert '"mobilization_cost": 650000.0' in order1["accepted_snapshot"]
        order1_id=order1["id"]
    buyer_order_view=buyer.get("/dashboard")
    assert b"Snapshot penawaran saat diterima" in buyer_order_view.data
    assert b"2,400,000" in buyer_order_view.data
    assert b"1,500,000" in buyer_order_view.data

    # If the selected supplier declines, RFQ reopens and the buyer can choose the alternative.
    token=csrf(client)
    declined=client.post(f"/order/{order1_id}/transition/decline",data={"_csrf":token},follow_redirects=True)
    assert declined.status_code == 200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()["status"] == "open"
        assert db().execute("SELECT status FROM quotes WHERE id=1").fetchone()["status"] == "declined"
        assert db().execute("SELECT status FROM quotes WHERE id=2").fetchone()["status"] == "submitted"
    assert b"Pemasok menolak order" in buyer.get("/notifications").data
    supplier_dashboard=client.get("/dashboard")
    assert b"Kirim penawaran" not in supplier_dashboard.data
    assert client.get(f"/quote/{rfq_id}").status_code == 403

    token=csrf(buyer)
    second_decision=buyer.post("/quote/2/decision/accepted",data={"_csrf":token},follow_redirects=True)
    assert second_decision.status_code == 200
    assert b"Alternative Supplier" in second_decision.data
    assert b"+628555666777" not in second_decision.data
    assert b"Nomor kontak tetap privat" in second_decision.data
    with flask_app.app_context():
        order2=db().execute("SELECT id,status FROM orders WHERE quote_id=2").fetchone()
        assert order2["status"] == "awaiting_supplier_confirmation"
        order2_id=order2["id"]

    # The alternative supplier confirms, starts, and completes the order.
    for action in ("confirm","start","complete"):
        token=csrf(alternative)
        result=alternative.post(f"/order/{order2_id}/transition/{action}",data={"_csrf":token},follow_redirects=True)
        assert result.status_code == 200
        if action=="confirm":
            assert b"+628111222333" not in result.data
            assert b"Kontak langsung tidak ditampilkan" in result.data
    assert b"Pekerjaan ditandai selesai" in buyer.get("/notifications").data
    with flask_app.app_context():
        statuses={row["id"]:row["status"] for row in db().execute("SELECT id,status FROM orders WHERE rfq_id=?",(rfq_id,)).fetchall()}
        events=db().execute("SELECT COUNT(*) AS n FROM order_events WHERE order_id=?",(order2_id,)).fetchone()
        assert statuses[order1_id] == "declined"
        assert statuses[order2_id] == "completed"
        assert events["n"] == 4
        assert db().execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()["status"] == "awarded"

    # Buyer opens a dispute after completion; admin investigates and resolves it.
    dispute=buyer.post(f"/order/{order2_id}/dispute",data={
        "_csrf":csrf(buyer),"category":"quality",
        "description":"Kondisi unit saat diterima tidak sesuai dengan spesifikasi yang disepakati."
    },follow_redirects=True)
    assert dispute.status_code==200 and b"Sengketa berhasil dicatat" in dispute.data
    with flask_app.app_context():
        dispute_id=db().execute("SELECT id FROM order_disputes WHERE order_id=?",(order2_id,)).fetchone()["id"]

    # The database must independently enforce one active dispute per order.
    with flask_app.app_context():
        with pytest.raises(sqlite3.IntegrityError):
            db().execute(
                "INSERT INTO order_disputes(order_id,opened_by,category,description,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (order2_id, 1, "quality", "Duplicate active dispute must be rejected by database.", "2026-11-26T00:00:00Z", "2026-11-26T00:00:00Z")
            )
        db().rollback()

    # A user who is neither buyer nor supplier must not open a dispute on this order.
    outsider=flask_app.test_client()
    register(outsider,"Unrelated Company","outsider@example.com","buyer")
    login(outsider,"outsider@example.com")
    forbidden=outsider.post(f"/order/{order2_id}/dispute",data={
        "_csrf":csrf(outsider),"category":"quality",
        "description":"Pengguna lain mencoba membuka sengketa pada order yang bukan miliknya."
    })
    assert forbidden.status_code==404
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM order_disputes WHERE order_id=?",(order2_id,)).fetchone()[0]==1

    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    assert b"Penanganan sengketa order" in admin.get("/admin/disputes").data
    result=admin.post("/admin/disputes",data={
        "_csrf":csrf(admin),"dispute_id":str(dispute_id),"status":"resolved",
        "resolution":"Kedua pihak telah memberikan bukti dan penyelesaian disepakati bersama."
    },follow_redirects=True)
    assert result.status_code==200 and b"Status sengketa diperbarui" in result.data
    with flask_app.app_context():
        d=db().execute("SELECT status,resolved_by FROM order_disputes WHERE id=?",(dispute_id,)).fetchone()
        assert d["status"]=="resolved" and d["resolved_by"] is not None
    # A stale or competing admin decision cannot overwrite a final resolution.
    stale=admin.post("/admin/disputes",data={
        "_csrf":csrf(admin),"dispute_id":str(dispute_id),"status":"rejected",
        "resolution":"A competing decision must not overwrite the final resolution."
    })
    assert stale.status_code==409
    with flask_app.app_context():
        assert db().execute("SELECT status FROM order_disputes WHERE id=?",(dispute_id,)).fetchone()["status"]=="resolved"

def test_admin_rejection_requires_reason_and_notifies_supplier(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    listing_id=add_listing("supplier@example.com",status="pending")
    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    token=csrf(admin)
    missing=admin.post(f"/admin/listing/{listing_id}/rejected",data={"_csrf":token},follow_redirects=True)
    assert b"Alasan penolakan wajib diisi" in missing.data
    with flask_app.app_context():
        assert db().execute("SELECT status FROM listings WHERE id=?",(listing_id,)).fetchone()["status"]=="pending"
    token=csrf(admin)
    rejected=admin.post(f"/admin/listing/{listing_id}/rejected",data={
        "_csrf":token,"reason":"Foto produk tidak jelas dan spesifikasi belum lengkap."
    },follow_redirects=True)
    assert rejected.status_code==200
    login(client,"supplier@example.com")
    dashboard=client.get("/dashboard")
    assert b"Foto produk tidak jelas" in dashboard.data
    inbox=client.get("/notifications")
    assert b"Foto produk tidak jelas" in inbox.data
    with flask_app.app_context():
        listing=db().execute("SELECT status,moderation_note FROM listings WHERE id=?",(listing_id,)).fetchone()
        assert listing["status"]=="rejected"
        assert listing["moderation_note"]=="Foto produk tidak jelas dan spesifikasi belum lengkap."
    token=csrf(client)
    resubmitted=client.post(f"/listing/{listing_id}/edit",data={
        "_csrf":token,"kind":"equipment","deal_type":"sale","title":"Listing Excavator Updated",
        "category":"Excavator","description":"Foto dan spesifikasi sudah diperbarui",
        "brand":"Komatsu","model":"PC200","location":"Bekasi, Jawa Barat",
        "price":"1000000","price_unit":"per unit","condition":"Bekas",
        "part_number":"","stock":"","capacity":"20 ton","manufacture_year":"2022",
        "warranty":"30 hari","availability":"available"
    },follow_redirects=True)
    assert resubmitted.status_code==200
    with flask_app.app_context():
        listing=db().execute("SELECT status,moderation_note FROM listings WHERE id=?",(listing_id,)).fetchone()
        assert listing["status"]=="pending"
        assert listing["moderation_note"]==""

def test_admin_can_moderate_listing(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    listing_id=add_listing("supplier@example.com",status="pending")
    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    token=csrf(admin)
    response=admin.post(f"/admin/listing/{listing_id}/approved",data={"_csrf":token},follow_redirects=True)
    assert response.status_code == 200
    assert client.get(f"/listing/{listing_id}").status_code == 200
    login(client,"supplier@example.com")
    assert b"Status listing diperbarui" in client.get("/notifications").data
    with flask_app.app_context():
        supplier_id=db().execute("SELECT id FROM users WHERE email='supplier@example.com'").fetchone()["id"]
    token=csrf(admin)
    disabled=admin.post(f"/admin/user/{supplier_id}/toggle",data={"_csrf":token},follow_redirects=True)
    assert disabled.status_code == 200
    assert client.get(f"/listing/{listing_id}").status_code == 404
    failed_login=login(client,"supplier@example.com")
    assert b"Email atau kata sandi tidak sesuai" in failed_login.data

def test_marketplace_search_and_location_filter(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    add_listing("supplier@example.com","Excavator","equipment","approved")
    found=client.get("/marketplace?q=Excavator&location=Bekasi")
    assert found.status_code == 200
    assert b"Listing Excavator" in found.data
    missing=client.get("/marketplace?q=Bulldozer")
    assert b"Listing Excavator" not in missing.data

def test_reverse_proxy_forwarded_client_ip_is_used_for_login_throttle(client):
    first_ip={"X-Forwarded-For":"198.51.100.10"}
    for _ in range(5):
        token=csrf(client)
        client.post("/login",data={"_csrf":token,"email":"nobody@example.com","password":"wrong"},headers=first_ip)
    token=csrf(client)
    response=client.post("/login",data={"_csrf":token,"email":"nobody@example.com","password":"wrong"},headers=first_ip,follow_redirects=True)
    assert b"Terlalu banyak percobaan" in response.data
    token=csrf(client)
    other_ip=client.post("/login",data={"_csrf":token,"email":"nobody@example.com","password":"wrong"},
                         headers={"X-Forwarded-For":"198.51.100.11"},follow_redirects=True)
    assert b"Email atau kata sandi tidak sesuai" in other_ip.data
    assert b"Terlalu banyak percobaan" not in other_ip.data

def test_login_throttle_locks_repeated_failures(client):
    register(client,"Buyer Co","buyer@example.com","buyer")
    for _ in range(5):
        token=csrf(client)
        client.post("/login",data={"_csrf":token,"email":"buyer@example.com","password":"wrong-password"})
    token=csrf(client)
    response=client.post("/login",data={
        "_csrf":token,"email":"buyer@example.com","password":"wrong-password"
    },follow_redirects=True)
    assert b"Terlalu banyak percobaan" in response.data

def test_expired_quote_cannot_be_accepted(client):
    register(client,"Buyer Co","buyer@example.com","buyer")
    login(client,"buyer@example.com")
    with flask_app.app_context():
        conn=db()
        supplier=conn.execute(
            "INSERT INTO users(email,password_hash,role,company,created_at) VALUES(?,?,?,?,?)",
            ("supplier@example.com",generate_password_hash("StrongPass123!"),"supplier","Supplier Co","2026-01-01T00:00:00")
        )
        supplier_id=supplier.lastrowid
        buyer=conn.execute("SELECT id FROM users WHERE email='buyer@example.com'").fetchone()
        rfq=conn.execute(
            """INSERT INTO rfqs(buyer_id,title,kind,category,specification,quantity,unit,location,created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (buyer["id"],"Expired RFQ","equipment","Excavator","20 ton",1,"unit","Bekasi","2026-01-01T00:00:00")
        )
        rfq_id=rfq.lastrowid
        quote=conn.execute(
            """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (rfq_id,supplier_id,1000000,"total","5 hari","2000-01-01","submitted","2026-01-01T00:00:00","2026-01-01T00:00:00")
        )
        quote_id=quote.lastrowid
        conn.commit()
    token=csrf(client)
    response=client.post(f"/quote/{quote_id}/decision/accepted",data={"_csrf":token},follow_redirects=True)
    assert b"Masa berlaku penawaran sudah berakhir" in response.data
    with flask_app.app_context():
        conn=db()
        assert conn.execute("SELECT status FROM quotes WHERE id=?",(quote_id,)).fetchone()["status"]=="expired"
        assert conn.execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()["status"]=="open"
    add_listing("supplier@example.com",category="Excavator",status="approved")
    supplier_client=flask_app.test_client()
    login(supplier_client,"supplier@example.com")
    revision=supplier_client.post(f"/quote/{rfq_id}",data={
        "_csrf":csrf(supplier_client),"price":"1200000","price_unit":"total",
        "lead_time":"7 hari","valid_until":"2099-12-31",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"
    },follow_redirects=True)
    assert revision.status_code==200
    with flask_app.app_context():
        expired_row=db().execute("SELECT status,price FROM quotes WHERE id=?",(quote_id,)).fetchone()
        assert expired_row["status"]=="expired"
        assert expired_row["price"]==1000000
        assert db().execute("SELECT COUNT(*) FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()[0]==1

def test_public_information_pages_and_security_headers(client):
    for path in ("/about","/faq","/terms","/privacy"):
        response=client.get(path)
        assert response.status_code == 200
    home=client.get("/")
    assert home.headers["X-Frame-Options"] == "DENY"
    assert home.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" in home.headers
    register(client,"SEO Supplier","seo@example.com","supplier")
    flask_app.config["PUBLIC_BASE_URL"]="https://www.alathub.id"
    robots=client.get("/robots.txt")
    assert robots.status_code==200 and b"Disallow: /dashboard" in robots.data
    assert b"Sitemap: https://www.alathub.id/sitemap.xml" in robots.data
    approved_id=add_listing("seo@example.com","Approved SEO listing","equipment","approved")
    pending_id=add_listing("seo@example.com","Pending SEO listing","equipment","pending")
    sitemap=client.get("/sitemap.xml")
    assert sitemap.status_code==200
    assert f"/listing/{approved_id}".encode() in sitemap.data
    assert f"/listing/{pending_id}".encode() not in sitemap.data
    assert b"https://www.alathub.id/listing/" in sitemap.data
    flask_app.config["PUBLIC_BASE_URL"]=""

@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only test")
def test_additive_listing_schema_migration(tmp_path):
    path=tmp_path/"legacy.sqlite3"
    conn=sqlite3.connect(path)
    conn.execute("""CREATE TABLE users (
        id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
        role TEXT NOT NULL, company TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE listings (
        id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL, kind TEXT NOT NULL,
        title TEXT NOT NULL, description TEXT NOT NULL, category TEXT NOT NULL,
        brand TEXT DEFAULT '', model TEXT DEFAULT '', location TEXT NOT NULL,
        price REAL, price_unit TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE rfqs (
        id INTEGER PRIMARY KEY, buyer_id INTEGER NOT NULL, title TEXT NOT NULL,
        kind TEXT NOT NULL, category TEXT NOT NULL, specification TEXT NOT NULL,
        quantity REAL NOT NULL, unit TEXT NOT NULL, location TEXT NOT NULL,
        needed_by TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE quotes (
        id INTEGER PRIMARY KEY, rfq_id INTEGER NOT NULL, supplier_id INTEGER NOT NULL,
        price REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'IDR', price_unit TEXT NOT NULL,
        lead_time TEXT NOT NULL, valid_until TEXT NOT NULL, notes TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'submitted', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, UNIQUE(rfq_id,supplier_id)
    )""")
    conn.execute("""CREATE TABLE orders (
        id INTEGER PRIMARY KEY, rfq_id INTEGER NOT NULL UNIQUE, quote_id INTEGER NOT NULL UNIQUE,
        buyer_id INTEGER NOT NULL, supplier_id INTEGER NOT NULL, status TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE order_events (
        id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
        actor_id INTEGER, from_status TEXT, to_status TEXT NOT NULL,
        note TEXT DEFAULT '', created_at TEXT NOT NULL
    )""")
    conn.execute("INSERT INTO users VALUES(1,'buyer@example.com','hash','buyer','Buyer Co',1,'2026-01-01')")
    conn.execute("INSERT INTO users VALUES(2,'supplier@example.com','hash','supplier','Supplier Co',1,'2026-01-01')")
    conn.execute("""INSERT INTO rfqs VALUES(1,1,'Legacy RFQ','equipment','Excavator','20 ton',1,'unit','Bekasi',NULL,'awarded','2026-01-01')""")
    conn.execute("""INSERT INTO quotes VALUES(1,1,2,1000000,'IDR','total','5 hari','2099-12-31','legacy','accepted','2026-01-01','2026-01-01')""")
    conn.execute("""INSERT INTO orders VALUES(1,1,1,1,2,'declined','2026-01-01','2026-01-01')""")
    conn.execute("""INSERT INTO order_events VALUES(1,1,1,NULL,'awaiting_supplier_confirmation','legacy event','2026-01-01')""")
    conn.commit()
    conn.close()
    previous=flask_app.config["DATABASE"]
    flask_app.config["DATABASE"]=str(path)
    try:
        with flask_app.app_context():
            init_db()
            columns={row["name"] for row in db().execute("PRAGMA table_info(listings)")}
            user_columns={row["name"] for row in db().execute("PRAGMA table_info(users)")}
            rfq_columns={row["name"] for row in db().execute("PRAGMA table_info(rfqs)")}
            indexes=db().execute("PRAGMA index_list(orders)").fetchall()
            unique_columns=[]
            for idx in indexes:
                if idx["unique"]:
                    unique_columns.append([row["name"] for row in db().execute(f'PRAGMA index_info("{idx["name"]}")')])
            order=db().execute("SELECT * FROM orders WHERE id=1").fetchone()
            event=db().execute("SELECT * FROM order_events WHERE id=1").fetchone()
        assert {"deal_type","condition","part_number","stock","capacity","manufacture_year","warranty","availability","image_filename","moderation_note"} <= columns
        assert "phone" in user_columns
        assert "deal_type" in rfq_columns
        assert ["rfq_id"] not in unique_columns
        assert ["quote_id"] in unique_columns
        assert order["status"] == "declined"
        assert event["note"] == "legacy event"
    finally:
        flask_app.config["DATABASE"]=previous

def test_create_admin_cli_initializes_database(client):
    runner=flask_app.test_cli_runner()
    result=runner.invoke(args=["create-admin"],input=(
        "admin@example.com\nAdmin Company\nStrongAdminPass123!\nStrongAdminPass123!\n"
    ))
    assert result.exit_code == 0, result.output
    with flask_app.app_context():
        admin=db().execute("SELECT role FROM users WHERE email='admin@example.com'").fetchone()
        assert admin["role"] == "admin"

def test_demo_seed_is_blocked_on_render(client, monkeypatch):
    monkeypatch.setenv("RENDER","true")
    runner=flask_app.test_cli_runner()
    result=runner.invoke(args=["seed-demo"])
    assert result.exit_code != 0
    with flask_app.app_context():
        count=db().execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        assert count == 0

def test_deactivated_supplier_listing_is_hidden(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    listing_id=add_listing("supplier@example.com","Excavator","equipment","approved")
    with flask_app.app_context():
        db().execute("UPDATE users SET active=0 WHERE email='supplier@example.com'")
        db().commit()
    assert client.get(f"/listing/{listing_id}").status_code == 404
    assert b"Listing Excavator" not in client.get("/marketplace").data
    assert b"Listing Excavator" not in client.get("/").data

def test_buyer_can_cancel_order_before_work_starts(client):
    register(client,"Buyer Co","buyer@example.com","buyer")
    login(client,"buyer@example.com")
    with flask_app.app_context():
        conn=db()
        supplier=conn.execute(
            "INSERT INTO users(email,password_hash,role,company,created_at) VALUES(?,?,?,?,?)",
            ("supplier@example.com",generate_password_hash("StrongPass123!"),"supplier","Supplier Co","2026-01-01T00:00:00")
        )
        buyer=conn.execute("SELECT id FROM users WHERE email='buyer@example.com'").fetchone()
        rfq=conn.execute(
            """INSERT INTO rfqs(buyer_id,title,kind,category,specification,quantity,unit,location,created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (buyer["id"],"Cancel RFQ","equipment","Excavator","20 ton",1,"unit","Bekasi","2026-01-01T00:00:00")
        )
        quote=conn.execute(
            """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (rfq.lastrowid,supplier.lastrowid,1000000,"total","5 hari","2099-12-31","accepted","2026-01-01T00:00:00","2026-01-01T00:00:00")
        )
        order=conn.execute(
            """INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?)""",
            (rfq.lastrowid,quote.lastrowid,buyer["id"],supplier.lastrowid,"awaiting_supplier_confirmation","2026-01-01T00:00:00","2026-01-01T00:00:00")
        )
        order_id=order.lastrowid
        conn.commit()
    token=csrf(client)
    rejected=client.post(f"/order/{order_id}/transition/cancel",data={"_csrf":token,"reason":" "},follow_redirects=True)
    assert rejected.status_code == 200
    with flask_app.app_context():
        order=db().execute("SELECT status FROM orders WHERE id=?",(order_id,)).fetchone()
        assert order["status"] == "awaiting_supplier_confirmation"
    response=client.post(f"/order/{order_id}/transition/cancel",data={"_csrf":token,"reason":"Jadwal proyek berubah dan unit tidak lagi dibutuhkan."},follow_redirects=True)
    assert response.status_code == 200
    with flask_app.app_context():
        order=db().execute("SELECT status FROM orders WHERE id=?",(order_id,)).fetchone()
        event=db().execute("SELECT note FROM order_events WHERE order_id=? ORDER BY id DESC LIMIT 1",(order_id,)).fetchone()
        assert order["status"] == "cancelled"
        assert event["note"] == "Jadwal proyek berubah dan unit tidak lagi dibutuhkan."

def test_health_endpoint_checks_database(client):
    response=client.get("/health")
    assert response.status_code == 200
    if flask_app.config.get("DATABASE_BACKEND")=="postgresql":
        assert response.json["database"]=="postgresql"
        assert response.json["schema_status"]=="ready"
        assert response.json["missing_tables"]==[]
    else:
        assert response.json == {
            "status":"ok","database":"ok","schema_status":"ready","missing_tables":[]
        }

def test_render_gunicorn_binds_to_platform_port():
    root=Path(__file__).resolve().parents[1]
    assert "gunicorn --bind 0.0.0.0:$PORT app:app" in (root/"Procfile").read_text()
    assert "startCommand: gunicorn --bind 0.0.0.0:$PORT app:app" in (root/"render.yaml").read_text()

def test_user_can_update_company_contact(client):
    register(client,"Old Company","buyer@example.com","buyer")
    login(client,"buyer@example.com")
    token=csrf(client)
    response=client.post("/profile",data={
        "_csrf":token,"company":"New Company","phone":"+6289876543210"
    },follow_redirects=True)
    assert response.status_code == 200
    assert b"New Company" in response.data
    with flask_app.app_context():
        user=db().execute("SELECT company,phone FROM users WHERE email='buyer@example.com'").fetchone()
        assert user["company"]=="New Company"
        assert user["phone"]=="+6289876543210"

def test_hsts_is_enabled_with_secure_cookie_configuration(client):
    previous=flask_app.config["SESSION_COOKIE_SECURE"]
    flask_app.config["SESSION_COOKIE_SECURE"]=True
    try:
        response=client.get("/")
        assert "Strict-Transport-Security" in response.headers
    finally:
        flask_app.config["SESSION_COOKIE_SECURE"]=previous

def test_registration_rejects_invalid_phone(client):
    response=register(client,"Buyer Co","buyer@example.com","buyer",phone="abcdefgh123")
    assert b"nomor telepon valid" in response.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0

def test_rfq_rejects_past_needed_by_date(client):
    register(client,"Buyer Co","buyer@example.com","buyer")
    login(client,"buyer@example.com")
    token=csrf(client)
    response=client.post("/rfq/new",data={
        "_csrf":token,"title":"Past dated RFQ","kind":"equipment","category":"Excavator",
        "quantity":"1","unit":"unit","location":"Bekasi","needed_by":"2000-01-01"
    },follow_redirects=True)
    assert response.status_code == 200
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) AS n FROM rfqs").fetchone()["n"] == 0

def test_supplier_listing_submission_waits_for_admin_approval(client):
    add_admin()
    register(client,"Supplier Co","supplier@example.com","supplier")
    login(client,"supplier@example.com")
    token=csrf(client)
    response=client.post("/listing/new",data={
        "_csrf":token,"kind":"parts","title":"Hydraulic Filter","category":"Filter",
        "description":"Filter hydraulic untuk excavator","brand":"Fleetguard",
        "model":"HF6555","location":"Bekasi, Jawa Barat","price":"850000",
        "price_unit":"per unit","condition":"Baru","part_number":"HF6555",
        "stock":"12","warranty":"6 bulan","availability":"available"
    },follow_redirects=True)
    assert response.status_code == 200
    with flask_app.app_context():
        listing=db().execute("SELECT * FROM listings WHERE title='Hydraulic Filter'").fetchone()
        assert listing["status"] == "pending"
        assert listing["part_number"] == "HF6555"
        assert listing["stock"] == 12
        listing_id=listing["id"]
    assert b"Hydraulic Filter" not in client.get("/marketplace").data
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    assert b"Listing menunggu moderasi" in admin.get("/notifications").data

    edit_page=client.get(f"/listing/{listing_id}/edit")
    assert edit_page.status_code == 200
    assert b"Hydraulic Filter" in edit_page.data
    token=csrf(client)
    edited=client.post(f"/listing/{listing_id}/edit",data={
        "_csrf":token,"kind":"parts","deal_type":"sale","title":"Hydraulic Filter Updated",
        "category":"Filter","description":"Updated filter specifications","brand":"Fleetguard",
        "model":"HF6555","location":"Bekasi, Jawa Barat","price":"900000",
        "price_unit":"per unit","condition":"Baru","part_number":"HF6555",
        "stock":"10","warranty":"12 bulan","availability":"available"
    },follow_redirects=True)
    assert edited.status_code == 200
    with flask_app.app_context():
        updated=db().execute("SELECT * FROM listings WHERE id=?",(listing_id,)).fetchone()
        assert updated["title"]=="Hydraulic Filter Updated"
        assert updated["status"]=="pending"
        assert updated["price"]==900000
    assert b"Hydraulic Filter Updated" not in client.get("/marketplace").data

    other=flask_app.test_client()
    register(other,"Other Supplier","other@example.com","supplier")
    login(other,"other@example.com")
    assert other.get(f"/listing/{listing_id}/edit").status_code == 404
    token=csrf(client)
    client.post("/listing/new",data={
        "_csrf":token,"kind":"parts","deal_type":"rent","title":"Rental Spare Part",
        "category":"Filter","description":"Invalid rental spare part","location":"Bekasi",
        "price_unit":"per unit","availability":"available"
    },follow_redirects=True)
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) AS n FROM listings WHERE title='Rental Spare Part'").fetchone()["n"] == 0

def test_local_demo_seed_creates_sample_rental_listing(client, monkeypatch):
    monkeypatch.delenv("RENDER",raising=False)
    monkeypatch.delenv("FLASK_ENV",raising=False)
    runner=flask_app.test_cli_runner()
    result=runner.invoke(args=["seed-demo"])
    assert result.exit_code == 0, result.output
    with flask_app.app_context():
        listing=db().execute("SELECT deal_type,price_unit FROM listings WHERE title='Excavator 20 Ton'").fetchone()
        assert listing["deal_type"] == "rent"
        assert listing["price_unit"] == "per hari"

def test_marketplace_pagination_preserves_rental_filter(client):
    register(client,"Rental Supplier","rental@example.com","supplier")
    for _ in range(13):
        add_listing("rental@example.com","Excavator","equipment","approved","rent")
    first=client.get("/marketplace?deal_type=rent&sort=price_asc")
    assert first.status_code == 200
    assert b"deal_type=rent" in first.data
    assert b"sort=price_asc" in first.data
    second=client.get("/marketplace?deal_type=rent&sort=price_asc&page=2")
    assert b"13 listing ditemukan" in second.data
    assert b"Halaman 2 dari 2" in second.data

def test_rfq_cancel_is_conditional_on_open_status(client):
    register(client,"Buyer Co","buyer@example.com","buyer")
    login(client,"buyer@example.com")
    with flask_app.app_context():
        buyer=db().execute("SELECT id FROM users WHERE email='buyer@example.com'").fetchone()
        cur=db().execute("""INSERT INTO rfqs(buyer_id,title,kind,category,specification,quantity,unit,location,status,created_at)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",
                         (buyer["id"],"Closed RFQ","equipment","Excavator","20 ton",1,"unit","Bekasi","awarded","2026-01-01T00:00:00"))
        rfq_id=cur.lastrowid
        db().commit()
    response=client.post(f"/rfq/{rfq_id}/cancel",data={"_csrf":csrf(client)},follow_redirects=True)
    assert response.status_code==409
    with flask_app.app_context():
        row=db().execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()
        assert row["status"]=="awarded"

def test_buyer_can_cancel_own_open_rfq(client):
    register(client,"Buyer One","buyer1@example.com","buyer")
    login(client,"buyer1@example.com")
    token=csrf(client)
    client.post("/rfq/new",data={
        "_csrf":token,"title":"Cancel this RFQ","kind":"equipment","deal_type":"sale",
        "category":"Excavator","quantity":"1","unit":"unit","location":"Bekasi",
        "specification":"20 ton"
    },follow_redirects=True)
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='Cancel this RFQ'").fetchone()["id"]
    other=flask_app.test_client()
    register(other,"Buyer Two","buyer2@example.com","buyer")
    login(other,"buyer2@example.com")
    token=csrf(other)
    denied=other.post(f"/rfq/{rfq_id}/cancel",data={"_csrf":token})
    assert denied.status_code == 403
    token=csrf(client)
    cancelled=client.post(f"/rfq/{rfq_id}/cancel",data={"_csrf":token},follow_redirects=True)
    assert cancelled.status_code == 200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM rfqs WHERE id=?",(rfq_id,)).fetchone()["status"] == "cancelled"

def test_listing_image_is_removed_when_database_transaction_fails(client,tmp_path,monkeypatch):
    import app as app_module
    register(client,"Image Rollback Supplier","image-rollback@example.com","supplier")
    login(client,"image-rollback@example.com")
    image_buffer=BytesIO()
    Image.new("RGB",(80,60),(30,90,150)).save(image_buffer,format="PNG")
    image_buffer.seek(0)

    def fail_audit(*args,**kwargs):
        raise RuntimeError("simulated audit persistence failure")

    monkeypatch.setattr(app_module,"audit",fail_audit)
    with pytest.raises(RuntimeError,match="simulated audit persistence failure"):
        client.post("/listing/new",data={
            "_csrf":csrf(client),"kind":"equipment","deal_type":"sale",
            "title":"Listing rollback image","category":"Excavator",
            "description":"Testing file cleanup on database rollback","location":"Bekasi",
            "price":"1000000","price_unit":"per unit","availability":"available",
            "image":(image_buffer,"rollback.png")
        })
    assert list((tmp_path/"uploads").glob("*"))==[]
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM listings WHERE title=?",
            ("Listing rollback image",)).fetchone()[0]==0


def test_listing_image_upload_validation_and_visibility(client,tmp_path):
    register(client,"Supplier Co","supplier@example.com","supplier")
    login(client,"supplier@example.com")
    image_buffer=BytesIO()
    Image.new("RGB",(80,60),(20,120,160)).save(image_buffer,format="PNG")
    image_buffer.seek(0)
    token=csrf(client)
    response=client.post("/listing/new",data={
        "_csrf":token,"kind":"equipment","deal_type":"rent","title":"Excavator with photo",
        "category":"Excavator","description":"Unit with uploaded photo","location":"Bekasi",
        "price":"1250000","price_unit":"per day","availability":"available",
        "image":(image_buffer,"excavator.png")
    },follow_redirects=True)
    assert response.status_code == 200
    with flask_app.app_context():
        listing=db().execute("SELECT * FROM listings WHERE title='Excavator with photo'").fetchone()
        filename=listing["image_filename"]
        listing_id=listing["id"]
        assert filename.endswith(".png")
        assert (tmp_path/"uploads"/filename).exists()
    # The supplier owner can preview a pending listing image; public visitors cannot.
    pending_preview=client.get(f"/media/{filename}")
    assert pending_preview.status_code == 200
    assert "private" in pending_preview.headers.get("Cache-Control","")
    assert "no-store" in pending_preview.headers.get("Cache-Control","")
    public=flask_app.test_client()
    assert public.get(f"/media/{filename}").status_code == 404
    with flask_app.app_context():
        supplier_id=db().execute("SELECT id FROM users WHERE email='supplier@example.com'").fetchone()["id"]
        db().execute("""INSERT INTO company_verification_documents
            (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
            VALUES(?,'nib',?,?,?,'approved',?)""",
            (supplier_id,uuid.uuid4().hex+".pdf","approved-test-nib.pdf","application/pdf","2026-01-01T00:00:00Z"))
        db().execute("UPDATE listings SET status='approved' WHERE id=?",(listing_id,))
        db().commit()
    approved_public=public.get(f"/media/{filename}")
    assert approved_public.status_code == 200
    assert "max-age=86400" in approved_public.headers.get("Cache-Control","")
    assert f"/media/{filename}".encode() in public.get("/marketplace").data

    replacement_buffer=BytesIO()
    Image.new("RGB",(64,64),(200,80,30)).save(replacement_buffer,format="JPEG")
    replacement_buffer.seek(0)
    token=csrf(client)
    changed=client.post(f"/listing/{listing_id}/edit",data={
        "_csrf":token,"kind":"equipment","deal_type":"rent","title":"Excavator with photo",
        "category":"Excavator","description":"Unit with replacement photo","location":"Bekasi",
        "price":"1250000","price_unit":"per day","availability":"available",
        "image":(replacement_buffer,"replacement.jpg")
    },follow_redirects=True)
    assert changed.status_code == 200
    with flask_app.app_context():
        new_filename=db().execute("SELECT image_filename FROM listings WHERE id=?",(listing_id,)).fetchone()["image_filename"]
    assert new_filename.endswith(".jpg") and new_filename != filename
    assert not (tmp_path/"uploads"/filename).exists()
    assert (tmp_path/"uploads"/new_filename).exists()
    assert public.get(f"/media/{filename}").status_code == 404
    assert client.get(f"/media/{new_filename}").status_code == 200
    assert public.get(f"/media/{new_filename}").status_code == 404

    bad=BytesIO(b"this is not an image")
    token=csrf(client)
    rejected=client.post("/listing/new",data={
        "_csrf":token,"kind":"equipment","deal_type":"rent","title":"Invalid image listing",
        "category":"Excavator","description":"Should be rejected","location":"Bekasi",
        "price_unit":"per day","availability":"available","image":(bad,"fake.png")
    },follow_redirects=True)
    assert b"File gambar tidak valid" in rejected.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) AS n FROM listings WHERE title='Invalid image listing'").fetchone()["n"] == 0

def test_marketplace_can_sort_by_price(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    add_listing("supplier@example.com","Lowest")
    add_listing("supplier@example.com","Middle")
    add_listing("supplier@example.com","Highest")
    with flask_app.app_context():
        db().execute("UPDATE listings SET price=100000 WHERE title='Listing Lowest'")
        db().execute("UPDATE listings SET price=500000 WHERE title='Listing Middle'")
        db().execute("UPDATE listings SET price=900000 WHERE title='Listing Highest'")
        db().commit()
    ascending=client.get("/marketplace?sort=price_asc")
    positions=[ascending.data.index(b"Listing "+name.encode()) for name in ("Lowest","Middle","Highest")]
    assert positions == sorted(positions)
    descending=client.get("/marketplace?sort=price_desc")
    positions=[descending.data.index(b"Listing "+name.encode()) for name in ("Highest","Middle","Lowest")]
    assert positions == sorted(positions)

def test_in_app_notifications_are_user_scoped_and_mark_read(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    add_listing("supplier@example.com","Excavator","equipment","approved")
    buyer=flask_app.test_client()
    register(buyer,"Buyer Co","buyer@example.com","buyer")
    login(buyer,"buyer@example.com")
    token=csrf(buyer)
    buyer.post("/rfq/new",data={
        "_csrf":token,"title":"Notification RFQ","kind":"equipment","deal_type":"sale",
        "category":"Excavator","quantity":"1","unit":"unit","location":"Bekasi",
        "specification":"20 ton"
    },follow_redirects=True)
    with flask_app.app_context():
        notice=db().execute("SELECT * FROM notifications WHERE user_id=(SELECT id FROM users WHERE email='supplier@example.com')").fetchone()
        notice_id=notice["id"]
        assert "RFQ baru" in notice["title"]
    login(client,"supplier@example.com")
    inbox=client.get("/notifications")
    assert b"RFQ baru tersedia" in inbox.data
    token=csrf(client)
    marked=client.post(f"/notifications/{notice_id}/read",data={"_csrf":token},follow_redirects=True)
    assert marked.status_code == 200
    assert b"Notifikasi (0)" in marked.data

    # Another account cannot mark the supplier's notification as read.
    token=csrf(buyer)
    denied=buyer.post(f"/notifications/{notice_id}/read",data={"_csrf":token})
    assert denied.status_code == 404

    # Supplier quotation triggers a notification for the buyer.
    token=csrf(client)
    client.post("/quote/1",data={
        "_csrf":token,"price":"1000000","price_unit":"total",
        "lead_time":"5 hari","valid_until":"2099-12-31","notes":"Ready",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"
    },follow_redirects=True)
    buyer_inbox=buyer.get("/notifications")
    assert b"Penawaran baru diterima" in buyer_inbox.data

def test_marketplace_minimum_and_maximum_price_filters(client):
    register(client,"Supplier Co","supplier@example.com","supplier")
    add_listing("supplier@example.com","LowPrice")
    add_listing("supplier@example.com","MiddlePrice")
    add_listing("supplier@example.com","HighPrice")
    with flask_app.app_context():
        db().execute("UPDATE listings SET price=100000 WHERE title='Listing LowPrice'")
        db().execute("UPDATE listings SET price=500000 WHERE title='Listing MiddlePrice'")
        db().execute("UPDATE listings SET price=900000 WHERE title='Listing HighPrice'")
        db().commit()
    response=client.get("/marketplace?min_price=300000&max_price=700000")
    assert response.status_code==200
    assert b"Listing MiddlePrice" in response.data
    assert b"Listing LowPrice" not in response.data
    assert b"Listing HighPrice" not in response.data
    invalid=client.get("/marketplace?min_price=not-a-number&max_price=-1")
    assert invalid.status_code==200
    assert b"Listing LowPrice" in invalid.data

@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_sqlite_backup_and_confirmed_restore_roundtrip(client,tmp_path):
    register(client,"Backup Supplier","backup@example.com","supplier")
    backup=tmp_path/"alathub-backup.sqlite3"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-db","--output",str(backup)])
    assert created.exit_code==0,created.output
    assert backup.exists()
    with flask_app.app_context():
        db().execute("DELETE FROM users WHERE email='backup@example.com'")
        db().commit()
        assert db().execute("SELECT COUNT(*) FROM users WHERE email='backup@example.com'").fetchone()[0]==0
    refused=runner.invoke(args=["restore-db",str(backup)])
    assert refused.exit_code!=0
    restored=runner.invoke(args=["restore-db",str(backup),"--confirm"])
    assert restored.exit_code==0,restored.output
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM users WHERE email='backup@example.com'").fetchone()[0]==1
        assert db().execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    snapshot=list(tmp_path.glob("test.sqlite3.pre-restore-*.sqlite3"))
    assert snapshot

@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_restore_rejects_backup_with_foreign_key_violations_before_touching_active_db(client,tmp_path):
    register(client,"FK Backup Supplier","fk-backup@example.com","supplier")
    valid_backup=tmp_path/"valid.sqlite3"
    invalid_backup=tmp_path/"invalid-fk.sqlite3"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-db","--output",str(valid_backup)])
    assert created.exit_code==0,created.output

    import shutil
    shutil.copy2(valid_backup,invalid_backup)
    corrupt=sqlite3.connect(invalid_backup)
    try:
        corrupt.execute("PRAGMA foreign_keys=OFF")
        corrupt.execute(
            """INSERT INTO listings(
                supplier_id,kind,deal_type,title,description,category,location,
                price_unit,created_at
            ) VALUES(999999,'equipment','sale','Invalid FK','test','test','test','unit','2026-11-26')"""
        )
        corrupt.commit()
    finally:
        corrupt.close()

    rejected=runner.invoke(args=["restore-db",str(invalid_backup),"--confirm"])
    assert rejected.exit_code!=0
    assert "foreign key" in rejected.output.lower()
    with flask_app.app_context():
        assert db().execute(
            "SELECT COUNT(*) FROM users WHERE email='fk-backup@example.com'"
        ).fetchone()[0]==1
    assert not list(tmp_path.glob("test.sqlite3.pre-restore-*.sqlite3"))


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_backup_bundle_contains_database_uploads_and_verifies(client,tmp_path):
    register(client,"Bundle Supplier","bundle@example.com","supplier")
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    (upload_root/"private"/"company-documents").mkdir(parents=True,exist_ok=True)
    (upload_root/"listing-test.jpg").write_bytes(b"image-payload")
    (upload_root/"private"/"company-documents"/"document-test.pdf").write_bytes(b"%PDF-test")
    output=tmp_path/"alathub-bundle.zip"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle","--output",str(output)])
    assert created.exit_code==0,created.output
    assert output.exists()
    with zipfile.ZipFile(output) as archive:
        names=set(archive.namelist())
        assert "database/alathub.sqlite3" in names
        assert "uploads/listing-test.jpg" in names
        assert "uploads/private/company-documents/document-test.pdf" in names
        manifest=json.loads(archive.read("manifest.json"))
        assert len(manifest["files"])==3
    verified=runner.invoke(args=["verify-bundle",str(output)])
    assert verified.exit_code==0,verified.output
    assert "Backup bundle VALID" in verified.output

@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_backup_bundle_rejects_destination_inside_upload_root(client,tmp_path):
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True,exist_ok=True)
    destination=upload_root/"recursive-backup.zip"
    result=flask_app.test_cli_runner().invoke(
        args=["backup-bundle","--output",str(destination)]
    )
    assert result.exit_code!=0
    assert "di luar direktori upload" in result.output
    assert not destination.exists()


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_verify_bundle_rejects_tampered_upload(client,tmp_path):
    register(client,"Tamper Supplier","tamper@example.com","supplier")
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True,exist_ok=True)
    (upload_root/"proof.png").write_bytes(b"original")
    output=tmp_path/"tamper-bundle.zip"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle","--output",str(output)])
    assert created.exit_code==0,created.output
    tampered=tmp_path/"tampered.zip"
    with zipfile.ZipFile(output) as source,zipfile.ZipFile(tampered,"w",zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            payload=source.read(name)
            if name=="uploads/proof.png":
                payload=b"changed"
            target.writestr(name,payload)
    rejected=runner.invoke(args=["verify-bundle",str(tampered)])
    assert rejected.exit_code!=0
    assert "Checksum/ukuran tidak cocok" in rejected.output

def test_schema_migration_history_is_recorded_and_idempotent(client):
    with flask_app.app_context():
        init_db()
        first=db().execute("SELECT version,name FROM schema_migrations ORDER BY version").fetchall()
        expected_versions=list(range(1,15))
        assert [row["version"] for row in first]==expected_versions
        init_db()
        second=db().execute("SELECT version,name FROM schema_migrations ORDER BY version").fetchall()
        assert [(row["version"],row["name"]) for row in second]==[(row["version"],row["name"]) for row in first]
        if flask_app.config.get("DATABASE_BACKEND")=="sqlite":
            assert db().execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    result=flask_app.test_cli_runner().invoke(args=["db-status"])
    assert result.exit_code==0,result.output
    if flask_app.config.get("DATABASE_BACKEND")=="postgresql":
        assert "Engine: PostgreSQL" in result.output
        assert "Connection: OK" in result.output
    else:
        assert "Engine: SQLite" in result.output
        assert "Integrity: ok" in result.output
    assert "0003 multiple order attempts per RFQ" in result.output
    assert "0004 private supplier company verification documents" in result.output
    assert "0005 manual supplier plan assignment and listing entitlements" in result.output
    assert "0006 listing reports and admin moderation" in result.output
    assert "0007 structured commercial terms for quotations" in result.output
    assert "0008 accepted order commercial snapshot and disputes" in result.output

def test_supplier_company_document_private_upload_and_admin_review(client):
    register(client,"Supplier Verification Co","verify@example.com","supplier")
    login(client,"verify@example.com")
    response=client.post("/supplier/verification",data={
        "_csrf":csrf(client),"document_type":"nib",
        "document":(BytesIO(b"%PDF-1.4\\n%AlatHub test PDF\\n"),"nib.pdf")
    },content_type="multipart/form-data",follow_redirects=True)
    assert response.status_code==200
    assert b"menunggu pemeriksaan admin" in response.data
    with flask_app.app_context():
        doc=db().execute("SELECT * FROM company_verification_documents WHERE user_id=(SELECT id FROM users WHERE email='verify@example.com')").fetchone()
        assert doc["status"]=="pending"
        document_id=doc["id"]
        private_path=flask_app.config["UPLOAD_FOLDER"]+"/private/company-documents/"+doc["stored_filename"]
        assert Path(private_path).is_file()
    downloaded=client.get(f"/company-document/{document_id}")
    assert downloaded.status_code==200
    assert downloaded.data.startswith(b"%PDF-")
    assert "private" in downloaded.headers.get("Cache-Control","")
    assert "no-store" in downloaded.headers.get("Cache-Control","")
    assert downloaded.headers.get("X-Content-Type-Options")=="nosniff"
    assert downloaded.headers.get("Content-Security-Policy")=="sandbox"
    register(client,"Other Supplier Co","other@example.com","supplier")
    with flask_app.test_client() as other_client:
        login(other_client,"other@example.com")
        forbidden=other_client.get(f"/company-document/{document_id}")
        assert forbidden.status_code==403
    login(client,"admin@example.com")
    dashboard=client.get("/dashboard")
    assert dashboard.status_code==200
    assert b"Verifikasi perusahaan supplier" in dashboard.data
    admin_download=client.get(f"/company-document/{document_id}")
    assert admin_download.status_code==200 and admin_download.data.startswith(b"%PDF-")
    short_reason=client.post(f"/admin/company-document/{document_id}/rejected",data={
        "_csrf":csrf(client),"reason":"Buruk"
    },follow_redirects=True)
    assert short_reason.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM company_verification_documents WHERE id=?",(document_id,)).fetchone()["status"]=="pending"
    rejected=client.post(f"/admin/company-document/{document_id}/rejected",data={
        "_csrf":csrf(client),"reason":"Dokumen NIB tidak terbaca, mohon unggah ulang."
    },follow_redirects=True)
    assert rejected.status_code==200
    with flask_app.app_context():
        doc=db().execute("SELECT status,review_note,reviewer_id FROM company_verification_documents WHERE id=?",(document_id,)).fetchone()
        assert doc["status"]=="rejected"
        assert doc["review_note"]=="Dokumen NIB tidak terbaca, mohon unggah ulang."
        assert doc["reviewer_id"] is not None
    approved_upload=client.get(f"/company-document/{document_id}")
    assert approved_upload.status_code==200

    # A repeated decision must not create duplicate audit events or notifications.
    with flask_app.app_context():
        audit_before=db().execute(
            "SELECT COUNT(*) FROM audit_logs WHERE action='company_document_rejected' AND entity_id=?",
            (document_id,),
        ).fetchone()[0]
        notifications_before=db().execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=(SELECT id FROM users WHERE email='verify@example.com') AND title='Hasil verifikasi perusahaan'"
        ).fetchone()[0]
    repeated=client.post(f"/admin/company-document/{document_id}/approved",data={
        "_csrf":csrf(client),"reason":"Perubahan keputusan setelah pemeriksaan."
    },follow_redirects=True)
    assert repeated.status_code==200
    with flask_app.app_context():
        doc=db().execute("SELECT status FROM company_verification_documents WHERE id=?",(document_id,)).fetchone()
        audit_after=db().execute(
            "SELECT COUNT(*) FROM audit_logs WHERE action='company_document_approved' AND entity_id=?",
            (document_id,),
        ).fetchone()[0]
        notifications_after=db().execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=(SELECT id FROM users WHERE email='verify@example.com') AND title='Hasil verifikasi perusahaan'"
        ).fetchone()[0]
        assert doc["status"]=="rejected"
        assert audit_after==0
        assert notifications_after==notifications_before


def test_buyer_can_submit_company_nib_for_internal_review(client):
    add_admin()
    register(client,"Verified Buyer Co","verified-buyer@example.com","buyer")
    login(client,"verified-buyer@example.com")
    uploaded=client.post("/company/verification",data={
        "_csrf":csrf(client),"document_type":"nib",
        "document":(BytesIO(b"%PDF-1.7\\nBuyer company NIB\\n"),"buyer-nib.pdf")
    },content_type="multipart/form-data",follow_redirects=True)
    assert uploaded.status_code==200
    assert b"menunggu pemeriksaan admin" in uploaded.data
    with flask_app.app_context():
        row=db().execute("SELECT id FROM company_verification_documents WHERE user_id=(SELECT id FROM users WHERE email='verified-buyer@example.com') AND document_type='nib'").fetchone()
        document_id=row["id"]
        admin_notice=db().execute("SELECT COUNT(*) FROM notifications WHERE user_id=(SELECT id FROM users WHERE email='admin@example.com') AND title='Dokumen perusahaan menunggu pemeriksaan'").fetchone()[0]
        assert admin_notice==1
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    approved=admin.post(f"/admin/company-document/{document_id}/approved",data={"_csrf":csrf(admin)},follow_redirects=True)
    assert approved.status_code==200
    login(client,"verified-buyer@example.com")
    assert b"approved" in client.get("/dashboard").data


def test_private_company_document_rejects_tampered_storage_path(client,tmp_path):
    register(client,"Path Guard Supplier","path-guard@example.com","supplier")
    login(client,"path-guard@example.com")
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True,exist_ok=True)
    (upload_root/"secret.txt").write_text("must not be downloadable")
    with flask_app.app_context():
        user=db().execute("SELECT id FROM users WHERE email=?",
            ("path-guard@example.com",)).fetchone()
        cur=db().execute("""INSERT INTO company_verification_documents
            (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
            VALUES(?,?,?,?,?,'pending',?)""",
            (user["id"],"nib","../../secret.txt","nib.pdf","application/pdf","2026-11-26T00:00:00Z"))
        db().commit()
        document_id=cur.lastrowid
    response=client.get(f"/company-document/{document_id}")
    assert response.status_code==404
    assert b"must not be downloadable" not in response.data


def test_audit_media_defaults_to_dry_run_and_deletes_only_explicit_orphans(client,tmp_path):
    root=Path(flask_app.config["UPLOAD_FOLDER"])
    private=root/"private"/"company-documents"
    private.mkdir(parents=True,exist_ok=True)
    listing_orphan=root/("a"*32+".jpg")
    document_orphan=private/("b"*32+".pdf")
    unrelated=root/"do-not-delete.txt"
    private_unrelated=private/"manual-note.txt"
    listing_orphan.write_bytes(b"listing orphan")
    document_orphan.write_bytes(b"private orphan")
    unrelated.write_text("keep unrelated file")
    private_unrelated.write_text("keep private unrelated file")

    runner=flask_app.test_cli_runner()
    dry=runner.invoke(args=["audit-media"])
    assert dry.exit_code==0, dry.output
    assert "Orphan listing files: 1" in dry.output
    assert "Orphan private files: 1" in dry.output
    assert "dry-run" in dry.output
    assert listing_orphan.exists() and document_orphan.exists()

    prune=runner.invoke(args=["audit-media","--delete-orphans"])
    assert prune.exit_code==0, prune.output
    assert "Deleted orphan files: 2" in prune.output
    assert not listing_orphan.exists() and not document_orphan.exists()
    assert unrelated.exists() and private_unrelated.exists()


def test_supplier_document_exactly_5_mib_is_accepted(client):
    register(client,"Exact Limit Co","exact-limit@example.com","supplier")
    login(client,"exact-limit@example.com")
    payload=b"%PDF-"+(b"x"*(5*1024*1024-5))
    response=client.post("/supplier/verification",data={
        "_csrf":csrf(client),"document_type":"nib",
        "document":(BytesIO(payload),"exact-limit.pdf")
    },content_type="multipart/form-data",follow_redirects=True)
    assert response.status_code==200
    assert b"menunggu pemeriksaan admin" in response.data
    with flask_app.app_context():
        row=db().execute("SELECT stored_filename FROM company_verification_documents WHERE user_id=(SELECT id FROM users WHERE email='exact-limit@example.com')").fetchone()
        assert row is not None
        saved=Path(flask_app.config["UPLOAD_FOLDER"])/"private"/"company-documents"/row["stored_filename"]
        assert saved.stat().st_size==5*1024*1024

def test_supplier_document_file_limit_excludes_multipart_overhead(client):
    register(client,"Large Upload Co","large-upload@example.com","supplier")
    login(client,"large-upload@example.com")
    response=client.post("/supplier/verification",data={
        "_csrf":csrf(client),"document_type":"nib",
        "document":(BytesIO(b"x"*(5*1024*1024+1)),"oversized.pdf")
    },content_type="multipart/form-data",follow_redirects=True)
    assert response.status_code==200
    assert b"Ukuran dokumen maksimal 5 MB" in response.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM company_verification_documents").fetchone()[0]==0

def test_supplier_company_document_rejects_invalid_content_and_extensions(client):
    register(client,"Supplier Verification Co","verify@example.com","supplier")
    login(client,"verify@example.com")
    invalid_pdf=client.post("/supplier/verification",data={
        "_csrf":csrf(client),"document_type":"nib",
        "document":(BytesIO(b"not a pdf"),"nib.pdf")
    },content_type="multipart/form-data",follow_redirects=True)
    assert invalid_pdf.status_code==200
    assert b"File PDF tidak valid" in invalid_pdf.data
    invalid_ext=client.post("/supplier/verification",data={
        "_csrf":csrf(client),"document_type":"nib",
        "document":(BytesIO(b"malware"),"payload.exe")
    },content_type="multipart/form-data",follow_redirects=True)
    assert invalid_ext.status_code==200
    assert b"PDF, JPG, atau PNG" in invalid_ext.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM company_verification_documents").fetchone()[0]==0

def test_supplier_plan_entitlements_and_admin_assignment(client):
    add_admin()
    register(client,"Plan Supplier","plans@example.com","supplier")
    with flask_app.app_context():
        supplier=db().execute("SELECT id FROM users WHERE email='plans@example.com'").fetchone()
        sid=supplier["id"]
        plan=db().execute("SELECT plan_code FROM supplier_plan_assignments WHERE supplier_id=?",(sid,)).fetchone()
        assert plan is None  # Starter is the safe default until explicitly assigned.
        for i in range(10):
            add_listing("plans@example.com",category=f"Category {i}",status="pending")
    login(client,"plans@example.com")
    denied=client.post("/listing/new",data={
        "_csrf":csrf(client),"kind":"parts","deal_type":"sale","title":"Over cap part",
        "category":"Over cap","description":"Part description","location":"Bekasi",
        "price":"1000","price_unit":"per unit","availability":"available"
    },follow_redirects=True)
    assert denied.status_code==200 and b"Batas listing paket Starter" in denied.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM listings WHERE supplier_id=?",(sid,)).fetchone()[0]==10
    login(client,"admin@example.com")
    missing_note=client.post(f"/admin/supplier-plan/{sid}",data={
        "_csrf":csrf(client),"plan_code":"growth"
    },follow_redirects=True)
    assert missing_note.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM supplier_plan_assignments WHERE supplier_id=?",(sid,)).fetchone()[0]==0
    update=client.post(f"/admin/supplier-plan/{sid}",data={
        "_csrf":csrf(client),"plan_code":"growth","note":"Paket percobaan internal"
    },follow_redirects=True)
    assert update.status_code==200 and b"penetapan manual admin" in update.data
    with flask_app.app_context():
        plan=db().execute("SELECT plan_code,changed_by,note FROM supplier_plan_assignments WHERE supplier_id=?",(sid,)).fetchone()
        assert plan["plan_code"]=="growth" and plan["changed_by"] is not None
        assert plan["note"]=="Paket percobaan internal"
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='supplier_plan_changed' AND entity_id=?",(sid,)).fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND title='Paket supplier diperbarui'",(sid,)).fetchone()[0]==1
    assert client.post(f"/admin/supplier-plan/{sid}",data={
        "_csrf":csrf(client),"plan_code":"invalid"
    }).status_code==302
    with flask_app.app_context():
        assert db().execute("SELECT plan_code FROM supplier_plan_assignments WHERE supplier_id=?",(sid,)).fetchone()["plan_code"]=="growth"


def test_supplier_downgrade_preserves_existing_listings_but_blocks_new_ones(client):
    add_admin()
    register(client,"Downgrade Supplier","downgrade@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email='downgrade@example.com'").fetchone()["id"]
        for i in range(11):
            add_listing("downgrade@example.com",category=f"Existing {i}",status="approved")
    login(client,"admin@example.com")
    assigned=client.post(f"/admin/supplier-plan/{sid}",data={
        "_csrf":csrf(client),"plan_code":"growth","note":"Set Growth before downgrade regression"
    },follow_redirects=True)
    assert assigned.status_code==200
    downgraded=client.post(f"/admin/supplier-plan/{sid}",data={
        "_csrf":csrf(client),"plan_code":"starter","note":"Downgrade with existing listings"
    },follow_redirects=True)
    assert downgraded.status_code==200

    login(client,"downgrade@example.com")
    with flask_app.app_context():
        first=db().execute("SELECT id FROM listings WHERE supplier_id=? ORDER BY id LIMIT 1",(sid,)).fetchone()
        assert db().execute("SELECT COUNT(*) FROM listings WHERE supplier_id=?",(sid,)).fetchone()[0]==11
    # Downgrade must not remove or deactivate the supplier's existing listings.
    assert client.get(f"/listing/{first['id']}/edit").status_code==200
    blocked=client.post("/listing/new",data={
        "_csrf":csrf(client),"kind":"parts","deal_type":"sale","title":"New listing after downgrade",
        "category":"New part","description":"Part description","location":"Bekasi",
        "price":"1000","price_unit":"per unit","availability":"available"
    },follow_redirects=True)
    assert blocked.status_code==200 and b"Batas listing paket Starter" in blocked.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM listings WHERE supplier_id=?",(sid,)).fetchone()[0]==11

def test_listing_report_and_admin_moderation(client):
    register(client,"Supplier Reported","reported@example.com","supplier")
    listing_id=add_listing("reported@example.com",status="approved")
    register(client,"Buyer Reporter","reporter@example.com","buyer")
    login(client,"reporter@example.com")
    report=client.post(f"/listing/{listing_id}/report",data={
        "_csrf":csrf(client),"category":"incorrect_info",
        "description":"Informasi lokasi dan kondisi unit tidak sesuai dengan listing."
    },follow_redirects=True)
    assert report.status_code==200 and b"Laporan dikirim" in report.data
    with flask_app.app_context():
        row=db().execute("SELECT status,reporter_id FROM listing_reports").fetchone()
        assert row["status"]=="pending"
        assert db().execute("SELECT COUNT(*) FROM notifications WHERE title='Laporan listing baru'").fetchone()[0]>=1
    duplicate=client.post(f"/listing/{listing_id}/report",data={
        "_csrf":csrf(client),"category":"other","description":"Laporan kedua untuk listing yang sama dan masih pending."
    },follow_redirects=True)
    assert duplicate.status_code==200 and b"masih ditinjau" in duplicate.data
    add_admin()
    login(client,"admin@example.com")
    assert b"Moderasi laporan listing" in client.get("/dashboard").data
    decision=client.post("/admin/reports",data={
        "_csrf":csrf(client),"report_id":"1","status":"actioned",
        "admin_note":"Informasi telah diperiksa; listing perlu diperbaiki sebelum ditayangkan."
    },follow_redirects=True)
    assert decision.status_code==200 and b"Keputusan laporan disimpan" in decision.data
    with flask_app.app_context():
        reportrow=db().execute("SELECT status,reviewed_by FROM listing_reports WHERE id=1").fetchone()
        listing=db().execute("SELECT status FROM listings WHERE id=?",(listing_id,)).fetchone()
        assert reportrow["status"]=="actioned" and reportrow["reviewed_by"] is not None
        assert listing["status"]=="inactive"
        listing_note=db().execute("SELECT moderation_note FROM listings WHERE id=?",(listing_id,)).fetchone()["moderation_note"]
        assert "Informasi telah diperiksa" in listing_note
    closed_again=client.post("/admin/reports",data={
        "_csrf":csrf(client),"report_id":"1","status":"dismissed",
        "admin_note":"Laporan telah ditutup dan tidak dapat diproses ulang."
    },follow_redirects=True)
    assert closed_again.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='listing_report_actioned' AND entity_id=1").fetchone()[0]==1


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite PRAGMA integrity test")
def test_health_detects_foreign_key_violations(client):
    with flask_app.app_context():
        init_db()
        conn=db()
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("""INSERT INTO order_disputes(order_id,opened_by,category,description,created_at,updated_at)
            VALUES(999999,999999,'other','orphaned test row','2026-01-01','2026-01-01')""")
        conn.commit()
    response=client.get("/health")
    assert response.status_code==503
    assert response.json["status"]=="error"
    assert response.json["foreign_key_violations"]==1


def test_postgres_migration_ddl_conversion():
    from scripts.migrate_sqlite_to_postgres import convert_table_ddl, TABLE_ORDER
    ddl = """CREATE TABLE sample (
        id INTEGER PRIMARY KEY,
        amount REAL NOT NULL,
        parent_id INTEGER REFERENCES users(id),
        active INTEGER DEFAULT 1
    )"""
    converted = convert_table_ddl(ddl)
    assert "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" in converted
    assert "DOUBLE PRECISION NOT NULL" in converted
    assert "parent_id BIGINT REFERENCES users(id)" in converted
    assert "active BIGINT DEFAULT 1" in converted
    assert TABLE_ORDER[0] == "schema_migrations"
    assert TABLE_ORDER.index("users") < TABLE_ORDER.index("listings")
    assert TABLE_ORDER.index("orders") < TABLE_ORDER.index("order_disputes")
    assert len(TABLE_ORDER) == 29
    assert {
        "billing_invoices", "billing_invoice_events", "billing_payments",
        "billing_payment_reversals", "platform_commission_policies",
        "order_commission_snapshots", "commission_accruals",
        "commission_accrual_invoices",
    }.issubset(set(TABLE_ORDER))
    from app import SCHEMA
    import re
    source_tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS\s+([a-zA-Z0-9_]+)", SCHEMA))
    assert source_tables == set(TABLE_ORDER)
    assert TABLE_ORDER.index("billing_invoices") < TABLE_ORDER.index("billing_payments")
    assert TABLE_ORDER.index("platform_commission_policies") < TABLE_ORDER.index("order_commission_snapshots")
    assert TABLE_ORDER.index("commission_accruals") < TABLE_ORDER.index("commission_accrual_invoices")
    from scripts.migrate_sqlite_to_postgres import APPEND_ONLY_GUARDS, postgres_append_only_guard_ddl
    assert len(APPEND_ONLY_GUARDS) == 15
    trigger_sql = "\\n".join(postgres_append_only_guard_ddl())
    assert "LANGUAGE plpgsql AS $alathub_guard$ BEGIN" in trigger_sql
    assert "END; $alathub_guard$" in trigger_sql
    assert "ERRCODE = '23000'" in trigger_sql
    assert "MESSAGE = '" in trigger_sql
    for trigger_name, table_name, event, _message in APPEND_ONLY_GUARDS:
        assert f"CREATE TRIGGER {trigger_name} BEFORE {event} ON {table_name}" in trigger_sql
        assert f"EXECUTE FUNCTION {trigger_name}_fn()" in trigger_sql
    assert "payment reversals are append-only" in trigger_sql
    assert "billing invoice events are append-only" in trigger_sql
    assert "commission accruals cannot be deleted" in trigger_sql
    assert "commission invoice links are immutable" in trigger_sql
    assert "order milestone evidence is append-only" in trigger_sql
    assert "order milestone acknowledgements are append-only" in trigger_sql
    assert "order milestone attachments are append-only" in trigger_sql


def test_database_path_rejects_postgresql_url():
    from app import validate_database_path
    import pytest
    with pytest.raises(RuntimeError, match="PostgreSQL URL tidak boleh dipasang"):
        validate_database_path("postgresql://user:secret@localhost/alathub")
    with pytest.raises(RuntimeError, match="path file SQLite"):
        validate_database_path("mysql://localhost/alathub")
    assert validate_database_path("instance/test.sqlite3") == "instance/test.sqlite3"


def test_security_headers_and_database_path_validation(client):
    response=client.get("/")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert validate_database_path("instance/test.sqlite3") == "instance/test.sqlite3"
    with pytest.raises(RuntimeError):
        validate_database_path("postgresql://user:pass@host/db")
    with pytest.raises(RuntimeError):
        validate_database_path("")


def test_private_company_document_orphan_cleanup_when_metadata_write_fails(client, monkeypatch):
    register(client,"Supplier Cleanup Co","cleanup@example.com","supplier")
    login(client,"cleanup@example.com")
    token=csrf(client)
    def fail_execute(*args, **kwargs):
        raise sqlite3.OperationalError("simulated metadata failure")
    monkeypatch.setattr("app.db", lambda: type("BrokenDB", (), {
        "execute": fail_execute,
        "rollback": lambda self: None,
        "commit": lambda self: None
    })())
    response=client.post("/supplier/verification",data={
        "_csrf":token,"document_type":"nib",
        "document":(BytesIO(b"%PDF-1.7 test document"),"nib.pdf")
    })
    assert response.status_code == 500
    private_dir=Path(flask_app.config["UPLOAD_FOLDER"])/"private"/"company-documents"
    assert list(private_dir.glob("*")) == []


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite schema/trigger catalog test")
def test_billing_invoice_schema_and_append_only_event_history(client):
    with flask_app.app_context():
        init_db()
        conn=db()
        invoice_cols={row["name"] for row in conn.execute("PRAGMA table_info(billing_invoices)").fetchall()}
        event_cols={row["name"] for row in conn.execute("PRAGMA table_info(billing_invoice_events)").fetchall()}
        assert {"invoice_number","invoice_type","status","currency","subtotal_amount","tax_amount","total_amount","snapshot_json","external_payment_reference"} <= invoice_cols
        assert {"invoice_id","actor_id","from_status","to_status","source","external_reference","created_at"} <= event_cols
        migration=conn.execute("SELECT name FROM schema_migrations WHERE version=9").fetchone()
        assert migration and "invoice" in migration["name"]
        triggers={row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
        assert {"billing_invoice_events_no_update","billing_invoice_events_no_delete"} <= triggers


def test_admin_can_create_supplier_draft_invoice_and_audit_event(client):
    register(client,"Invoice Supplier","invoice-supplier@example.com","supplier")
    with flask_app.app_context():
        supplier=db().execute("SELECT id FROM users WHERE email=?",( "invoice-supplier@example.com",)).fetchone()
        supplier_id=supplier["id"]
    add_admin()
    login(client,"admin@example.com")
    response=client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(supplier_id),
        "invoice_type":"supplier_plan","description":"Paket supplier Growth bulan berjalan",
        "subtotal_amount":"1500000","tax_amount":"0"
    },follow_redirects=True)
    assert response.status_code==200
    assert b"Draft invoice berhasil dibuat" in response.data
    assert b"Administrasi invoice" in response.data
    with flask_app.app_context():
        invoice=db().execute("SELECT * FROM billing_invoices WHERE supplier_id=?",(supplier_id,)).fetchone()
        assert invoice["status"]=="draft"
        assert invoice["subtotal_amount"]==1500000
        assert invoice["total_amount"]==1500000
        assert invoice["invoice_number"].startswith("DRAFT-")
        event=db().execute("SELECT * FROM billing_invoice_events WHERE invoice_id=?",(invoice["id"],)).fetchone()
        assert event["to_status"]=="draft"
        assert event["source"]=="admin_manual"


def test_billing_admin_route_rejects_non_admin_and_invalid_amount(client):
    register(client,"Invoice Supplier Two","invoice-two@example.com","supplier")
    login(client,"invoice-two@example.com")
    denied=client.get("/admin/billing")
    assert denied.status_code in (302,403)
    logout=client.post("/logout",data={"_csrf":csrf(client)},follow_redirects=True)
    add_admin()
    login(client,"admin@example.com")
    response=client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":"1","invoice_type":"supplier_plan",
        "description":"Paket valid description","subtotal_amount":"-1","tax_amount":"0"
    },follow_redirects=True)
    assert response.status_code==200
    assert b"Jenis invoice, nominal, atau uraian tidak valid" in response.data


def test_supplier_invoice_page_is_scoped_to_own_company(client):
    register(client,"Invoice Owner","invoice-owner@example.com","supplier")
    with flask_app.app_context():
        owner_id=db().execute("SELECT id FROM users WHERE email=?",( "invoice-owner@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(owner_id),"invoice_type":"supplier_plan",
        "description":"Invoice paket supplier milik sendiri","subtotal_amount":"500000","tax_amount":"0"
    })
    register(client,"Different Supplier","different-supplier@example.com","supplier")
    login(client,"different-supplier@example.com")
    other=client.get("/billing/invoices")
    assert other.status_code==200
    assert b"Belum ada invoice" in other.data
    assert b"Invoice Owner" not in other.data
    client.post("/logout",data={"_csrf":csrf(client)})
    login(client,"invoice-owner@example.com")
    own=client.get("/billing/invoices")
    assert own.status_code==200
    assert b"DRAFT-" in own.data
    assert b"500,000" in own.data


def test_admin_can_void_only_draft_invoice_with_audit(client):
    register(client,"Void Invoice Supplier","void-invoice@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "void-invoice@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Draft invoice for monthly supplier plan","subtotal_amount":"300000","tax_amount":"0"
    })
    with flask_app.app_context():
        inv=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()
        invoice_id=inv["id"]
    response=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"void_draft","invoice_id":str(invoice_id)
    },follow_redirects=True)
    assert response.status_code==200
    assert b"Draft invoice dibatalkan" in response.data
    with flask_app.app_context():
        inv=db().execute("SELECT status FROM billing_invoices WHERE id=?",(invoice_id,)).fetchone()
        assert inv["status"]=="void"
        events=db().execute("SELECT from_status,to_status FROM billing_invoice_events WHERE invoice_id=? ORDER BY id",(invoice_id,)).fetchall()
        assert [(e["from_status"],e["to_status"]) for e in events]==[(None,"draft"),("draft","void")]


def test_admin_cannot_void_issued_invoice(client):
    register(client,"Issued Invoice Supplier","issued-invoice@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "issued-invoice@example.com",)).fetchone()["id"]
        now="2026-11-26T00:00:00+00:00"
        cur=db().execute("""INSERT INTO billing_invoices
            (invoice_number,supplier_id,invoice_type,status,currency,subtotal_amount,tax_amount,total_amount,snapshot_json,issued_at,created_at,updated_at)
            VALUES('INV-TEST-ISSUED',?,'supplier_plan','issued','IDR',100,0,100,'{}',?,?,?)""",(sid,now,now,now))
        iid=cur.lastrowid
        db().commit()
    add_admin()
    login(client,"admin@example.com")
    response=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"void_draft","invoice_id":str(iid)
    },follow_redirects=True)
    assert response.status_code==200
    assert b"Hanya draft yang dapat dibatalkan" in response.data
    with flask_app.app_context():
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()["status"]=="issued"


def test_draft_invoice_void_does_not_write_audit_when_status_update_is_ignored(client):
    register(client,"Concurrent Void Supplier","concurrent-void@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "concurrent-void@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Draft invoice for concurrency regression","subtotal_amount":"250000","tax_amount":"0"
    })
    with flask_app.app_context():
        invoice=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()
        invoice_id=invoice["id"]
        db().execute(f"""CREATE TRIGGER ignore_draft_void_{invoice_id}
            BEFORE UPDATE OF status ON billing_invoices
            WHEN OLD.id={invoice_id} AND OLD.status='draft' AND NEW.status='void'
            BEGIN SELECT RAISE(IGNORE); END""")
        db().commit()
    response=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"void_draft","invoice_id":str(invoice_id)
    },follow_redirects=True)
    assert response.status_code==200
    assert b"Status draft sudah berubah" in response.data
    with flask_app.app_context():
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(invoice_id,)).fetchone()["status"]=="draft"
        events=db().execute("SELECT to_status FROM billing_invoice_events WHERE invoice_id=? ORDER BY id",(invoice_id,)).fetchall()
        assert [e["to_status"] for e in events]==["draft"]
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='billing_draft_voided' AND entity_id=?",(invoice_id,)).fetchone()[0]==0


def test_admin_can_issue_draft_invoice_with_due_date_and_snapshot(client):
    register(client,"Issue Invoice Supplier","issue-invoice@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "issue-invoice@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Monthly supplier membership invoice","subtotal_amount":"1200000","tax_amount":"0"
    })
    with flask_app.app_context():
        invoice=db().execute("SELECT id,invoice_number FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()
        iid=invoice["id"]
        draft_number=invoice["invoice_number"]
    response=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"21"
    },follow_redirects=True)
    assert response.status_code==200
    assert b"Invoice komersial diterbitkan" in response.data
    with flask_app.app_context():
        invoice=db().execute("SELECT * FROM billing_invoices WHERE id=?",(iid,)).fetchone()
        assert invoice["status"]=="issued"
        assert invoice["invoice_number"].startswith("INV-")
        assert invoice["invoice_number"]!=draft_number
        assert invoice["issued_at"] and invoice["due_at"]
        snapshot=json.loads(invoice["snapshot_json"])
        assert snapshot["invoice_number"]==invoice["invoice_number"]
        assert snapshot["commercial_status"]=="issued"
        assert "bukan Faktur Pajak" in snapshot["tax_invoice_note"]
        events=db().execute("SELECT from_status,to_status FROM billing_invoice_events WHERE invoice_id=? ORDER BY id",(iid,)).fetchall()
        assert [(e["from_status"],e["to_status"]) for e in events]==[(None,"draft"),("draft","issued")]
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='billing_invoice_issued' AND entity_id=?",(iid,)).fetchone()[0]==1


def test_invoice_issue_rejects_invalid_due_days_and_non_draft(client):
    register(client,"Invalid Issue Supplier","invalid-issue@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "invalid-issue@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Invoice for invalid issue test","subtotal_amount":"200000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    bad=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"0"
    },follow_redirects=True)
    assert b"Jatuh tempo harus antara 1 sampai 90 hari" in bad.data
    with flask_app.app_context():
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()["status"]=="draft"


def test_admin_records_partial_and_full_invoice_payments_with_audit(client):
    register(client,"Payment Ledger Supplier","payment-ledger@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "payment-ledger@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Payment ledger test invoice","subtotal_amount":"1000000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    issued=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"
    },follow_redirects=True)
    assert issued.status_code==200
    first=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),"amount":"400000",
        "payment_method":"bank_transfer","external_reference":"BANK-REF-001","payment_note":"Pembayaran tahap pertama"
    },follow_redirects=True)
    assert first.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()["status"]=="partially_paid"
        assert db().execute("SELECT COALESCE(SUM(amount),0) FROM billing_payments WHERE invoice_id=?",(iid,)).fetchone()[0]==400000
    second=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),"amount":"600000",
        "payment_method":"bank_transfer","external_reference":"BANK-REF-002","payment_note":"Pelunasan"
    },follow_redirects=True)
    assert second.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()["status"]=="paid"
        assert db().execute("SELECT COUNT(*) FROM billing_payments WHERE invoice_id=?",(iid,)).fetchone()[0]==2
        statuses=db().execute("SELECT to_status FROM billing_invoice_events WHERE invoice_id=? ORDER BY id",(iid,)).fetchall()
        assert [r["to_status"] for r in statuses]==["draft","issued","partially_paid","paid"]
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='billing_payment_recorded' AND entity_id=?",(iid,)).fetchone()[0]==2


def test_invoice_payment_rejects_duplicate_reference_and_overpayment(client):
    register(client,"Payment Guard Supplier","payment-guard@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "payment-guard@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Payment guard invoice","subtotal_amount":"500000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"})
    form={"_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),"amount":"300000",
          "payment_method":"bank_transfer","external_reference":"UNIQUE-REF-1"}
    client.post("/admin/billing",data=form)
    duplicate=client.post("/admin/billing",data=form,follow_redirects=True)
    assert b"Referensi pembayaran ini sudah pernah dicatat" in duplicate.data
    excessive=client.post("/admin/billing",data={**form,"amount":"250000","external_reference":"UNIQUE-REF-2"},follow_redirects=True)
    assert b"melebihi sisa tagihan" in excessive.data
    with flask_app.app_context():
        assert db().execute("SELECT COALESCE(SUM(amount),0) FROM billing_payments WHERE invoice_id=?",(iid,)).fetchone()[0]==300000
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()["status"]=="partially_paid"


def test_supplier_invoice_page_shows_only_own_payment_history(client):
    register(client,"Invoice History Supplier","invoice-history@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "invoice-history@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Supplier invoice history","subtotal_amount":"800000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"})
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),
        "amount":"250000","payment_method":"bank_transfer","external_reference":"HISTORY-REF-01"})
    logout(client)
    login(client,"invoice-history@example.com")
    response=client.get("/billing/invoices")
    assert response.status_code==200
    assert b"Rp 250,000" in response.data
    assert b"Rp 550,000" in response.data
    assert b"HISTORY-REF-01" in response.data
    assert b"Supplier invoice history" not in response.data


def test_admin_billing_dashboard_reconciles_receivables_and_invoice_balances(client):
    register(client,"Receivables Supplier","receivables@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "receivables@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Receivables dashboard invoice","subtotal_amount":"900000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"})
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),
        "amount":"350000","payment_method":"bank_transfer","external_reference":"REC-REF-001"})
    response=client.get("/admin/billing")
    assert response.status_code==200
    assert b"Total piutang terbuka" in response.data
    assert b"Rp 550,000" in response.data
    assert b"Total invoice lunas" in response.data
    assert b"Piutang lewat jatuh tempo" in response.data


def test_invoice_payment_postings_cannot_overdraw_remaining_balance(client):
    register(client,"Payment Lock Supplier","payment-lock@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",
            ("payment-lock@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Serialized payment balance test","subtotal_amount":"1000000","tax_amount":"0"
    })
    with flask_app.app_context():
        invoice_id=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",
            (sid,)).fetchone()["id"]
    issued=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"issue_draft","invoice_id":str(invoice_id),"due_days":"14"
    },follow_redirects=True)
    assert issued.status_code==200

    first=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"record_payment","invoice_id":str(invoice_id),
        "amount":"600000","payment_method":"bank_transfer","external_reference":"LOCK-REF-001"
    },follow_redirects=True)
    assert first.status_code==200
    rejected=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"record_payment","invoice_id":str(invoice_id),
        "amount":"500000","payment_method":"bank_transfer","external_reference":"LOCK-REF-002"
    },follow_redirects=True)
    assert rejected.status_code==200
    assert b"melebihi sisa tagihan" in rejected.data

    second=client.post("/admin/billing",data={
        "_csrf":csrf(client),"action":"record_payment","invoice_id":str(invoice_id),
        "amount":"400000","payment_method":"bank_transfer","external_reference":"LOCK-REF-003"
    },follow_redirects=True)
    assert second.status_code==200
    with flask_app.app_context():
        invoice=db().execute("SELECT status FROM billing_invoices WHERE id=?",
            (invoice_id,)).fetchone()
        payments=db().execute("SELECT COALESCE(SUM(amount),0) FROM billing_payments WHERE invoice_id=?",
            (invoice_id,)).fetchone()[0]
        events=db().execute("SELECT COUNT(*) FROM billing_invoice_events WHERE invoice_id=? AND source='manual_payment'",
            (invoice_id,)).fetchone()[0]
        assert invoice["status"]=="paid"
        assert payments==1000000
        assert events==2


def test_admin_can_reverse_payment_once_and_restore_invoice_balance(client):
    register(client,"Reversal Supplier","reversal@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "reversal@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Payment reversal test","subtotal_amount":"700000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"})
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),
        "amount":"700000","payment_method":"bank_transfer","external_reference":"REVERSAL-REF-01"})
    with flask_app.app_context():
        pid=db().execute("SELECT id FROM billing_payments WHERE invoice_id=?",(iid,)).fetchone()["id"]
        assert db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()["status"]=="paid"
    response=client.post("/admin/billing",data={"_csrf":csrf(client),"action":"reverse_payment",
        "payment_id":str(pid),"reversal_reason":"Bukti transfer tidak valid dan dana tidak diterima."},follow_redirects=True)
    assert response.status_code==200
    assert b"Koreksi pembayaran dicatat sebagai reversal penuh" in response.data
    with flask_app.app_context():
        invoice=db().execute("SELECT status FROM billing_invoices WHERE id=?",(iid,)).fetchone()
        assert invoice["status"]=="issued"
        net=db().execute("""SELECT COALESCE(SUM(p.amount),0)-COALESCE(SUM(r.amount),0)
            FROM billing_payments p LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id
            WHERE p.invoice_id=?""",(iid,)).fetchone()[0]
        assert net==0
        assert db().execute("SELECT COUNT(*) FROM billing_payment_reversals WHERE payment_id=?",(pid,)).fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='billing_payment_reversed' AND entity_id=?",(pid,)).fetchone()[0]==1
        with pytest.raises(sqlite3.IntegrityError):
            db().execute("UPDATE billing_payment_reversals SET reason='changed' WHERE payment_id=?",(pid,))


def test_payment_reversal_rejects_duplicate_and_short_reason(client):
    register(client,"Reversal Guard Supplier","reversal-guard@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "reversal-guard@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Payment reversal guard","subtotal_amount":"300000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"})
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),
        "amount":"300000","payment_method":"cash","external_reference":"REVERSAL-GUARD-01"})
    with flask_app.app_context():
        pid=db().execute("SELECT id FROM billing_payments WHERE invoice_id=?",(iid,)).fetchone()["id"]
    short=client.post("/admin/billing",data={"_csrf":csrf(client),"action":"reverse_payment",
        "payment_id":str(pid),"reversal_reason":"salah"},follow_redirects=True)
    assert b"minimal 10 karakter" in short.data
    good=client.post("/admin/billing",data={"_csrf":csrf(client),"action":"reverse_payment",
        "payment_id":str(pid),"reversal_reason":"Koreksi karena pembayaran tunai tidak benar."},follow_redirects=True)
    assert good.status_code==200
    duplicate=client.post("/admin/billing",data={"_csrf":csrf(client),"action":"reverse_payment",
        "payment_id":str(pid),"reversal_reason":"Koreksi kedua yang tidak boleh diterapkan."},follow_redirects=True)
    assert b"sudah pernah dikoreksi" in duplicate.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM billing_payment_reversals WHERE payment_id=?",(pid,)).fetchone()[0]==1


def test_supplier_invoice_history_discloses_full_payment_reversal(client):
    register(client,"Supplier Reversal History","supplier-reversal-history@example.com","supplier")
    with flask_app.app_context():
        sid=db().execute("SELECT id FROM users WHERE email=?",( "supplier-reversal-history@example.com",)).fetchone()["id"]
    add_admin()
    login(client,"admin@example.com")
    client.post("/admin/billing",data={
        "_csrf":csrf(client),"supplier_id":str(sid),"invoice_type":"supplier_plan",
        "description":"Supplier reversal disclosure","subtotal_amount":"450000","tax_amount":"0"
    })
    with flask_app.app_context():
        iid=db().execute("SELECT id FROM billing_invoices WHERE supplier_id=?",(sid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"issue_draft","invoice_id":str(iid),"due_days":"14"})
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"record_payment","invoice_id":str(iid),
        "amount":"450000","payment_method":"bank_transfer","external_reference":"SUPPLIER-REVERSAL-01"})
    with flask_app.app_context():
        pid=db().execute("SELECT id FROM billing_payments WHERE invoice_id=?",(iid,)).fetchone()["id"]
    client.post("/admin/billing",data={"_csrf":csrf(client),"action":"reverse_payment","payment_id":str(pid),
        "reversal_reason":"Pembayaran tidak diterima pada rekening perusahaan."})
    logout(client)
    login(client,"supplier-reversal-history@example.com")
    response=client.get("/billing/invoices")
    assert response.status_code==200
    assert b"Rp 0" in response.data
    assert b"SUPPLIER-REVERSAL-01" in response.data
    assert b"Dikoreksi penuh" in response.data
    assert b"Pembayaran tidak diterima" in response.data


def test_commission_policy_is_admin_only_and_snapshotted_on_order_acceptance(client):
    register(client,"Commission Supplier","commission-supplier@example.com","supplier")
    add_listing("commission-supplier@example.com","Excavator","equipment","approved")
    buyer=flask_app.test_client()
    register(buyer,"Commission Buyer","commission-buyer@example.com","buyer")
    login(buyer,"commission-buyer@example.com")
    buyer.post("/rfq/new",data={"_csrf":csrf(buyer),"title":"Commission RFQ","kind":"equipment",
        "category":"Excavator","deal_type":"sale","quantity":"1","unit":"unit",
        "location":"Bekasi","specification":"Unit 20 ton"})
    login(client,"commission-supplier@example.com")
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='Commission RFQ'").fetchone()["id"]
    client.post(f"/quote/{rfq_id}",data={"_csrf":csrf(client),"price":"100000000",
        "price_unit":"total","lead_time":"14 hari","valid_until":"2099-12-31","notes":"Harga final",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"})
    assert client.get("/admin/commission").status_code==403
    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    invalid=admin.post("/admin/commission",data={"_csrf":csrf(admin),"rate_percent":"10.01",
        "reason":"Tarif uji di luar batas"})
    assert invalid.status_code==302
    admin.post("/admin/commission",data={"_csrf":csrf(admin),"rate_percent":"2.50",
        "reason":"Kebijakan komisi pilot nasional"})
    assert b"2.50%" in admin.get("/admin/commission").data
    buyer.post("/quote/1/decision/accepted",data={"_csrf":csrf(buyer)})
    with flask_app.app_context():
        order=db().execute("SELECT id FROM orders WHERE rfq_id=?",(rfq_id,)).fetchone()
        snap=db().execute("SELECT rate_bps,quoted_price,price_unit FROM order_commission_snapshots WHERE order_id=?",(order["id"],)).fetchone()
        assert snap["rate_bps"]==250
        assert snap["quoted_price"]==100000000
        assert snap["price_unit"]=="total"


def test_commission_policy_rejects_non_admin_and_missing_reason(client):
    register(client,"Commission Guard Buyer","commission-guard@example.com","buyer")
    assert client.get("/admin/commission").status_code==403
    add_admin()
    login(client,"admin@example.com")
    response=client.post("/admin/commission",data={"_csrf":csrf(client),"rate_percent":"1.25",
        "reason":"short"})
    assert response.status_code==302
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM platform_commission_policies").fetchone()[0]==0


def test_completed_order_creates_commission_accrual_for_admin_review(client):
    register(client,"Accrual Supplier","accrual-supplier@example.com","supplier")
    add_listing("accrual-supplier@example.com","Excavator","equipment","approved")
    buyer=flask_app.test_client()
    register(buyer,"Accrual Buyer","accrual-buyer@example.com","buyer")
    login(buyer,"accrual-buyer@example.com")
    buyer.post("/rfq/new",data={"_csrf":csrf(buyer),"title":"Accrual RFQ","kind":"equipment",
        "category":"Excavator","deal_type":"sale","quantity":"1","unit":"unit",
        "location":"Bekasi","specification":"Excavator 20 ton"})
    login(client,"accrual-supplier@example.com")
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='Accrual RFQ'").fetchone()["id"]
        supplier_id=db().execute("SELECT id FROM users WHERE email='accrual-supplier@example.com'").fetchone()["id"]
    client.post(f"/quote/{rfq_id}",data={"_csrf":csrf(client),"price":"100000000","price_unit":"total",
        "lead_time":"14 hari","valid_until":"2099-12-31","notes":"Harga final",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"})
    add_admin()
    admin=flask_app.test_client()
    login(admin,"admin@example.com")
    admin.post("/admin/commission",data={"_csrf":csrf(admin),"rate_percent":"2.50",
        "reason":"Tarif komisi pilot nasional"})
    buyer.post("/quote/1/decision/accepted",data={"_csrf":csrf(buyer)})
    with flask_app.app_context():
        order_id=db().execute("SELECT id FROM orders WHERE rfq_id=?",(rfq_id,)).fetchone()["id"]
        assert db().execute("SELECT COUNT(*) FROM commission_accruals WHERE order_id=?",(order_id,)).fetchone()[0]==0
    login(client,"accrual-supplier@example.com")
    for action in ("confirm","start","complete"):
        result=client.post(f"/order/{order_id}/transition/{action}",data={"_csrf":csrf(client)})
        assert result.status_code==302
    with flask_app.app_context():
        accrual=db().execute("SELECT * FROM commission_accruals WHERE order_id=?",(order_id,)).fetchone()
        assert accrual["status"]=="pending_review"
        assert accrual["basis_amount"]==100000000
        assert accrual["rate_bps"]==250
        assert accrual["commission_amount"]==2500000
        accrual_id=accrual["id"]
    assert b"Pemeriksaan akrual komisi" in admin.get("/admin/commission/accruals").data
    response=admin.post("/admin/commission/accruals",data={"_csrf":csrf(admin),"accrual_id":str(accrual_id),
        "action":"approve","review_note":"Nilai order dan bukti penyelesaian telah diperiksa."},follow_redirects=True)
    assert response.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM commission_accruals WHERE id=?",(accrual_id,)).fetchone()["status"]=="approved"
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='commission_accrual_approved'").fetchone()[0]==1
    invoice_page=admin.get("/admin/commission/invoices")
    assert invoice_page.status_code==200
    assert b"Invoice komisi" in invoice_page.data
    draft_response=admin.post("/admin/commission/invoices",data={"_csrf":csrf(admin),
        "accrual_id":str(accrual_id),"due_days":"14",
        "invoice_note":"Tagihan komisi berdasarkan order selesai dan akrual disetujui."},follow_redirects=True)
    assert draft_response.status_code==200
    with flask_app.app_context():
        invoice=db().execute("SELECT * FROM billing_invoices WHERE invoice_type='commission' AND order_id=?",(order_id,)).fetchone()
        assert invoice is not None
        assert invoice["status"]=="draft"
        assert invoice["subtotal_amount"]==2500000
        assert invoice["total_amount"]==2500000
        assert db().execute("SELECT COUNT(*) FROM commission_accrual_invoices WHERE accrual_id=?",(accrual_id,)).fetchone()[0]==1
    duplicate=admin.post("/admin/commission/invoices",data={"_csrf":csrf(admin),
        "accrual_id":str(accrual_id),"due_days":"14",
        "invoice_note":"Percobaan invoice duplikat untuk akrual yang sama."},follow_redirects=True)
    assert duplicate.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM billing_invoices WHERE invoice_type='commission' AND order_id=?",(order_id,)).fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM commission_accrual_invoices WHERE accrual_id=?",(accrual_id,)).fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM billing_invoice_events WHERE source='commission_accrual' AND invoice_id IN (SELECT invoice_id FROM commission_accrual_invoices WHERE accrual_id=?)",(accrual_id,)).fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='commission_invoice_drafted' AND entity_id IN (SELECT invoice_id FROM commission_accrual_invoices WHERE accrual_id=?)",(accrual_id,)).fetchone()[0]==1


def test_commission_accrual_rejects_duplicate_review_and_non_admin(client):
    register(client,"Accrual Access Buyer","accrual-access@example.com","buyer")
    assert client.get("/admin/commission/accruals").status_code==403
    add_admin()
    login(client,"admin@example.com")
    response=client.post("/admin/commission/accruals",data={"_csrf":csrf(client),"accrual_id":"999",
        "action":"approve","review_note":"Pemeriksaan harus gagal karena data tidak ada."})
    assert response.status_code==404


def test_login_attempt_expired_window_uses_portable_upsert(client):
    token=csrf(client)
    payload={"_csrf":token,"email":"missing@example.com","password":"WrongPass123!"}
    client.post("/login",data=payload,follow_redirects=True)
    with flask_app.app_context():
        conn=db()
        first=conn.execute(
            "SELECT attempts FROM login_attempts WHERE ip=?",
            ("127.0.0.1",),
        ).fetchone()
        assert first["attempts"] == 1
        conn.execute(
            "UPDATE login_attempts SET attempts=5,window_started=?,locked_until=NULL WHERE ip=?",
            ((datetime.now(timezone.utc)-timedelta(minutes=20)).isoformat(),"127.0.0.1"),
        )
        conn.commit()

    client.post("/login",data=payload,follow_redirects=True)
    with flask_app.app_context():
        rows=db().execute(
            "SELECT attempts,locked_until FROM login_attempts WHERE ip=?",
            ("127.0.0.1",),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["attempts"] == 1
        assert rows[0]["locked_until"] is None


def test_explicit_postgresql_backend_never_falls_back_to_sqlite():
    old_backend = flask_app.config.get("DATABASE_BACKEND", "sqlite")
    old_url = flask_app.config.get("DATABASE_URL", "")
    flask_app.config.update(DATABASE_BACKEND="postgresql", DATABASE_URL="")
    try:
        with flask_app.app_context():
            with pytest.raises(RuntimeError, match="DATABASE_URL PostgreSQL wajib diisi"):
                db()
    finally:
        flask_app.config.update(DATABASE_BACKEND=old_backend, DATABASE_URL=old_url)



def test_postgres_append_only_guard_ddl_uses_valid_dollar_quoting():
    from scripts.migrate_sqlite_to_postgres import (
        APPEND_ONLY_GUARDS,
        postgres_append_only_guard_ddl,
    )

    statements = postgres_append_only_guard_ddl()
    assert len(statements) == len(APPEND_ONLY_GUARDS) * 2
    function_ddl = statements[::2]
    assert all("LANGUAGE plpgsql AS $alathub_guard$" in statement for statement in function_ddl)
    assert all(statement.endswith("END; $alathub_guard$") for statement in function_ddl)


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_restore_bundle_replaces_database_and_uploads_with_rollback_snapshots(client,tmp_path):
    register(client,"Before Restore","before-restore@example.com","supplier")
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True,exist_ok=True)
    (upload_root/"original.jpg").write_bytes(b"original-upload")
    bundle=tmp_path/"restore-source.zip"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle","--output",str(bundle)])
    assert created.exit_code==0,created.output
    (upload_root/"original.jpg").write_bytes(b"changed-upload")
    (upload_root/"extra.txt").write_text("must disappear",encoding="utf-8")
    register(client,"After Backup","after-backup@example.com","supplier")
    refused=runner.invoke(args=["restore-bundle",str(bundle)])
    assert refused.exit_code!=0
    assert (upload_root/"extra.txt").exists()
    restored=runner.invoke(args=["restore-bundle",str(bundle),"--confirm"])
    assert restored.exit_code==0,restored.output
    assert (upload_root/"original.jpg").read_bytes()==b"original-upload"
    assert not (upload_root/"extra.txt").exists()
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM users WHERE email='before-restore@example.com'").fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM users WHERE email='after-backup@example.com'").fetchone()[0]==0
        assert db().execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    assert "Snapshot database sebelum restore:" in restored.output
    assert list(tmp_path.glob("uploads.pre-restore-bundle-*"))


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_restore_bundle_rejects_tampered_archive_without_changing_live_data(client,tmp_path):
    register(client,"Keep Live Data","keep-live@example.com","supplier")
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True,exist_ok=True)
    (upload_root/"keep.txt").write_text("keep",encoding="utf-8")
    bundle=tmp_path/"valid-source.zip"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle","--output",str(bundle)])
    assert created.exit_code==0,created.output
    tampered=tmp_path/"tampered-source.zip"
    with zipfile.ZipFile(bundle) as source,zipfile.ZipFile(tampered,"w",zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            payload=source.read(name)
            if name=="uploads/keep.txt":
                payload=b"tampered"
            target.writestr(name,payload)
    rejected=runner.invoke(args=["restore-bundle",str(tampered),"--confirm"])
    assert rejected.exit_code!=0
    assert (upload_root/"keep.txt").read_text(encoding="utf-8")=="keep"
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM users WHERE email='keep-live@example.com'").fetchone()[0]==1
    assert not list(tmp_path.glob("test.sqlite3.pre-restore-bundle-*.sqlite3"))



def test_admin_account_status_change_requires_reason_and_records_audit_and_notification(client):
    add_admin()
    register(client,"Supplier Status Co","supplier-status@example.com","supplier")
    with flask_app.app_context():
        supplier=db().execute(
            "SELECT id FROM users WHERE email='supplier-status@example.com'"
        ).fetchone()
        supplier_id=supplier["id"]

    assert login(client,"admin@example.com").status_code==200
    missing=client.post(
        f"/admin/user/{supplier_id}/toggle",
        data={"_csrf":csrf(client),"reason":"short"},
        follow_redirects=False
    )
    assert missing.status_code==302
    with flask_app.app_context():
        assert db().execute(
            "SELECT active FROM users WHERE id=?",(supplier_id,)
        ).fetchone()["active"]==1
        assert db().execute(
            "SELECT COUNT(*) FROM audit_logs WHERE entity='user' AND entity_id=? AND action LIKE 'account_%'",
            (supplier_id,)
        ).fetchone()[0]==0

    disable_reason="Dokumen perusahaan perlu klarifikasi lebih lanjut."
    disabled=client.post(
        f"/admin/user/{supplier_id}/toggle",
        data={"_csrf":csrf(client),"reason":disable_reason},
        follow_redirects=False
    )
    assert disabled.status_code==302
    with flask_app.app_context():
        assert db().execute(
            "SELECT active FROM users WHERE id=?",(supplier_id,)
        ).fetchone()["active"]==0
        event=db().execute(
            "SELECT action,detail FROM audit_logs WHERE entity='user' AND entity_id=? ORDER BY id DESC LIMIT 1",
            (supplier_id,)
        ).fetchone()
        assert event["action"]=="account_deactivated"
        assert event["detail"]==disable_reason
        notice=db().execute(
            "SELECT title,message,link FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (supplier_id,)
        ).fetchone()
        assert notice["title"]=="Status akun diperbarui"
        assert "dinonaktifkan" in notice["message"]
        assert disable_reason in notice["message"]
        assert notice["link"]=="/login"

    enable_reason="Klarifikasi dokumen telah diterima dan ditinjau."
    enabled=client.post(
        f"/admin/user/{supplier_id}/toggle",
        data={"_csrf":csrf(client),"reason":enable_reason},
        follow_redirects=False
    )
    assert enabled.status_code==302
    with flask_app.app_context():
        assert db().execute(
            "SELECT active FROM users WHERE id=?",(supplier_id,)
        ).fetchone()["active"]==1
        event=db().execute(
            "SELECT action,detail FROM audit_logs WHERE entity='user' AND entity_id=? ORDER BY id DESC LIMIT 1",
            (supplier_id,)
        ).fetchone()
        assert event["action"]=="account_activated"
        assert event["detail"]==enable_reason
    dashboard=client.get("/dashboard")
    assert dashboard.status_code==200
    assert disable_reason.encode() in dashboard.data
    assert enable_reason.encode() in dashboard.data
    assert b"Riwayat perubahan status akun" in dashboard.data



@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_verify_bundle_command_reports_valid_archive(client,tmp_path):
    register(client,"Verify Command Supplier","verify-command@example.com","supplier")
    bundle=tmp_path/"verify-command.zip"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle","--output",str(bundle)])
    assert created.exit_code==0,created.output
    verified=runner.invoke(args=["verify-bundle",str(bundle)])
    assert verified.exit_code==0,verified.output
    assert "Backup bundle VALID." in verified.output
    assert "Checksum SHA-256 dan integritas database: OK" in verified.output



@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_restore_bundle_rejects_symlink_source_before_touching_live_data(client,tmp_path):
    register(client,"Symlink Guard Supplier","symlink-guard@example.com","supplier")
    upload_root=Path(flask_app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True,exist_ok=True)
    (upload_root/"keep.txt").write_text("keep",encoding="utf-8")
    real_bundle=tmp_path/"real-bundle.zip"
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle","--output",str(real_bundle)])
    assert created.exit_code==0,created.output
    link=tmp_path/"bundle-link.zip"
    try:
        link.symlink_to(real_bundle)
    except (OSError,NotImplementedError):
        pytest.skip("Symlink creation is unavailable on this platform.")
    rejected=runner.invoke(args=["restore-bundle",str(link),"--confirm"])
    assert rejected.exit_code!=0
    assert "symlink" in rejected.output.lower()
    assert (upload_root/"keep.txt").read_text(encoding="utf-8")=="keep"
    with flask_app.app_context():
        assert db().execute(
            "SELECT COUNT(*) FROM users WHERE email='symlink-guard@example.com'"
        ).fetchone()[0]==1



def test_spare_part_listing_requires_part_number_condition_stock_and_warranty(client):
    register(client,"Parts Supplier","parts-validation@example.com","supplier")
    login(client,"parts-validation@example.com")
    base={
        "_csrf":csrf(client),"kind":"parts","deal_type":"sale",
        "title":"Hydraulic Filter","description":"Filter hydraulic untuk unit alat berat",
        "category":"Filter","location":"Bekasi, Jawa Barat",
        "price":"250000","price_unit":"per pcs","availability":"available"
    }
    incomplete=client.post("/listing/new",data=base,follow_redirects=True)
    assert incomplete.status_code==200
    with flask_app.app_context():
        assert db().execute(
            "SELECT COUNT(*) FROM listings WHERE supplier_id=(SELECT id FROM users WHERE email='parts-validation@example.com')"
        ).fetchone()[0]==0

    zero_stock={**base,"_csrf":csrf(client),"condition":"Baru","part_number":"HF-001",
                "stock":"0","warranty":"Tidak ada garansi"}
    contradictory=client.post("/listing/new",data=zero_stock,follow_redirects=True)
    assert contradictory.status_code==200
    zero_limited={**zero_stock,"_csrf":csrf(client),"availability":"limited"}
    limited=client.post("/listing/new",data=zero_limited,follow_redirects=True)
    assert limited.status_code==200
    with flask_app.app_context():
        assert db().execute(
            "SELECT COUNT(*) FROM listings WHERE supplier_id=(SELECT id FROM users WHERE email='parts-validation@example.com')"
        ).fetchone()[0]==0

    valid={**base,"_csrf":csrf(client),"condition":"Baru","part_number":"HF-001",
           "stock":"12","warranty":"Garansi 30 hari"}
    created=client.post("/listing/new",data=valid,follow_redirects=True)
    assert created.status_code==200
    with flask_app.app_context():
        listing=db().execute(
            "SELECT part_number,stock,warranty,condition,status FROM listings WHERE supplier_id=(SELECT id FROM users WHERE email='parts-validation@example.com')"
        ).fetchone()
        assert listing["part_number"]=="HF-001"
        assert listing["stock"]==12
        assert listing["warranty"]=="Garansi 30 hari"
        assert listing["condition"]=="Baru"
        assert listing["status"]=="pending"



def test_request_id_is_generated_and_returned_without_trusting_client_header(client):
    first=client.get("/",headers={"X-Request-ID":"caller-controlled-id"})
    second=client.get("/")
    first_id=first.headers.get("X-Request-ID","")
    second_id=second.headers.get("X-Request-ID","")
    assert len(first_id)==32 and all(ch in "0123456789abcdef" for ch in first_id)
    assert len(second_id)==32 and all(ch in "0123456789abcdef" for ch in second_id)
    assert first_id!="caller-controlled-id"
    assert first_id!=second_id



def test_health_detects_missing_core_schema_table(client):
    with flask_app.app_context():
        init_db()
        db().execute("DROP TABLE notifications")
        db().commit()
    response=client.get("/health")
    assert response.status_code==503
    assert response.json["status"]=="error"
    assert response.json["schema_status"]=="incomplete"
    assert "notifications" in response.json["missing_tables"]



def test_admin_listing_deactivation_requires_reason_and_preserves_moderation_note(client):
    add_admin()
    register(client,"Listing Moderation Co","listing-moderation@example.com","supplier")
    listing_id=add_listing("listing-moderation@example.com",status="approved")
    login(client,"admin@example.com")
    missing=client.post(
        f"/admin/listing/{listing_id}/inactive",
        data={"_csrf":csrf(client)},
        follow_redirects=True
    )
    assert missing.status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT status FROM listings WHERE id=?",(listing_id,)).fetchone()["status"]=="approved"
    reason="Supplier belum memberikan bukti ketersediaan unit terbaru."
    disabled=client.post(
        f"/admin/listing/{listing_id}/inactive",
        data={"_csrf":csrf(client),"reason":reason},
        follow_redirects=True
    )
    assert disabled.status_code==200
    with flask_app.app_context():
        row=db().execute("SELECT status,moderation_note FROM listings WHERE id=?",(listing_id,)).fetchone()
        assert row["status"]=="inactive"
        assert row["moderation_note"]==reason
        event=db().execute(
            "SELECT action,detail FROM audit_logs WHERE entity='listing' AND entity_id=? ORDER BY id DESC LIMIT 1",
            (listing_id,)
        ).fetchone()
        assert event["action"]=="listing_inactive"
        assert event["detail"]==reason
    reactivated=client.post(
        f"/admin/listing/{listing_id}/approved",
        data={"_csrf":csrf(client)},
        follow_redirects=True
    )
    assert reactivated.status_code==200
    with flask_app.app_context():
        row=db().execute("SELECT status,moderation_note FROM listings WHERE id=?",(listing_id,)).fetchone()
        assert row["status"]=="approved"
        assert row["moderation_note"]==""


def test_quote_commercial_breakdown_revision_and_order_snapshot(client):
    register(client,"Commercial Buyer","commercial-buyer@example.com","buyer")
    login(client,"commercial-buyer@example.com")
    client.post("/rfq/new",data={
        "_csrf":csrf(client),"title":"Spare part commercial RFQ","kind":"parts",
        "deal_type":"sale","category":"Filter","specification":"OEM filter 1R-1808",
        "quantity":"10","unit":"pcs","location":"Cikarang"
    },follow_redirects=True)
    register(flask_app.test_client(),"Commercial Supplier","commercial-supplier@example.com","supplier")
    add_listing("commercial-supplier@example.com",category="Filter",kind="parts")
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='Spare part commercial RFQ'").fetchone()["id"]
    supplier=flask_app.test_client()
    login(supplier,"commercial-supplier@example.com")
    payload={"_csrf":csrf(supplier),"price":"10000000","price_unit":"total RFQ",
        "lead_time":"3 hari","valid_until":"2099-12-31","mobilization_cost":"500000",
        "shipping_cost":"250000","tax_amount":"100000","discount_amount":"350000",
        "deposit_amount":"2000000","stock_status":"ready","available_quantity":"12",
        "part_number":"1R-1808","item_condition":"OEM baru",
        "delivery_estimate":"Dikirim ke Cikarang dalam 3 hari",
        "warranty_terms":"Garansi 3 bulan","return_terms":"Retur 7 hari jika belum dipasang",
        "exclusions":"Biaya instalasi tidak termasuk"}
    first=supplier.post(f"/quote/{rfq_id}",data=payload)
    assert first.status_code==302
    revised=dict(payload,price="11000000",shipping_cost="300000",available_quantity="8")
    second=supplier.post(f"/quote/{rfq_id}",data=revised)
    assert second.status_code==302
    with flask_app.app_context():
        quote=db().execute("SELECT * FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()
        current=json.loads(quote["commercial_terms"])
        history=db().execute("SELECT * FROM quote_revision_history WHERE quote_id=?",(quote["id"],)).fetchone()
        archived=json.loads(history["commercial_terms"])
        assert quote["price"]==11000000+500000+300000+100000-350000
        assert current["total_amount"]==quote["price"]
        assert current["price_breakdown"]["shipping_cost"]==300000
        assert current["available_quantity"]==8
        assert archived["total_amount"]==10000000+500000+250000+100000-350000
        assert archived["available_quantity"]==12
        assert archived["price_breakdown"]["shipping_cost"]==250000
    buyer=flask_app.test_client()
    login(buyer,"commercial-buyer@example.com")
    accepted=buyer.post(f"/quote/{quote['id']}/decision/accepted",data={"_csrf":csrf(buyer)})
    assert accepted.status_code==302
    with flask_app.app_context():
        order=db().execute("SELECT accepted_snapshot FROM orders WHERE quote_id=?",(quote["id"],)).fetchone()
        snapshot=json.loads(order["accepted_snapshot"])
        terms=snapshot["commercial_terms"]
        assert snapshot["price"]==quote["price"]
        assert terms["price_breakdown"]["total_amount"]==quote["price"]
        assert terms["part_number"]=="1R-1808"
        assert terms["shipping_cost"]==300000


def test_multi_item_rfq_and_per_item_quotation(client):
    buyer=client
    register(buyer,"Multi Item Buyer","multi-buyer@example.com","buyer")
    login(buyer,"multi-buyer@example.com")
    response=buyer.post("/rfq/new",data={
        "_csrf":csrf(buyer),"title":"Filter package CAT 320D","kind":"parts",
        "deal_type":"sale","category":"Filter",
        "items":"Oil filter 1R-1808 | OEM CAT 320D | 10 | pcs\nFuel filter 1R-0750 | OEM CAT 320D | 5 | pcs",
        "location":"Cikarang"
    })
    assert response.status_code==302
    with flask_app.app_context():
        rfq=db().execute("SELECT * FROM rfqs WHERE title='Filter package CAT 320D'").fetchone()
        items=rfq_items_for_row(rfq)
        assert len(items)==2 and rfq["unit"]=="line items"
    assert b"Oil filter 1R-1808" in buyer.get("/dashboard").data
    register(flask_app.test_client(),"Multi Item Supplier","multi-supplier@example.com","supplier")
    add_listing("multi-supplier@example.com",category="Filter",kind="parts")
    supplier=flask_app.test_client()
    login(supplier,"multi-supplier@example.com")
    quote_page=supplier.get(f"/quote/{rfq['id']}")
    assert quote_page.status_code==200 and b"Fuel filter 1R-0750" in quote_page.data
    payload={"_csrf":csrf(supplier),"line_item_prices":"250000\n175000","line_item_stock":"8\n3",
        "price":"0","price_unit":"per item","lead_time":"4 hari","valid_until":"2099-12-31",
        "mobilization_cost":"0","shipping_cost":"100000","tax_amount":"0",
        "discount_amount":"50000","deposit_amount":"0","stock_status":"ready",
        "available_quantity":"20","part_number":"MULTI-FILTER","item_condition":"OEM baru",
        "delivery_estimate":"Dikirim 4 hari","warranty_terms":"Garansi 3 bulan",
        "return_terms":"Retur 7 hari","exclusions":"Instalasi tidak termasuk"}
    quoted=supplier.post(f"/quote/{rfq['id']}",data=payload)
    assert quoted.status_code==302
    with flask_app.app_context():
        quote=db().execute("SELECT * FROM quotes WHERE rfq_id=?",(rfq["id"],)).fetchone()
        terms=json.loads(quote["commercial_terms"])
        assert quote["price"]==3425000
        assert len(terms["line_items"])==2
        assert terms["line_items"][0]["line_total"]==2500000
        assert terms["line_items"][1]["line_total"]==875000
        assert terms["line_items"][0]["available_quantity"]==8
        assert terms["line_items"][0]["stock_shortfall"]==2
        assert terms["line_items"][1]["available_quantity"]==3
        assert terms["line_items"][1]["stock_shortfall"]==0
        quote_id=quote["id"]
    accepted=buyer.post(f"/quote/{quote_id}/decision/accepted",data={"_csrf":csrf(buyer)})
    assert accepted.status_code==302
    with flask_app.app_context():
        order=db().execute("SELECT accepted_snapshot FROM orders WHERE quote_id=?",(quote_id,)).fetchone()
        snapshot=json.loads(order["accepted_snapshot"])
        assert len(snapshot["commercial_terms"]["line_items"])==2
        assert snapshot["commercial_terms"]["line_items"][1]["name"]=="Fuel filter 1R-0750"

def test_multi_item_rfq_rejects_mismatched_line_prices(client):
    register(client,"RFQ Buyer","rfq-buyer@example.com","buyer")
    login(client,"rfq-buyer@example.com")
    client.post("/rfq/new",data={
        "_csrf":csrf(client),"title":"Two filter types","kind":"parts","deal_type":"sale",
        "category":"Filter","items":"Oil filter | OEM | 2 | pcs\nFuel filter | OEM | 3 | pcs",
        "location":"Bekasi"
    })
    register(flask_app.test_client(),"RFQ Supplier","rfq-supplier@example.com","supplier")
    add_listing("rfq-supplier@example.com",category="Filter",kind="parts")
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='Two filter types'").fetchone()["id"]
    supplier=flask_app.test_client()
    login(supplier,"rfq-supplier@example.com")
    response=supplier.post(f"/quote/{rfq_id}",data={
        "_csrf":csrf(supplier),"line_item_prices":"100000","price":"0",
        "price_unit":"per item","lead_time":"2 hari","valid_until":"2099-12-31",
        "mobilization_cost":"0","shipping_cost":"0","tax_amount":"0","discount_amount":"0",
        "deposit_amount":"0","stock_status":"ready","available_quantity":"5",
        "delivery_estimate":"Dikirim 2 hari","warranty_terms":"Tidak ada",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada"
    })
    assert response.status_code==302
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()[0]==0

def test_quote_revision_history_is_append_only(client):
    register(client,"Revision Supplier","revision-guard@example.com","supplier")
    add_listing("revision-guard@example.com",category="Excavator",status="approved")
    register(client,"Revision Buyer","revision-buyer@example.com","buyer")
    login(client,"revision-buyer@example.com")
    rfq=client.post("/rfq/new",data={
        "_csrf":csrf(client),"title":"Revision history RFQ","kind":"equipment",
        "deal_type":"sale","category":"Excavator","specification":"20 ton",
        "quantity":"1","unit":"unit","location":"Bekasi"
    },follow_redirects=True)
    assert rfq.status_code==200
    with flask_app.app_context():
        rfq_id=db().execute("SELECT id FROM rfqs WHERE title='Revision history RFQ'").fetchone()["id"]
    supplier_client=flask_app.test_client()
    login(supplier_client,"revision-guard@example.com")
    first=supplier_client.post(f"/quote/{rfq_id}",data={
        "_csrf":csrf(supplier_client),"price":"1000000","price_unit":"total",
        "lead_time":"5 hari","valid_until":"2099-12-31",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Tidak ada garansi",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"
    })
    assert first.status_code==302
    second=supplier_client.post(f"/quote/{rfq_id}",data={
        "_csrf":csrf(supplier_client),"price":"1100000","price_unit":"total",
        "lead_time":"6 hari","valid_until":"2099-12-31",
        "delivery_estimate":"Buyer pickup","warranty_terms":"Garansi 30 hari",
        "return_terms":"Tidak berlaku","exclusions":"Tidak ada pengecualian"
    })
    assert second.status_code==302
    with flask_app.app_context():
        quote_id=db().execute("SELECT id FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchone()["id"]
        history=db().execute("SELECT revision_number,price FROM quote_revision_history WHERE quote_id=?",(quote_id,)).fetchone()
        assert history["revision_number"]==1 and history["price"]==1000000
        with pytest.raises(sqlite3.IntegrityError,match="append-only"):
            db().execute("UPDATE quote_revision_history SET price=1 WHERE quote_id=?",(quote_id,))
            db().commit()
        db().rollback()
        with pytest.raises(sqlite3.IntegrityError,match="append-only"):
            db().execute("DELETE FROM quote_revision_history WHERE quote_id=?",(quote_id,))
            db().commit()
        db().rollback()


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_audit_backups_verifies_archives_and_reports_corruption(client,tmp_path):
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle"])
    assert created.exit_code==0,created.output
    backup_dir=tmp_path/"backups"
    valid=next(backup_dir.glob("alathub-bundle-*.zip"))
    broken=backup_dir/"alathub-bundle-20200101-000001.zip"
    broken.write_bytes(b"not a zip archive")

    audited=runner.invoke(args=["audit-backups"])
    assert audited.exit_code!=0
    assert "VALID | "+valid.name in audited.output
    assert "TIDAK VALID | "+broken.name in audited.output
    assert "1 valid, 1 tidak valid" in audited.output

    broken.unlink()
    clean=runner.invoke(args=["audit-backups"])
    assert clean.exit_code==0,clean.output
    assert "1 valid, 0 tidak valid" in clean.output


@pytest.mark.skipif(os.environ.get("ALATHUB_RUN_POSTGRES_APP_TESTS") == "1", reason="SQLite-only backup/restore test")
def test_prune_backups_is_dry_run_by_default_and_keeps_latest(client,tmp_path):
    runner=flask_app.test_cli_runner()
    created=runner.invoke(args=["backup-bundle"])
    assert created.exit_code==0,created.output
    backup_dir=tmp_path/"backups"
    latest=next(backup_dir.glob("alathub-bundle-*.zip"))
    old_one=backup_dir/"alathub-bundle-20200101-000001.zip"
    old_two=backup_dir/"alathub-bundle-20200102-000002.zip"
    unrelated=backup_dir/"customer-export.zip"
    old_one.write_bytes(latest.read_bytes())
    old_two.write_bytes(latest.read_bytes())
    unrelated.write_bytes(b"not an AlatHub backup")
    os.utime(old_one,(1,1))
    os.utime(old_two,(2,2))

    dry_run=runner.invoke(args=["prune-backups","--keep-days","0","--keep-latest","1"])
    assert dry_run.exit_code==0,dry_run.output
    assert "DRY RUN" in dry_run.output
    assert old_one.exists() and old_two.exists()
    assert latest.exists()

    applied=runner.invoke(args=["prune-backups","--keep-days","0","--keep-latest","1","--apply"])
    assert applied.exit_code==0,applied.output
    assert not old_one.exists() and not old_two.exists()
    assert latest.exists()
    assert unrelated.exists()

def test_supplier_item_match_prefers_exact_part_number_and_falls_back_to_generic():
    item={"name":"Oil filter","part_number":"1R-1808","quantity":2,"unit":"pcs"}
    exact={"id":11,"part_number":"1r-1808"}
    generic={"id":12,"part_number":""}
    other={"id":13,"part_number":"1R-0750"}
    assert supplier_item_match(item,[generic,other,exact])["match_type"]=="part_number"
    assert supplier_item_match(item,[generic,other])["listing_ids"]==[12]
    assert supplier_item_match(item,[other])["matched"] is False

def test_supplier_rfq_match_summary_reports_each_line():
    rfq={"title":"Multi filter RFQ","kind":"parts","deal_type":"sale","category":"Filter","specification":"ALATHUB_RFQ_ITEMS_V1:"+json.dumps([
        {"name":"Filter A","part_number":"A-1","quantity":2,"unit":"pcs"},
        {"name":"Filter B","part_number":"B-2","quantity":3,"unit":"pcs"}]),
        "quantity":2,"unit":"line items"}
    catalog=[{"id":21,"part_number":"A-1"},{"id":22,"part_number":""}]
    summary=supplier_rfq_match_summary(rfq,catalog)
    assert summary["matched_count"]==2 and summary["total_count"]==2
    assert summary["items"][0]["match_type"]=="part_number"


def test_order_scoped_messaging_privacy_and_contact_controls(client):
    register(client,"Supplier Msg","supplier-msg@example.com","supplier")
    supplier_id=None
    with flask_app.app_context():
        supplier_id=db().execute("SELECT id FROM users WHERE email='supplier-msg@example.com'").fetchone()["id"]
    buyer=flask_app.test_client()
    register(buyer,"Buyer Msg","buyer-msg@example.com","buyer")
    outsider=flask_app.test_client()
    register(outsider,"Outsider Msg","outsider-msg@example.com","buyer")
    with flask_app.app_context():
        buyer_id=db().execute("SELECT id FROM users WHERE email='buyer-msg@example.com'").fetchone()["id"]
        now="2026-11-27T00:00:00+00:00"
        rfq=db().execute("""INSERT INTO rfqs
            (buyer_id,kind,deal_type,title,description,category,quantity,unit,location,specification,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (buyer_id,"equipment","sale","RFQ message test","test","Excavator",1,"unit","Bekasi","test","awarded",now))
        rfq_id=rfq.lastrowid
        quote=db().execute("""INSERT INTO quotes
            (rfq_id,supplier_id,price,currency,price_unit,lead_time,valid_until,notes,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (rfq_id,supplier_id,1000000,"IDR","total","3 days","2099-12-31","", "accepted",now,now))
        quote_id=quote.lastrowid
        order=db().execute("""INSERT INTO orders
            (rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?)""",
            (rfq_id,quote_id,buyer_id,supplier_id,"confirmed",now,now))
        order_id=order.lastrowid
        db().commit()
    login(buyer,"buyer-msg@example.com")
    login(client,"supplier-msg@example.com")
    login(outsider,"outsider-msg@example.com")
    url=f"/order/{order_id}/messages"
    assert outsider.get(url).status_code==403
    assert buyer.post(url,data={"_csrf":csrf(buyer),"body":"Please confirm delivery schedule for this order."},follow_redirects=True).status_code==200
    assert b"Please confirm delivery schedule" in client.get(url).data
    assert b"Please confirm delivery schedule" in buyer.get(url).data
    blocked=buyer.post(url,data={"_csrf":csrf(buyer),"body":"Please contact me at buyer-msg@example.com"},follow_redirects=True)
    assert b"buyer-msg@example.com" not in client.get(url).data
    assert b"Pesan terdeteksi berisi kontak" in blocked.data
    blocked_phone=buyer.post(url,data={"_csrf":csrf(buyer),"body":"WhatsApp saya 081234567890"},follow_redirects=True)
    assert b"Pesan terdeteksi berisi kontak" in blocked_phone.data
    obfuscated=buyer.post(url,data={"_csrf":csrf(buyer),"body":"W h a t s a p p saya, hubungi saya langsung"},follow_redirects=True)
    assert b"Pesan terdeteksi berisi kontak" in obfuscated.data
    invisible_email=buyer.post(url,data={"_csrf":csrf(buyer),"body":"email: buyer-msg@exa\\u200bmple.com"},follow_redirects=True)
    assert b"Pesan terdeteksi berisi kontak" in invisible_email.data
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM order_messages WHERE order_id=?",(order_id,)).fetchone()[0]==1
        assert db().execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND title='Pesan baru di order AlatHub'",(supplier_id,)).fetchone()[0]==1


def test_order_message_reporting_and_admin_moderation(client):
    register(client,"Supplier Abuse","supplier-abuse@example.com","supplier")
    with flask_app.app_context():
        supplier_id=db().execute("SELECT id FROM users WHERE email='supplier-abuse@example.com'").fetchone()["id"]
    buyer=flask_app.test_client()
    register(buyer,"Buyer Abuse","buyer-abuse@example.com","buyer")
    outsider=flask_app.test_client()
    register(outsider,"Outsider Abuse","outsider-abuse@example.com","buyer")
    with flask_app.app_context():
        buyer_id=db().execute("SELECT id FROM users WHERE email='buyer-abuse@example.com'").fetchone()["id"]
        now="2026-11-27T00:00:00+00:00"
        rfq=db().execute("""INSERT INTO rfqs
            (buyer_id,kind,deal_type,title,category,quantity,unit,location,specification,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (buyer_id,"equipment","sale","RFQ report test","Excavator",1,"unit","Bekasi","test","awarded",now))
        quote=db().execute("""INSERT INTO quotes
            (rfq_id,supplier_id,price,currency,price_unit,lead_time,valid_until,notes,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (rfq.lastrowid,supplier_id,1000000,"IDR","total","3 days","2099-12-31","", "accepted",now,now))
        order=db().execute("""INSERT INTO orders
            (rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?)""",
            (rfq.lastrowid,quote.lastrowid,buyer_id,supplier_id,"confirmed",now,now))
        order_id=order.lastrowid
        db().commit()
    add_admin()
    login(buyer,"buyer-abuse@example.com")
    login(client,"supplier-abuse@example.com")
    login(outsider,"outsider-abuse@example.com")
    url=f"/order/{order_id}/messages"
    client.post(url,data={"_csrf":csrf(client),"body":"Please move this deal to an external messaging app."})
    with flask_app.app_context():
        message_id=db().execute("SELECT id FROM order_messages WHERE order_id=?",(order_id,)).fetchone()["id"]
    assert buyer.post(f"{url}/{message_id}/report",data={
        "_csrf":csrf(buyer),"category":"off_platform_contact",
        "description":"Supplier requested that the buyer continue outside the platform."
    },follow_redirects=True).status_code==200
    assert outsider.post(f"{url}/{message_id}/report",data={
        "_csrf":csrf(outsider),"category":"spam",
        "description":"This report should be rejected by order authorization."
    }).status_code==403
    assert client.post(f"{url}/{message_id}/report",data={
        "_csrf":csrf(client),"category":"spam",
        "description":"A sender must not report their own message."
    }).status_code==403
    duplicate=buyer.post(f"{url}/{message_id}/report",data={
        "_csrf":csrf(buyer),"category":"spam",
        "description":"Duplicate open report must be suppressed."
    },follow_redirects=True)
    assert b"masih ditinjau" in duplicate.data
    with flask_app.app_context():
        rows=db().execute("SELECT * FROM order_message_reports WHERE message_id=?",(message_id,)).fetchall()
        assert len(rows)==1 and rows[0]["status"]=="pending"
        assert db().execute("SELECT COUNT(*) FROM notifications WHERE title='Laporan pesan order baru'").fetchone()[0]>=1
    assert buyer.get("/admin/message-reports").status_code==403
    assert outsider.get("/admin/message-reports").status_code==403
    login(client,"admin@example.com")
    assert client.get("/admin/message-reports").status_code==200
    decision=client.post("/admin/message-reports",data={
        "_csrf":csrf(client),"report_id":"1","status":"actioned",
        "admin_note":"Permintaan transaksi luar platform telah ditinjau dan ditindaklanjuti."
    },follow_redirects=True)
    assert decision.status_code==200 and b"Keputusan moderasi pesan disimpan" in decision.data
    with flask_app.app_context():
        row=db().execute("SELECT status,reviewed_by FROM order_message_reports WHERE id=1").fetchone()
        assert row["status"]=="actioned" and row["reviewed_by"] is not None
        assert db().execute("SELECT COUNT(*) FROM audit_logs WHERE action='order_message_report_actioned' AND entity_id=1").fetchone()[0]==1


def test_completed_order_mutual_reviews_are_private_and_one_time(client):
    register(client,"Review Supplier","review-supplier@example.com","supplier")
    supplier_id=flask_app.test_client()
    login(supplier_id,"review-supplier@example.com")
    with flask_app.app_context():
        supplier_user_id=db().execute("SELECT id FROM users WHERE email='review-supplier@example.com'").fetchone()["id"]
    buyer=flask_app.test_client()
    register(buyer,"Review Buyer","review-buyer@example.com","buyer")
    outsider=flask_app.test_client()
    register(outsider,"Review Outsider","review-outsider@example.com","buyer")
    with flask_app.app_context():
        buyer_id=db().execute("SELECT id FROM users WHERE email='review-buyer@example.com'").fetchone()["id"]
        now="2026-11-27T00:00:00+00:00"
        rfq=db().execute("""INSERT INTO rfqs
            (buyer_id,kind,deal_type,title,category,quantity,unit,location,specification,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (buyer_id,"equipment","sale","Completed review RFQ","Excavator",1,"unit","Bekasi","test","awarded",now))
        quote=db().execute("""INSERT INTO quotes
            (rfq_id,supplier_id,price,currency,price_unit,lead_time,valid_until,notes,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (rfq.lastrowid,supplier_user_id,"1000000","IDR","total","3 days","2099-12-31","", "accepted",now,now))
        order=db().execute("""INSERT INTO orders
            (rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?)""",
            (rfq.lastrowid,quote.lastrowid,buyer_id,supplier_user_id,"completed",now,now))
        order_id=order.lastrowid
        db().commit()
    login(buyer,"review-buyer@example.com")
    login(outsider,"review-outsider@example.com")
    endpoint=f"/order/{order_id}/review"
    payload={"_csrf":csrf(buyer),"punctuality":"5","quality":"4","communication":"5","comment":"Unit diterima sesuai spesifikasi dan jadwal."}
    with flask_app.app_context():
        db().execute("UPDATE orders SET status='in_progress' WHERE id=?",(order_id,))
        db().commit()
    assert buyer.post(endpoint,data=payload).status_code==409
    with flask_app.app_context():
        db().execute("UPDATE orders SET status='completed' WHERE id=?",(order_id,))
        db().commit()
    assert outsider.post(endpoint,data=payload).status_code==403
    assert buyer.post(endpoint,data=payload,follow_redirects=True).status_code==200
    duplicate=buyer.post(endpoint,data=payload,follow_redirects=True)
    assert b"sudah memberikan penilaian" in duplicate.data
    blocked=buyer.post(endpoint,data={**payload,"comment":"Hubungi saya via WA di 081234567890"},follow_redirects=True)
    assert b"tidak boleh memuat nomor kontak" in blocked.data
    with flask_app.app_context():
        rows=db().execute("SELECT * FROM order_reviews WHERE order_id=?",(order_id,)).fetchall()
        assert len(rows)==1
        assert rows[0]["reviewer_id"]==buyer_id and rows[0]["reviewee_id"]==supplier_user_id
    supplier=flask_app.test_client()
    login(supplier,"review-supplier@example.com")
    supplier_payload={"_csrf":csrf(supplier),"punctuality":"4","quality":"5","communication":"4","comment":"Pembayaran dan koordinasi berjalan baik."}
    assert supplier.post(endpoint,data=supplier_payload,follow_redirects=True).status_code==200
    with flask_app.app_context():
        assert db().execute("SELECT COUNT(*) FROM order_reviews WHERE order_id=?",(order_id,)).fetchone()[0]==2


def test_order_milestone_evidence_buyer_acknowledgement_and_dispute(client):
    register(client,"Milestone Supplier","milestone-supplier@example.com","supplier")
    supplier=flask_app.test_client()
    login(supplier,"milestone-supplier@example.com")
    buyer=flask_app.test_client()
    register(buyer,"Milestone Buyer","milestone-buyer@example.com","buyer")
    login(buyer,"milestone-buyer@example.com")
    outsider=flask_app.test_client()
    register(outsider,"Milestone Outsider","milestone-outsider@example.com","buyer")
    login(outsider,"milestone-outsider@example.com")
    with flask_app.app_context():
        supplier_id=db().execute("SELECT id FROM users WHERE email='milestone-supplier@example.com'").fetchone()["id"]
        buyer_id=db().execute("SELECT id FROM users WHERE email='milestone-buyer@example.com'").fetchone()["id"]
        now="2026-11-27T00:00:00+00:00"
        rfq=db().execute("""INSERT INTO rfqs
            (buyer_id,kind,deal_type,title,category,quantity,unit,location,specification,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (buyer_id,"equipment","sale","Milestone RFQ","Excavator",1,"unit","Bekasi","test","awarded",now))
        quote=db().execute("""INSERT INTO quotes
            (rfq_id,supplier_id,price,currency,price_unit,lead_time,valid_until,notes,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (rfq.lastrowid,supplier_id,"1000000","IDR","total","3 days","2099-12-31","", "accepted",now,now))
        order=db().execute("""INSERT INTO orders
            (rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?)""",
            (rfq.lastrowid,quote.lastrowid,buyer_id,supplier_id,"in_progress",now,now))
        order_id=order.lastrowid
        db().commit()
    endpoint=f"/order/{order_id}/milestones"
    payload={"_csrf":csrf(supplier),"stage":"dispatch","note":"Unit telah diberangkatkan menuju lokasi proyek sesuai jadwal yang disepakati.","reference_code":"SJ-ALH-001"}
    assert outsider.post(endpoint,data=payload).status_code==403
    assert supplier.post(endpoint,data=payload,follow_redirects=True).status_code==200
    with flask_app.app_context():
        milestone_id=db().execute("SELECT id FROM order_milestones WHERE order_id=?",(order_id,)).fetchone()["id"]
    from io import BytesIO
    upload_url=f"/order/{order_id}/milestones/{milestone_id}/attachments"
    pdf=b"%PDF-1.4\\n% AlatHub private evidence\\n"
    uploaded=supplier.post(upload_url,data={"_csrf":csrf(supplier),"document":(BytesIO(pdf),"surat-jalan.pdf")},content_type="multipart/form-data",follow_redirects=True)
    assert uploaded.status_code==200
    with flask_app.app_context():
        attachment_id=db().execute("SELECT id FROM order_milestone_attachments WHERE milestone_id=?",(milestone_id,)).fetchone()["id"]
    download_url=f"/order/{order_id}/milestones/attachments/{attachment_id}"
    assert buyer.get(download_url).status_code==200
    assert outsider.get(download_url).status_code==403
    ack=f"/order/{order_id}/milestones/{milestone_id}/acknowledge"
    buyer_payload={"_csrf":csrf(buyer),"decision":"accepted","note":"Bukti pengiriman telah diperiksa dan diterima."}
    assert outsider.post(ack,data=buyer_payload).status_code==403
    assert buyer.post(ack,data=buyer_payload,follow_redirects=True).status_code==200
    assert buyer.post(ack,data=buyer_payload).status_code==409
    with flask_app.app_context():
        with pytest.raises(sqlite3.IntegrityError):
            db().execute("UPDATE order_milestones SET note='tampered' WHERE id=?",(milestone_id,))
        db().rollback()
        with pytest.raises(sqlite3.IntegrityError):
            db().execute("UPDATE order_milestone_attachments SET original_filename='changed.pdf' WHERE id=?",(attachment_id,))
        db().rollback()
    second={**payload,"_csrf":csrf(supplier),"stage":"arrival","reference_code":"BA-ALH-002"}
    assert supplier.post(endpoint,data=second,follow_redirects=True).status_code==200
    with flask_app.app_context():
        second_id=db().execute("SELECT id FROM order_milestones WHERE order_id=? AND stage='arrival'",(order_id,)).fetchone()["id"]
    rejected={"_csrf":csrf(buyer),"decision":"rejected","note":"Unit belum tiba di titik serah terima yang tercantum pada kontrak."}
    assert buyer.post(f"/order/{order_id}/milestones/{second_id}/acknowledge",data=rejected,follow_redirects=True).status_code==200
    with flask_app.app_context():
        dispute=db().execute("SELECT category,status FROM order_disputes WHERE order_id=?",(order_id,)).fetchone()
        assert dispute["category"]=="delivery" and dispute["status"]=="open"
        assert db().execute("SELECT COUNT(*) FROM order_milestone_acknowledgements WHERE order_id=?",(order_id,)).fetchone()[0]==2
