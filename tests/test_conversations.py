import re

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


def test_contact_sharing_patterns_flag_contacts_but_not_part_numbers():
    assert alathub.contact_sharing_reason("Hubungi saya 0812-3456-7890") == "phone_number"
    assert alathub.contact_sharing_reason("email: procurement@example.co.id") == "email"
    assert alathub.contact_sharing_reason("chat di wa.me/6281234567890") == "external_link"
    assert alathub.contact_sharing_reason("Part number 1R-1808 untuk CAT 320D") is None
    assert alathub.contact_sharing_reason("Harga 12.500.000 IDR untuk 10 unit") is None


def test_rfq_conversation_is_scoped_and_blocked_contact_is_not_stored(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "conversation.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="conversation-test-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        supplier = flask_app.test_client()
        outsider = flask_app.test_client()
        _register(buyer, "buyer@example.com", "PT Buyer", "buyer")
        _register(supplier, "supplier@example.com", "PT Supplier", "supplier")
        _register(outsider, "outsider@example.com", "PT Outsider", "supplier")

        with flask_app.app_context():
            buyer_id = db().execute("SELECT id FROM users WHERE email=?", ("buyer@example.com",)).fetchone()["id"]
            supplier_id = db().execute("SELECT id FROM users WHERE email=?", ("supplier@example.com",)).fetchone()["id"]
            now = "2026-11-27T00:00:00+00:00"
            rfq_id = db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id, "Filter excavator", "parts", "sale", "Filter", "OEM",
                 10, "pcs", "Bekasi", now),
            ).lastrowid
            db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id, supplier_id, 100000, "total", "3 hari", "2026-12-31",
                 "", now, now),
            )
            db().commit()

        _login(buyer, "buyer@example.com")
        thread = f"/conversation/rfq/{rfq_id}/{supplier_id}"
        assert buyer.get(thread).status_code == 200

        blocked = buyer.post(thread, data={
            "_csrf": _csrf(buyer, thread),
            "body": "Silakan hubungi saya 0812-3456-7890 untuk lanjut.",
        }, follow_redirects=True)
        assert b"tidak dikirim" in blocked.data.lower()

        sent = buyer.post(thread, data={
            "_csrf": _csrf(buyer, thread),
            "body": "Mohon konfirmasi part number 1R-1808 dan estimasi pengiriman.",
        }, follow_redirects=True)
        assert sent.status_code == 200
        assert b"1R-1808" in sent.data

        visit = buyer.post(thread, data={
            "_csrf": _csrf(buyer, thread),
            "action": "site_visit",
            "visit_location": "Site proyek Bekasi - Gate utama",
            "scheduled_at": "2030-05-10T10:00",
            "visit_purpose": "Inspeksi fisik unit dan pemeriksaan kecocokan part number.",
        }, follow_redirects=True)
        assert visit.status_code == 200
        assert b"USULAN KUNJUNGAN" in visit.data or b"SCHEDULED" in visit.data

        _login(supplier, "supplier@example.com")
        assert supplier.get(thread).status_code == 200

        _login(outsider, "outsider@example.com")
        assert outsider.get(thread).status_code == 404

        with flask_app.app_context():
            messages = db().execute(
                "SELECT body FROM conversation_messages WHERE scope_type='rfq' AND scope_id=?",
                (rfq_id,),
            ).fetchall()
            moderation = db().execute(
                "SELECT reason_code FROM conversation_moderation_events WHERE scope_type='rfq' AND scope_id=?",
                (rfq_id,),
            ).fetchall()
            assert len(messages) == 1
            assert "0812-3456-7890" not in messages[0]["body"]
            assert [row["reason_code"] for row in moderation] == ["phone_number"]
            moderation_audit = db().execute(
                "SELECT context_type,reason_code FROM contact_moderation_events WHERE context_type='conversation' AND context_id=?",
                (rfq_id,),
            ).fetchall()
            assert len(moderation_audit) == 1
            assert moderation_audit[0]["reason_code"] == "phone_number"
            visits = db().execute(
                "SELECT location,status,purpose FROM site_visits WHERE scope_type='rfq' AND scope_id=?",
                (rfq_id,),
            ).fetchall()
            assert len(visits) == 1
            assert visits[0]["status"] == "scheduled"
            assert visits[0]["location"] == "Site proyek Bekasi - Gate utama"
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)


def test_active_company_buyer_member_can_access_company_rfq_thread(tmp_path):
    old_config=dict(flask_app.config)
    database_path=str(tmp_path/"conversation_company.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="conversation-company-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path/"uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        owner=flask_app.test_client()
        staff=flask_app.test_client()
        supplier=flask_app.test_client()
        outsider=flask_app.test_client()
        _register(owner,"buyer-owner@example.com","PT Buyer Team","buyer")
        _register(supplier,"supplier-team@example.com","PT Supplier Team","supplier")
        _register(outsider,"other-buyer@example.com","PT Other Buyer","buyer")

        _login(owner,"buyer-owner@example.com")
        invitation=owner.post("/company/invitations",data={
            "_csrf":_csrf(owner,"/company"),
            "email":"buyer-staff@example.com",
            "role":"procurement_staff",
        })
        import re
        match=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",invitation.data)
        assert match
        token=match.group(1).decode("ascii")
        owner.post("/logout",data={"_csrf":_csrf(owner,"/company")})

        staff.get(f"/company/invitations/{token}")
        accepted=staff.post(f"/company/invitations/{token}",data={
            "_csrf":_csrf(staff,f"/company/invitations/{token}"),
            "phone":"+6281234567895",
            "password":"StrongPass123!",
        },follow_redirects=True)
        assert accepted.status_code==200

        with flask_app.app_context():
            buyer_id=db().execute("SELECT id FROM users WHERE email=?",("buyer-owner@example.com",)).fetchone()["id"]
            supplier_id=db().execute("SELECT id FROM users WHERE email=?",("supplier-team@example.com",)).fetchone()["id"]
            now="2026-11-27T00:00:00+00:00"
            rfq_id=db().execute(
                """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
                   quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (buyer_id,"Shared company RFQ","parts","sale","Filter","OEM",2,"pcs","Bekasi",now),
            ).lastrowid
            db().execute(
                """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
                   notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (rfq_id,supplier_id,100000,"total","3 days","2030-01-01","",now,now),
            )
            db().commit()

        thread=f"/conversation/rfq/{rfq_id}/{supplier_id}"
        assert staff.get(thread).status_code==200
        posted=staff.post(thread,data={
            "_csrf":_csrf(staff,thread),
            "action":"message",
            "body":"Mohon konfirmasi ketersediaan filter dan lead time.",
        },follow_redirects=True)
        assert posted.status_code==200
        _login(outsider,"other-buyer@example.com")
        assert outsider.get(thread).status_code==404
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)
