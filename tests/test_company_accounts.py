import re
from datetime import datetime, timezone, timedelta

import pytest

import app as alathub
from app import app as flask_app, db


@pytest.fixture()
def client(tmp_path):
    old_config=dict(flask_app.config)
    database_path=str(tmp_path/"company_accounts.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="company-test-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path/"uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        with flask_app.test_client() as test_client:
            yield test_client
    finally:
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)


def csrf(client):
    client.get("/register")
    with client.session_transaction() as session:
        return session["_csrf"]


def register(client,email,company,role="buyer"):
    return client.post("/register",data={
        "_csrf":csrf(client),
        "email":email,
        "company":company,
        "phone":"+6281234567890",
        "role":role,
        "password":"StrongPass123!",
    },follow_redirects=True)


def login(client,email):
    return client.post("/login",data={
        "_csrf":csrf(client),
        "email":email,
        "password":"StrongPass123!",
    },follow_redirects=True)


def test_registration_creates_isolated_company_owner_membership(client):
    register(client,"owner-one@example.com","PT Nama Sama","buyer")
    register(client,"owner-two@example.com","PT Nama Sama","buyer")
    with flask_app.app_context():
        rows=db().execute(
            """SELECT u.email,c.id AS company_id,m.role
               FROM users u JOIN company_memberships m ON m.user_id=u.id
               JOIN companies c ON c.id=m.company_id
               WHERE u.email IN (?,?) ORDER BY u.email""",
            ("owner-one@example.com","owner-two@example.com")
        ).fetchall()
        assert len(rows)==2
        assert rows[0]["company_id"] != rows[1]["company_id"]
        assert {row["role"] for row in rows}=={"owner"}


def test_company_invitation_creates_member_with_scoped_role(client):
    register(client,"owner@example.com","PT Kontraktor Utama","buyer")
    login(client,"owner@example.com")
    response=client.post("/company/invitations",data={
        "_csrf":csrf(client),
        "email":"staff@example.com",
        "role":"procurement_staff",
    })
    assert response.status_code==200
    match=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",response.data)
    assert match
    token=match.group(1).decode("ascii")
    assert client.get("/company").status_code==200

    client.post("/logout",data={"_csrf":csrf(client)})
    assert client.get(f"/company/invitations/{token}").status_code==200
    accepted=client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),
        "phone":"+6281234567891",
        "password":"StrongPass123!",
    },follow_redirects=True)
    assert accepted.status_code==200
    assert b"berhasil bergabung" in accepted.data.lower()

    with flask_app.app_context():
        member=db().execute(
            """SELECT u.email,u.role,m.role AS membership_role,c.legal_name
               FROM users u JOIN company_memberships m ON m.user_id=u.id
               JOIN companies c ON c.id=m.company_id WHERE u.email=?""",
            ("staff@example.com",)
        ).fetchone()
        assert member["role"]=="buyer"
        assert member["membership_role"]=="procurement_staff"
        assert member["legal_name"]=="PT Kontraktor Utama"


def test_invitation_cannot_be_accepted_twice(client):
    register(client,"owner@example.com","PT Supplier Utama","supplier")
    login(client,"owner@example.com")
    response=client.post("/company/invitations",data={
        "_csrf":csrf(client),
        "email":"staff@example.com",
        "role":"supplier_staff",
    })
    match=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",response.data)
    assert match
    token=match.group(1).decode("ascii")
    client.post("/logout",data={"_csrf":csrf(client)})
    first=client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),"phone":"+6281234567892","password":"StrongPass123!"
    },follow_redirects=True)
    assert first.status_code==200
    second=client.get(f"/company/invitations/{token}")
    assert second.status_code==404


