from datetime import date, datetime, timedelta, timezone
import pytest

from app import Company, EmailOutbox, RFQ, RFQInvitation, RFQSiteVisit, User, create_app, db


@pytest.fixture()
def site_visit_context():
    app = create_app({
        "TESTING": True, "SECRET_KEY": "site-visit-test",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False, "RATELIMIT_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        buyer_company = Company(name="Buyer Visit Co", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier_company = Company(name="Supplier Visit Co", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        outsider_company = Company(name="Outsider Visit Co", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        db.session.add_all([buyer_company, supplier_company, outsider_company])
        db.session.flush()
        buyer = User(email="buyer-visit@test.invalid", role="buyer",
            company_id=buyer_company.id)
        supplier = User(email="supplier-visit@test.invalid", role="supplier",
            company_id=supplier_company.id)
        supplier_member = User(email="supplier-ops@test.invalid", role="supplier",
            company_id=supplier_company.id)
        inactive_supplier_member = User(email="supplier-former@test.invalid", role="supplier",
            company_id=supplier_company.id, company_member_active=False)
        outsider = User(email="outsider-visit@test.invalid", role="supplier",
            company_id=outsider_company.id)
        for user in (buyer, supplier, supplier_member, inactive_supplier_member, outsider):
            user.set_password("test-password-long-enough")
        rfq = RFQ(buyer_company_id=buyer_company.id, title="Site visit RFQ",
            category="Excavator", description="Visit scope", quantity=1, unit="unit",
            province="DKI Jakarta", city="Jakarta", needed_date=date.today()+timedelta(days=14))
        db.session.add_all([buyer, supplier, supplier_member, inactive_supplier_member, outsider, rfq])
        db.session.flush()
        invitation = RFQInvitation(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            invited_by_user_id=buyer.id, status="invited")
        db.session.add(invitation)
        db.session.commit()
        ids = (buyer_company.id, supplier_company.id, outsider_company.id, rfq.id)
    client = app.test_client()
    yield app, client, ids
    with app.app_context():
        db.session.remove()
        db.drop_all()


def login(client, email):
    response = client.post("/login", data={
        "email": email, "password": "test-password-long-enough"
    })
    assert response.status_code == 302


def test_buyer_can_request_and_invited_supplier_can_confirm_site_visit(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, outsider_id, rfq_id = ids
    login(client, "buyer-visit@test.invalid")
    response = client.post(f"/rfq/{rfq_id}/site-visits", data={
        "supplier_company_id": str(supplier_id),
        "visit_at": (date.today()+timedelta(days=3)).isoformat()+"T09:00",
        "location": "Site project Jakarta", "agenda": "Inspect access and equipment scope",
    })
    assert response.status_code == 302
    with app.app_context():
        visit = RFQSiteVisit.query.one()
        visit_id = visit.id
        assert visit.status == "requested"
        assert visit.buyer_company_id == buyer_id
        supplier_emails = EmailOutbox.query.filter(
            EmailOutbox.recipient_email.in_([
                "supplier-visit@test.invalid",
                "supplier-ops@test.invalid",
                "supplier-former@test.invalid",
            ]),
            EmailOutbox.status == "pending",
            EmailOutbox.subject.like("Permintaan kunjungan RFQ%"),
        ).order_by(EmailOutbox.recipient_email).all()
        assert [row.recipient_email for row in supplier_emails] == [
            "supplier-ops@test.invalid", "supplier-visit@test.invalid"
        ]
        assert all(f"/rfq/{rfq_id}/site-visits" in row.body for row in supplier_emails)
    client.post("/logout")
    login(client, "supplier-visit@test.invalid")
    page = client.get(f"/rfq/{rfq_id}/site-visits")
    assert page.status_code == 200
    accepted = client.post(f"/supplier/site-visits/{visit_id}/decision", data={
        "decision": "accepted", "response": "Confirmed by operations",
    })
    assert accepted.status_code == 302
    with app.app_context():
        buyer_email = EmailOutbox.query.filter_by(
            recipient_email="buyer-visit@test.invalid",
            status="pending",
        ).filter(EmailOutbox.subject.like("Respons kunjungan RFQ%")).one()
        assert f"/rfq/{rfq_id}/site-visits" in buyer_email.body
    # A processed request is terminal: a second, conflicting supplier
    # response must not overwrite the accepted decision.
    conflicting = client.post(f"/supplier/site-visits/{visit_id}/decision", data={
        "decision": "declined", "response": "Conflicting second response",
    })
    assert conflicting.status_code == 409
    with app.app_context():
        assert db.session.get(RFQSiteVisit, visit_id).status == "accepted"


def test_site_visit_access_and_decision_are_company_scoped(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, outsider_id, rfq_id = ids
    with app.app_context():
        visit = RFQSiteVisit(rfq_id=rfq_id, buyer_company_id=buyer_id,
            supplier_company_id=supplier_id, requested_by_user_id=User.query.filter_by(
                email="buyer-visit@test.invalid").one().id,
            visit_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc)+timedelta(days=2),
            location="Restricted project", agenda="", status="requested")
        db.session.add(visit)
        db.session.commit()
        visit_id = visit.id
    login(client, "outsider-visit@test.invalid")
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 404
    assert client.post(f"/supplier/site-visits/{visit_id}/decision",
        data={"decision":"accepted"}).status_code == 404
    login(client, "buyer-visit@test.invalid")
    invalid = client.post(f"/rfq/{rfq_id}/site-visits", data={
        "supplier_company_id": str(outsider_id),
        "visit_at": (date.today()+timedelta(days=3)).isoformat()+"T09:00",
        "location": "Other", "agenda": "",
    })
    assert invalid.status_code == 404


def test_buyer_can_cancel_future_site_visit_and_supplier_sees_status(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, outsider_id, rfq_id = ids
    login(client, "buyer-visit@test.invalid")
    client.post(f"/rfq/{rfq_id}/site-visits", data={
        "supplier_company_id": str(supplier_id),
        "visit_at": (date.today()+timedelta(days=4)).isoformat()+"T09:00",
        "location": "Project site", "agenda": "",
    })
    with app.app_context():
        visit_id = RFQSiteVisit.query.one().id
    buyer_page = client.get(f"/rfq/{rfq_id}/site-visits")
    assert buyer_page.status_code == 200
    assert b"Batalkan jadwal" in buyer_page.data
    response = client.post(f"/buyer/site-visits/{visit_id}/cancel")
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(RFQSiteVisit, visit_id).status == "cancelled"
        supplier_email = EmailOutbox.query.filter_by(
            recipient_email="supplier-visit@test.invalid",
            status="pending",
        ).filter(EmailOutbox.subject.like("Jadwal kunjungan dibatalkan%")).one()
        assert f"/rfq/{rfq_id}/site-visits" in supplier_email.body
    client.post("/logout")
    login(client, "supplier-visit@test.invalid")
    page = client.get(f"/rfq/{rfq_id}/site-visits")
    assert page.status_code == 200
    assert b"cancelled" in page.data
    assert client.post(f"/supplier/site-visits/{visit_id}/decision",
        data={"decision":"accepted"}).status_code == 409

def test_supplier_cannot_respond_to_past_site_visit(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, _outsider_id, rfq_id = ids
    with app.app_context():
        from datetime import datetime, timezone
        visit = RFQSiteVisit(
            rfq_id=rfq_id,
            buyer_company_id=buyer_id,
            supplier_company_id=supplier_id,
            requested_by_user_id=User.query.filter_by(
                email="buyer-visit@test.invalid"
            ).one().id,
            visit_at=datetime.now(timezone.utc) - timedelta(days=1),
            location="Past project site",
            agenda="",
            status="requested",
        )
        db.session.add(visit)
        db.session.commit()
        visit_id = visit.id
    login(client, "supplier-visit@test.invalid")
    response = client.post(
        "/supplier/site-visits/" + str(visit_id) + "/decision",
        data={"decision": "accepted", "response": "Too late"},
    )
    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(RFQSiteVisit, visit_id).status == "requested"

def test_inactive_supplier_membership_cannot_read_or_respond_to_site_visit(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, _outsider_id, rfq_id = ids
    with app.app_context():
        buyer = User.query.filter_by(email="buyer-visit@test.invalid").one()
        supplier = User.query.filter_by(email="supplier-visit@test.invalid").one()
        visit = RFQSiteVisit(
            rfq_id=rfq_id,
            buyer_company_id=buyer_id,
            supplier_company_id=supplier_id,
            requested_by_user_id=buyer.id,
            visit_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc) + timedelta(days=2),
            location="Restricted project",
            agenda="",
            status="requested",
        )
        db.session.add(visit)
        db.session.commit()
        visit_id = visit.id
    login(client, "supplier-visit@test.invalid")
    with app.app_context():
        supplier = User.query.filter_by(email="supplier-visit@test.invalid").one()
        supplier.company_member_active = False
        db.session.commit()
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 403
    assert client.post(
        f"/supplier/site-visits/{visit_id}/decision",
        data={"decision": "accepted", "response": "Not authorized"},
    ).status_code == 403
    with app.app_context():
        assert db.session.get(RFQSiteVisit, visit_id).status == "requested"


def test_finance_member_cannot_schedule_rfq_site_visit(site_visit_context):
    app, client, ids = site_visit_context
    _buyer_id, supplier_id, _outsider_id, rfq_id = ids
    with app.app_context():
        buyer = User.query.filter_by(email="buyer-visit@test.invalid").one()
        buyer.company_role = "finance"
        db.session.commit()
    login(client, "buyer-visit@test.invalid")
    response = client.post(f"/rfq/{rfq_id}/site-visits", data={
        "supplier_company_id": str(supplier_id),
        "visit_at": (date.today()+timedelta(days=3)).isoformat()+"T09:00",
        "location": "Project site",
        "agenda": "Finance role must not schedule",
    })
    assert response.status_code == 403
    with app.app_context():
        assert RFQSiteVisit.query.count() == 0



def test_unverified_buyer_and_closed_rfq_cannot_schedule_site_visit(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, _outsider_id, rfq_id = ids
    login(client, "buyer-visit@test.invalid")
    payload = {
        "supplier_company_id": str(supplier_id),
        "visit_at": (date.today() + timedelta(days=3)).isoformat() + "T09:00",
        "location": "Project site",
        "agenda": "Verification and RFQ state guard",
    }
    with app.app_context():
        buyer_company = db.session.get(Company, buyer_id)
        buyer_company.verification_status = "pending"
        db.session.commit()
    unverified = client.post(f"/rfq/{rfq_id}/site-visits", data=payload)
    assert unverified.status_code == 409
    with app.app_context():
        buyer_company = db.session.get(Company, buyer_id)
        buyer_company.verification_status = "verified"
        rfq = db.session.get(RFQ, rfq_id)
        rfq.status = "closed"
        db.session.commit()
    closed = client.post(f"/rfq/{rfq_id}/site-visits", data=payload)
    assert closed.status_code == 409
    with app.app_context():
        assert RFQSiteVisit.query.count() == 0


def test_unverified_supplier_cannot_accept_site_visit(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, _outsider_id, rfq_id = ids
    with app.app_context():
        buyer = User.query.filter_by(email="buyer-visit@test.invalid").one()
        visit = RFQSiteVisit(
            rfq_id=rfq_id,
            buyer_company_id=buyer_id,
            supplier_company_id=supplier_id,
            requested_by_user_id=buyer.id,
            visit_at=datetime.now(timezone.utc) + timedelta(days=2),
            location="Verified supplier only",
            agenda="",
            status="requested",
        )
        supplier_company = db.session.get(Company, supplier_id)
        supplier_company.verification_status = "pending"
        db.session.add(visit)
        db.session.commit()
        visit_id = visit.id
    login(client, "supplier-visit@test.invalid")
    # Unverified suppliers must not even read private visit details.
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 404
    response = client.post(
        f"/supplier/site-visits/{visit_id}/decision",
        data={"decision": "accepted", "response": "Not verified"},
    )
    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(RFQSiteVisit, visit_id).status == "requested"


def test_buyer_site_visit_supplier_picker_excludes_expired_invitations(site_visit_context):
    app, client, ids = site_visit_context
    _buyer_id, _supplier_id, _outsider_id, rfq_id = ids
    with app.app_context():
        invitation = RFQInvitation.query.filter_by(rfq_id=rfq_id).one()
        invitation.status = "expired"
        db.session.commit()
    login(client, "buyer-visit@test.invalid")
    page = client.get(f"/rfq/{rfq_id}/site-visits")
    assert page.status_code == 200
    assert b"Supplier Visit Co" not in page.data
    assert b"Ajukan jadwal kunjungan" in page.data


def test_buyer_cannot_create_duplicate_active_site_visit_for_same_supplier(site_visit_context):
    app, client, ids = site_visit_context
    _buyer_id, supplier_id, _outsider_id, rfq_id = ids
    login(client, "buyer-visit@test.invalid")
    payload = {
        "supplier_company_id": str(supplier_id),
        "visit_at": (date.today() + timedelta(days=5)).isoformat() + "T10:00",
        "location": "Project site",
        "agenda": "Initial visit",
    }
    first = client.post(f"/rfq/{rfq_id}/site-visits", data=payload)
    assert first.status_code == 302
    second_payload = dict(payload, visit_at=(date.today() + timedelta(days=6)).isoformat() + "T10:00")
    second = client.post(f"/rfq/{rfq_id}/site-visits", data=second_payload)
    assert second.status_code == 409
    with app.app_context():
        assert RFQSiteVisit.query.filter_by(
            rfq_id=rfq_id, supplier_company_id=supplier_id,
            status="requested",
        ).count() == 1


def test_rfq_site_visit_history_is_paginated(site_visit_context):
    app, client, ids = site_visit_context
    buyer_id, supplier_id, _outsider_id, rfq_id = ids
    with app.app_context():
        buyer = User.query.filter_by(email="buyer-visit@test.invalid").one()
        base = datetime.now(timezone.utc)
        db.session.add_all([
            RFQSiteVisit(
                rfq_id=rfq_id,
                buyer_company_id=buyer_id,
                supplier_company_id=supplier_id,
                requested_by_user_id=buyer.id,
                visit_at=base + timedelta(days=index + 1),
                location=f"Project site {index + 1}",
                agenda="Historical visit",
                status="cancelled",
            )
            for index in range(27)
        ])
        db.session.commit()

    login(client, "buyer-visit@test.invalid")
    first_page = client.get(f"/rfq/{rfq_id}/site-visits")
    assert first_page.status_code == 200
    assert b"27 jadwal kunjungan" in first_page.data
    assert b"Halaman 1 dari 2" in first_page.data
    assert first_page.data.count(b"<article class=\"item\"><b>Supplier Visit Co</b>") == 25
    assert b"Berikutnya" in first_page.data

    second_page = client.get(f"/rfq/{rfq_id}/site-visits?page=2")
    assert second_page.status_code == 200
    assert b"Halaman 2 dari 2" in second_page.data
    assert second_page.data.count(b"<article class=\"item\"><b>Supplier Visit Co</b>") == 2
    assert b"Sebelumnya" in second_page.data

    out_of_range = client.get(f"/rfq/{rfq_id}/site-visits?page=999")
    assert out_of_range.status_code == 200
    assert b"Halaman 2 dari 2" in out_of_range.data