def test_company_member_sees_company_rfq_and_suspension_revokes_access(client):
    register(client,"owner-scope@example.com","PT Shared Procurement","buyer")
    login(client,"owner-scope@example.com")
    invite=client.post("/company/invitations",data={
        "_csrf":csrf(client),
        "email":"staff-scope@example.com",
        "role":"procurement_staff",
    })
    match=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",invite.data)
    assert match
    token=match.group(1).decode("ascii")
    client.post("/logout",data={"_csrf":csrf(client)})
    client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),
        "phone":"+6281234567893",
        "password":"StrongPass123!",
    },follow_redirects=True)

    with flask_app.app_context():
        owner_id=db().execute("SELECT id FROM users WHERE email=?",("owner-scope@example.com",)).fetchone()["id"]
        staff_id=db().execute("SELECT id FROM users WHERE email=?",("staff-scope@example.com",)).fetchone()["id"]
        now=datetime.now(timezone.utc).isoformat()
        db().execute(
            """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
               quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (owner_id,"RFQ COMPANY SHARED","parts","sale","Filter","OEM",
             10,"pcs","Bekasi",now),
        )
        db().commit()
        assert alathub.same_company_member(owner_id,staff_id)

    assert b"RFQ COMPANY SHARED" in client.get("/dashboard").data
    assert client.get("/rfq/new").status_code==200
    with flask_app.app_context():
        staff_membership=db().execute(
            "SELECT id FROM company_memberships WHERE user_id=?",(staff_id,)
        ).fetchone()["id"]
        db().execute(
            "UPDATE company_memberships SET status='suspended' WHERE id=?",
            (staff_membership,),
        )
        db().commit()
        assert not alathub.same_company_member(owner_id,staff_id)
    assert client.get("/dashboard").status_code==403


def test_owner_can_change_member_role_suspend_and_revoke_invitation(client):
    register(client,"owner-controls@example.com","PT Controls","supplier")
    login(client,"owner-controls@example.com")
    invite=client.post("/company/invitations",data={
        "_csrf":csrf(client),
        "email":"staff-controls@example.com",
        "role":"supplier_staff",
    })
    token_match=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",invite.data)
    assert token_match
    token=token_match.group(1).decode("ascii")
    client.post("/logout",data={"_csrf":csrf(client)})
    client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),
        "phone":"+6281234567894",
        "password":"StrongPass123!",
    },follow_redirects=True)
    client.post("/logout",data={"_csrf":csrf(client)})
    login(client,"owner-controls@example.com")

    with flask_app.app_context():
        staff_id=db().execute(
            "SELECT id FROM users WHERE email=?",("staff-controls@example.com",)
        ).fetchone()["id"]
    changed=client.post(f"/company/members/{staff_id}/role",data={
        "_csrf":csrf(client),
        "role":"supplier_manager",
    },follow_redirects=True)
    assert changed.status_code==200
    with flask_app.app_context():
        role=db().execute(
            "SELECT role FROM company_memberships WHERE user_id=?",(staff_id,)
        ).fetchone()["role"]
        assert role=="supplier_manager"

    suspended=client.post(f"/company/members/{staff_id}/status",data={
        "_csrf":csrf(client),
        "status":"suspended",
    },follow_redirects=True)
    assert suspended.status_code==200
    with flask_app.app_context():
        status=db().execute(
            "SELECT status FROM company_memberships WHERE user_id=?",(staff_id,)
        ).fetchone()["status"]
        assert status=="suspended"

    second=client.post("/company/invitations",data={
        "_csrf":csrf(client),
        "email":"another-staff@example.com",
        "role":"supplier_staff",
    })
    second_token=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",second.data).group(1).decode("ascii")
    company_page=client.get("/company")
    invitation_id=int(re.search(rb"/company/invitations/(\d+)/resend",company_page.data).group(1))
    resent=client.post(f"/company/invitations/{invitation_id}/resend",data={
        "_csrf":csrf(client),
    })
    new_token=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",resent.data).group(1).decode("ascii")
    assert client.get(f"/company/invitations/{second_token}").status_code==404
    assert client.get(f"/company/invitations/{new_token}").status_code==200
    company_page=client.get("/company")
    new_invitation_id=int(re.search(rb"/company/invitations/(\d+)/revoke",company_page.data).group(1))
    revoked=client.post(f"/company/invitations/{new_invitation_id}/revoke",data={
        "_csrf":csrf(client),
    },follow_redirects=True)
    assert revoked.status_code==200
    assert client.get(f"/company/invitations/{new_token}").status_code==404


def test_supplier_company_can_hold_only_one_quote_claim_per_rfq(client):
    register(client,"buyer-claims@example.com","PT Buyer Claims","buyer")
    register(client,"supplier-claims@example.com","PT Supplier Claims","supplier")
    login(client,"supplier-claims@example.com")
    invitation=client.post("/company/invitations",data={
        "_csrf":csrf(client),
        "email":"supplier-staff-claims@example.com",
        "role":"supplier_staff",
    })
    token=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",invitation.data).group(1).decode("ascii")
    client.post("/logout",data={"_csrf":csrf(client)})
    client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),
        "phone":"+6281234567896",
        "password":"StrongPass123!",
    },follow_redirects=True)

    with flask_app.app_context():
        buyer_id=db().execute("SELECT id FROM users WHERE email=?",("buyer-claims@example.com",)).fetchone()["id"]
        owner_id=db().execute("SELECT id FROM users WHERE email=?",("supplier-claims@example.com",)).fetchone()["id"]
        staff_id=db().execute("SELECT id FROM users WHERE email=?",("supplier-staff-claims@example.com",)).fetchone()["id"]
        company_id=db().execute("SELECT company_id FROM company_memberships WHERE user_id=?",(owner_id,)).fetchone()["company_id"]
        now=datetime.now(timezone.utc).isoformat()
        rfq_id=db().execute(
            """INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,
               quantity,unit,location,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (buyer_id,"RFQ single supplier quote","parts","sale","Filter","OEM",1,"pcs","Bekasi",now),
        ).lastrowid
        quote_one=db().execute(
            """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
               notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            (rfq_id,owner_id,100000,"total","3 days","2030-01-01","",now,now),
        ).lastrowid
        quote_two=db().execute(
            """INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,
               notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            (rfq_id,staff_id,110000,"total","4 days","2030-01-01","",now,now),
        ).lastrowid
        db().execute(
            """INSERT INTO company_rfq_quote_claims(company_id,rfq_id,quote_id,supplier_id,created_at)
               VALUES(?,?,?,?,?)""",
            (company_id,rfq_id,quote_one,owner_id,now),
        )
        with pytest.raises(Exception):
            db().execute(
                """INSERT INTO company_rfq_quote_claims(company_id,rfq_id,quote_id,supplier_id,created_at)
                   VALUES(?,?,?,?,?)""",
                (company_id,rfq_id,quote_two,staff_id,now),
            )
        db().rollback()

def test_owner_transfer_is_audited_and_preserves_one_owner(client):
    register(client,"owner-transfer@example.com","PT Owner Transfer","buyer")
    login(client,"owner-transfer@example.com")
    invitation=client.post("/company/invitations",data={
        "_csrf":csrf(client),"email":"new-owner@example.com","role":"procurement_manager",
    })
    token=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",invitation.data).group(1).decode("ascii")
    client.post("/logout",data={"_csrf":csrf(client)})
    client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),"phone":"+6281234567897","password":"StrongPass123!",
    },follow_redirects=True)
    client.post("/logout",data={"_csrf":csrf(client)})
    login(client,"owner-transfer@example.com")
    with flask_app.app_context():
        new_owner_id=db().execute("SELECT id FROM users WHERE email=?",("new-owner@example.com",)).fetchone()["id"]
    response=client.post("/company/transfer-owner",data={
        "_csrf":csrf(client),"target_user_id":str(new_owner_id),"confirmation":"TRANSFER",
    },follow_redirects=True)
    assert response.status_code==200
    with flask_app.app_context():
        roles=db().execute(
            """SELECT u.email,m.role FROM company_memberships m
               JOIN users u ON u.id=m.user_id
               WHERE u.email IN (?,?) ORDER BY u.email""",
            ("owner-transfer@example.com","new-owner@example.com"),
        ).fetchall()
        assert {row["email"]:row["role"] for row in roles}=={
            "owner-transfer@example.com":"company_admin","new-owner@example.com":"owner",
        }
        assert db().execute(
            "SELECT COUNT(*) FROM company_audit_events WHERE event_type='company_owner_transferred'"
        ).fetchone()[0]==1

def test_only_company_admin_roles_can_change_canonical_company_name(client):
    register(client,"owner-name@example.com","PT Old Legal Name","buyer")
    login(client,"owner-name@example.com")
    invitation=client.post("/company/invitations",data={
        "_csrf":csrf(client),"email":"staff-name@example.com","role":"procurement_staff",
    })
    token=re.search(rb"/company/invitations/([A-Za-z0-9_-]{32,128})",invitation.data).group(1).decode("ascii")
    client.post("/logout",data={"_csrf":csrf(client)})
    client.post(f"/company/invitations/{token}",data={
        "_csrf":csrf(client),"phone":"+6281234567898","password":"StrongPass123!",
    },follow_redirects=True)
    client.post("/logout",data={"_csrf":csrf(client)})
    login(client,"owner-name@example.com")
    updated=client.post("/profile",data={
        "_csrf":csrf(client),"company":"PT New Legal Name","phone":"+6281234567890",
    },follow_redirects=True)
    assert updated.status_code==200
    client.post("/logout",data={"_csrf":csrf(client)})
    login(client,"staff-name@example.com")
    denied_edit=client.post("/profile",data={
        "_csrf":csrf(client),"company":"PT Unauthorized Name","phone":"+6281234567899",
    },follow_redirects=True)
    assert denied_edit.status_code==200
    with flask_app.app_context():
        company=db().execute("SELECT legal_name FROM companies").fetchone()["legal_name"]
        names=db().execute("SELECT DISTINCT company FROM users WHERE role='buyer'").fetchall()
        assert company=="PT New Legal Name"
        assert {row["company"] for row in names}=={"PT New Legal Name"}
