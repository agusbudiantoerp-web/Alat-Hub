from sqlalchemy.exc import IntegrityError
import hashlib
from datetime import date, datetime, timedelta, timezone
from io import BytesIO, StringIO
import csv
from decimal import Decimal
import os

import pytest
from PIL import Image
import app as app_module

from app import AuditLog, CommissionLedger, Company, CompanyInvitation, CompanyServiceArea, DeliveryEvidence, Dispute, DisputeMessage, GoodsReceipt, Listing, ListingPhoto, Notification, Order, OrderDelivery, OrderDeliveryEvent, OrderDocument, OrderInvoice, OrderInventoryReservation, OrderItem, OrderMessage, OrderUpdate, EmailOutbox, PasswordResetToken, InventoryAdjustment, PaymentGatewayEvent, PaymentProviderAdjustment, PaymentRecord, PaymentRefund, PlatformSetting, Quote, QuoteItem, RentalBooking, RentalEvidence, RFQ, RFQItem, RFQInvitation, User, WarrantyClaim, WarrantyClaimEvent, create_app, db


@pytest.fixture()
def app():
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        # Keep SQLite as the fast local default, but let CI run the same
        # application workflow suite against real PostgreSQL row-lock semantics.
        "SQLALCHEMY_DATABASE_URI": os.getenv("ALATHUB_TEST_DATABASE_URL", "sqlite://"),
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    with application.app_context():
        db.drop_all()
        db.create_all()
        admin_company = Company(name="AlatHub Admin", province="DKI Jakarta", city="Jakarta")
        admin_company.verification_status = "verified"
        admin = User(email="admin@alathub.test", role="admin", company=admin_company)
        admin.set_password("admin-password-very-long")
        db.session.add_all([admin_company, admin])
        db.session.commit()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def database_index_names(connection, table_name):
    names = {
        item["name"]
        for item in __import__("sqlalchemy").inspect(connection).get_indexes(table_name)
        if item.get("name")
    }
    if connection.dialect.name == "sqlite":
        names.update(row[0] for row in connection.execute(
            __import__("sqlalchemy").text(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=:table"
            ), {"table": table_name}
        ))
    return names


def register(client, role, email, company, *, verified=True):
    # Registration authenticates the newly created account. Preserve an already
    # authenticated test actor when seeding additional tenants, otherwise later
    # workflow requests accidentally run as the last fixture user (often a
    # supplier instead of the buyer or an admin instead of a company owner).
    # Snapshot Flask's decoded session, rather than copying its signed cookie:
    # registration may rotate/clear the cookie and test-client cookie domains
    # differ between Werkzeug versions. Restoring the session data keeps the
    # caller's authenticated actor stable across fixture-user creation.
    with client.session_transaction() as session:
        prior_session = dict(session)
    response = client.post("/register", data={
        "company_name": company,
        "email": email,
        "password": "correct-horse-battery-staple",
        "role": role,
        "province": "Kalimantan Timur",
        "city": "Balikpapan",
    }, follow_redirects=True)
    prior_user_id = prior_session.get("_user_id")
    if prior_user_id:
        # Re-authenticate the fixture actor through Flask-Login after account
        # registration. A raw session restore is not reliable when registration
        # rotates the session/cookie in newer Flask/Werkzeug combinations.
        with client.application.app_context():
            prior_user = db.session.get(User, int(prior_user_id))
            prior_email = prior_user.email if prior_user else None
            prior_role = prior_user.role if prior_user else None
        if prior_email:
            prior_password = (
                "admin-password-very-long"
                if prior_role == "admin"
                else "correct-horse-battery-staple"
            )
            client.post("/login", data={
                "email": prior_email,
                "password": prior_password,
            }, follow_redirects=False)
    # Workflow scenarios opt into an already-reviewed tenant. Registration
    # and compliance-gate tests pass verified=False to preserve pending state.
    if verified:
        with client.application.app_context():
            member = User.query.filter_by(email=email.lower()).first()
            if member and member.company:
                member.company.verification_status = "verified"
                db.session.commit()
    return response


def test_production_requires_shared_rate_limits_and_private_object_storage(monkeypatch):
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "production-test-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@db.example/alathub")
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "memory://")
    for key in ("OBJECT_STORAGE_BUCKET", "OBJECT_STORAGE_ACCESS_KEY", "OBJECT_STORAGE_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(RuntimeError, match="Redis bersama"):
        create_app()

    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "rediss://cache.example.test:6379/0")
    with pytest.raises(RuntimeError, match="object storage privat"):
        create_app()

    monkeypatch.setenv("OBJECT_STORAGE_BUCKET", "private-test-bucket")
    monkeypatch.setenv("OBJECT_STORAGE_ACCESS_KEY", "test-access")
    monkeypatch.setenv("OBJECT_STORAGE_SECRET_KEY", "test-secret")
    with pytest.raises(RuntimeError, match="CLAMAV_HOST"):
        create_app()


def test_production_startup_rejects_sqlite_database(monkeypatch):
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "production-test-secret")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unsafe.db")
    with pytest.raises(RuntimeError, match="Production wajib memakai PostgreSQL"):
        create_app()


def test_production_startup_rejects_insecure_object_storage_endpoint(monkeypatch):
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "production-test-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@db.example/alathub")
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "redis://redis.example:6379/0")
    monkeypatch.setenv("OBJECT_STORAGE_BUCKET", "alathub-private")
    monkeypatch.setenv("OBJECT_STORAGE_ACCESS_KEY", "access")
    monkeypatch.setenv("OBJECT_STORAGE_SECRET_KEY", "secret")
    monkeypatch.setenv("OBJECT_STORAGE_ENDPOINT_URL", "http://storage.example")
    monkeypatch.setenv("CLAMAV_HOST", "clamav")
    with pytest.raises(RuntimeError, match="HTTPS"):
        create_app()

def test_registration_handles_concurrent_duplicate_email_without_partial_company(client, app, monkeypatch):
    # Simulate the race: the initial advisory lookup sees no account, but a
    # competing registration commits the same email before our INSERT commits.
    lookup_results = iter([False, True])
    monkeypatch.setattr(app_module, "registration_email_exists", lambda email: next(lookup_results))

    def raise_unique_conflict():
        raise IntegrityError(
            "INSERT INTO user (email) VALUES (?)",
            {"email": "racing-registration@company.test"},
            Exception("unique constraint violation"),
        )

    with app.app_context():
        monkeypatch.setattr(db.session, "flush", raise_unique_conflict)

    response = client.post("/register", data={
        "company_name": "PT Registration Race",
        "email": "racing-registration@company.test",
        "password": "correct-horse-battery-staple",
        "role": "buyer",
        "province": "Kalimantan Timur",
        "city": "Balikpapan",
    }, follow_redirects=True)

    assert response.status_code == 200
    assert b"Email sudah terdaftar" in response.data
    with app.app_context():
        assert User.query.filter_by(email="racing-registration@company.test").count() == 0
        assert Company.query.filter_by(name="PT Registration Race").count() == 0
        assert AuditLog.query.filter_by(event="ACCOUNT_REGISTERED").count() == 0


def test_registration_and_role_scoped_dashboard(client):
    response = register(client, "buyer", "buyer@company.test", "PT Buyer")
    assert response.status_code == 200
    assert b"Dashboard Buyer" in response.data
    assert client.get("/supplier/listing/new").status_code == 403


def test_deactivated_company_member_cannot_read_dashboard_or_team(client, app):
    register(client, "buyer", "inactive-dashboard@company.test", "PT Inactive Dashboard")
    with app.app_context():
        member = User.query.filter_by(email="inactive-dashboard@company.test").one()
        member.company_member_active = False
        db.session.commit()

    assert client.get("/dashboard").status_code == 403
    assert client.get("/company/team").status_code == 403
    assert client.get("/notifications").status_code == 403
    assert client.post("/notifications/read-all").status_code == 403


def test_admin_moderation_reason_rejects_external_contact_details(client, app):
    with app.app_context():
        pending = Company(name="PT Pending Review", province="DKI Jakarta", city="Jakarta")
        db.session.add(pending)
        db.session.commit()
        company_id = pending.id

    login = client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert login.status_code == 302

    response = client.post(f"/admin/company/{company_id}/reject", data={
        "reason": "Hubungi admin melalui wa dot me slash 6281234567890",
    })
    assert response.status_code == 400
    with app.app_context():
        assert db.session.get(Company, company_id).verification_status == "pending"


def test_notifications_never_expose_external_contact_details(client, app):
    with app.app_context():
        supplier = Company(name="PT Notification Supplier", province="DKI Jakarta", city="Jakarta", verification_status="verified")
        member = User(email="notification@company.test", role="supplier", company=supplier)
        member.set_password("correct-horse-battery-staple")
        db.session.add_all([supplier, member])
        db.session.flush()

        app_module.notify_company(
            supplier.id,
            "Kontak buyer",
            "Hubungi buyer di wa dot me slash 6281234567890",
            "https://outside.example/contact",
        )
        db.session.commit()
        notification = Notification.query.filter_by(recipient_user_id=member.id).one()
        assert notification.title == "Pembaruan AlatHub"
        assert "wa dot me" not in notification.body
        assert notification.target_url == "/dashboard"


def test_marketplace_filters_by_keyword_category_and_province(client, app):
    with app.app_context():
        company = Company(name="PT Verified Market", province="DKI Jakarta", city="Jakarta", verification_status="verified")
        db.session.add(company)
        db.session.flush()
        db.session.add(Listing(company_id=company.id, listing_type="part", title="Hydraulic Filter Excavator",
            category="Spare Part", description="Filter hydraulic original", province="DKI Jakarta",
            city="Jakarta", brand="Komatsu", price_amount=1500000, price_unit="per pcs", stock_qty=12, status="published"))
        db.session.commit()
    response = client.get("/marketplace?q=hydraulic&category=Spare%20Part&province=DKI%20Jakarta")
    assert response.status_code == 200
    assert b"Hydraulic Filter Excavator" in response.data
    assert b"Rp 1.500.000" in response.data
    assert b"/ per pcs" in response.data
    assert b"12 unit" in response.data

def test_marketplace_filters_by_unit_year_and_business_type(client, app):
    with app.app_context():
        jakarta = Company(name="PT Unit Filter Jakarta", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        balikpapan = Company(name="PT Unit Filter Balikpapan", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        db.session.add_all([jakarta, balikpapan])
        db.session.flush()
        db.session.add_all([
            Listing(company_id=jakarta.id, listing_type="equipment", business_type="sale",
                title="Excavator Sale 2021", category="Excavator", brand="Komatsu",
                unit_year=2021, description="Unit jual beli", province="DKI Jakarta",
                city="Jakarta", status="published"),
            Listing(company_id=jakarta.id, listing_type="rental", business_type="rental",
                title="Excavator Rental 2020", category="Excavator", brand="Komatsu",
                unit_year=2020, description="Unit rental", province="DKI Jakarta",
                city="Jakarta", status="published"),
            Listing(company_id=balikpapan.id, listing_type="equipment", business_type="sale",
                title="Dozer Sale 2018", category="Bulldozer", brand="Caterpillar",
                unit_year=2018, description="Unit jual beli", province="Kalimantan Timur",
                city="Balikpapan", status="published"),
        ])
        db.session.commit()

    response = client.get("/marketplace", query_string={
        "category": "Excavator",
        "brand": "Komatsu",
        "province": "DKI Jakarta",
        "city": "Jakarta",
        "unit_year": "2020",
        "business_type": "rental",
    })
    assert response.status_code == 200
    assert b"Excavator Rental 2020" in response.data
    assert b"Excavator Sale 2021" not in response.data
    assert b"Dozer Sale 2018" not in response.data
    assert b"RENTAL / SEWA" in response.data
    assert b"Tahun 2020" in response.data


def test_rental_business_type_works_for_equipment_category(client, app):
    with app.app_context():
        supplier = Company(name="PT Rental Equipment", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        db.session.add(supplier)
        db.session.flush()
        db.session.add(Listing(company_id=supplier.id, listing_type="equipment",
            business_type="rental", title="Excavator Rental Equipment Category",
            category="Excavator", description="Unit excavator untuk disewa",
            province="DKI Jakarta", city="Jakarta", brand="Komatsu",
            unit_year=2022, stock_qty=2, status="published"))
        db.session.commit()

    marketplace = client.get("/marketplace?business_type=rental")
    assert marketplace.status_code == 200
    assert b"Excavator Rental Equipment Category" in marketplace.data
    assert b"Ajukan rental" in marketplace.data

    availability = client.get("/marketplace/rental-availability")
    assert availability.status_code == 200
    assert b"Excavator Rental Equipment Category" in availability.data


def test_marketplace_paginates_all_matching_listings_and_preserves_filters(client, app):
    with app.app_context():
        company = Company(name="PT Marketplace Pagination", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        db.session.add(company)
        db.session.flush()
        rows = [Listing(company_id=company.id, listing_type="part",
            title=f"Pagination Hydraulic Filter {index:02d}", category="Spare Part",
            description="Hydraulic filter untuk alat berat", province="DKI Jakarta",
            city="Jakarta", brand="Komatsu", status="published")
            for index in range(30)]
        db.session.add_all(rows)
        db.session.commit()

    first = client.get("/marketplace?q=Hydraulic&category=Spare%20Part&province=DKI%20Jakarta")
    assert first.status_code == 200
    assert b"Pagination Hydraulic Filter 29" in first.data
    assert b"Pagination Hydraulic Filter 00" not in first.data
    assert b"Menampilkan 24 dari 30" in first.data
    assert b"page=2" in first.data
    second = client.get("/marketplace?q=Hydraulic&category=Spare%20Part&province=DKI%20Jakarta&page=2")
    assert second.status_code == 200
    assert b"Pagination Hydraulic Filter 00" in second.data
    assert b"Menampilkan 6 dari 30" in second.data
    assert b"page=1" in second.data
    last = client.get("/marketplace?q=Hydraulic&category=Spare%20Part&province=DKI%20Jakarta&page=999")
    assert last.status_code == 200
    assert b"Pagination Hydraulic Filter 00" in last.data


def test_supplier_can_pause_and_resubmit_own_listing_only(client, app):
    register(client, "supplier", "listing-status@company.test", "PT Listing Status")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-status@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental", title="Excavator Status",
            category="Excavator", description="Rental", province="Kalimantan Timur", city="Balikpapan", status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id
    response = client.post(f"/supplier/listing/{listing_id}/status", data={"action": "pause"})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Listing, listing_id).status == "paused"
    response = client.post(f"/supplier/listing/{listing_id}/status", data={"action": "resubmit"})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Listing, listing_id).status == "pending_review"

def test_supplier_listing_accepts_indicative_price_and_stock(client, app):
    register(client, "supplier", "listing-supplier@company.test", "PT Listing Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.commit()
    response = client.post("/supplier/listing/new", data={
        "title": "Excavator 20 ton", "listing_type": "rental", "category": "Excavator",
        "description": "Rental excavator untuk proyek.", "price_amount": "2500000",
        "price_unit": "per hari", "stock_qty": "3",
    }, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        listing = Listing.query.filter_by(title="Excavator 20 ton").one()
        assert float(listing.price_amount) == 2500000
        assert listing.price_unit == "per hari"
        assert listing.stock_qty == 3
        assert listing.business_type == "rental"
        assert listing.status == "pending_review"


def test_supplier_listing_rejects_invalid_stock(client, app):
    register(client, "supplier", "invalid-stock@company.test", "PT Invalid Stock")
    with app.app_context():
        supplier = User.query.filter_by(email="invalid-stock@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.commit()
    response = client.post("/supplier/listing/new", data={
        "title": "Hydraulic Filter", "listing_type": "part", "category": "Filter",
        "description": "Filter hydraulic.", "stock_qty": "0",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Jumlah unit/stok harus antara" in response.data
    with app.app_context():
        assert Listing.query.filter_by(title="Hydraulic Filter").count() == 0

def test_supplier_cannot_see_rfq_without_matching_category(client, app):
    register(client, "supplier", "supplier@company.test", "PT Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.add(Listing(company_id=supplier.company_id, listing_type="equipment",
            title="Excavator", category="Excavator", description="Excavator 20 ton",
            province="Kalimantan Timur", city="Balikpapan", status="published"))
        buyer_company = Company(name="PT Buyer", province="Kalimantan Timur", city="Balikpapan",
                                verification_status="verified")
        rfq = RFQ(buyer_company=buyer_company, title="Dump truck", category="Dump truck",
            description="Kebutuhan dump truck", quantity=2, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([buyer_company, rfq])
        db.session.commit()
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"Belum ada RFQ yang cocok" in response.data


def test_buyer_can_invite_only_eligible_supplier_to_rfq_inside_platform(client, app):
    register(client, "buyer", "invite-buyer@company.test", "PT Invite Buyer")
    register(client, "supplier", "invite-supplier@company.test", "PT Invite Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="invite-buyer@company.test").one()
        buyer.company.verification_status = "verified"
        supplier = User.query.filter_by(email="invite-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.add(Listing(
            company_id=supplier.company_id, listing_type="rental",
            title="Excavator 20 ton", category="Excavator",
            description="Unit siap kerja", province="Kalimantan Timur",
            city="Balikpapan", status="published",
        ))
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Sewa Excavator 20 Ton",
            category="Excavator", description="Kebutuhan proyek tambang",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.commit()
        rfq_id = rfq.id
        supplier_company_id = supplier.company_id
        supplier_user_id = supplier.id

    with app.app_context():
        unlisted = Company(
            name="PT Unlisted Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified",
        )
        db.session.add(unlisted)
        db.session.commit()
        unlisted_company_id = unlisted.id

    login = client.post("/login", data={
        "email": "invite-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302

    rejected = client.post(f"/buyer/rfq/{rfq_id}/invite/{unlisted_company_id}")
    assert rejected.status_code == 404

    invited = client.post(f"/buyer/rfq/{rfq_id}/invite/{supplier_company_id}")
    assert invited.status_code == 302
    duplicate = client.post(f"/buyer/rfq/{rfq_id}/invite/{supplier_company_id}")
    assert duplicate.status_code == 409

    with app.app_context():
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq_id, supplier_company_id=supplier_company_id
        ).one()
        assert invitation.status == "invited"
        assert invitation.invited_by_user_id == User.query.filter_by(
            email="invite-buyer@company.test"
        ).one().id
        assert AuditLog.query.filter_by(event="RFQ_SUPPLIER_INVITED", object_id=rfq_id).count() == 1
        notification = Notification.query.filter_by(
            recipient_user_id=supplier_user_id, title="Undangan RFQ khusus"
        ).one()
        assert notification.target_url == f"/supplier/rfq/{rfq_id}"
        email = EmailOutbox.query.filter_by(
            idempotency_key=hashlib.sha256(
                f"rfq-invitation:{rfq_id}:{supplier_company_id}:{supplier_user_id}".encode("utf-8")
            ).hexdigest()
        ).one()
        assert email.recipient_email == "invite-supplier@company.test"
        assert email.status == "pending"
        assert f"/supplier/rfq/{rfq_id}" in email.body
        assert "Sewa Excavator 20 Ton" in email.subject

    supplier_login = client.post("/logout")
    assert supplier_login.status_code == 302
    client.post("/login", data={
        "email": "invite-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    supplier_page = client.get(f"/supplier/rfq/{rfq_id}")
    assert supplier_page.status_code == 200
    assert b"Sewa Excavator 20 Ton" in supplier_page.data


def test_supplier_can_decline_invitation_and_buyer_is_notified(client, app):
    register(client, "buyer", "decline-buyer@company.test", "PT Decline Buyer")
    register(client, "supplier", "decline-supplier@company.test", "PT Decline Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="decline-buyer@company.test").one()
        supplier = User.query.filter_by(email="decline-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        db.session.add(Listing(
            company_id=supplier.company_id, listing_type="rental",
            title="Excavator 20 ton", category="Excavator",
            description="Unit siap kerja", province="Kalimantan Timur",
            city="Balikpapan", status="published",
        ))
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Sewa Excavator",
            category="Excavator", description="Kebutuhan proyek",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.flush()
        invitation = RFQInvitation(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            invited_by_user_id=buyer.id, status="invited",
        )
        db.session.add(invitation)
        db.session.commit()
        rfq_id, supplier_company_id, supplier_user_id = rfq.id, supplier.company_id, supplier.id

    client.post("/login", data={
        "email": "decline-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    page_response = client.get(f"/supplier/rfq/{rfq_id}")
    assert page_response.status_code == 200
    assert "Tolak undangan".encode() in page_response.data
    declined = client.post(f"/supplier/rfq/{rfq_id}/invitation/decline")
    assert declined.status_code == 302
    with app.app_context():
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq_id, supplier_company_id=supplier_company_id
        ).one()
        assert invitation.status == "declined"
        assert invitation.status_changed_at is not None
        assert AuditLog.query.filter_by(event="RFQ_INVITATION_DECLINED", object_id=rfq_id).count() == 1
        notice = Notification.query.filter_by(
            recipient_user_id=User.query.filter_by(email="decline-buyer@company.test").one().id,
            title="Respons undangan RFQ",
        ).one()
        assert notice.target_url == f"/buyer/rfq/{rfq_id}"
        email = EmailOutbox.query.filter_by(
            recipient_email="decline-buyer@company.test"
        ).one()
        assert email.status == "pending"
        assert f"/buyer/rfq/{rfq_id}" in email.body
        assert "Sewa Excavator" in email.subject
    blocked = client.get(f"/supplier/rfq/{rfq_id}")
    assert blocked.status_code == 404


def test_buyer_can_withdraw_unanswered_rfq_invitation(client, app):
    register(client, "buyer", "withdraw-buyer@company.test", "PT Withdraw Buyer")
    register(client, "supplier", "withdraw-supplier@company.test", "PT Withdraw Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="withdraw-buyer@company.test").one()
        supplier = User.query.filter_by(email="withdraw-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        db.session.add(Listing(
            company_id=supplier.company_id, listing_type="rental",
            title="Excavator 20 ton", category="Excavator",
            description="Unit siap kerja", province="Kalimantan Timur",
            city="Balikpapan", status="published",
        ))
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Sewa Excavator",
            category="Excavator", description="Kebutuhan proyek",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.flush()
        invitation = RFQInvitation(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            invited_by_user_id=buyer.id, status="invited",
        )
        db.session.add(invitation)
        db.session.commit()
        rfq_id, supplier_company_id = rfq.id, supplier.company_id

    client.post("/login", data={
        "email": "withdraw-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.post(
        f"/buyer/rfq/{rfq_id}/invite/{supplier_company_id}/withdraw"
    )
    assert response.status_code == 302
    with app.app_context():
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq_id, supplier_company_id=supplier_company_id
        ).one()
        assert invitation.status == "withdrawn"
        email = EmailOutbox.query.filter_by(
            recipient_email="withdraw-supplier@company.test"
        ).one()
        assert email.status == "pending"
        assert "Undangan RFQ dibatalkan" in email.subject
        assert "/dashboard" in email.body
        assert invitation.status_changed_at is not None
        assert AuditLog.query.filter_by(event="RFQ_INVITATION_WITHDRAWN", object_id=rfq_id).count() == 1
        assert Notification.query.filter_by(
            title="Undangan RFQ dibatalkan"
        ).count() == 1


def test_new_rfq_notifies_only_verified_matching_suppliers(client, app):
    register(client, "buyer", "rfq-notify-buyer@company.test", "PT RFQ Notify Buyer")
    register(client, "supplier", "rfq-notify-supplier@company.test", "PT RFQ Notify Supplier")
    register(client, "supplier", "rfq-notify-unmatched@company.test", "PT RFQ Unmatched Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="rfq-notify-buyer@company.test").one()
        buyer.company.verification_status = "verified"
        supplier = User.query.filter_by(email="rfq-notify-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.add(Listing(company_id=supplier.company_id, listing_type="rental",
            title="Excavator 20 ton", category="Excavator", description="Unit siap kerja",
            province="Kalimantan Timur", city="Balikpapan", status="published"))
        unmatched = User.query.filter_by(email="rfq-notify-unmatched@company.test").one()
        unmatched.company.verification_status = "verified"
        db.session.add(Listing(company_id=unmatched.company_id, listing_type="part",
            title="Filter oli", category="Spare part", description="Filter",
            province="Kalimantan Timur", city="Balikpapan", status="published"))
        db.session.commit()

    response = client.post("/buyer/rfq/new", data={
        "title": "Sewa Excavator 20 ton", "category": "Excavator",
        "quantity": "2", "unit": "unit", "description": "Untuk pekerjaan proyek",
    }, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        supplier = User.query.filter_by(email="rfq-notify-supplier@company.test").one()
        unmatched = User.query.filter_by(email="rfq-notify-unmatched@company.test").one()
        assert Notification.query.filter_by(recipient_user_id=supplier.id,
            title="RFQ baru yang sesuai").count() == 1
        assert Notification.query.filter_by(recipient_user_id=unmatched.id,
            title="RFQ baru yang sesuai").count() == 0
        matched_email = EmailOutbox.query.filter_by(
            recipient_email="rfq-notify-supplier@company.test"
        ).one()
        assert matched_email.status == "pending"
        assert matched_email.subject == "RFQ baru sesuai layanan Anda · AlatHub"
        assert "Sewa Excavator 20 ton" in matched_email.body
        assert "/dashboard" in matched_email.body
        assert EmailOutbox.query.filter_by(
            recipient_email="rfq-notify-unmatched@company.test"
        ).count() == 0
        assert AuditLog.query.filter_by(event="RFQ_CREATED").count() == 1


def test_unverified_buyer_cannot_publish_rfq_or_expose_it_to_suppliers(client, app):
    register(client, "buyer", "pending-buyer@company.test", "PT Pending Buyer", verified=False)
    blocked = client.post("/buyer/rfq/new", data={
        "title": "Excavator 20 ton", "category": "Excavator", "quantity": "1",
        "unit": "unit", "description": "Kebutuhan proyek",
    })
    assert blocked.status_code == 403
    with app.app_context():
        buyer = User.query.filter_by(email="pending-buyer@company.test").one()
        assert RFQ.query.filter_by(buyer_company_id=buyer.company_id).count() == 0

def test_buyer_can_close_only_own_open_rfq_and_stop_supplier_quotes(client, app):
    register(client, "buyer", "rfq-close-buyer@company.test", "PT RFQ Close Buyer")
    register(client, "buyer", "rfq-close-other@company.test", "PT Other Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="rfq-close-buyer@company.test").one()
        other = User.query.filter_by(email="rfq-close-other@company.test").one()
        supplier_company = Company(name="PT RFQ Close Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="rfq-close-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        invited_company = Company(name="PT RFQ Invited Supplier", province="Kalimantan Timur",
            city="Samarinda", verification_status="verified")
        invited_supplier = User(email="rfq-close-invited@company.test", role="supplier",
            company=invited_company)
        invited_supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental Excavator 20 Ton",
            category="Excavator", description="Kebutuhan proyek", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier, invited_company, invited_supplier, rfq])
        db.session.flush()
        listing = Listing(company_id=supplier_company.id, listing_type="rental",
            title="Rental Excavator", category="Excavator", description="Unit siap kerja",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        db.session.add_all([
            listing,
            Listing(company_id=invited_company.id, listing_type="rental",
                title="Rental Excavator Undangan", category="Excavator",
                description="Unit siap kerja", province="Kalimantan Timur",
                city="Samarinda", status="published"),
        ])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1500000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        invitation = RFQInvitation(
            rfq_id=rfq.id, supplier_company_id=invited_company.id,
            invited_by_user_id=buyer.id, status="invited",
        )
        db.session.add(invitation)
        db.session.commit()
        rfq_id = rfq.id
        quote_id = quote.id
        invitation_id = invitation.id

    assert client.post(f"/buyer/rfq/{rfq_id}/close").status_code == 302
    with app.app_context():
        rfq = db.session.get(RFQ, rfq_id)
        assert rfq.status == "closed"
        assert db.session.get(RFQInvitation, invitation_id).status == "expired"
        assert db.session.get(RFQInvitation, invitation_id).status_changed_at is not None
        assert AuditLog.query.filter_by(event="RFQ_CLOSED", object_id=rfq_id).count() == 1
        supplier_user = User.query.filter_by(email="rfq-close-supplier@company.test").one()
        notification = Notification.query.filter_by(recipient_user_id=supplier_user.id,
            title="RFQ ditutup").one()
        assert "menutup RFQ" in notification.body
        invited_user = User.query.filter_by(email="rfq-close-invited@company.test").one()
        expired_notice = Notification.query.filter_by(
            recipient_user_id=invited_user.id, title="Undangan RFQ kedaluwarsa"
        ).one()
        assert "otomatis kedaluwarsa" in expired_notice.body
        quote_email = EmailOutbox.query.filter_by(
            recipient_email="rfq-close-supplier@company.test"
        ).one()
        assert quote_email.status == "pending"
        assert quote_email.subject == "RFQ ditutup oleh buyer · AlatHub"
        assert "Rental Excavator 20 Ton" in quote_email.body
        invited_email = EmailOutbox.query.filter_by(
            recipient_email="rfq-close-invited@company.test"
        ).one()
        assert invited_email.status == "pending"
        assert invited_email.subject == "Undangan RFQ kedaluwarsa · AlatHub"
        assert "Rental Excavator 20 Ton" in invited_email.body

    other_client = app.test_client()
    other_client.post("/login", data={
        "email": "rfq-close-other@company.test", "password": "correct-horse-battery-staple"
    })
    assert other_client.post(f"/buyer/rfq/{rfq_id}/close").status_code == 404

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "rfq-close-supplier@company.test", "password": "correct-horse-battery-staple"
    })
    # A supplier cannot view or submit a quote against a closed RFQ, even if
    # its listing and coverage still match.
    assert supplier_client.get(f"/supplier/rfq/{rfq_id}").status_code == 404
    assert supplier_client.post(f"/supplier/rfq/{rfq_id}", data={
        "unit_price": "1000000", "tax_amount": "0", "delivery_charge": "0",
        "lead_time": "7 hari", "valid_until": "2030-01-01",
        "warranty_terms": "Garansi 30 hari",
    }).status_code == 404
    # Existing quotations cannot be accepted or decided after the buyer closes the RFQ.
    assert client.post(f"/buyer/quote/{quote_id}/accept").status_code == 403
    assert client.post(f"/buyer/quote/{quote_id}/decision", data={
        "decision": "declined",
    }).status_code == 403
    assert client.post(f"/buyer/rfq/{rfq_id}/close").status_code == 409


def test_accepting_quote_creates_single_order(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        supplier_company = Company(name="PT Supplier", province="Kalimantan Timur",
                                   city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Excavator 20 ton",
            category="Excavator", description="Sewa excavator", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        listing = Listing(company_id=supplier_company.id, title="Excavator 20 ton aktif",
            listing_type="rental", category="Excavator", description="Listing aktif untuk RFQ",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        db.session.add(listing)
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.commit()
        quote_id = quote.id
    response = client.post(f"/buyer/quote/{quote_id}/accept", follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        assert Order.query.count() == 1
        assert db.session.get(RFQ, 1).status == "awarded"
        assert db.session.get(Quote, quote_id).status == "accepted"
        invoice = OrderInvoice.query.one()
        assert invoice.invoice_number.startswith("AH-PRO-")
        assert invoice.total_amount == invoice.subtotal + invoice.tax_amount + invoice.delivery_charge


def test_quote_award_rejects_quote_item_linked_to_another_rfq(client, app):
    register(client, "buyer", "cross-rfq-award-buyer@company.test",
        "PT Cross RFQ Award Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="cross-rfq-award-buyer@company.test").one()
        buyer.company.verification_status = "verified"
        supplier_company = Company(
            name="PT Cross RFQ Award Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified",
        )
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="RFQ buyer item asli",
            category="Spare Part", description="Satu item yang wajib dipenuhi",
            quantity=2, unit="pcs", province="DKI Jakarta", city="Jakarta",
        )
        other_rfq = RFQ(
            buyer_company_id=buyer.company_id, title="RFQ item lain",
            category="Spare Part", description="Item dari RFQ berbeda",
            quantity=2, unit="pcs", province="DKI Jakarta", city="Jakarta",
        )
        db.session.add_all([supplier_company, rfq, other_rfq])
        db.session.flush()
        required_item = RFQItem(
            rfq_id=rfq.id, position=1, description="Filter asli",
            quantity=2, unit="pcs",
        )
        foreign_item = RFQItem(
            rfq_id=other_rfq.id, position=1, description="Filter asing",
            quantity=2, unit="pcs",
        )
        listing = Listing(
            company_id=supplier_company.id, listing_type="part",
            title="Filter spare part", category="Spare Part",
            description="Listing supplier", province="DKI Jakarta",
            city="Jakarta", stock_qty=10, status="published",
        )
        db.session.add_all([required_item, foreign_item, listing])
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=200000, lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        db.session.add(QuoteItem(
            quote_id=quote.id, rfq_item_id=foreign_item.id, position=1,
            description="Filter asing", quantity=2, unit="pcs",
            unit_price=100000, line_total=200000,
        ))
        db.session.commit()
        quote_id, rfq_id = quote.id, rfq.id

    response = client.post(f"/buyer/quote/{quote_id}/accept")
    assert response.status_code == 409
    with app.app_context():
        assert Order.query.filter_by(rfq_id=rfq_id).count() == 0
        assert db.session.get(RFQ, rfq_id).status == "open"
        assert db.session.get(Quote, quote_id).status == "submitted"


def test_suspended_buyer_company_cannot_award_existing_quote(client, app):
    register(client, "buyer", "suspended-award-buyer@company.test", "PT Suspended Award Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="suspended-award-buyer@company.test").one()
        supplier = Company(name="PT Eligible Award Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ after buyer suspension",
            category="Excavator", description="Existing quote must not be awarded",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.commit()
        buyer_company_id, quote_id = buyer.company_id, quote.id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long",
    })
    assert admin_client.post(
        f"/admin/company/{buyer_company_id}/suspend",
        data={"reason": "Pemeriksaan kepatuhan"},
    ).status_code == 302
    # Reactivate only the member login in this isolated regression so the
    # request reaches the locked company-compliance check in accept_quote.
    with app.app_context():
        buyer = User.query.filter_by(email="suspended-award-buyer@company.test").one()
        buyer.is_active = True
        db.session.commit()

    # Company suspension revokes the pre-existing auth_version; establish a
    # fresh session so the request reaches the company-level compliance guard.
    client.post("/logout")
    client.post("/login", data={
        "email": "suspended-award-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    decision = client.post(f"/buyer/quote/{quote_id}/decision", data={
        "decision": "declined",
    })
    assert decision.status_code == 409
    response = client.post(f"/buyer/quote/{quote_id}/accept")
    assert response.status_code == 409
    with app.app_context():
        assert Order.query.filter_by(rfq_id=RFQ.query.one().id).count() == 0
        assert Quote.query.get(quote_id).status == "submitted"
        assert RFQ.query.one().status == "open"


def test_only_one_competing_quote_can_be_awarded_for_an_rfq(client, app):
    register(client, "buyer", "single-award@company.test", "PT Single Award Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="single-award@company.test").one()
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Excavator 20 ton",
            category="Excavator", description="Kebutuhan unit untuk proyek", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        supplier_a = Company(name="PT Supplier A", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier_b = Company(name="PT Supplier B", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        db.session.add_all([rfq, supplier_a, supplier_b])
        db.session.flush()
        db.session.add_all([
            Listing(company_id=supplier_a.id, title="Excavator supplier A",
                listing_type="rental", category="Excavator", description="Listing A",
                province="Kalimantan Timur", city="Balikpapan", status="published"),
            Listing(company_id=supplier_b.id, title="Excavator supplier B",
                listing_type="rental", category="Excavator", description="Listing B",
                province="Kalimantan Timur", city="Balikpapan", status="published"),
        ])
        quote_a = Quote(rfq_id=rfq.id, supplier_company_id=supplier_a.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        quote_b = Quote(rfq_id=rfq.id, supplier_company_id=supplier_b.id,
            unit_price=1100000, lead_time="4 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add_all([quote_a, quote_b])
        db.session.commit()
        quote_a_id, quote_b_id = quote_a.id, quote_b.id

    first = client.post(f"/buyer/quote/{quote_a_id}/accept")
    second = client.post(f"/buyer/quote/{quote_b_id}/accept")
    assert first.status_code == 302
    assert second.status_code == 403
    with app.app_context():
        assert Order.query.count() == 1
        assert RFQ.query.one().status == "awarded"
        assert Quote.query.filter_by(status="accepted").count() == 1


def test_order_status_transitions_are_role_authorized(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        supplier_company = Company(name="PT Supplier", province="Kalimantan Timur",
                                   city="Balikpapan", verification_status="verified")
        supplier = User(email="supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        staff = User(email="buyer-staff@company.test", role="buyer",
            company_id=buyer.company_id, company_role="staff")
        staff.set_password("buyer-staff-password-long")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental excavator",
            category="Excavator", description="Rental unit", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier, staff, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()
        ledger = CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
            rate_bps=250, basis_amount=1000000, commission_amount=25000,
            status="pending_completion")
        db.session.add(ledger)
        db.session.commit()
        order_id = order.id
        ledger_id = ledger.id

    # Buyer cannot perform a supplier-only confirmation.
    denied = client.post(f"/orders/{order_id}/status", data={"status": "supplier_confirmed"})
    assert denied.status_code == 403

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert supplier_client.post(f"/orders/{order_id}/status",
        data={"status": "supplier_confirmed"}).status_code == 302
    # Supplier cannot start work until admin has reconciled the buyer payment.
    assert supplier_client.post(f"/orders/{order_id}/status",
        data={"status": "in_progress"}).status_code == 409
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        db.session.add(PaymentRecord(order_id=order_id, submitted_by_user_id=buyer.id,
            amount=1000000, transaction_reference="TRX-VERIFIED-ORDER", status="verified"))
        db.session.commit()
    assert supplier_client.post(f"/orders/{order_id}/status",
        data={"status": "in_progress"}).status_code == 302

    staff_client = app.test_client()
    staff_client.post("/login", data={
        "email": "buyer-staff@company.test",
        "password": "buyer-staff-password-long",
    })
    staff_order_page = staff_client.get(f"/orders/{order_id}")
    assert staff_order_page.status_code == 200
    assert b"Konfirmasi selesai" not in staff_order_page.data
    assert b"Batalkan order" not in staff_order_page.data
    assert staff_client.post(f"/orders/{order_id}/status",
        data={"status": "completed"}).status_code == 403
    assert client.post(f"/orders/{order_id}/status",
        data={"status": "completed"}).status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == "completed"
        assert db.session.get(CommissionLedger, ledger_id).status == "due"
        transitions = AuditLog.query.filter_by(object_type="order", object_id=order_id).all()
        assert any("created -> supplier_confirmed" in event.details for event in transitions)
        assert any("in_progress -> completed" in event.details for event in transitions)





def test_admin_cannot_bypass_verified_payment_gate(client, app):
    register(client, "buyer", "admin-payment-gate@company.test", "PT Admin Payment Gate Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="admin-payment-gate@company.test").one()
        supplier_company = Company(name="PT Admin Payment Gate Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Payment gate rental",
            category="Excavator", description="Payment gate", quantity=1, unit="unit",
            province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=2000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id, status="supplier_confirmed")
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    admin_order_page = admin_client.get(f"/orders/{order_id}")
    assert admin_order_page.status_code == 200
    assert f'href="/orders/{order_id}/deliveries"'.encode() not in admin_order_page.data
    assert f'href="/orders/{order_id}/warranty"'.encode() not in admin_order_page.data
    assert f'href="/orders/{order_id}/dispute"'.encode() not in admin_order_page.data
    assert f'action="/orders/{order_id}/documents"'.encode() not in admin_order_page.data
    start_attempt = admin_client.post(f"/orders/{order_id}/status", data={
        "status": "in_progress", "reason": "Admin attempted override"
    })
    assert start_attempt.status_code == 409
    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "supplier_confirmed"
        order.status = "in_progress"
        db.session.commit()

    completion_attempt = admin_client.post(f"/orders/{order_id}/status", data={
        "status": "completed", "reason": "Admin attempted completion without verified funds"
    })
    assert completion_attempt.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"


def test_duplicate_verified_receipts_block_order_start_and_completion(client, app):
    register(client, "buyer", "duplicate-receipt-order-gate@company.test",
        "PT Duplicate Receipt Order Gate Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="duplicate-receipt-order-gate@company.test").one()
        buyer.company.verification_status = "verified"
        supplier = Company(name="PT Duplicate Receipt Order Gate Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        supplier_user = User(email="duplicate-receipt-supplier@company.test",
            role="supplier", company=supplier)
        supplier_user.set_password("correct-horse-battery-staple")
        db.session.add_all([supplier, supplier_user])
        db.session.flush()
        supplier_user_id = supplier_user.id
        order_ids = []
        for index, initial_status in enumerate(("supplier_confirmed", "in_progress"), start=1):
            rfq = RFQ(buyer_company_id=buyer.company_id,
                title=f"Duplicate receipt gate {index}", category="Spare Part",
                description="Duplicate receipt must be reconciled", quantity=1, unit="pcs",
                province="DKI Jakarta", city="Jakarta")
            db.session.add(rfq)
            db.session.flush()
            quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
                unit_price=1000000, lead_time="2 hari",
                valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            order = Order(rfq_id=rfq.id, quote_id=quote.id,
                buyer_company_id=buyer.company_id, supplier_company_id=supplier.id,
                status=initial_status)
            db.session.add(order)
            db.session.flush()
            for receipt_number in (1, 2):
                db.session.add(PaymentRecord(order_id=order.id,
                    submitted_by_user_id=buyer.id, amount=1000000,
                    method="midtrans_snap",
                    transaction_reference=f"DUPLICATE-RECEIPT-{index}-{receipt_number}",
                    status="verified",
                    provider_order_id=f"AH-{order.id}-P{receipt_number}",
                    provider_mode="sandbox", paid_at=datetime.now(timezone.utc)))
            order_ids.append(order.id)
        db.session.commit()

    # Use the platform admin so these assertions reach the payment gate
    # rather than being rejected earlier by the supplier-only start rule.
    client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    for order_id, target, expected_status in (
        (order_ids[0], "in_progress", "supplier_confirmed"),
        (order_ids[1], "completed", "in_progress"),
    ):
        response = client.post(f"/orders/{order_id}/status", data={
            "status": target, "reason": "Duplicate receipts still require admin reconciliation"
        })
        assert response.status_code == 409
        assert b"lebih dari satu pembayaran terverifikasi" in response.data.lower()
        with app.app_context():
            assert db.session.get(Order, order_id).status == expected_status

    # A refund aggregate above a receipt is ledger corruption, not a
    # successfully resolved duplicate. It must block lifecycle progression.
    with app.app_context():
        admin = User.query.filter_by(email="admin@alathub.test").one()
        duplicate = PaymentRecord.query.filter_by(
            order_id=order_ids[0]
        ).order_by(PaymentRecord.id.desc()).first()
        over_refund = PaymentRefund(
            payment_id=duplicate.id, recorded_by_user_id=admin.id,
            amount=Decimal("1000001.00"),
            transaction_reference="DUPLICATE-REFUND-OVERAGE",
            admin_note="Corrupt legacy over-refund fixture",
        )
        db.session.add(over_refund)
        db.session.commit()
    over_refunded = client.post(f"/orders/{order_ids[0]}/status", data={
        "status": "in_progress", "reason": "Over-refunded ledger must fail closed"
    })
    assert over_refunded.status_code == 409
    assert b"melebihi nominal penerimaan" in over_refunded.data.lower()
    with app.app_context():
        assert db.session.get(Order, order_ids[0]).status == "supplier_confirmed"
        PaymentRefund.query.filter_by(
            transaction_reference="DUPLICATE-REFUND-OVERAGE"
        ).delete()
        db.session.commit()

    # A full, bank-confirmed refund of the duplicate receipt resolves the
    # excess retained payment. The historical receipt stays verified, but
    # it must no longer block the order when exactly one paid balance remains.
    with app.app_context():
        admin = User.query.filter_by(email="admin@alathub.test").one()
        for index, order_id in enumerate(order_ids, start=1):
            duplicate = PaymentRecord.query.filter_by(order_id=order_id).order_by(
                PaymentRecord.id.desc()
            ).first()
            db.session.add(PaymentRefund(
                payment_id=duplicate.id,
                recorded_by_user_id=admin.id,
                amount=duplicate.amount,
                transaction_reference=f"DUPLICATE-REFUND-RESOLVED-{index}",
                admin_note="Full refund of duplicate Midtrans receipt confirmed in bank",
            ))
        db.session.commit()

    for order_id, target, final_status in (
        (order_ids[0], "in_progress", "in_progress"),
        (order_ids[1], "completed", "completed"),
    ):
        response = client.post(f"/orders/{order_id}/status", data={
            "status": target, "reason": "Duplicate receipt fully refunded and reconciled"
        })
        assert response.status_code == 302
        with app.app_context():
            assert db.session.get(Order, order_id).status == final_status

    # The same fully refunded duplicate must also be accepted by the delivery
    # gate; otherwise the order lifecycle would advance but fulfillment deadlock.
    with app.app_context():
        delivery = OrderDelivery(order_id=order_ids[0], carrier="Ekspedisi Demo",
            tracking_reference="TRACK-DUPLICATE-REFUND",
            created_by_user_id=supplier_user_id)
        db.session.add(delivery)
        db.session.commit()
        delivery_id = delivery.id
    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "duplicate-receipt-supplier@company.test",
        "password": "correct-horse-battery-staple"
    })
    delivery_response = supplier_client.post(
        f"/orders/{order_ids[0]}/deliveries/{delivery_id}/status",
        data={"status": "in_transit", "note": "Duplicate receipt fully refunded"}
    )
    assert delivery_response.status_code == 302
    with app.app_context():
        assert db.session.get(OrderDelivery, delivery_id).status == "in_transit"


def test_order_cannot_be_completed_while_dispute_is_open_or_under_review(client, app):
    register(client, "buyer", "dispute-gate-buyer@company.test", "PT Dispute Gate Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="dispute-gate-buyer@company.test").one()
        supplier_company = Company(name="PT Dispute Gate Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Dispute gate excavator",
            category="Excavator", description="Dispute completion gate", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        dispute = Dispute(order_id=order.id, opened_by_user_id=buyer.id,
            category="delivery", description="Material delivery is incomplete", status="open")
        db.session.add_all([dispute, PaymentRecord(order_id=order.id,
            submitted_by_user_id=buyer.id, amount=1000000,
            transaction_reference="TRX-DISPUTE-GATE", status="verified")])
        db.session.commit()
        order_id, dispute_id = order.id, dispute.id

    blocked = client.post(f"/orders/{order_id}/status", data={
        "status": "completed", "reason": "Buyer attempted completion while dispute open"
    })
    assert blocked.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"
        dispute = db.session.get(Dispute, dispute_id)
        dispute.status = "under_review"
        db.session.commit()

    still_blocked = client.post(f"/orders/{order_id}/status", data={
        "status": "completed", "reason": "Dispute remains under review"
    })
    assert still_blocked.status_code == 409
    with app.app_context():
        dispute = db.session.get(Dispute, dispute_id)
        dispute.status = "resolved"
        dispute.resolution_note = "Resolved through AlatHub admin review"
        dispute.resolved_at = datetime.now(timezone.utc)
        db.session.commit()

    completed = client.post(f"/orders/{order_id}/status", data={
        "status": "completed", "reason": "Dispute resolved and handover accepted"
    })
    assert completed.status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == "completed"



def test_registration_rejects_contact_details_in_company_profile(client, app):
    response = client.post("/register", data={
        "company_name": "PT Vendor WA 0812-3456-7890",
        "email": "vendor@company.test",
        "password": "correct-horse-battery-staple",
        "role": "supplier",
        "province": "Kalimantan Timur",
        "city": "Balikpapan",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"memuat informasi kontak" in response.data
    with app.app_context():
        assert User.query.filter_by(email="vendor@company.test").first() is None


def test_listing_contact_details_are_rejected_in_structured_fields(client, app):
    register(client, "supplier", "supplier@company.test", "PT Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.commit()
    response = client.post("/supplier/listing/new", data={
        "title": "Hydraulic filter",
        "listing_type": "part",
        "category": "Spare part",
        "brand": "WA 0812-3456-7890",
        "model": "HF-200",
        "capacity": "",
        "condition": "New",
        "description": "Filter hydraulic excavator",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"memuat informasi kontak" in response.data
    with app.app_context():
        assert Listing.query.filter_by(company_id=User.query.filter_by(email="supplier@company.test").one().company_id).count() == 0



def test_rfq_messages_stay_in_platform_and_block_contact_exchange(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        supplier_company = Company(name="PT Supplier", province="Kalimantan Timur",
                                   city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental excavator",
            category="Excavator", description="Rental unit", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        supplier_user = User(email="dispute-supplier@company.test", role="supplier", company=supplier_company)
        supplier_user.set_password("correct-horse-battery-staple")
        db.session.add(supplier_user)
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.commit()
        rfq_id, supplier_id = rfq.id, supplier_company.id

    blocked = client.post(f"/rfq/{rfq_id}/messages", data={
        "recipient_company_id": str(supplier_id),
        "body": "Silakan hubungi WA 0812-3456-7890",
    }, follow_redirects=True)
    assert blocked.status_code == 200
    assert b"memuat informasi kontak" in blocked.data

    sent = client.post(f"/rfq/{rfq_id}/messages", data={
        "recipient_company_id": str(supplier_id),
        "body": "Mohon konfirmasi ketersediaan unit dan jadwal mobilisasi.",
    }, follow_redirects=True)
    assert sent.status_code == 200
    assert b"Pesan tersimpan di kanal komunikasi AlatHub" in sent.data
    with app.app_context():
        from app import RFQMessage
        assert RFQMessage.query.filter_by(rfq_id=rfq_id).count() == 1
        buyer = User.query.filter_by(email="buyer@company.test").one()
        buyer.company_member_active = False
        db.session.commit()

    # A previously authenticated but deactivated member must not read the
    # private RFQ conversation after access is revoked.
    assert client.get(f"/rfq/{rfq_id}/messages").status_code == 403



def test_suspended_rfq_message_sender_is_rejected_after_compliance_lock(client, app):
    register(client, "buyer", "rfq-lock-buyer@company.test", "PT RFQ Lock Buyer")
    register(client, "supplier", "rfq-lock-supplier@company.test", "PT RFQ Lock Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="rfq-lock-buyer@company.test").one()
        supplier = User.query.filter_by(email="rfq-lock-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        supplier.company.province = "Kalimantan Timur"
        supplier.company.city = "Balikpapan"
        listing = Listing(company_id=supplier.company_id, listing_type="equipment",
            title="Excavator 20 ton", category="Excavator", description="Unit excavator",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental excavator",
            category="Excavator", description="Kebutuhan unit", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.commit()
        rfq_id = rfq.id

    # Establish a valid session while the supplier is verified, then suspend
    # the company mid-session to exercise the write-route compliance recheck.
    supplier_client = app.test_client()
    login = supplier_client.post("/login", data={
        "email": "rfq-lock-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    with app.app_context():
        supplier = User.query.filter_by(email="rfq-lock-supplier@company.test").one()
        supplier.company.verification_status = "suspended"
        db.session.commit()

    response = supplier_client.post(f"/rfq/{rfq_id}/messages", data={
        "body": "Mohon konfirmasi ketersediaan unit.",
    })
    assert response.status_code == 409
    with app.app_context():
        from app import RFQMessage
        assert RFQMessage.query.filter_by(rfq_id=rfq_id).count() == 0
        assert AuditLog.query.filter_by(event="RFQ_MESSAGE_SENT").count() == 0


def test_buyer_can_request_quote_revision_and_supplier_can_resubmit(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        finance = User(email="buyer-finance@company.test", role="buyer",
            company_id=buyer.company_id, company_role="finance")
        finance.set_password("buyer-finance-password-long")
        supplier_company = Company(name="PT Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        db.session.add(Listing(company=supplier_company, listing_type="equipment", title="Excavator",
            category="Excavator", description="Excavator 20 ton", province="Kalimantan Timur",
            city="Balikpapan", status="published"))
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental excavator",
            category="Excavator", description="Rental unit", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([finance, supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.commit()
        rfq_id, quote_id = rfq.id, quote.id

    decision = client.post(f"/buyer/quote/{quote_id}/decision",
        data={"decision": "revision_requested"})
    assert decision.status_code == 302

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    revised = supplier_client.post(f"/supplier/rfq/{rfq_id}", data={
        "unit_price": "950000",
        "tax_amount": "0",
        "delivery_charge": "50000",
        "lead_time": "2 hari",
        "valid_until": (date.today()+timedelta(days=10)).isoformat(),
        "notes": "Harga revisi dengan jadwal mobilisasi lebih cepat.",
        "warranty_terms": "Garansi 90 hari untuk cacat manufaktur.",
    })
    assert revised.status_code == 302
    with app.app_context():
        updated = db.session.get(Quote, quote_id)
        assert updated.revision == 2
        assert updated.status == "revised"
        assert float(updated.unit_price) == 950000



def test_order_dispute_is_recorded_and_admin_can_resolve(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        # Pending verification must not remove either party's ability to
        # raise or respond to a dispute on an existing contractual order.
        supplier_company = Company(name="PT Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="pending")
        buyer.company.verification_status = "pending"
        dispute_supplier = User(email="dispute-supplier@company.test", role="supplier", company=supplier_company)
        dispute_supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental excavator",
            category="Excavator", description="Rental unit", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, dispute_supplier, rfq])
        db.session.flush()
        buyer_company_id = buyer.company_id
        supplier_company_id = supplier_company.id
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company_id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id, status="in_progress")
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    # Verification status is an onboarding/trading gate, not a reason to
    # suppress contractual remedies or the platform's dispute process.
    opened = client.post(f"/orders/{order_id}/dispute", data={
        "category": "delivery",
        "description": "Unit belum tiba sesuai jadwal mobilisasi yang disepakati.",
    }, follow_redirects=True)
    assert opened.status_code == 200
    assert b"Kendala tercatat" in opened.data

    with app.app_context():
        dispute_id = Dispute.query.one().id
        opened_notice = EmailOutbox.query.filter_by(
            recipient_email="dispute-supplier@company.test", status="pending"
        ).one()
        assert "kendala baru" in opened_notice.subject
        assert f"/orders/{order_id}/dispute" in opened_notice.body
        admin_notice = EmailOutbox.query.filter(
            EmailOutbox.recipient_email == "admin@alathub.test",
            EmailOutbox.subject.like("Sengketa baru%"),
        ).one()
        assert f"order #{order_id}" in admin_notice.body
    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "dispute-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert supplier_client.post(f"/disputes/{dispute_id}/messages", data={"body": "   "}).status_code == 400
    assert supplier_client.post(f"/disputes/{dispute_id}/messages", data={"body": "x" * 3001}).status_code == 400
    supplier_reply = supplier_client.post(f"/disputes/{dispute_id}/messages", data={
        "body": "Supplier sedang menyiapkan unit pengganti dan jadwal mobilisasi."
    })
    assert supplier_reply.status_code == 302
    with app.app_context():
        assert db.session.get(Company, buyer_company_id).verification_status == "pending"
        assert db.session.get(Company, supplier_company_id).verification_status == "pending"
    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    admin_reply = admin.post(f"/disputes/{dispute_id}/messages", data={
        "body": "Tim AlatHub meminta kedua pihak melampirkan bukti jadwal dan kondisi unit."
    })
    assert admin_reply.status_code == 302
    admin_queue = admin.get("/admin/disputes")
    assert admin_queue.status_code == 200
    assert b"Supplier sedang menyiapkan unit pengganti" in admin_queue.data
    outsider = app.test_client()
    register(outsider, "buyer", "dispute-outsider@company.test", "PT Dispute Outsider")
    assert outsider.post(f"/disputes/{dispute_id}/messages", data={
        "body": "Tidak berhak mengakses sengketa ini."
    }).status_code == 404
    buyer_thread = client.get(f"/orders/{order_id}/dispute")
    assert b"Supplier sedang menyiapkan unit pengganti" in buyer_thread.data
    assert b"Tim AlatHub meminta kedua pihak" in buyer_thread.data
    # Revoked tenant membership must not retain read access to private dispute history.
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        buyer.company_member_active = False
        db.session.commit()
    assert client.get(f"/orders/{order_id}/dispute").status_code == 403
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        buyer.company_member_active = True
        db.session.commit()
        assert DisputeMessage.query.filter_by(dispute_id=dispute_id).count() == 2
        assert AuditLog.query.filter_by(event="DISPUTE_MESSAGE_ADDED",
            object_type="dispute", object_id=dispute_id).count() == 2
        buyer_email = EmailOutbox.query.filter_by(
            recipient_email="buyer@company.test", status="pending"
        ).all()
        supplier_email = EmailOutbox.query.filter_by(
            recipient_email="dispute-supplier@company.test", status="pending"
        ).all()
        assert any("Pesan baru" in row.subject for row in buyer_email)
        assert any("Pesan baru" in row.subject for row in supplier_email)
        assert EmailOutbox.query.filter(
            EmailOutbox.recipient_email == "admin@alathub.test",
            EmailOutbox.subject.like("Tanggapan baru%"),
        ).count() == 1
    # A supplier whose company loses verification must lose access to
    # private dispute history and must not be able to add another message.
    with app.app_context():
        dispute_order = Dispute.query.filter_by(id=dispute_id).one()
        supplier_company_id = db.session.get(Order, dispute_order.order_id).supplier_company_id
        suspended_supplier = db.session.get(Company, supplier_company_id)
        suspended_supplier.verification_status = "suspended"
        db.session.commit()
    assert supplier_client.get(f"/orders/{order_id}/dispute").status_code == 404
    assert supplier_client.post(f"/disputes/{dispute_id}/messages", data={
        "body": "Akses setelah verifikasi supplier dicabut."
    }).status_code == 404
    with app.app_context():
        db.session.get(Company, supplier_company_id).verification_status = "verified"
        db.session.commit()

    resolved = admin.post(f"/admin/dispute/{dispute_id}/resolve", data={
        "status": "resolved",
        "resolution_note": "Tim operasional mengonfirmasi jadwal pengiriman pengganti.",
    })
    assert resolved.status_code == 302
    with app.app_context():
        dispute = db.session.get(Dispute, dispute_id)
        assert dispute.status == "resolved"
        assert dispute.resolved_by_user_id is not None
        resolved_emails = EmailOutbox.query.filter(
            EmailOutbox.subject.like("Status sengketa%"),
            EmailOutbox.status == "pending",
        ).all()
        assert any(row.recipient_email == "buyer@company.test" and "resolved" in row.body
            for row in resolved_emails)
        assert any(row.recipient_email == "dispute-supplier@company.test" and "resolved" in row.body
            for row in resolved_emails)
    closed_reply = client.post(f"/disputes/{dispute_id}/messages", data={
        "body": "Pesan setelah penyelesaian tidak boleh masuk."
    })
    assert closed_reply.status_code == 409


def test_notifications_are_created_and_scoped_to_recipient(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        supplier_company = Company(name="PT Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Sewa excavator",
            category="Excavator", description="Unit 20 ton", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        listing = Listing(company=supplier_company, listing_type="equipment",
            title="Excavator 20 ton", category="Excavator", description="Rental excavator",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        db.session.add_all([supplier_company, rfq, listing])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1500000, lead_time="3 hari", valid_until=date.today()+timedelta(days=5))
        db.session.add(quote)
        db.session.commit()
        supplier = User(email="supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        db.session.add(supplier)
        db.session.commit()
        supplier_id = supplier.id
        buyer_id = buyer.id
        quote_id = quote.id
        buyer_notification_count = Notification.query.filter_by(recipient_user_id=buyer_id).count()

    accepted = client.post(f"/buyer/quote/{quote_id}/accept")
    assert accepted.status_code == 302
    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    notifications = supplier_client.get("/notifications")
    assert notifications.status_code == 200
    assert b"Penawaran diterima" in notifications.data
    with app.app_context():
        item = Notification.query.filter_by(recipient_user_id=supplier_id).one()
        assert item.is_read is False
        assert Notification.query.filter_by(recipient_user_id=buyer_id).count() == buyer_notification_count
        notification_id = item.id

    assert client.post(f"/notifications/{notification_id}/read").status_code == 404
    assert supplier_client.post(f"/notifications/{notification_id}/read").status_code == 302
    with app.app_context():
        assert db.session.get(Notification, notification_id).is_read is True



def test_rfq_rejects_non_finite_quantity(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    response = client.post("/buyer/rfq/new", data={
        "title": "Sewa excavator",
        "category": "Excavator",
        "quantity": "NaN",
        "unit": "unit",
        "description": "Kebutuhan unit excavator 20 ton",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Kuantitas harus berupa angka positif yang valid" in response.data
    with app.app_context():
        assert RFQ.query.count() == 0



def test_admin_can_reject_pending_company_with_reason(client, app):
    register(client, "buyer", "reject-company@company.test", "PT Reject Company", verified=False)
    with app.app_context():
        user = User.query.filter_by(email="reject-company@company.test").one()
        company_id = user.company_id
    admin_client = app.test_client()
    admin_client.post("/login", data={"email": "admin@alathub.test", "password": "admin-password-very-long"})
    response = admin_client.post(f"/admin/company/{company_id}/reject", data={"reason": "Dokumen legal tidak lengkap"})
    assert response.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="reject-company@company.test").one()
        assert user.company.verification_status == "rejected"
        assert user.is_active is True
        assert AuditLog.query.filter_by(event="COMPANY_REJECTED", object_id=company_id).one().details == "Dokumen legal tidak lengkap"
        queued = EmailOutbox.query.filter(
            EmailOutbox.idempotency_key == __import__("hashlib").sha256(
                f"company-rejected:{company_id}:{user.id}".encode("utf-8")
            ).hexdigest()
        ).one()
        assert queued.recipient_email == "reject-company@company.test"
        assert queued.subject == "Pendaftaran perusahaan belum dapat disetujui · AlatHub"
        assert "Dokumen legal tidak lengkap" in queued.body
        assert queued.status == "pending"
        notice = Notification.query.filter_by(
            recipient_user_id=user.id, title="Verifikasi perusahaan ditolak"
        ).one()
        assert "Dokumen legal tidak lengkap" in notice.body
    applicant = app.test_client()
    assert applicant.post("/login", data={
        "email": "reject-company@company.test",
        "password": "correct-horse-battery-staple",
    }).status_code == 302
    dashboard = applicant.get("/dashboard")
    assert dashboard.status_code == 200
    assert b"Verifikasi perusahaan ditolak" in dashboard.data
    assert b"Dokumen legal tidak lengkap" in dashboard.data
    assert applicant.get("/buyer/rfq/new").status_code == 403


def test_admin_can_suspend_and_restore_supplier_company(client, app):
    register(client, "supplier", "suspend@company.test", "PT Suspend")
    with app.app_context():
        supplier = User.query.filter_by(email="suspend@company.test").one()
        supplier.company.verification_status = "verified"
        company_id = supplier.company_id
        db.session.commit()
    admin_client = app.test_client()
    admin_client.post("/login", data={"email": "admin@alathub.test", "password": "admin-password-very-long"})
    response = admin_client.post(f"/admin/company/{company_id}/suspend", data={"reason": "Dokumen legal tidak valid"})
    assert response.status_code == 302
    with app.app_context():
        supplier = User.query.filter_by(email="suspend@company.test").one()
        assert supplier.is_active is False
        assert supplier.company.verification_status == "suspended"
        event = AuditLog.query.filter_by(event="COMPANY_SUSPENDED", object_id=company_id).one()
        assert event.details == "Dokumen legal tidak valid"
        queued = EmailOutbox.query.filter(
            EmailOutbox.idempotency_key == __import__("hashlib").sha256(
                f"company-suspended:{company_id}:{supplier.id}".encode("utf-8")
            ).hexdigest()
        ).one()
        assert queued.recipient_email == "suspend@company.test"
        assert queued.subject == "Akses perusahaan ditangguhkan · AlatHub"
        assert "Dokumen legal tidak valid" in queued.body
        assert queued.status == "pending"
    # Existing supplier session must be forced out after suspension.
    blocked_session = client.get("/dashboard")
    assert blocked_session.status_code == 302
    assert "/login" in blocked_session.headers["Location"]
    admin_client.post(f"/admin/company/{company_id}/restore")
    with app.app_context():
        supplier = User.query.filter_by(email="suspend@company.test").one()
        assert supplier.is_active is True
        assert supplier.company.verification_status == "verified"
        restored_event = AuditLog.query.filter_by(
            event="COMPANY_RESTORED", object_id=company_id
        ).one()
        assert "verified" in restored_event.details


def test_admin_cannot_publish_rejected_listing_or_reverify_suspended_company(client, app):
    register(client, "supplier", "state-guard@company.test", "PT State Guard")
    with app.app_context():
        supplier = User.query.filter_by(email="state-guard@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part", title="Rejected Part",
            category="Spare Part", description="Part", province="Kalimantan Timur", city="Balikpapan", status="rejected")
        db.session.add(listing)
        db.session.commit()
        company_id, listing_id = supplier.company_id, listing.id
    admin_client = app.test_client()
    admin_client.post("/login", data={"email": "admin@alathub.test", "password": "admin-password-very-long"})
    assert admin_client.post(f"/admin/listing/{listing_id}/publish").status_code == 409
    admin_client.post(f"/admin/company/{company_id}/suspend", data={"reason": "Review kepatuhan"})
    assert admin_client.post(f"/admin/company/{company_id}/verify").status_code == 409

def test_admin_listing_review_queue_shows_supplier_specs_and_photo_evidence(client, app):
    register(client, "supplier", "listing-review-context@company.test", "PT Listing Review Context")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-review-context@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Hydraulic Pump Review", category="Hydraulic Spare Part",
            description="Pompa hydraulic untuk excavator kelas 20 ton.",
            province="DKI Jakarta", city="Jakarta", brand="Komatsu",
            model="PC200", capacity="20 ton", condition="Baru",
            price_amount=1250000, price_unit="per unit", stock_qty=7,
            status="pending_review")
        db.session.add(listing)
        db.session.flush()
        photo = ListingPhoto(listing_id=listing.id,
            storage_name="review-queue-photo.jpg", original_name="pump.jpg",
            content_type="image/jpeg", size_bytes=1234)
        db.session.add(photo)
        db.session.commit()
        listing_id, photo_id = listing.id, photo.id

    admin_client = app.test_client()
    login = admin_client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert login.status_code == 302
    response = admin_client.get("/admin?listing_status=pending_review")
    assert response.status_code == 200
    for expected in (
        "Hydraulic Pump Review", "PT Listing Review Context",
        "Hydraulic Spare Part", "Komatsu", "PC200", "20 ton",
        "Baru", "1.250.000", "per unit", "7",
        "Pompa hydraulic untuk excavator kelas 20 ton.",
        f"/listing-photos/{photo_id}",
    ):
        assert expected.encode() in response.data
    assert f"/admin/listing/{listing_id}/publish".encode() in response.data


def test_admin_can_reject_pending_listing_with_reason(client, app):
    register(client, "supplier", "reject-listing@company.test", "PT Reject Listing")
    with app.app_context():
        supplier = User.query.filter_by(email="reject-listing@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part", title="Filter Reject",
            category="Spare Part", description="Filter", province="Kalimantan Timur", city="Balikpapan")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id
    admin_client = app.test_client()
    admin_client.post("/login", data={"email": "admin@alathub.test", "password": "admin-password-very-long"})
    response = admin_client.post(f"/admin/listing/{listing_id}/reject", data={"reason": "Foto dan spesifikasi tidak memadai"})
    assert response.status_code == 302
    # Moderation decisions are terminal; a stale publish/reject request cannot
    # overwrite the first admin decision.
    stale_publish = admin_client.post(f"/admin/listing/{listing_id}/publish")
    stale_reject = admin_client.post(f"/admin/listing/{listing_id}/reject", data={
        "reason": "Conflicting stale decision",
    })
    assert stale_publish.status_code == 409
    assert stale_reject.status_code == 409
    with app.app_context():
        assert db.session.get(Listing, listing_id).status == "rejected"
        event = AuditLog.query.filter_by(event="LISTING_REJECTED", object_id=listing_id).one()
        assert event.details == "Foto dan spesifikasi tidak memadai"

def test_supplier_is_notified_when_admin_publishes_or_rejects_listing(client, app):
    register(client, "supplier", "listing-moderation-notice@company.test", "PT Listing Moderation Notice")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-moderation-notice@company.test").one()
        supplier.company.verification_status = "verified"
        published_listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Hydraulic Pump Approved", category="Spare Part", description="Pompa hydraulic",
            province="Kalimantan Timur", city="Balikpapan")
        rejected_listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Hydraulic Hose Review", category="Spare Part", description="Selang hydraulic",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([published_listing, rejected_listing])
        db.session.commit()
        published_id, rejected_id, supplier_id = published_listing.id, rejected_listing.id, supplier.id

    admin_client = app.test_client()
    login = admin_client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert login.status_code == 302
    assert admin_client.post(f"/admin/listing/{published_id}/publish").status_code == 302
    assert admin_client.post(f"/admin/listing/{rejected_id}/reject", data={
        "reason": "Foto produk belum jelas",
    }).status_code == 302

    with app.app_context():
        assert db.session.get(Listing, published_id).status == "published"
        assert db.session.get(Listing, rejected_id).status == "rejected"
        approved_notice = Notification.query.filter_by(
            recipient_user_id=supplier_id,
            title="Listing berhasil dipublikasikan",
        ).one()
        rejected_notice = Notification.query.filter_by(
            recipient_user_id=supplier_id,
            title="Listing belum disetujui",
        ).one()
        assert "Hydraulic Pump Approved" in approved_notice.body
        assert approved_notice.target_url == "/dashboard"
        assert "Foto produk belum jelas" in rejected_notice.body
        assert "Hydraulic Hose Review" in rejected_notice.body
        assert rejected_notice.target_url == "/dashboard"
        approved_email = EmailOutbox.query.filter(
            EmailOutbox.subject == "Listing berhasil dipublikasikan · AlatHub",
            EmailOutbox.body.contains("Hydraulic Pump Approved"),
        ).one()
        rejected_email = EmailOutbox.query.filter(
            EmailOutbox.subject == "Listing belum disetujui · AlatHub",
            EmailOutbox.body.contains("Foto produk belum jelas"),
        ).one()
        assert approved_email.recipient_email == "listing-moderation-notice@company.test"
        assert rejected_email.recipient_email == "listing-moderation-notice@company.test"
        assert approved_email.status == "pending"
        assert rejected_email.status == "pending"


def test_admin_audit_trail_is_admin_only_and_filterable(client, app):
    with app.app_context():
        db.session.add(AuditLog(event="TEST_AUDIT_EVENT", object_type="test", object_id=42, details="Aktivitas uji"))
        db.session.add(AuditLog(event="OTHER_AUDIT_EVENT", object_type="test", object_id=43))
        db.session.commit()
    login = client.post("/login", data={"email": "admin@alathub.test", "password": "admin-password-very-long"})
    assert login.status_code == 302
    response = client.get("/admin/audit?event=TEST_AUDIT_EVENT")
    assert response.status_code == 200
    assert b"TEST_AUDIT_EVENT" in response.data
    # The filter restricts rendered audit rows; all event types remain in the
    # filter dropdown so an administrator can select another event afterwards.
    assert b"<article class=\"item\"><b>OTHER_AUDIT_EVENT</b>" not in response.data
    assert b"Aktivitas uji" in response.data
    client.post("/logout")
    register(client, "buyer", "buyer-audit@company.test", "PT Buyer Audit")
    assert client.get("/admin/audit").status_code == 403

def test_health_checks_database_and_security_headers(client):
    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json == {"status": "ok", "service": "alathub"}

    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["database"] == "ready"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_authenticated_workspace_responses_are_not_cached(client):
    register(client, "buyer", "private-cache-buyer@company.test", "PT Private Cache Buyer")
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "no-store, private"
    assert response.headers.get("Pragma") == "no-cache"


def test_supplier_service_area_matches_rfqs_outside_home_province(client, app):
    register(client, "supplier", "supplier@company.test", "PT Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.add(Listing(company_id=supplier.company_id, listing_type="rental",
            title="Excavator 20 ton", category="Excavator", description="Rental excavator",
            province="Kalimantan Timur", city="Balikpapan", status="published"))
        buyer_company = Company(name="PT Buyer", province="DKI Jakarta",
            city="Jakarta Selatan", verification_status="verified")
        rfq = RFQ(buyer_company=buyer_company, title="Rental excavator Jakarta",
            category="Excavator", description="Kebutuhan proyek Jakarta", quantity=1,
            unit="unit", province="dki jakarta", city="Jakarta Selatan")
        db.session.add_all([buyer_company, rfq])
        db.session.commit()
        rfq_id = rfq.id

    saved = client.post("/supplier/service-areas", data={
        "provinces": "DKI Jakarta\nJawa Barat",
    }, follow_redirects=True)
    assert saved.status_code == 200
    assert b"Cakupan layanan supplier diperbarui" in saved.data
    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert b"Rental excavator Jakarta" in dashboard.data
    assert client.get(f"/supplier/rfq/{rfq_id}").status_code == 200
    with app.app_context():
        assert CompanyServiceArea.query.filter_by(
            company_id=User.query.filter_by(email="supplier@company.test").one().company_id,
            province="DKI Jakarta",
        ).count() == 1


def test_supplier_service_area_normalizes_and_rejects_unknown_provinces(client, app):
    register(client, "supplier", "supplier@company.test", "PT Supplier")
    valid = client.post("/supplier/service-areas", data={
        "provinces": " jawa barat  \nJAWA BARAT\nntb\nKalimantan Timur",
    }, follow_redirects=True)
    assert valid.status_code == 200
    assert "Cakupan layanan supplier diperbarui".encode() in valid.data
    with app.app_context():
        supplier = User.query.filter_by(email="supplier@company.test").one()
        areas = [x.province for x in CompanyServiceArea.query.filter_by(company_id=supplier.company_id).order_by(CompanyServiceArea.province).all()]
        assert areas == ["Jawa Barat", "Nusa Tenggara Barat"]
    invalid = client.post("/supplier/service-areas", data={
        "provinces": "Jawa Barat\nProvinsi Antah Berantah",
    }, follow_redirects=True)
    assert invalid.status_code == 200
    assert "Nama provinsi tidak dikenali".encode() in invalid.data
    with app.app_context():
        supplier = User.query.filter_by(email="supplier@company.test").one()
        areas = [x.province for x in CompanyServiceArea.query.filter_by(company_id=supplier.company_id).all()]
        assert areas == ["Jawa Barat", "Nusa Tenggara Barat"]


def test_registration_requires_canonical_indonesian_province(client, app):
    invalid = client.post("/register", data={
        "company_name": "PT Provinsi Invalid",
        "email": "invalid-province@company.test",
        "password": "correct-horse-battery-staple",
        "role": "buyer",
        "province": "Provinsi Antah Berantah",
        "city": "Kota Contoh",
    }, follow_redirects=True)
    assert invalid.status_code == 200
    assert "38 provinsi resmi Indonesia".encode() in invalid.data
    with app.app_context():
        assert User.query.filter_by(email="invalid-province@company.test").first() is None

    valid = client.post("/register", data={
        "company_name": "PT Provinsi Valid",
        "email": "valid-province@company.test",
        "password": "correct-horse-battery-staple",
        "role": "buyer",
        "province": " kalimantan timur ",
        "city": "Balikpapan",
    }, follow_redirects=True)
    assert valid.status_code == 200
    with app.app_context():
        user = User.query.filter_by(email="valid-province@company.test").one()
        assert user.company.province == "Kalimantan Timur"


def test_buyer_quote_comparison_orders_by_estimated_total(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@company.test").one()
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan excavator",
            category="Excavator", description="Kebutuhan proyek", quantity=2, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        suppliers = [
            Company(name="PT Supplier Mahal", province="Kalimantan Timur",
                city="Balikpapan", verification_status="verified"),
            Company(name="PT Supplier Hemat", province="Kalimantan Timur",
                city="Samarinda", verification_status="verified"),
        ]
        db.session.add_all([rfq, *suppliers])
        db.session.flush()
        db.session.add_all([
            Quote(rfq_id=rfq.id, supplier_company_id=suppliers[0].id,
                unit_price=900000, tax_amount=100000, delivery_charge=50000,
                lead_time="3 hari", valid_until=date.today()+timedelta(days=7)),
            Quote(rfq_id=rfq.id, supplier_company_id=suppliers[1].id,
                unit_price=800000, tax_amount=50000, delivery_charge=250000,
                lead_time="4 hari", valid_until=date.today()+timedelta(days=7)),
        ])
        db.session.commit()
        rfq_id = rfq.id
    response = client.get(f"/buyer/rfq/{rfq_id}")
    assert response.status_code == 200
    html = response.data.decode()
    assert html.index("PT Supplier Hemat") < html.index("PT Supplier Mahal")
    assert "Estimasi total: Rp 1900000.00" in html


def test_buyer_rfq_can_set_needed_date_and_reject_past_date(client, app):
    register(client, "buyer", "buyer@company.test", "PT Buyer")
    yesterday = (date.today()-timedelta(days=1)).isoformat()
    rejected = client.post("/buyer/rfq/new", data={
        "title": "Rental excavator",
        "category": "Excavator",
        "quantity": "1",
        "unit": "unit",
        "description": "Rental untuk proyek.",
        "needed_date": yesterday,
    }, follow_redirects=True)
    assert rejected.status_code == 200
    assert b"Tanggal kebutuhan tidak boleh berada di masa lalu" in rejected.data
    with app.app_context():
        assert RFQ.query.count() == 0

    needed = (date.today()+timedelta(days=14)).isoformat()
    accepted = client.post("/buyer/rfq/new", data={
        "title": "Rental excavator",
        "category": "Excavator",
        "quantity": "1",
        "unit": "unit",
        "description": "Rental untuk proyek.",
        "needed_date": needed,
    }, follow_redirects=True)
    assert accepted.status_code == 200
    with app.app_context():
        assert RFQ.query.one().needed_date == date.fromisoformat(needed)

def test_admin_dashboard_filters_companies_and_listings(client, app):
    register(client, "supplier", "filter-supplier@company.test", "PT Filter Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="filter-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.add_all([
            Listing(company_id=supplier.company_id, listing_type="part",
                title="Hydraulic Filter 320", category="Spare Part",
                description="Filter excavator", province="Kalimantan Timur",
                city="Balikpapan", status="published"),
            Listing(company_id=supplier.company_id, listing_type="part",
                title="Oil Pump 320", category="Spare Part",
                description="Oil pump excavator", province="Kalimantan Timur",
                city="Balikpapan", status="pending_review"),
        ])
        db.session.add(Company(name="PT Other Company", province="DKI Jakarta",
            city="Jakarta", verification_status="pending"))
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    response = admin.get("/admin?q=Hydraulic&listing_status=published")
    assert response.status_code == 200
    html = response.data.decode()
    assert "Hydraulic Filter 320" in html
    assert "Oil Pump 320" not in html
    assert "PT Other Company" not in html

    pending_companies = admin.get("/admin?company_status=pending")
    assert pending_companies.status_code == 200
    assert "PT Other Company" in pending_companies.data.decode()

def test_admin_can_suspend_and_restore_one_member_without_suspending_company(client, app):
    register(client, "supplier", "member-status@company.test", "PT Member Status")
    with app.app_context():
        member = User.query.filter_by(email="member-status@company.test").one()
        member.company.verification_status = "verified"
        member_id = member.id
        company_id = member.company_id
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    suspended = admin.post(f"/admin/user/{member_id}/status", data={
        "action": "suspend",
        "reason": "Pelanggaran kebijakan komunikasi.",
    })
    assert suspended.status_code == 302
    with app.app_context():
        member = db.session.get(User, member_id)
        assert member.is_active is False
        assert member.company.verification_status == "verified"
        event = AuditLog.query.filter_by(
            event="USER_ACCOUNT_SUSPENDED", object_id=member_id
        ).one()
        assert event.details == "Pelanggaran kebijakan komunikasi."

    # Keep the old session idle through suspension and restoration. It must
    # not become valid again merely because the account was reactivated.
    restored = admin.post(f"/admin/user/{member_id}/status", data={
        "action": "restore",
    })
    assert restored.status_code == 302
    forced_logout = client.get("/dashboard")
    assert forced_logout.status_code == 302
    assert "/login" in forced_logout.headers["Location"]
    with app.app_context():
        member = db.session.get(User, member_id)
        assert member.is_active is True
        assert member.company.verification_status == "verified"
        assert AuditLog.query.filter_by(
            event="USER_ACCOUNT_RESTORED", object_id=member_id
        ).count() == 1
        assert db.session.get(Company, company_id).verification_status == "verified"


def test_admin_member_status_change_rejects_suspended_company_even_if_member_session_is_active(client, app):
    register(client, "supplier", "member-suspended-company@company.test", "PT Member Suspended Company")
    with app.app_context():
        member = User.query.filter_by(email="member-suspended-company@company.test").one()
        member.company.verification_status = "suspended"
        member.is_active = True  # Isolate the route-level company guard from the login guard.
        member_id = member.id
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    response = admin.post(f"/admin/user/{member_id}/status", data={
        "action": "restore",
    })
    assert response.status_code == 409
    with app.app_context():
        member = db.session.get(User, member_id)
        assert member.is_active is True
        assert member.company.verification_status == "suspended"
        assert AuditLog.query.filter(
            AuditLog.object_type == "user",
            AuditLog.object_id == member_id,
            AuditLog.event.in_(("USER_ACCOUNT_SUSPENDED", "USER_ACCOUNT_RESTORED")),
        ).count() == 0


def test_admin_cannot_suspend_another_admin_account(client, app):
    with app.app_context():
        admin_company = Company(name="Second Admin Org", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        second_admin = User(email="second-admin@alathub.test", role="admin",
            company=admin_company)
        second_admin.set_password("another-admin-password-long")
        db.session.add_all([admin_company, second_admin])
        db.session.commit()
        admin_id = second_admin.id

    response = client.post(f"/admin/user/{admin_id}/status", data={
        "action": "suspend", "reason": "Test",
    })
    assert response.status_code == 302  # Admin UI uses post/redirect/get for rejected actions.
    with app.app_context():
        assert db.session.get(User, admin_id).is_active is True

def test_company_restore_preserves_prior_individual_account_suspension(client, app):
    register(client, "supplier", "preserve-status@company.test", "PT Preserve Status")
    with app.app_context():
        member = User.query.filter_by(email="preserve-status@company.test").one()
        member.company.verification_status = "verified"
        member_id = member.id
        company_id = member.company_id
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert admin.post(f"/admin/user/{member_id}/status", data={
        "action": "suspend", "reason": "Pemeriksaan kepatuhan individual.",
    }).status_code == 302
    assert admin.post(f"/admin/company/{company_id}/suspend", data={
        "reason": "Pemeriksaan kepatuhan perusahaan.",
    }).status_code == 302
    assert admin.post(f"/admin/company/{company_id}/restore").status_code == 302

    with app.app_context():
        member = db.session.get(User, member_id)
        assert member.company.verification_status == "verified"
        assert member.is_active is False

    assert admin.post(f"/admin/user/{member_id}/status", data={
        "action": "restore",
    }).status_code == 302
    with app.app_context():
        assert db.session.get(User, member_id).is_active is True



def test_order_milestone_updates_are_role_scoped_and_audited(client, app):
    register(client, "buyer", "milestone-buyer@company.test", "PT Milestone Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="milestone-buyer@company.test").one()
        supplier_company = Company(name="PT Milestone Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="milestone-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        supplier_finance = User(email="milestone-finance@company.test", role="supplier",
            company=supplier_company, company_role="finance")
        supplier_finance.set_password("milestone-finance-password-long")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental excavator",
            category="Excavator", description="Rental unit", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier, supplier_finance, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    # Buyer cannot claim a supplier-only milestone.
    assert client.post(f"/orders/{order_id}/updates", data={
        "milestone": "arrived", "description": "Alat tiba di lokasi"
    }).status_code == 400

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "milestone-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert supplier_client.post(f"/orders/{order_id}/updates", data={
        "milestone": "arrived", "description": "Excavator tiba di lokasi proyek."
    }).status_code == 302
    assert supplier_client.post(f"/orders/{order_id}/updates", data={
        "milestone": "acceptance", "description": "Buyer menyetujui serah terima."
    }).status_code == 400

    response = client.get(f"/orders/{order_id}")
    assert response.status_code == 200
    assert b"Excavator tiba di lokasi proyek." in response.data
    with app.app_context():
        update = OrderUpdate.query.filter_by(order_id=order_id).one()
        assert update.milestone == "arrived"
        assert AuditLog.query.filter_by(event="ORDER_MILESTONE_RECORDED",
            object_type="order", object_id=order_id).count() == 1


def test_order_milestone_rejects_contact_details(client, app):
    register(client, "buyer", "milestone-contact-buyer@company.test", "PT Milestone Contact Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="milestone-contact-buyer@company.test").one()
        supplier_company = Company(name="PT Contact Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="milestone-contact-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Spare part",
            category="Spare Part", description="Hydraulic filter", quantity=1, unit="pcs",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.commit()
        order_id = order.id
    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "milestone-contact-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = supplier_client.post(f"/orders/{order_id}/updates", data={
        "milestone": "dispatched", "description": "Hubungi WA 0812-3456-7890"
    })
    assert response.status_code == 400
    with app.app_context():
        assert OrderUpdate.query.filter_by(order_id=order_id).count() == 0


def test_order_documents_are_private_and_participant_scoped(client, app, tmp_path, monkeypatch):
    app.config["PRIVATE_UPLOAD_DIR"] = str(tmp_path / "private-order-files")
    register(client, "buyer", "docs-buyer@company.test", "PT Docs Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="docs-buyer@company.test").one()
        supplier_company = Company(name="PT Docs Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="docs-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        observer = User(email="docs-observer@company.test", role="supplier",
            company=supplier_company, company_role="observer", company_member_active=True)
        observer.set_password("correct-horse-battery-staple")
        outsider_company = Company(name="PT Docs Outsider", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        outsider = User(email="docs-outsider@company.test", role="buyer", company=outsider_company)
        outsider.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Hydraulic pump",
            category="Spare Part", description="Pump excavator", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier, observer, outsider_company, outsider, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    # A matching extension alone is insufficient: reject malformed content
    # before any private object or SQL metadata is created.
    malformed = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Surat jalan",
        "document": (BytesIO(b"not really a PDF"), "spoofed.pdf"),
    }, content_type="multipart/form-data")
    assert malformed.status_code == 400
    with app.app_context():
        assert OrderDocument.query.filter_by(order_id=order_id).count() == 0
        assert not (tmp_path / "private-order-files").exists()

    uploaded = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Surat jalan",
        "document": (BytesIO(b"%PDF-1.7\\nprivate proof"), "surat-jalan.pdf"),
    }, content_type="multipart/form-data")
    assert uploaded.status_code == 302
    with app.app_context():
        doc = OrderDocument.query.filter_by(order_id=order_id).one()
        document_id = doc.id
        assert (tmp_path / "private-order-files" / doc.storage_name).is_file()
        assert AuditLog.query.filter_by(event="ORDER_DOCUMENT_UPLOADED",
            object_type="order", object_id=order_id).count() == 1
        document_notice = EmailOutbox.query.filter_by(
            recipient_email="docs-supplier@company.test", status="pending"
        ).one()
        assert "Dokumen baru" in document_notice.subject
        assert "Surat jalan" in document_notice.body
        assert f"/orders/{order_id}" in document_notice.body

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "docs-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    download = supplier_client.get(f"/orders/{order_id}/documents/{document_id}")
    assert download.status_code == 200
    assert download.data.startswith(b"%PDF-")
    cache_directives = {item.strip().lower() for item in download.headers.get("Cache-Control", "").split(",")}
    assert {"no-store", "private"} <= cache_directives
    assert download.headers.get("X-Content-Type-Options") == "nosniff"
    assert download.headers.get("X-Frame-Options") == "DENY"
    assert download.headers.get("Content-Disposition", "").startswith("attachment;")

    # An active tenant member outside the upload permission set cannot read
    # private order documents merely by belonging to the supplier company.
    observer_client = app.test_client()
    observer_client.post("/login", data={
        "email": "docs-observer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert observer_client.get(
        f"/orders/{order_id}/documents/{document_id}"
    ).status_code == 403

    # Revoking supplier verification must revoke access to private order documents.
    with app.app_context():
        supplier = User.query.filter_by(email="docs-supplier@company.test").one()
        supplier.company.verification_status = "pending"
        db.session.commit()
    assert supplier_client.get(
        f"/orders/{order_id}/documents/{document_id}"
    ).status_code == 404
    revoked_upload = supplier_client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Dokumen setelah pencabutan",
        "document": (BytesIO(b"%PDF-1.7 revoked"), "revoked.pdf"),
    }, content_type="multipart/form-data")
    assert revoked_upload.status_code == 404

    # The private object store is not part of the SQL transaction. A failed
    # metadata commit must roll back the row and remove the newly written object.
    def fail_document_commit():
        raise RuntimeError("simulated database commit failure")

    monkeypatch.setattr(app_module.db.session, "commit", fail_document_commit)
    with pytest.raises(RuntimeError, match="simulated database commit failure"):
        client.post(f"/orders/{order_id}/documents", data={
            "document_type": "Dokumen kedua",
            "document": (BytesIO(b"%PDF-1.7\\nrollback proof"), "rollback.pdf"),
        }, content_type="multipart/form-data")
    with app.app_context():
        assert OrderDocument.query.filter_by(order_id=order_id).count() == 1
        assert len(list((tmp_path / "private-order-files").iterdir())) == 1

    # Authorized participants receive private, non-cacheable download headers.
    monkeypatch.setattr(app_module, "read_private_file", lambda *args, **kwargs: b"%PDF-test")
    authorized_document = client.get(f"/orders/{order_id}/documents/{document_id}")
    assert authorized_document.status_code == 200
    assert authorized_document.headers["X-Content-Type-Options"] == "nosniff"
    assert authorized_document.headers["Cache-Control"] == "private, no-store"
    assert authorized_document.headers["Content-Security-Policy"] == "default-src 'none'; sandbox"

    outsider_client = app.test_client()
    outsider_client.post("/login", data={
        "email": "docs-outsider@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert outsider_client.get(f"/orders/{order_id}/documents/{document_id}").status_code == 404


def test_order_document_rejects_fake_pdf_and_external_contact(client, app, tmp_path, monkeypatch):
    app.config["PRIVATE_UPLOAD_DIR"] = str(tmp_path / "private-order-files")
    register(client, "buyer", "docs-invalid-buyer@company.test", "PT Docs Invalid Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="docs-invalid-buyer@company.test").one()
        supplier_company = Company(name="PT Docs Invalid Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="docs-invalid-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Filter",
            category="Spare Part", description="Filter", quantity=1, unit="pcs",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    fake = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Invoice",
        "document": (BytesIO(b"not really a pdf"), "invoice.pdf"),
    }, content_type="multipart/form-data")
    assert fake.status_code == 400
    contact = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Invoice WA 0812-3456-7890",
        "document": (BytesIO(b"%PDF-1.7\\nvalid signature"), "invoice.pdf"),
    }, content_type="multipart/form-data")
    assert contact.status_code == 400
    filename_contact = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Invoice",
        "document": (BytesIO(b"%PDF-1.7\nvalid signature"), "WA-0812-3456-7890.pdf"),
    }, content_type="multipart/form-data")
    assert filename_contact.status_code == 400
    domain_filename = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Invoice",
        "document": (BytesIO(b"%PDF-1.7\nvalid signature"), "catalog-alatberat.co.id.pdf"),
    }, content_type="multipart/form-data")
    assert domain_filename.status_code == 400

    def scanner_unavailable(*args, **kwargs):
        raise RuntimeError("scanner unavailable")
    monkeypatch.setattr(app_module, "scan_upload", scanner_unavailable)
    unavailable = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Invoice",
        "document": (BytesIO(b"%PDF-1.7\\nvalid signature"), "invoice.pdf"),
    }, content_type="multipart/form-data")
    assert unavailable.status_code == 503

    def malware_detected(*args, **kwargs):
        raise ValueError("malware detected")
    monkeypatch.setattr(app_module, "scan_upload", malware_detected)
    rejected = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Invoice",
        "document": (BytesIO(b"%PDF-1.7\\nmalware signature"), "invoice.pdf"),
    }, content_type="multipart/form-data")
    assert rejected.status_code == 400
    with app.app_context():
        assert OrderDocument.query.filter_by(order_id=order_id).count() == 0
        assert AuditLog.query.filter_by(event="ORDER_DOCUMENT_MALWARE_REJECTED",
            object_type="order", object_id=order_id).count() == 1


def test_buyer_payment_submission_and_admin_manual_review(client, app):
    register(client, "buyer", "pay-buyer@company.test", "PT Payment Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="pay-buyer@company.test").one()
        supplier_company = Company(name="PT Payment Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental dump truck",
            category="Dump Truck", description="Rental armada", quantity=2, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=500000, tax_amount=100000, delivery_charge=50000,
            lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()
        invoice = OrderInvoice(order_id=order.id, invoice_number="AH-PRO-TEST-000001",
            buyer_name=buyer.company.name, supplier_name=supplier_company.name,
            description=rfq.title, quantity=rfq.quantity, unit=rfq.unit,
            unit_price=quote.unit_price, tax_amount=quote.tax_amount,
            delivery_charge=quote.delivery_charge, subtotal=1000000,
            total_amount=1150000, currency="IDR")
        db.session.add(invoice)
        db.session.commit()
        order_id = order.id

    proof = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Bukti transfer",
        "document": (BytesIO(b"%PDF-1.7\\ntransfer receipt"), "bukti-transfer.pdf"),
    }, content_type="multipart/form-data")
    assert proof.status_code == 302
    # A later replacement proof must be attached to this payment attempt,
    # rather than whichever file happens to be newest when an admin reviews it.
    newer_proof = client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Bukti transfer",
        "document": (BytesIO(b"%PDF-1.7\\nreplacement transfer receipt"), "bukti-transfer-terbaru.pdf"),
    }, content_type="multipart/form-data")
    assert newer_proof.status_code == 302

    with app.app_context():
        buyer_company = Company.query.filter_by(name="PT Payment Buyer").one()
        buyer_company.verification_status = "pending"
        db.session.commit()
    revoked_submission = client.post(f"/orders/{order_id}/payments", data={
        "transaction_reference": "TRX-ALATHUB-REVOKED"
    })
    assert revoked_submission.status_code == 404
    with app.app_context():
        buyer_company = Company.query.filter_by(name="PT Payment Buyer").one()
        buyer_company.verification_status = "verified"
        invoice = OrderInvoice.query.filter_by(order_id=order_id).one()
        invoice.total_amount = Decimal("1150000.50")
        db.session.commit()
    fractional_invoice = client.post(f"/orders/{order_id}/payments", data={
        "transaction_reference": "TRX-ALATHUB-FRACTIONAL"
    })
    assert fractional_invoice.status_code == 409
    with app.app_context():
        assert PaymentRecord.query.filter_by(order_id=order_id).count() == 0
        invoice = OrderInvoice.query.filter_by(order_id=order_id).one()
        invoice.total_amount = 1150000
        db.session.commit()

    submitted = client.post(f"/orders/{order_id}/payments", data={
        "transaction_reference": "TRX-ALATHUB-0001"
    }, follow_redirects=True)
    assert submitted.status_code == 200
    with app.app_context():
        payment = PaymentRecord.query.filter_by(order_id=order_id).one()
        assert payment.status == "submitted"
        payment_id = payment.id
        linked_proof = db.session.get(OrderDocument, payment.proof_document_id)
        assert linked_proof is not None
        assert linked_proof.original_name == "bukti-transfer-terbaru.pdf"
        linked_proof_id = linked_proof.id
        duplicate = PaymentRecord(
            order_id=order_id,
            submitted_by_user_id=payment.submitted_by_user_id,
            amount=payment.amount,
            transaction_reference="  trx-alathub-0001  ",
        )
        db.session.add(duplicate)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        duplicate_order_payment = PaymentRecord(
            order_id=order_id,
            submitted_by_user_id=payment.submitted_by_user_id,
            amount=payment.amount,
            transaction_reference="TRX-ALATHUB-0002",
        )
        db.session.add(duplicate_order_payment)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        assert PaymentRecord.query.filter_by(order_id=order_id).count() == 1

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    review_queue = admin_client.get("/admin/payments")
    assert review_queue.status_code == 200
    assert b"Buka bukti transfer privat" in review_queue.data
    assert b"Menunggu pemeriksaan" in review_queue.data
    assert f"/orders/{order_id}/documents/{linked_proof_id}".encode() in review_queue.data
    assert b"1 pembayaran sesuai filter" in review_queue.data
    assert admin_client.get("/admin/payments?status=invalid").status_code == 400
    # An older valid transfer proof must not substitute for the exact proof
    # linked to this payment attempt when an administrator verifies it.
    with app.app_context():
        linked_proof = db.session.get(OrderDocument, linked_proof_id)
        linked_proof.document_type = "Surat jalan"
        db.session.commit()
    wrong_proof_review = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Jangan menerima bukti yang tidak terikat"
    })
    assert wrong_proof_review.status_code == 409
    with app.app_context():
        linked_proof = db.session.get(OrderDocument, linked_proof_id)
        linked_proof.document_type = "Bukti transfer"
        db.session.commit()
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        invoice = OrderInvoice.query.filter_by(order_id=order_id).one()
        payment.amount = 1149999
        db.session.commit()
    mismatch = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Nominal belum cocok"
    })
    assert mismatch.status_code == 409
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        invoice = OrderInvoice.query.filter_by(order_id=order_id).one()
        payment.amount = Decimal("1150000.50")
        invoice.total_amount = Decimal("1150000.50")
        db.session.commit()
    fractional = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Nominal pecahan tidak boleh diterima"
    })
    assert fractional.status_code == 409
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        invoice = OrderInvoice.query.filter_by(order_id=order_id).one()
        assert payment.status == "submitted"
        payment.amount = 1150000
        invoice.total_amount = 1150000
        db.session.commit()
    reviewed = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Mutasi bank sudah dicocokkan"
    }, follow_redirects=True)
    assert reviewed.status_code == 200
    verified_queue = admin_client.get("/admin/payments?status=verified")
    assert verified_queue.status_code == 200
    assert b"1 pembayaran sesuai filter" in verified_queue.data
    empty_submitted_queue = admin_client.get("/admin/payments?status=submitted")
    assert empty_submitted_queue.status_code == 200
    assert b"0 pembayaran sesuai filter" in empty_submitted_queue.data
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        assert payment.status == "verified"
        assert payment.reviewed_by_user_id is not None
        assert AuditLog.query.filter_by(event="PAYMENT_VERIFIED",
            object_type="order", object_id=order_id).count() == 1
        order = db.session.get(Order, order_id)
        order.status = "completed"
        db.session.commit()

    late_submission = client.post(f"/orders/{order_id}/payments", data={
        "transaction_reference": "TRX-ALATHUB-LATE"
    })
    assert late_submission.status_code == 409

    # A verified order payment cannot be submitted or verified a second time.
    duplicate_submission = client.post(f"/orders/{order_id}/payments", data={
        "transaction_reference": "TRX-SECOND-PAYMENT"
    })
    assert duplicate_submission.status_code == 409


def test_payment_reference_cannot_be_reused_across_orders(client, app):
    register(client, "buyer", "payment-ref-buyer@company.test", "PT Payment Ref Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="payment-ref-buyer@company.test").one()
        supplier_company = Company(name="PT Payment Ref Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfqs = [
            RFQ(buyer_company_id=buyer.company_id, title=f"Filter order {n}",
                category="Spare Part", description="Filter", quantity=1, unit="pcs",
                province="DKI Jakarta", city="Jakarta")
            for n in (1, 2)
        ]
        db.session.add_all([supplier_company, *rfqs])
        db.session.flush()
        quotes = [
            Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
                unit_price=100000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
            for rfq in rfqs
        ]
        db.session.add_all(quotes)
        db.session.flush()
        orders = [
            Order(rfq_id=rfq.id, quote_id=quote.id,
                buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
            for rfq, quote in zip(rfqs, quotes)
        ]
        db.session.add_all(orders)
        db.session.flush()
        db.session.add(PaymentRecord(order_id=orders[0].id, submitted_by_user_id=buyer.id,
            amount=100000, transaction_reference="BANK-REF-UNIQUE-001", status="verified"))
        db.session.flush()
        duplicate = PaymentRecord(order_id=orders[1].id, submitted_by_user_id=buyer.id,
            amount=100000, transaction_reference=" bank-ref-unique-001 ", status="submitted")
        db.session.add(duplicate)
        # Normalized reference uniqueness is enforced at the DB layer before
        # a second order can persist the same bank transaction reference.
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

def test_payment_review_rejects_duplicate_review_and_non_admin(client, app):
    register(client, "buyer", "pay-guard-buyer@company.test", "PT Payment Guard Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="pay-guard-buyer@company.test").one()
        supplier_company = Company(name="PT Payment Guard Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Filter oil",
            category="Spare Part", description="Filter", quantity=1, unit="pcs",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=100000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()
        invoice = OrderInvoice(order_id=order.id, invoice_number="AH-PRO-TEST-000002",
            buyer_name=buyer.company.name, supplier_name=supplier_company.name,
            description=rfq.title, quantity=rfq.quantity, unit=rfq.unit,
            unit_price=quote.unit_price, tax_amount=0, delivery_charge=0,
            subtotal=100000, total_amount=100000, currency="IDR")
        db.session.add(invoice)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=100000, transaction_reference="TRX-PENDING-2")
        db.session.add(payment)
        db.session.commit()
        payment_id = payment.id

    denied = client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Test"
    })
    assert denied.status_code == 403
    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    first = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "rejected", "admin_note": "Bukti tidak cocok"
    })
    assert first.status_code == 302
    second = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Percobaan perubahan status"
    })
    assert second.status_code == 409


def test_order_chat_keeps_negotiation_on_platform_and_blocks_contact_details(client, app):
    register(client, "buyer", "chat-buyer@company.test", "PT Chat Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="chat-buyer@company.test").one()
        supplier_company = Company(name="PT Chat Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier_user = User(email="chat-supplier@company.test", role="supplier", company=supplier_company)
        supplier_user.set_password("correct-horse-battery-staple")
        finance = User(email="chat-finance@company.test", role="buyer",
            company_id=buyer.company_id, company_role="finance")
        finance.set_password("chat-finance-password-long")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Excavator 20 ton",
            category="Excavator", description="Rental excavator", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier_company, supplier_user, finance, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()
        db.session.add_all([
            OrderUpdate(
                order_id=order.id, actor_user_id=supplier_user.id,
                actor_company_id=supplier_company.id, milestone="mobilization",
                description="PRIVATE_OPERATIONAL_UPDATE_MARKER",
            ),
            AuditLog(
                actor_user_id=supplier_user.id, event="PRIVATE_OPERATIONAL_AUDIT_MARKER",
                object_type="order", object_id=order.id,
                details="PRIVATE_OPERATIONAL_AUDIT_DETAIL_MARKER",
            ),
            OrderDocument(
                order_id=order.id, uploaded_by_user_id=supplier_user.id,
                uploaded_by_company_id=supplier_company.id,
                original_name="surat-jalan.pdf", storage_name="finance-hidden-delivery-doc",
                document_type="Surat jalan", size_bytes=100,
            ),
            OrderDocument(
                order_id=order.id, uploaded_by_user_id=supplier_user.id,
                uploaded_by_company_id=supplier_company.id,
                original_name="invoice.pdf", storage_name="finance-visible-invoice",
                document_type="Invoice", size_bytes=100,
            ),
        ])
        db.session.commit()
        order_id = order.id
        operational_document_id = OrderDocument.query.filter_by(
            storage_name="finance-hidden-delivery-doc"
        ).one().id

    finance_client = app.test_client()
    finance_client.post("/login", data={
        "email": "chat-finance@company.test",
        "password": "chat-finance-password-long",
    })
    finance_page = finance_client.get(f"/orders/{order_id}")
    assert finance_page.status_code == 200
    assert b'action="/orders/' + str(order_id).encode() + b'/messages' not in finance_page.data
    # Finance retains the order's commercial/payment view, but not operational
    # milestone notes or the internal order activity audit trail.
    assert b"PRIVATE_OPERATIONAL_UPDATE_MARKER" not in finance_page.data
    assert b"PRIVATE_OPERATIONAL_AUDIT_MARKER" not in finance_page.data
    assert b"PRIVATE_OPERATIONAL_AUDIT_DETAIL_MARKER" not in finance_page.data
    assert b"surat-jalan.pdf" not in finance_page.data
    assert b"invoice.pdf" in finance_page.data
    assert finance_client.get(
        f"/orders/{order_id}/documents/{operational_document_id}"
    ).status_code == 404
    finance_upload = finance_client.post(
        f"/orders/{order_id}/documents",
        data={
            "document_type": "Surat jalan",
            "document": (BytesIO(b"%PDF-1.7 finance must not upload dispatch docs"), "surat-jalan.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert finance_upload.status_code == 403
    owner_page = client.get(f"/orders/{order_id}")
    assert owner_page.status_code == 200
    assert b"PRIVATE_OPERATIONAL_UPDATE_MARKER" in owner_page.data
    assert b"PRIVATE_OPERATIONAL_AUDIT_DETAIL_MARKER" in owner_page.data
    assert finance_client.post(f"/orders/{order_id}/messages", data={
        "body": "Mohon konfirmasi jadwal mobilisasi.",
    }).status_code == 403

    sent = client.post(f"/orders/{order_id}/messages", data={
        "body": "Mohon konfirmasi jadwal mobilisasi melalui ruang order ini."
    }, follow_redirects=True)
    assert sent.status_code == 200
    blocked = client.post(f"/orders/{order_id}/messages", data={
        "body": "Hubungi saya di 0812-3456-7890"
    })
    assert blocked.status_code == 400
    with app.app_context():
        sent_message = OrderMessage.query.filter_by(order_id=order_id).one()
        assert sent_message.sender_company_id == User.query.filter_by(
            email="chat-buyer@company.test").one().company_id
        assert sent_message.recipient_company_id == User.query.filter_by(
            email="chat-supplier@company.test").one().company_id
        assert AuditLog.query.filter_by(event="ORDER_MESSAGE_SENT",
            object_type="order_message").count() == 1
        assert Notification.query.filter_by(title="Pesan order baru").count() == 1


def test_commission_rate_snapshot_due_and_waiver_are_audited(client, app):
    register(client, "buyer", "commission-buyer@company.test", "PT Commission Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="commission-buyer@company.test").one()
        buyer.company.verification_status = "verified"
        supplier_company = Company(name="PT Commission Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier_member = User(email="commission-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier_member.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan spare part",
            category="Spare Part", description="Spare part alat berat", quantity=2, unit="pcs",
            province="DKI Jakarta", city="Jakarta")
        listing = Listing(company=supplier_company, listing_type="part",
            title="Filter spare part", category="Spare Part", description="Spare part alat berat",
            province="DKI Jakarta", city="Jakarta", stock_qty=20, status="published")
        db.session.add_all([supplier_company, supplier_member, rfq, listing])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        db.session.add(PlatformSetting(key="commission_rate_bps", value="250"))
        db.session.commit()
        quote_id = quote.id

    accepted = client.post(f"/buyer/quote/{quote_id}/accept", follow_redirects=True)
    assert accepted.status_code == 200
    with app.app_context():
        ledger = CommissionLedger.query.one()
        assert ledger.rate_bps == 250
        assert float(ledger.basis_amount) == 2000000
        assert float(ledger.commission_amount) == 50000
        assert ledger.status == "pending_completion"
        order_id = ledger.order_id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    changed = admin_client.post("/admin/commission/rate", data={"rate_percent": "3.50"})
    assert changed.status_code == 302
    with app.app_context():
        assert PlatformSetting.query.filter_by(key="commission_rate_bps").one().value == "350"
        ledger = CommissionLedger.query.one()
        assert ledger.rate_bps == 250  # Existing order keeps its original snapshot.

    waived = admin_client.post(f"/admin/commission/{ledger.id}/waive", data={
        "reason": "Pengecualian komersial yang disetujui"
    })
    assert waived.status_code == 302
    duplicate_waiver = admin_client.post(f"/admin/commission/{ledger.id}/waive", data={"reason": "Percobaan status kedua"})
    assert duplicate_waiver.status_code == 409
    with app.app_context():
        ledger = CommissionLedger.query.one()
        assert ledger.status == "waived"
        assert ledger.waived_by_user_id is not None
        assert AuditLog.query.filter_by(event="COMMISSION_WAIVED",
            object_type="order", object_id=order_id).count() == 1
        notices = EmailOutbox.query.filter_by(
            recipient_email="commission-supplier@company.test", status="pending"
        ).all()
        notice = next(row for row in notices if "dibebaskan" in row.subject)
        assert "Pengecualian komersial yang disetujui" in notice.body
        assert f"/commission/{ledger.id}/invoice" in notice.body


def test_commission_rate_rejects_out_of_range_and_precision(client):
    admin_client = client.application.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    assert admin_client.post("/admin/commission/rate", data={"rate_percent": "20.01"}).status_code == 400
    assert admin_client.post("/admin/commission/rate", data={"rate_percent": "1.234"}).status_code == 400


def test_admin_commission_ledger_is_paginated_and_clamps_page(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Commission Page Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Commission Page Supplier", province="DKI Jakarta", city="Jakarta")
        buyer = User(email="commission-page-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("fixture-password-long")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        for i in range(51):
            rfq = RFQ(buyer_company_id=buyer_company.id, title=f"Commission page RFQ {i}",
                category="Crane", description="Pagination fixture", quantity=1, unit="unit",
                province="DKI Jakarta", city="Jakarta")
            db.session.add(rfq)
            db.session.flush()
            quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
                unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
                supplier_company_id=supplier_company.id, status="completed")
            db.session.add(order)
            db.session.flush()
            db.session.add(CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
                rate_bps=250, basis_amount=100000, commission_amount=2500, status="due"))
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    first = admin_client.get("/admin/commission")
    second = admin_client.get("/admin/commission?page=2")
    clamped = admin_client.get("/admin/commission?page=999")
    assert first.status_code == second.status_code == clamped.status_code == 200
    assert b"Menampilkan 50 dari 51 ledger" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Menampilkan 1 dari 51 ledger" in second.data
    assert b"Halaman 2 dari 2" in second.data
    assert b"Halaman 2 dari 2" in clamped.data


def test_admin_can_record_supplier_commission_receipt_once(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Receipt Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Receipt Supplier", province="DKI Jakarta", city="Jakarta")
        supplier_member = User(email="receipt-supplier@company.test", role="supplier", company=supplier_company)
        supplier_member.set_password("correct-horse-battery-staple")
        buyer = User(email="receipt-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company=buyer_company, title="Rental crane", category="Crane",
            description="Rental crane", quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([buyer_company, supplier_company, buyer, supplier_member, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=2000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier_company.id, status="completed")
        db.session.add(order)
        db.session.flush()
        ledger = CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
            rate_bps=250, basis_amount=2000000, commission_amount=50000, status="due")
        db.session.add(ledger)
        db.session.commit()
        ledger_id = ledger.id
        order_id = order.id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    response = admin_client.post(f"/admin/commission/{ledger_id}/mark-paid", data={
        "payment_reference": "TRX-KOMISI-ALATHUB-2026"
    })
    assert response.status_code == 302
    duplicate = admin_client.post(f"/admin/commission/{ledger_id}/mark-paid", data={
        "payment_reference": "TRX-DUPLICATE"
    })
    assert duplicate.status_code == 409
    with app.app_context():
        ledger = db.session.get(CommissionLedger, ledger_id)
        assert ledger.status == "paid"
        assert ledger.payment_reference == "TRX-KOMISI-ALATHUB-2026"
        assert ledger.paid_by_user_id is not None
        assert AuditLog.query.filter_by(event="COMMISSION_MARKED_PAID",
            object_type="order", object_id=order_id).count() == 1
        notice = EmailOutbox.query.filter_by(
            recipient_email="receipt-supplier@company.test", status="pending"
        ).one()
        assert "telah diterima" in notice.subject
        assert "TRX-KOMISI-ALATHUB-2026" in notice.body
        assert f"/commission/{ledger.id}/invoice" in notice.body

def test_commission_receipt_reference_cannot_be_reused_across_ledgers(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Commission Ref Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Commission Ref Supplier", province="DKI Jakarta", city="Jakarta")
        buyer = User(email="commission-ref-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        rfqs = [
            RFQ(buyer_company=buyer_company, title=f"Commission reference RFQ {i}",
                category="Crane", description="Commission reference test", quantity=1,
                unit="unit", province="DKI Jakarta", city="Jakarta")
            for i in range(2)
        ]
        db.session.add_all([buyer_company, supplier_company, buyer, *rfqs])
        db.session.flush()
        ledgers = []
        for rfq in rfqs:
            quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
                unit_price=2000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
                supplier_company_id=supplier_company.id, status="completed")
            db.session.add(order)
            db.session.flush()
            ledger = CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
                rate_bps=250, basis_amount=2000000, commission_amount=50000, status="due")
            db.session.add(ledger)
            db.session.flush()
            ledgers.append(ledger.id)
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    first = admin_client.post(f"/admin/commission/{ledgers[0]}/mark-paid", data={
        "payment_reference": " BANK-COMMISSION-REF-001 "
    })
    assert first.status_code == 302
    duplicate = admin_client.post(f"/admin/commission/{ledgers[1]}/mark-paid", data={
        "payment_reference": "bank-commission-ref-001"
    })
    assert duplicate.status_code == 409
    with app.app_context():
        rows = [db.session.get(CommissionLedger, ledger_id) for ledger_id in ledgers]
        assert [row.status for row in rows] == ["paid", "due"]
        assert rows[0].payment_reference == "BANK-COMMISSION-REF-001"
        assert rows[1].payment_reference in (None, "")


def test_commission_receipt_reference_migration_is_safe_for_baseline_and_legacy_schema(app):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0025_commission_receipt_reference_guard.py"
    )
    spec = importlib.util.spec_from_file_location(
        "alathub_migration_0025_commission_receipt_reference_guard", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        with db.engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            index_names = database_index_names(connection, "commission_ledger")
            assert migration.INDEX_NAME in index_names
            migration.upgrade()

            migration.op.drop_index(
                migration.INDEX_NAME, table_name="commission_ledger"
            )
            migration.upgrade()
            migration.upgrade()
            index_names = database_index_names(connection, "commission_ledger")
            assert migration.INDEX_NAME in index_names


def test_commission_receipt_migration_refuses_legacy_duplicate_paid_references(app):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0025_commission_receipt_reference_guard.py"
    )
    spec = importlib.util.spec_from_file_location(
        "alathub_migration_0025_duplicate_guard", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        buyer_company = Company(name="PT Legacy Commission Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Legacy Commission Supplier", province="DKI Jakarta", city="Jakarta")
        buyer_user = User(email="legacy-commission-buyer@company.test", role="buyer", company=buyer_company)
        buyer_user.set_password("fixture-password-long")
        rfqs = [
            RFQ(buyer_company=buyer_company, title=f"Legacy commission {i}", category="Crane",
                description="Migration duplicate fixture", quantity=1, unit="unit",
                province="DKI Jakarta", city="Jakarta")
            for i in range(2)
        ]
        db.session.add_all([buyer_company, supplier_company, buyer_user, *rfqs])
        db.session.flush()
        orders = []
        for rfq in rfqs:
            quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
                unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
                supplier_company_id=supplier_company.id, status="completed")
            db.session.add(order)
            db.session.flush()
            orders.append(order.id)
        db.session.commit()

        with db.engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            migration.op.drop_index(
                migration.INDEX_NAME, table_name="commission_ledger"
            )
            connection.execute(__import__("sqlalchemy").text("""
                INSERT INTO commission_ledger
                    (order_id, supplier_company_id, rate_bps, basis_amount,
                     commission_amount, status, payment_reference, created_at)
                VALUES
                    (:order_one, :supplier, 250, 100000, 2500, 'paid',
                     'LEGACY-BANK-REF', CURRENT_TIMESTAMP),
                    (:order_two, :supplier, 250, 100000, 2500, 'paid',
                     ' legacy-bank-ref ', CURRENT_TIMESTAMP)
            """), {
                "order_one": orders[0],
                "order_two": orders[1],
                "supplier": supplier_company.id,
            })
            with pytest.raises(RuntimeError, match="case/whitespace-equivalent"):
                migration.upgrade()


def test_commission_paid_reference_is_unique_at_database_layer(app):
    with app.app_context():
        buyer_company = Company(name="PT Commission Index Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Commission Index Supplier", province="DKI Jakarta", city="Jakarta")
        buyer = User(email="commission-index-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("fixture-password-long")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        ledgers = []
        # Each RFQ can have only one order. Create a separate RFQ and supplier
        # for each ledger so the fixture reaches commission-reference uniqueness.
        for i in range(2):
            quote_supplier = Company(
                name=f"PT Commission Index Supplier {i + 1}",
                province="DKI Jakarta", city="Jakarta",
            )
            rfq = RFQ(buyer_company_id=buyer_company.id,
                title=f"Commission index RFQ {i + 1}", category="Crane",
                description="Commission reference index", quantity=1, unit="unit",
                province="DKI Jakarta", city="Jakarta")
            db.session.add_all([quote_supplier, rfq])
            db.session.flush()
            quote = Quote(rfq_id=rfq.id, supplier_company_id=quote_supplier.id,
                unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
                supplier_company_id=quote_supplier.id, status="completed")
            db.session.add(order)
            db.session.flush()
            ledger = CommissionLedger(order_id=order.id, supplier_company_id=quote_supplier.id,
                rate_bps=250, basis_amount=100000, commission_amount=2500,
                status="paid", payment_reference=("BANK-REF-A" if i == 0 else "bank-ref-a"))
            db.session.add(ledger)
            ledgers.append(ledger)
            if i == 0:
                db.session.flush()
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()


def test_commission_settlement_rejects_ledger_supplier_mismatch(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Ledger Guard Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Ledger Guard Supplier", province="DKI Jakarta", city="Jakarta")
        unrelated_company = Company(name="PT Unrelated Ledger Company", province="DKI Jakarta", city="Jakarta")
        buyer = User(email="ledger-guard-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company=buyer_company, title="Ledger guard RFQ", category="Crane",
            description="Ledger consistency", quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([buyer_company, supplier_company, unrelated_company, buyer, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=2000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier_company.id, status="completed")
        db.session.add(order)
        db.session.flush()
        ledger = CommissionLedger(order_id=order.id, supplier_company_id=unrelated_company.id,
            rate_bps=250, basis_amount=2000000, commission_amount=50000, status="due")
        db.session.add(ledger)
        db.session.commit()
        ledger_id = ledger.id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    response = admin_client.post(f"/admin/commission/{ledger_id}/mark-paid", data={
        "payment_reference": "TRX-LEDGER-MISMATCH"
    })
    assert response.status_code == 409
    with app.app_context():
        ledger = db.session.get(CommissionLedger, ledger_id)
        assert ledger.status == "due"
        assert ledger.payment_reference in (None, "")


def test_supplier_commission_statement_is_private_and_printable(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Statement Buyer", province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Statement Supplier", province="DKI Jakarta", city="Jakarta")
        outsider_company = Company(name="PT Other Supplier", province="DKI Jakarta", city="Jakarta")
        supplier = User(email="statement-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        outsider = User(email="statement-outsider@company.test", role="supplier", company=outsider_company)
        outsider.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company=buyer_company, title="Excavator 20 ton", category="Excavator",
            description="Rental unit", quantity=2, unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([buyer_company, supplier_company, outsider_company, supplier, outsider, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier_company.id, status="completed")
        db.session.add(order)
        db.session.flush()
        ledger = CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
            rate_bps=250, basis_amount=2000000, commission_amount=50000, status="due")
        db.session.add(ledger)
        db.session.commit()
        ledger_id = ledger.id

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "statement-supplier@company.test", "password": "correct-horse-battery-staple"
    })
    statement = supplier_client.get(f"/commission/{ledger_id}/invoice")
    assert statement.status_code == 200
    assert b"Tagihan Komisi AlatHub" in statement.data
    assert b"AH-KOM-" in statement.data
    assert b"Rp 50000" in statement.data
    assert b"bukan faktur pajak" in statement.data

    outsider_client = app.test_client()
    outsider_client.post("/login", data={
        "email": "statement-outsider@company.test", "password": "correct-horse-battery-staple"
    })
    assert outsider_client.get(f"/commission/{ledger_id}/invoice").status_code == 404
    # Simulate a corrupt/legacy ledger tenant key: matching the ledger alone
    # must not expose another supplier's order or buyer commercial details.
    with app.app_context():
        ledger = db.session.get(CommissionLedger, ledger_id)
        ledger.supplier_company_id = Company.query.filter_by(name="PT Other Supplier").one().id
        db.session.commit()
    assert outsider_client.get(f"/commission/{ledger_id}/invoice").status_code == 404
    assert client.get(f"/commission/{ledger_id}/invoice").status_code == 302



def test_admin_operational_csv_report_is_private_filtered_and_formula_safe(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Report Buyer", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        supplier_company = Company(name="=2+2", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        buyer = User(email="report-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company=buyer_company, title="Rental excavator report",
            category="Excavator", description="Kebutuhan report", quantity=1, unit="unit",
            province="DKI Jakarta", city="Jakarta")
        db.session.add_all([buyer_company, supplier_company, buyer, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=2500000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier_company.id, status="created")
        db.session.add(order)
        db.session.flush()
        db.session.add_all([
            OrderInvoice(order_id=order.id, invoice_number="AH-PRO-REPORT-0001",
                buyer_name=buyer_company.name, supplier_name=supplier_company.name,
                description=rfq.title, quantity=1, unit="unit", unit_price=2500000,
                tax_amount=0, delivery_charge=0, subtotal=2500000, total_amount=2500000,
                currency="IDR"),
            PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id, amount=2500000,
                transaction_reference="TRX-REPORT-0001", status="submitted"),
            CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
                rate_bps=250, basis_amount=2500000, commission_amount=62500, status="pending_completion"),
            Dispute(order_id=order.id, opened_by_user_id=buyer.id, category="quality",
                description="PRIVATE_DISPUTE_DESCRIPTION_MUST_NOT_EXPORT", status="open"),
        ])
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    page_response = admin_client.get("/admin/reports")
    assert page_response.status_code == 200
    exported = admin_client.get("/admin/reports/export.csv")
    assert exported.status_code == 200
    assert "text/csv" in exported.content_type
    content = exported.get_data(as_text=True)
    assert content.startswith("\ufeffrecord_type")
    assert "order" in content and "payment" in content and "commission" in content and "dispute" in content
    assert "'=2+2" in content
    assert "PRIVATE_DISPUTE_DESCRIPTION_MUST_NOT_EXPORT" not in content

    invalid_range = admin_client.get("/admin/reports/export.csv?date_from=2026-12-02&date_to=2026-12-01")
    assert invalid_range.status_code == 400

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": "report-buyer@company.test", "password": "correct-horse-battery-staple"
    })
    assert buyer_client.get("/admin/reports").status_code == 403
    assert buyer_client.get("/admin/reports/export.csv").status_code == 403


def test_admin_audit_csv_export_is_private_filterable_and_formula_safe(client, app):
    with app.app_context():
        db.session.add_all([
            AuditLog(actor_user_id=None, event="AUDIT_EXPORT_CHECK", object_type="test",
                object_id=1, details="=HYPERLINK(\"https://example.invalid\",\"x\")"),
            AuditLog(actor_user_id=None, event="AUDIT_EXPORT_OTHER", object_type="test",
                object_id=2, details="ordinary detail"),
        ])
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    response = admin_client.get("/admin/audit/export.csv?event=AUDIT_EXPORT_CHECK")
    assert response.status_code == 200
    content = response.get_data(as_text=True)
    assert content.startswith("\ufeffaudit_id")
    assert "AUDIT_EXPORT_CHECK" in content
    assert "AUDIT_EXPORT_OTHER" not in content
    assert "'=HYPERLINK" in content
    assert response.headers.get("Cache-Control") == "no-store"

    invalid = admin_client.get("/admin/audit/export.csv?date_from=2026-12-03&date_to=2026-12-01")
    assert invalid.status_code == 400

    buyer_client = app.test_client()
    register(buyer_client, "buyer", "audit-export-buyer@company.test", "PT Audit Export Buyer")
    assert buyer_client.get("/admin/audit/export.csv").status_code == 403


def test_admin_operational_pulse_counts_work_queues_and_is_private(client, app):
    with app.app_context():
        buyer_company = Company(name="PT Pulse Buyer", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        supplier_company = Company(name="PT Pulse Supplier", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        buyer = User(email="pulse-buyer@company.test", role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        supplier = User(email="pulse-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company=buyer_company, title="RFQ Pulse", category="Excavator",
            description="Operational metric fixture", quantity=1, unit="unit",
            province="DKI Jakarta", city="Jakarta", status="open")
        pending_listing = Listing(company=supplier_company, listing_type="rental",
            title="Pending Pulse Listing", category="Excavator", description="Review",
            province="DKI Jakarta", city="Jakarta", status="pending_review")
        db.session.add_all([buyer_company, supplier_company, buyer, rfq, pending_listing])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7),
            status="accepted")
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier_company.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        db.session.add_all([
            PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
                amount=1000000, transaction_reference="PULSE-TRANSFER", status="submitted"),
            Dispute(order_id=order.id, opened_by_user_id=buyer.id, category="delivery",
                description="Private dispute content", status="open"),
            OrderDelivery(order_id=order.id, carrier="Armada A", tracking_reference="SJ-A",
                status="in_transit", created_by_user_id=supplier.id),
            OrderDelivery(order_id=order.id, carrier="Armada B", tracking_reference="SJ-B",
                status="delivered", created_by_user_id=supplier.id),
            WarrantyClaim(order_id=order.id, buyer_company_id=buyer_company.id,
                supplier_company_id=supplier_company.id, opened_by_user_id=buyer.id,
                category="defect", description="Private warranty detail", status="open"),
        ])
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    response = admin_client.get("/admin/operations")
    assert response.status_code == 200
    assert b"Ringkasan Operasional" in response.data
    assert b"RFQ terbuka: <b>1</b>" in response.data
    assert b"Order aktif: <b>1</b>" in response.data
    assert b"Pembayaran menunggu review: <b>1</b>" in response.data
    assert b"Sengketa terbuka: <b>1</b>" in response.data
    assert b"Pengiriman dalam perjalanan: <b>1</b>" in response.data
    assert b"Menunggu konfirmasi penerimaan: <b>1</b>" in response.data
    assert b"Klaim garansi aktif: <b>1</b>" in response.data
    assert b"Private dispute content" not in response.data

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": "pulse-buyer@company.test", "password": "correct-horse-battery-staple"
    })
    assert buyer_client.get("/admin/operations").status_code == 403


def test_admin_dispute_queue_filters_by_age_and_status_and_is_private(client, app):
    with app.app_context():
        company = Company(name="PT Dispute Queue Buyer", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        buyer = User(email="dispute-queue-buyer@company.test", role="buyer", company=company)
        buyer.set_password("correct-horse-battery-staple")
        supplier_company = Company(name="PT Dispute Queue Supplier", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        rfq = RFQ(buyer_company=company, title="Queue RFQ", category="Excavator",
            description="Queue test", quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([company, buyer, supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=company.id,
            supplier_company_id=supplier_company.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        old_dispute = Dispute(order_id=order.id, opened_by_user_id=buyer.id, category="delivery",
            description="Older dispute fixture", status="open", created_at=datetime.now(timezone.utc)-timedelta(days=4))
        recent_dispute = Dispute(order_id=order.id, opened_by_user_id=buyer.id, category="quality",
            description="Recent dispute fixture", status="under_review", created_at=datetime.now(timezone.utc)-timedelta(hours=4))
        paged_disputes = [
            Dispute(order_id=order.id, opened_by_user_id=buyer.id, category="delivery",
                description=f"Paged dispute {number:02d}", status="open",
                created_at=datetime.now(timezone.utc)-timedelta(days=1, minutes=number))
            for number in range(1, 52)
        ]
        db.session.add_all([old_dispute, recent_dispute, *paged_disputes])
        db.session.flush()
        db.session.add_all([
            DisputeMessage(
                dispute_id=old_dispute.id, author_user_id=buyer.id,
                author_company_id=company.id,
                body=f"Queue discussion message {number:02d}",
                created_at=datetime.now(timezone.utc) + timedelta(minutes=number),
            )
            for number in range(1, 13)
        ])
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    all_active = admin_client.get("/admin/disputes?status=all")
    assert all_active.status_code == 200
    # Operational queue intentionally prioritizes oldest cases first.
    assert b"Older dispute fixture" in all_active.data
    assert b"Prioritas tinggi" in all_active.data
    assert b"Menampilkan 10 tanggapan terbaru dari 12" in all_active.data
    assert b"Queue discussion message 12" in all_active.data
    assert b"Queue discussion message 02" not in all_active.data
    assert b"53 sengketa aktif sesuai filter" in all_active.data
    assert b"Halaman 1 dari 2" in all_active.data
    page_two = admin_client.get("/admin/disputes?status=all&page=2")
    assert page_two.status_code == 200
    assert b"Halaman 2 dari 2" in page_two.data
    assert b"Recent dispute fixture" in page_two.data
    assert b"Paged dispute 01" in page_two.data
    assert b"status=all" in page_two.data

    overdue = admin_client.get("/admin/disputes?status=all&age=72")
    assert overdue.status_code == 200
    assert b"Older dispute fixture" in overdue.data
    assert b"Recent dispute fixture" not in overdue.data

    invalid = admin_client.get("/admin/disputes?age=999")
    assert invalid.status_code == 400

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": "dispute-queue-buyer@company.test", "password": "correct-horse-battery-staple"
    })
    assert buyer_client.get("/admin/disputes").status_code == 403



def test_supplier_performance_dashboard_uses_only_company_transaction_metrics(client, app):
    register(client, "supplier", "performance-supplier@company.test", "PT Performance Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="performance-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        buyer_company = Company(name="PT Performance Buyer", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        other_supplier = Company(name="PT Other Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        db.session.add_all([buyer_company, other_supplier])
        db.session.flush()
        rfq1 = RFQ(buyer_company_id=buyer_company.id, title="Perf RFQ accepted",
            category="Excavator", description="Performance fixture", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        rfq2 = RFQ(buyer_company_id=buyer_company.id, title="Perf RFQ rejected",
            category="Excavator", description="Performance fixture", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        rfq3 = RFQ(buyer_company_id=buyer_company.id, title="Other supplier RFQ",
            category="Excavator", description="Private other supplier fixture", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([rfq1, rfq2, rfq3])
        db.session.flush()
        q1 = Quote(rfq_id=rfq1.id, supplier_company_id=supplier.company_id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7), status="accepted")
        q2 = Quote(rfq_id=rfq2.id, supplier_company_id=supplier.company_id,
            unit_price=1200000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7), status="rejected")
        q3 = Quote(rfq_id=rfq3.id, supplier_company_id=other_supplier.id,
            unit_price=900000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7), status="accepted")
        db.session.add_all([q1, q2, q3])
        db.session.flush()
        order1 = Order(rfq_id=rfq1.id, quote_id=q1.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier.company_id, status="completed")
        order2 = Order(rfq_id=rfq2.id, quote_id=q2.id, buyer_company_id=buyer_company.id,
            supplier_company_id=supplier.company_id, status="in_progress")
        other_order = Order(rfq_id=rfq3.id, quote_id=q3.id, buyer_company_id=buyer_company.id,
            supplier_company_id=other_supplier.id, status="completed")
        db.session.add_all([order1, order2, other_order])
        db.session.flush()
        db.session.add(Dispute(order_id=order2.id, opened_by_user_id=supplier.id,
            category="delivery", description="Supplier performance dispute fixture", status="open"))
        db.session.commit()

    response = client.get("/supplier/performance")
    assert response.status_code == 200
    assert b"Kinerja &amp; Rekam Jejak Supplier" in response.data
    assert b"Total penawaran: <b>2</b>" in response.data
    assert b"Rasio penerimaan: <b>50.0%</b>" in response.data
    assert b"Total order: <b>2</b>" in response.data
    assert b"Order selesai: <b>1</b>" in response.data
    assert b"Sengketa terbuka: <b>1</b>" in response.data
    assert b"PT Other Supplier" not in response.data
    assert b"Private other supplier fixture" not in response.data

    buyer_client = app.test_client()
    register(buyer_client, "buyer", "performance-buyer@company.test", "PT Performance Buyer Login")
    assert buyer_client.get("/supplier/performance").status_code == 403


def test_public_supplier_profile_exposes_trust_data_without_direct_contact(client, app):
    with app.app_context():
        company = Company(name="PT Verified Public Profile", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        buyer_company = Company(name="PT Profile Buyer", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        db.session.add_all([company, buyer_company])
        db.session.flush()
        db.session.add(CompanyServiceArea(company_id=company.id, province="Kalimantan Timur"))
        listing = Listing(company_id=company.id, listing_type="rental", title="Excavator Profile Listing",
            category="Excavator", description="Unit tersedia untuk RFQ melalui platform",
            province="Kalimantan Timur", city="Balikpapan", status="published",
            price_amount=2500000, price_unit="per hari", stock_qty=2)
        hidden_listing = Listing(company_id=company.id, listing_type="part", title="Hidden Draft Profile Listing",
            category="Spare Part", description="Not public", province="Kalimantan Timur",
            city="Balikpapan", status="pending_review")
        unverified = Company(name="PT Unverified Profile", province="Kalimantan Timur",
            city="Samarinda", verification_status="pending")
        db.session.add_all([listing, hidden_listing, unverified])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer_company.id, title="Profile completed RFQ",
            category="Excavator", description="Profile stats fixture", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=company.id, unit_price=2500000,
            lead_time="1 hari", valid_until=date.today()+timedelta(days=3), status="accepted")
        db.session.add(quote)
        db.session.flush()
        db.session.add(Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer_company.id,
            supplier_company_id=company.id, status="completed"))
        db.session.commit()
        company_id, unverified_id = company.id, unverified.id

    profile = client.get(f"/supplier/company/{company_id}")
    assert profile.status_code == 200
    assert b"PT Verified Public Profile" in profile.data
    assert b"Perusahaan terverifikasi" in profile.data
    assert b"Kalimantan Timur" in profile.data
    assert b"Order selesai di AlatHub: <b>1</b>" in profile.data
    assert b"Excavator Profile Listing" in profile.data
    assert b"Hidden Draft Profile Listing" not in profile.data
    assert b"email" not in profile.data.lower()
    assert b"telepon" not in profile.data.lower()
    assert client.get(f"/supplier/company/{unverified_id}").status_code == 404

    marketplace = client.get("/marketplace")
    assert marketplace.status_code == 200
    assert f"/supplier/company/{company_id}".encode() in marketplace.data



def test_buyer_rfq_quote_comparison_links_verified_supplier_profile_without_contact(client, app):
    register(client, "buyer", "quote-compare-buyer@company.test", "PT Quote Compare Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="quote-compare-buyer@company.test").one()
        buyer.company.verification_status = "verified"
        supplier = Company(name="PT Quote Compare Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        unverified_supplier = Company(name="PT Pending Quote Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="pending")
        db.session.add_all([supplier, unverified_supplier])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ Compare Excavator",
            category="Excavator", description="Comparison test", quantity=2, unit="unit",
            province="DKI Jakarta", city="Jakarta", status="open")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, tax_amount=200000, delivery_charge=300000,
            lead_time="3 hari", valid_until=date.today()+timedelta(days=5), status="submitted")
        pending_quote = Quote(rfq_id=rfq.id, supplier_company_id=unverified_supplier.id,
            unit_price=900000, tax_amount=0, delivery_charge=0,
            lead_time="5 hari", valid_until=date.today()+timedelta(days=5), status="submitted")
        db.session.add_all([quote, pending_quote])
        db.session.commit()
        rfq_id, supplier_id = rfq.id, supplier.id

    response = client.get(f"/buyer/rfq/{rfq_id}")
    assert response.status_code == 200
    assert b"Perbandingan penawaran" in response.data
    assert b"Estimasi total" in response.data
    assert b"Rp 2500000" in response.data
    assert f"/supplier/company/{supplier_id}".encode() in response.data
    assert b"PT Quote Compare Supplier" in response.data
    assert b"Terverifikasi" in response.data
    assert b"PT Pending Quote Supplier" in response.data
    assert b"Belum terverifikasi" in response.data
    assert b"nomor telepon dan email langsung tidak ditampilkan" in response.data




def test_supplier_can_renew_expired_quote_without_buyer_revision_request(client, app):
    register(client, "buyer", "renew-expired-buyer@company.test", "PT Renew Expired Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="renew-expired-buyer@company.test").one()
        supplier_company = Company(name="PT Renew Expired Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="renew-expired-supplier@company.test", role="supplier", company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        listing = Listing(company=supplier_company, listing_type="equipment", title="Excavator Renewal",
            category="Excavator", description="Excavator 20 ton", province="Kalimantan Timur",
            city="Balikpapan", status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ renewal excavator",
            category="Excavator", description="Renewal test", quantity=2, unit="unit",
            province="Kalimantan Timur", city="Balikpapan", status="open")
        db.session.add_all([supplier_company, supplier, listing, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()-timedelta(days=1),
            status="submitted")
        db.session.add(quote)
        db.session.commit()
        rfq_id, quote_id = rfq.id, quote.id

    supplier_client = app.test_client()
    login = supplier_client.post("/login", data={
        "email": "renew-expired-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code in (200, 302)
    form = supplier_client.get(f"/supplier/rfq/{rfq_id}")
    assert form.status_code == 200
    assert b"Penawaran sebelumnya telah kedaluwarsa" in form.data
    renewed = supplier_client.post(f"/supplier/rfq/{rfq_id}", data={
        "unit_price": "975000",
        "tax_amount": "25000",
        "delivery_charge": "50000",
        "lead_time": "2 hari",
        "valid_until": (date.today()+timedelta(days=7)).isoformat(),
        "notes": "Penawaran baru dengan masa berlaku diperpanjang.",
        "warranty_terms": "Garansi 90 hari untuk cacat manufaktur.",
    })
    assert renewed.status_code == 302
    with app.app_context():
        quote = db.session.get(Quote, quote_id)
        assert quote.revision == 2
        assert quote.status == "revised"
        assert float(quote.unit_price) == 975000
        assert quote.valid_until >= date.today()
        assert db.session.get(RFQ, rfq_id).status == "open"
        assert Order.query.count() == 0
        renewal_audit = AuditLog.query.filter_by(event="QUOTE_RENEWED", object_type="quote", object_id=quote_id).first()
        assert renewal_audit is not None
        renewal_email = EmailOutbox.query.filter_by(
            recipient_email="renew-expired-buyer@company.test",
            subject="Revisi penawaran · AlatHub",
        ).one()
        assert "RFQ renewal excavator" in renewal_email.body
        assert "/buyer/rfq/" in renewal_email.body
        assert renewal_email.status == "pending"


def test_expired_quote_is_marked_and_cannot_be_accepted_or_decided(client, app):
    register(client, "buyer", "expired-quote-buyer@company.test", "PT Expired Quote Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="expired-quote-buyer@company.test").one()
        buyer.company.verification_status = "verified"
        supplier_company = Company(name="PT Expired Quote Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ expired excavator",
            category="Excavator", description="Expired quote fixture", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan", status="open")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()-timedelta(days=1),
            status="submitted")
        db.session.add(quote)
        db.session.commit()
        rfq_id, quote_id = rfq.id, quote.id

    detail = client.get(f"/buyer/rfq/{rfq_id}")
    assert detail.status_code == 200
    assert b"Kedaluwarsa" in detail.data
    assert f"/buyer/quote/{quote_id}/accept".encode() not in detail.data
    assert f"/buyer/quote/{quote_id}/decision".encode() not in detail.data

    accepted = client.post(f"/buyer/quote/{quote_id}/accept")
    revised = client.post(f"/buyer/quote/{quote_id}/decision", data={"decision": "revision_requested"})
    assert accepted.status_code == 409
    assert revised.status_code == 409
    with app.app_context():
        assert Order.query.count() == 0
        assert db.session.get(RFQ, rfq_id).status == "open"
        assert db.session.get(Quote, quote_id).status == "submitted"


def test_order_cannot_be_cancelled_with_pending_or_verified_payment(client, app):
    register(client, "buyer", "cancel-payment-guard@company.test", "PT Cancel Payment Guard")
    with app.app_context():
        buyer = User.query.filter_by(email="cancel-payment-guard@company.test").one()
        supplier = Company(name="PT Cancel Payment Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        db.session.add(supplier)
        db.session.flush()
        order_ids = []
        for index, payment_status in enumerate(("submitted", "verified"), start=1):
            rfq = RFQ(buyer_company_id=buyer.company_id, title=f"Cancellation guard {index}",
                category="Excavator", description="Cancellation payment control",
                quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta")
            db.session.add(rfq)
            db.session.flush()
            quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
                unit_price=2500000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            order = Order(rfq_id=rfq.id, quote_id=quote.id,
                buyer_company_id=buyer.company_id, supplier_company_id=supplier.id,
                status="created")
            db.session.add(order)
            db.session.flush()
            db.session.add(PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
                amount=2500000, transaction_reference=f"CANCEL-GUARD-{index}",
                status=payment_status))
            order_ids.append(order.id)
        db.session.commit()

    for order_id in order_ids:
        response = client.post(f"/orders/{order_id}/status",
            data={"status": "cancelled", "reason": "Permintaan pembatalan"})
        assert response.status_code == 409
    with app.app_context():
        assert all(db.session.get(Order, order_id).status == "created" for order_id in order_ids)
        pending_payment = PaymentRecord.query.filter_by(transaction_reference="CANCEL-GUARD-1").one()
        pending_payment.status = "rejected"
        db.session.commit()

    allowed_after_rejection = client.post(f"/orders/{order_ids[0]}/status",
        data={"status": "cancelled", "reason": "Pembayaran telah ditolak admin"})
    assert allowed_after_rejection.status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_ids[0]).status == "cancelled"
        assert db.session.get(Order, order_ids[1]).status == "created"


def test_admin_can_record_bounded_audited_refund_only_for_verified_payment(client, app):
    register(client, "buyer", "refund-buyer@company.test", "PT Refund Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="refund-buyer@company.test").one()
        supplier = Company(name="PT Refund Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Refund test order",
            category="Spare Part", description="Refund workflow", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id)
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, transaction_reference="REFUND-ORIGINAL", status="verified")
        db.session.add(payment)
        db.session.commit()
        payment_id = payment.id
        order_id = order.id

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    # Legacy fractional payment rows must fail closed at the refund boundary.
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        payment.amount = Decimal("1000000.50")
        db.session.commit()
    assert admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "100.00", "transaction_reference": "REFUND-FRACTIONAL-SOURCE",
        "admin_note": "Nominal sumber pecahan harus ditolak"
    }).status_code == 409
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        payment.amount = 1000000
        db.session.commit()
    # Extremely large Decimal inputs must produce a controlled 400, not a 500
    # when Decimal.quantize exceeds the active precision.
    assert admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "9" * 5000, "transaction_reference": "REFUND-OVERSIZED",
        "admin_note": "Input boundary test"
    }).status_code == 400
    assert admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "1000001", "transaction_reference": "REFUND-TOO-MUCH",
        "admin_note": "Refund test"
    }).status_code == 409
    first = admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "400000.00", "transaction_reference": "REFUND-PART-1",
        "admin_note": "Pengembalian sebagian telah ditransfer"
    })
    assert first.status_code == 302
    reconciliation_page = admin.get("/admin/payments?status=verified")
    assert reconciliation_page.status_code == 200
    assert b"Refund tercatat: Rp 400000.00" in reconciliation_page.data
    assert b'max="600000.00"' in reconciliation_page.data
    assert b"Sisa yang dapat direfund: Rp 600000.00" in reconciliation_page.data
    assert admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "700000.00", "transaction_reference": "REFUND-PART-2",
        "admin_note": "Melebihi sisa nominal"
    }).status_code == 409
    assert admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "100000.00", "transaction_reference": "REFUND-PART-1",
        "admin_note": "Referensi duplikat"
    }).status_code == 409
    assert client.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Refund belum lengkap"
    }).status_code == 409
    assert admin.post(f"/orders/{order_id}/status", data={
        "status": "in_progress", "reason": "Mencoba lanjut setelah refund sebagian"
    }).status_code == 409
    assert client.post(f"/orders/{order_id}/updates", data={
        "milestone": "received", "description": "Penerimaan barang"
    }).status_code == 409
    second = admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "600000.00", "transaction_reference": "REFUND-PART-2",
        "admin_note": "Sisa pengembalian dana telah ditransfer"
    })
    assert second.status_code == 302
    fully_refunded_page = admin.get("/admin/payments?status=verified")
    assert fully_refunded_page.status_code == 200
    assert b"Refund tercatat: Rp 1000000.00" in fully_refunded_page.data
    assert b"Seluruh nominal pembayaran sudah tercatat direfund" in fully_refunded_page.data
    assert f'action="/admin/payments/{payment_id}/refund"'.encode() not in fully_refunded_page.data
    # A corrupted legacy ledger with refunds above the verified receipt must
    # not be treated as "fully refunded" for cancellation.
    with app.app_context():
        final_refund = PaymentRefund.query.filter_by(
            payment_id=payment_id, transaction_reference="REFUND-PART-2"
        ).one()
        final_refund.amount = Decimal("600001.00")
        db.session.commit()
    over_refunded = client.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Ledger over-refund must fail closed"
    })
    assert over_refunded.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "created"
        final_refund = PaymentRefund.query.filter_by(
            payment_id=payment_id, transaction_reference="REFUND-PART-2"
        ).one()
        final_refund.amount = Decimal("600000.00")
        db.session.commit()
    cancelled = client.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Seluruh dana telah dikembalikan"
    })
    assert cancelled.status_code == 302
    with app.app_context():
        rows = PaymentRefund.query.filter_by(payment_id=payment_id).all()
        assert len(rows) == 2
        assert sum((row.amount for row in rows), Decimal("0")) == Decimal("1000000.00")
        assert db.session.get(PaymentRecord, payment_id).status == "verified"
        assert db.session.get(Order, order_id).status == "cancelled"
        assert AuditLog.query.filter_by(event="PAYMENT_REFUND_RECORDED",
            object_type="order", object_id=order_id).count() == 2

    order_page = client.get(f"/orders/{order_id}")
    assert order_page.status_code == 200
    assert b"Riwayat refund tercatat" in order_page.data
    assert b"REFUND-PART-1" in order_page.data
    assert b"REFUND-PART-2" in order_page.data



def test_concurrent_postgres_refunds_cannot_exceed_verified_payment(app, client):
    """Real PostgreSQL row locks must serialize two competing refund requests."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            pytest.skip("Requires PostgreSQL row-lock semantics; SQLite ignores FOR UPDATE.")

    register(client, "buyer", "refund-race-buyer@company.test", "PT Refund Race Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="refund-race-buyer@company.test").one()
        supplier = Company(name="PT Refund Race Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Concurrent refund race",
            category="Spare Part", description="PostgreSQL row-lock regression",
            quantity=1, unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id)
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, transaction_reference="REFUND-RACE-ORIGINAL", status="verified")
        db.session.add(payment)
        db.session.commit()
        payment_id = payment.id

    start_together = Barrier(2)

    def submit_refund(index):
        with app.test_client() as worker:
            login = worker.post("/login", data={
                "email": "admin@alathub.test",
                "password": "admin-password-very-long",
            })
            assert login.status_code == 302
            start_together.wait(timeout=15)
            return worker.post(f"/admin/payments/{payment_id}/refund", data={
                "amount": "600000.00",
                "transaction_reference": f"REFUND-RACE-{index}",
                "admin_note": "Concurrent PostgreSQL refund serialization test",
            }).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(submit_refund, (1, 2)))

    assert sorted(outcomes) == [302, 409]
    with app.app_context():
        refunds = PaymentRefund.query.filter_by(payment_id=payment_id).all()
        assert len(refunds) == 1
        assert sum((row.amount for row in refunds), Decimal("0")) == Decimal("600000.00")

def test_health_endpoint_checks_database_and_returns_service_status(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "service": "alathub",
        "database": "ready",
    }


def test_security_headers_are_applied_to_public_health_endpoint(client):
    response = client.get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert "object-src 'none'" in response.headers["Content-Security-Policy"]

def test_authenticated_pages_are_marked_private_and_not_cacheable(client):
    response = register(client, "buyer", "cache-control@company.test", "PT Cache Control")
    assert response.status_code == 200
    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.headers["Cache-Control"] == "no-store, private"
    assert dashboard.headers["Pragma"] == "no-cache"


def test_awarded_rfq_messages_are_restricted_to_winning_supplier(client, app):
    register(client, "buyer", "rfq-award-chat@company.test", "PT RFQ Award Chat Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="rfq-award-chat@company.test").one()
        winning_supplier = Company(name="PT Supplier Pemenang", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        losing_supplier = Company(name="PT Supplier Kalah", province="Kalimantan Timur",
            city="Samarinda", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan dump truck",
            category="Dump Truck", description="Kebutuhan armada proyek", quantity=2, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        winner_listing = Listing(company=winning_supplier, listing_type="equipment",
            title="Dump truck 10 roda", category="Dump Truck", description="Armada dump truck",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        db.session.add_all([winning_supplier, losing_supplier, rfq, winner_listing])
        db.session.flush()
        winning_quote = Quote(rfq_id=rfq.id, supplier_company_id=winning_supplier.id,
            unit_price=500000000, lead_time="14 hari", valid_until=date.today()+timedelta(days=7))
        losing_quote = Quote(rfq_id=rfq.id, supplier_company_id=losing_supplier.id,
            unit_price=510000000, lead_time="10 hari", valid_until=date.today()+timedelta(days=7))
        winning_member = User(email="rfq-award-chat-supplier@company.test",
            role="supplier", company=winning_supplier)
        winning_member.set_password("correct-horse-battery-staple")
        db.session.add_all([winning_quote, losing_quote, winning_member])
        db.session.commit()
        rfq_id, winner_id, loser_id = rfq.id, winning_supplier.id, losing_supplier.id
        winning_quote_id = winning_quote.id

    accepted = client.post(f"/buyer/quote/{winning_quote_id}/accept")
    assert accepted.status_code == 302

    blocked = client.post(f"/rfq/{rfq_id}/messages", data={
        "recipient_company_id": str(loser_id),
        "body": "Mohon update penawaran.",
    }, follow_redirects=True)
    assert blocked.status_code == 200
    assert "komunikasi hanya tersedia untuk supplier pemenang".encode() in blocked.data

    allowed = client.post(f"/rfq/{rfq_id}/messages", data={
        "recipient_company_id": str(winner_id),
        "body": "Mohon konfirmasi jadwal mobilisasi melalui AlatHub.",
    }, follow_redirects=True)
    assert allowed.status_code == 200
    with app.app_context():
        from app import RFQMessage
        messages = RFQMessage.query.filter_by(rfq_id=rfq_id).all()
        assert len(messages) == 1
        assert messages[0].recipient_company_id == winner_id

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "rfq-award-chat-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    with app.app_context():
        winning_supplier = Company.query.get(winner_id)
        winning_supplier.verification_status = "pending"
        db.session.commit()
    assert supplier_client.get(f"/rfq/{rfq_id}/messages").status_code == 404

def test_order_delivery_and_buyer_goods_receipt_are_tracked(client, app):
    register(client, "buyer", "delivery-buyer@company.test", "PT Delivery Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="delivery-buyer@company.test").one()
        finance = User(email="delivery-finance@company.test", role="buyer",
            company_id=buyer.company_id, company_role="finance")
        finance.set_password("delivery-finance-password-long")
        supplier_company = Company(name="PT Delivery Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="delivery-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan hydraulic filter",
            category="Spare Part", description="Filter untuk excavator",
            quantity=10, unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        # Persist the separate finance member used by the read-only receipt test.
        db.session.add_all([finance, supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=250000, lead_time="5 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status="in_progress")
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    supplier_client = app.test_client()
    login_response = supplier_client.post("/login", data={
        "email": "delivery-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login_response.status_code == 302

    # Carrier and tracking fields are user-controlled surfaces too: reject
    # contact exchange before it can be persisted in delivery records.
    rejected_carrier = supplier_client.post(f"/orders/{order_id}/deliveries", data={
        "carrier": "WA 0812-3456-7890",
        "tracking_reference": "SJ-ALH-0001",
    })
    assert rejected_carrier.status_code == 302
    rejected_tracking = supplier_client.post(f"/orders/{order_id}/deliveries", data={
        "carrier": "Armada internal PT Supplier",
        "tracking_reference": "procurement@example.com",
    })
    assert rejected_tracking.status_code == 302
    with app.app_context():
        assert OrderDelivery.query.filter_by(order_id=order_id).count() == 0

    created = supplier_client.post(f"/orders/{order_id}/deliveries", data={
        "carrier": "Armada internal PT Supplier",
        "tracking_reference": "SJ-ALH-0001",
    })
    assert created.status_code == 302
    with app.app_context():
        delivery = OrderDelivery.query.filter_by(order_id=order_id).one()
        delivery_id = delivery.id
        assert delivery.status == "prepared"

    rejected_details = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/details",
        data={"carrier": "Armada Supplier", "tracking_reference": "sales@example.com",
            "estimated_arrival": "", "note": "Perubahan jadwal operasional."},
    )
    assert rejected_details.status_code == 302
    updated_details = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/details",
        data={"carrier": "Armada Supplier Regional", "tracking_reference": "SJ-ALH-0001-R1",
            "estimated_arrival": "", "note": "Armada pengganti telah ditetapkan."},
    )
    assert updated_details.status_code == 302
    with app.app_context():
        delivery = OrderDelivery.query.filter_by(id=delivery_id).one()
        assert delivery.carrier == "Armada Supplier Regional"
        assert delivery.tracking_reference == "SJ-ALH-0001-R1"
        update_event = OrderDeliveryEvent.query.filter_by(
            delivery_id=delivery_id, event_type="delivery_details_updated").one()
        assert "pengganti" in update_event.note.lower()
        assert AuditLog.query.filter_by(
            event="ORDER_DELIVERY_DETAILS_UPDATED", object_id=order_id).count() == 1
        supplier_company_id = delivery.supplier_company_id if hasattr(delivery, "supplier_company_id") else Order.query.filter_by(id=order_id).one().supplier_company_id
        supplier_company = db.session.get(Company, supplier_company_id)
        supplier_company.verification_status = "pending"
        db.session.commit()

    revoked_details = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/details",
        data={"carrier": "Armada Supplier Revoked", "tracking_reference": "SJ-REVOKED",
            "estimated_arrival": "", "note": "Perubahan setelah verifikasi dicabut."},
    )
    assert revoked_details.status_code == 404
    revoked_status = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/status",
        data={"status": "in_transit", "note": "Berangkat setelah verifikasi dicabut."},
    )
    assert revoked_status.status_code == 404
    revoked_create = supplier_client.post(
        f"/orders/{order_id}/deliveries",
        data={"carrier": "Armada saat verifikasi dicabut", "tracking_reference": "SJ-REVOKED"},
    )
    assert revoked_create.status_code == 404
    with app.app_context():
        supplier_company = db.session.get(Company, supplier_company_id)
        supplier_company.verification_status = "verified"
        db.session.commit()
        delivery = OrderDelivery.query.filter_by(id=delivery_id).one()
        assert delivery.carrier == "Armada Supplier Regional"
        assert delivery.status == "prepared"

    # A prepared shipment may be recorded before payment, but physical
    # dispatch must wait for admin verification of the buyer's funds.
    unpaid_dispatch = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/status",
        data={"status": "in_transit", "note": "Armada berangkat sebelum pembayaran."},
    )
    assert unpaid_dispatch.status_code == 409
    with app.app_context():
        assert OrderDelivery.query.filter_by(id=delivery_id).one().status == "prepared"
        buyer = User.query.filter_by(email="delivery-buyer@company.test").one()
        db.session.add(PaymentRecord(order_id=order_id, submitted_by_user_id=buyer.id,
            amount=2500000, method="bank_transfer_manual",
            transaction_reference="DELIVERY-VERIFIED-PAYMENT", status="verified"))
        db.session.commit()

    # Once the payment gate is satisfied, unsafe contact text is rejected
    # without changing the delivery state.
    rejected_status_note = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/status",
        data={"status": "in_transit", "note": "Hubungi procurement@example.com"},
    )
    assert rejected_status_note.status_code == 302
    with app.app_context():
        assert OrderDelivery.query.filter_by(id=delivery_id).one().status == "prepared"

    dispatched = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/status",
        data={"status": "in_transit", "note": "Armada berangkat menuju lokasi proyek."},
    )
    assert dispatched.status_code == 302
    arrived = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/status",
        data={"status": "delivered", "note": "Barang tiba di area penerimaan proyek."},
    )
    assert arrived.status_code == 302

    workspace = client.get(f"/orders/{order_id}/deliveries")
    assert workspace.status_code == 200
    assert b"Pengiriman #"+str(delivery_id).encode() in workspace.data

    from io import BytesIO
    rejected_evidence = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "arrival", "evidence": (BytesIO(b"not a pdf"), "bukti.pdf")},
        content_type="multipart/form-data",
    )
    assert rejected_evidence.status_code == 400
    contact_filename = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "arrival", "evidence": (BytesIO(b"%PDF-1.7 shipment proof"), "procurement@example.com.pdf")},
        content_type="multipart/form-data",
    )
    assert contact_filename.status_code == 400
    uploaded_evidence = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "arrival", "evidence": (BytesIO(b"%PDF-1.7 shipment proof"), "bukti-tiba.pdf")},
        content_type="multipart/form-data",
    )
    assert uploaded_evidence.status_code == 302
    with app.app_context():
        evidence = DeliveryEvidence.query.filter_by(order_id=order_id).one()
        evidence_id = evidence.id
        assert evidence.evidence_type == "arrival"
        assert evidence.content_type == "application/pdf"
        assert AuditLog.query.filter_by(event="ORDER_DELIVERY_EVIDENCE_UPLOADED",
            object_id=order_id).count() == 1

    finance_client = app.test_client()
    finance_login = finance_client.post("/login", data={
        "email": "delivery-finance@company.test",
        "password": "delivery-finance-password-long",
    })
    assert finance_login.status_code == 302
    finance_workspace = finance_client.get(f"/orders/{order_id}/deliveries")
    assert finance_workspace.status_code == 200
    # The read-only workspace may link to itself; finance must not receive
    # the buyer-only goods-receipt action.
    assert f"/orders/{order_id}/deliveries/{delivery_id}/receipt".encode() not in finance_workspace.data
    assert finance_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Finance tidak boleh mencatat penerimaan."},
    ).status_code == 403
    with app.app_context():
        buyer = User.query.filter_by(email="delivery-buyer@company.test").one()
        buyer_company = db.session.get(Company, buyer.company_id)
        buyer_company.verification_status = "pending"
        db.session.commit()
    pending_buyer_receipt = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Barang diterima."},
    )
    assert pending_buyer_receipt.status_code == 409
    with app.app_context():
        assert GoodsReceipt.query.filter_by(delivery_id=delivery_id).count() == 0
        buyer = User.query.filter_by(email="delivery-buyer@company.test").one()
        db.session.get(Company, buyer.company_id).verification_status = "verified"
        db.session.commit()

    rejected_receipt = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Hubungi 0812-3456-7890"},
    )
    assert rejected_receipt.status_code == 302
    with app.app_context():
        assert GoodsReceipt.query.filter_by(delivery_id=delivery_id).count() == 0

    received = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Sepuluh unit diterima dan sesuai spesifikasi."},
    )
    assert received.status_code == 302

    with app.app_context():
        receipt = GoodsReceipt.query.filter_by(delivery_id=delivery_id).one()
        assert receipt.receipt_status == "accepted"
        assert receipt.buyer_company_id == User.query.filter_by(
            email="delivery-buyer@company.test").one().company_id
        assert OrderDeliveryEvent.query.filter_by(delivery_id=delivery_id).count() == 6
        assert OrderDelivery.query.filter_by(id=delivery_id).one().status == "delivered"

    duplicate = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "partial", "notes": "Penerimaan kedua tidak boleh dibuat."},
    )
    assert duplicate.status_code == 409
    buyer_evidence = client.get(f"/delivery-evidence/{evidence_id}")
    assert buyer_evidence.status_code == 200
    assert buyer_evidence.data == b"%PDF-1.7 shipment proof"
    buyer_receipt_upload = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "receipt", "evidence": (BytesIO(b"%PDF-1.7 goods receipt"), "bukti-terima.pdf")},
        content_type="multipart/form-data",
    )
    assert buyer_receipt_upload.status_code == 302
    with app.app_context():
        receipt_evidence = DeliveryEvidence.query.filter_by(
            order_id=order_id, evidence_type="receipt").one()
        assert receipt_evidence.size_bytes == len(b"%PDF-1.7 goods receipt")
        db.session.get(Order, order_id).status = "completed"
        db.session.commit()

    # Once the order is closed, neither party may append new delivery or
    # receipt evidence to the finalized fulfillment record.
    frozen_supplier_upload = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "arrival",
            "evidence": (BytesIO(b"%PDF-1.7 late supplier evidence"), "late-arrival.pdf")},
        content_type="multipart/form-data",
    )
    assert frozen_supplier_upload.status_code == 409
    frozen_buyer_upload = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "receipt",
            "evidence": (BytesIO(b"%PDF-1.7 late buyer evidence"), "late-receipt.pdf")},
        content_type="multipart/form-data",
    )
    assert frozen_buyer_upload.status_code == 409
    with app.app_context():
        assert DeliveryEvidence.query.filter_by(order_id=order_id).count() == 2

    outsider = app.test_client()
    register(outsider, "buyer", "delivery-outsider@company.test", "PT Delivery Outsider")
    denied = outsider.get(f"/delivery-evidence/{evidence_id}")
    assert denied.status_code == 404

    # A supplier loses access to private shipment evidence immediately when
    # the company's verification is revoked, including already-issued sessions.
    with app.app_context():
        supplier = User.query.filter_by(email="delivery-supplier@company.test").one()
        supplier.company.verification_status = "pending"
        db.session.commit()
    assert supplier_client.get(f"/delivery-evidence/{evidence_id}").status_code == 404
    revoked_upload = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "arrival",
            "evidence": (BytesIO(b"%PDF-1.7 revoked"), "revoked.pdf")},
        content_type="multipart/form-data",
    )
    assert revoked_upload.status_code == 404

def test_order_dispute_history_and_messages_are_paginated_and_order_scoped(client, app):
    register(client, "buyer", "dispute-page-buyer@company.test", "PT Dispute Page Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="dispute-page-buyer@company.test").one()
        supplier_company = Company(name="PT Dispute Page Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier = User(email="dispute-page-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("dispute-page-supplier-password")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan komponen",
            category="Spare Part", description="Komponen mesin", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="5 hari",
            valid_until=date.today()+timedelta(days=7), warranty_terms="Garansi 30 hari")
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status="in_progress")
        db.session.add(order)
        db.session.flush()
        disputes = [
            Dispute(order_id=order.id, opened_by_user_id=buyer.id, category="delivery",
                description=f"Kendala paginasi {number:02d}", status="open")
            for number in range(27)
        ]
        db.session.add_all(disputes)
        db.session.flush()
        db.session.add_all([
            DisputeMessage(dispute_id=dispute.id, author_user_id=buyer.id,
                author_company_id=buyer.company_id, body=f"Diskusi paginasi {number:02d}")
            for number, dispute in enumerate(disputes)
        ])
        db.session.add_all([
            DisputeMessage(dispute_id=disputes[26].id, author_user_id=buyer.id,
                author_company_id=buyer.company_id,
                body=f"Riwayat panjang sengketa {number:02d}",
                created_at=datetime.now(timezone.utc) + timedelta(minutes=number))
            for number in range(1, 13)
        ])
        db.session.commit()
        order_id = order.id

    first = client.get(f"/orders/{order_id}/dispute")
    assert first.status_code == 200
    assert b"Total 27 kendala" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Kendala paginasi 26" in first.data
    assert b"Kendala paginasi 01" not in first.data
    assert b"Menampilkan 10 tanggapan terbaru dari 13" in first.data
    assert b"Riwayat panjang sengketa 12" in first.data
    assert b"Riwayat panjang sengketa 02" not in first.data
    assert b"Diskusi paginasi 26" not in first.data
    assert b"Diskusi paginasi 01" not in first.data

    second = client.get(f"/orders/{order_id}/dispute?page=2")
    assert second.status_code == 200
    assert b"Halaman 2 dari 2" in second.data
    assert b"Kendala paginasi 00" in second.data
    assert b"Kendala paginasi 01" in second.data
    assert b"Kendala paginasi 02" not in second.data
    assert b"Diskusi paginasi 00" in second.data
    assert b"Diskusi paginasi 02" not in second.data

    clamped = client.get(f"/orders/{order_id}/dispute?page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data


def test_order_delivery_history_is_paginated_and_scoped_to_current_order(client, app):
    register(client, "buyer", "delivery-page-buyer@company.test", "PT Delivery Page Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="delivery-page-buyer@company.test").one()
        supplier_company = Company(name="PT Delivery Page Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier = User(email="delivery-page-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("delivery-page-supplier-password")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan komponen",
            category="Spare Part", description="Komponen mesin", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="5 hari",
            valid_until=date.today()+timedelta(days=7), warranty_terms="Garansi 30 hari")
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status="in_progress")
        db.session.add(order)
        db.session.flush()
        deliveries = [
            OrderDelivery(order_id=order.id, carrier=f"Armada {number:02d}",
                tracking_reference=f"SJ-{number:02d}", status="in_transit",
                created_by_user_id=supplier.id)
            for number in range(27)
        ]
        db.session.add_all(deliveries)
        db.session.flush()
        db.session.add_all([
            OrderDeliveryEvent(delivery_id=delivery.id, actor_user_id=supplier.id,
                event_type="status_changed", from_status="prepared",
                to_status="in_transit", note=f"Catatan {number:02d}")
            for number, delivery in enumerate(deliveries)
        ])
        db.session.commit()
        order_id = order.id

    first = client.get(f"/orders/{order_id}/deliveries")
    assert first.status_code == 200
    assert b"Total 27 pengiriman" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Armada 26" in first.data
    assert b"Armada 01" not in first.data
    assert b"Catatan 26" in first.data
    assert b"Catatan 01" not in first.data

    second = client.get(f"/orders/{order_id}/deliveries?page=2")
    assert second.status_code == 200
    assert b"Halaman 2 dari 2" in second.data
    assert b"Armada 01" in second.data
    assert b"Armada 02" in second.data
    assert b"Armada 03" not in second.data
    assert b"Catatan 01" in second.data
    assert b"Catatan 03" not in second.data

    clamped = client.get(f"/orders/{order_id}/deliveries?page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data


def test_order_warranty_claim_history_is_paginated_and_order_scoped(client, app):
    register(client, "buyer", "warranty-page-buyer@company.test", "PT Warranty Page Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="warranty-page-buyer@company.test").one()
        supplier_company = Company(name="PT Warranty Page Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier = User(email="warranty-page-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("warranty-page-supplier-password")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan pompa",
            category="Spare Part", description="Pompa industri", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="5 hari",
            valid_until=date.today()+timedelta(days=7),
            warranty_terms="Garansi 90 hari")
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status="completed")
        db.session.add(order)
        db.session.flush()
        db.session.add_all([
            WarrantyClaim(order_id=order.id, buyer_company_id=buyer.company_id,
                supplier_company_id=supplier_company.id, opened_by_user_id=buyer.id,
                category="defect", description=f"Klaim paginasi {number:02d}", status="open")
            for number in range(27)
        ])
        db.session.flush()
        newest_claim = WarrantyClaim.query.filter_by(order_id=order.id).order_by(
            WarrantyClaim.created_at.desc(), WarrantyClaim.id.desc()
        ).first()
        db.session.add_all([
            WarrantyClaimEvent(claim_id=newest_claim.id, actor_user_id=buyer.id,
                event_type="history_test", from_status=None, to_status="open",
                note=f"Histori klaim {number:02d}")
            for number in range(13)
        ])
        db.session.commit()
        order_id = order.id

    first = client.get(f"/orders/{order_id}/warranty")
    assert first.status_code == 200
    assert b"Total 27 klaim" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Klaim paginasi 26" in first.data
    assert b"Klaim paginasi 01" not in first.data
    assert b"Menampilkan 10 riwayat terbaru dari 13" in first.data
    assert b"Histori klaim 12" in first.data
    assert b"Histori klaim 03" in first.data
    assert b"Histori klaim 02" not in first.data

    second = client.get(f"/orders/{order_id}/warranty?page=2")
    assert second.status_code == 200
    assert b"Halaman 2 dari 2" in second.data
    assert b"Klaim paginasi 01" in second.data
    assert b"Klaim paginasi 02" in second.data
    assert b"Klaim paginasi 03" not in second.data

    clamped = client.get(f"/orders/{order_id}/warranty?page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data


def test_warranty_claim_requires_buyer_supplier_workflow_and_records_history(client, app):
    register(client, "buyer", "warranty-buyer@company.test", "PT Warranty Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="warranty-buyer@company.test").one()
        supplier_company = Company(name="PT Warranty Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        supplier = User(email="warranty-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        supplier_finance = User(email="warranty-supplier-finance@company.test",
            role="supplier", company=supplier_company, company_role="finance")
        supplier_finance.set_password("supplier-finance-password-long")
        staff = User(email="warranty-buyer-staff@company.test", role="buyer",
            company_id=buyer.company_id, company_role="staff")
        staff.set_password("buyer-staff-password-long")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan seal hydraulic",
            category="Spare Part", description="Seal hydraulic untuk excavator",
            quantity=2, unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        # Persist both extra company members before testing their permissions.
        db.session.add_all([supplier_company, supplier, supplier_finance, staff, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=350000, lead_time="5 hari", valid_until=date.today()+timedelta(days=7),
            warranty_terms="Garansi 90 hari untuk cacat manufaktur.")
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status="completed")
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    blocked = client.post(f"/orders/{order_id}/warranty", data={
        "action": "open_claim", "category": "defect",
        "description": "Hubungi 0812-3456-7890 untuk membahas klaim.",
    })
    assert blocked.status_code == 400
    with app.app_context():
        assert WarrantyClaim.query.filter_by(order_id=order_id).count() == 0

    opened = client.post(f"/orders/{order_id}/warranty", data={
        "action": "open_claim", "category": "defect",
        "description": "Seal hydraulic mengalami kebocoran setelah pemasangan.",
    })
    assert opened.status_code == 302
    with app.app_context():
        claim = WarrantyClaim.query.filter_by(order_id=order_id).one()
        claim_id = claim.id
        assert claim.status == "open"
        warranty_notice = EmailOutbox.query.filter_by(
            recipient_email="warranty-supplier@company.test", status="pending"
        ).one()
        assert "Klaim garansi baru" in warranty_notice.subject
        assert f"/orders/{order_id}/warranty" in warranty_notice.body

    supplier_finance_client = app.test_client()
    supplier_finance_client.post("/login", data={
        "email": "warranty-supplier-finance@company.test",
        "password": "supplier-finance-password-long",
    })
    finance_claim_page = supplier_finance_client.get(f"/orders/{order_id}/warranty")
    assert finance_claim_page.status_code == 200
    assert b"Jabatan akun Anda hanya dapat melihat klaim garansi" in finance_claim_page.data
    assert b'action="/orders/' + str(order_id).encode() + b'/warranty"' not in finance_claim_page.data
    assert supplier_finance_client.post(f"/orders/{order_id}/warranty", data={
        "action": "supplier_response", "claim_id": str(claim_id),
        "status": "under_review", "resolution": "Finance mencoba merespons klaim.",
    }).status_code == 403

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "warranty-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    reviewing = supplier_client.post(f"/orders/{order_id}/warranty", data={
        "action": "supplier_response", "claim_id": str(claim_id),
        "status": "under_review", "resolution": "Supplier memulai pemeriksaan klaim.",
    })
    assert reviewing.status_code == 302
    approved = supplier_client.post(f"/orders/{order_id}/warranty", data={
        "action": "supplier_response", "claim_id": str(claim_id),
        "status": "approved", "resolution": "Klaim disetujui; penggantian seal disiapkan.",
    })
    assert approved.status_code == 302
    with app.app_context():
        buyer_notices = EmailOutbox.query.filter_by(
            recipient_email="warranty-buyer@company.test", status="pending"
        ).filter(EmailOutbox.subject.like("Pembaruan klaim%")).all()
        assert any(
            "under_review menjadi approved" in row.body
            and "penggantian seal disiapkan" in row.body
            for row in buyer_notices
        )

    staff_client = app.test_client()
    staff_client.post("/login", data={
        "email": "warranty-buyer-staff@company.test",
        "password": "buyer-staff-password-long",
    })
    staff_attempt = staff_client.post(f"/orders/{order_id}/warranty", data={
        "action": "buyer_confirm_resolution", "claim_id": str(claim_id),
        "resolution": "Staff mencoba menyelesaikan klaim.",
    })
    # Unauthorized warranty workflow actions are explicitly forbidden.
    assert staff_attempt.status_code == 403
    with app.app_context():
        assert db.session.get(WarrantyClaim, claim_id).status == "approved"
        assert WarrantyClaimEvent.query.filter_by(
            claim_id=claim_id, actor_user_id=User.query.filter_by(
                email="warranty-buyer-staff@company.test").one().id).count() == 0

    resolved = client.post(f"/orders/{order_id}/warranty", data={
        "action": "buyer_confirm_resolution", "claim_id": str(claim_id),
        "resolution": "Buyer mengonfirmasi penggantian seal telah diterima.",
    })
    assert resolved.status_code == 302
    with app.app_context():
        claim = db.session.get(WarrantyClaim, claim_id)
        assert claim.status == "resolved"
        assert claim.resolved_by_user_id == User.query.filter_by(
            email="warranty-buyer@company.test").one().id
        assert WarrantyClaimEvent.query.filter_by(claim_id=claim_id).count() == 4
        supplier_notice = EmailOutbox.query.filter_by(
            recipient_email="warranty-supplier@company.test", status="pending"
        ).filter(EmailOutbox.subject.like("Pembaruan klaim%")).all()
        assert any("approved menjadi resolved" in row.body for row in supplier_notice)
        assert any("Buyer mengonfirmasi penggantian seal" in row.body for row in supplier_notice)

        # Revoking supplier verification must revoke access to private warranty
        # history and prevent any further claim mutation.
        supplier_company_id = db.session.get(Order, order_id).supplier_company_id
        revoked_company = db.session.get(Company, supplier_company_id)
        revoked_company.verification_status = "suspended"
        db.session.commit()

    assert supplier_client.get(f"/orders/{order_id}/warranty").status_code == 404
    assert supplier_client.post(f"/orders/{order_id}/warranty", data={
        "action": "supplier_response", "claim_id": str(claim_id),
        "status": "under_review", "resolution": "Akses setelah verifikasi dicabut.",
    }).status_code == 404


def test_registration_rejects_city_longer_than_database_limit(client, app):
    response = client.post("/register", data={
        "company_name": "PT Long City", "email": "long-city@company.test",
        "password": "correct-horse-battery-staple", "role": "buyer",
        "province": "Kalimantan Timur", "city": "K" * 101,
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Kota/Kabupaten maksimal 100 karakter" in response.data
    with app.app_context():
        assert User.query.filter_by(email="long-city@company.test").count() == 0


def test_supplier_listing_rejects_title_longer_than_database_limit(client, app):
    register(client, "supplier", "long-title@company.test", "PT Long Title")
    with app.app_context():
        supplier = User.query.filter_by(email="long-title@company.test").one()
        supplier.company.verification_status = "verified"
        supplier_company_id = supplier.company_id
        db.session.commit()
    response = client.post("/supplier/listing/new", data={
        "title": "X" * 181, "listing_type": "part", "category": "Filter",
        "description": "Filter spare part.", "stock_qty": "1",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Nama listing maksimal 180 karakter" in response.data
    with app.app_context():
        assert Listing.query.filter_by(company_id=supplier_company_id).count() == 0



def test_quote_cannot_be_awarded_after_supplier_verification_is_revoked(client, app):
    register(client, "buyer", "revoked-quote@company.test", "PT Revoked Quote Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="revoked-quote@company.test").one()
        supplier = Company(name="PT Supplier Verification Revoked",
            province="Kalimantan Timur", city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Sewa excavator",
            category="Excavator", description="Kebutuhan proyek", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.commit()
        quote_id, supplier_id = quote.id, supplier.id

    with app.app_context():
        supplier = db.session.get(Company, supplier_id)
        supplier.verification_status = "suspended"
        db.session.commit()

    response = client.post(f"/buyer/quote/{quote_id}/accept")
    assert response.status_code == 409
    with app.app_context():
        assert Order.query.count() == 0
        assert RFQ.query.one().status == "open"
        assert Quote.query.one().status == "submitted"


def test_restoring_suspended_pending_company_does_not_grant_verification(client, app):
    register(client, "supplier", "pending-restore@company.test", "PT Pending Restore", verified=False)
    with app.app_context():
        supplier = User.query.filter_by(email="pending-restore@company.test").one()
        company_id = supplier.company_id
        assert supplier.company.verification_status == "pending"
    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    assert admin_client.post(f"/admin/company/{company_id}/suspend", data={
        "reason": "Pemeriksaan kepatuhan"
    }).status_code == 302
    assert admin_client.post(f"/admin/company/{company_id}/restore").status_code == 302
    with app.app_context():
        supplier = User.query.filter_by(email="pending-restore@company.test").one()
        assert supplier.company.verification_status == "pending"
        assert supplier.is_active is False


@pytest.mark.parametrize("unsafe_target", [
    "https://supplier.example/contact",
    "//supplier.example/contact",
    "javascript:alert(1)",
    "data:text/html,unsafe",
    "\\\\supplier.example\\contact",
    "/\\\\supplier.example\\contact",
    "/\\supplier.example/contact",
    "/orders/42\\r\\nLocation: https://evil.example",
])
def test_notification_payload_never_accepts_external_or_script_targets(unsafe_target):
    title, body, target = app_module._safe_notification_payload(
        "Status order", "Order diperbarui", unsafe_target
    )
    assert title == "Status order"
    assert body == "Order diperbarui"
    assert target == "/dashboard"


def test_notification_payload_falls_back_when_contact_is_present():
    title, body, target = app_module._safe_notification_payload(
        "Hubungi supplier@example.co.id",
        "WA 081234567890 untuk detail",
        "/orders/42",
    )
    assert title == "Pembaruan AlatHub"
    assert body == "Ada pembaruan transaksi. Silakan buka detail melalui dashboard AlatHub."
    assert target == "/orders/42"


def test_notification_payload_preserves_internal_relative_order_link():
    title, body, target = app_module._safe_notification_payload(
        "Order diperbarui", "Silakan lihat detail transaksi.", "/orders/42"
    )
    assert (title, body, target) == (
        "Order diperbarui", "Silakan lihat detail transaksi.", "/orders/42"
    )



def test_supplier_listing_rejects_oversized_description(client, app):
    register(client, "supplier", "long-description@company.test", "PT Long Description")
    with app.app_context():
        supplier = User.query.filter_by(email="long-description@company.test").one()
        supplier.company.verification_status = "verified"
        supplier_company_id = supplier.company_id
        db.session.commit()

    response = client.post("/supplier/listing/new", data={
        "title": "Hydraulic filter", "listing_type": "part", "category": "Filter",
        "description": "D" * 5001, "stock_qty": "1",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Deskripsi maksimal 5000 karakter" in response.data
    with app.app_context():
        assert Listing.query.filter_by(company_id=supplier_company_id).count() == 0



def test_request_payload_limits_are_configured(app):
    # 25 MiB upload allowance plus multipart/request overhead.
    assert app.config["MAX_CONTENT_LENGTH"] == 27 * 1024 * 1024
    assert app.config["MAX_FORM_MEMORY_SIZE"] == 512 * 1024
    assert app.config["MAX_FORM_PARTS"] == 100


def test_rfq_rejects_oversized_description_before_persisting(client, app):
    register(client, "buyer", "long-rfq-description@company.test", "PT Long RFQ")
    with app.app_context():
        buyer = User.query.filter_by(email="long-rfq-description@company.test").one()
        buyer.company.verification_status = "verified"
        db.session.commit()
    response = client.post("/buyer/rfq/new", data={
        "title": "Kebutuhan excavator", "category": "Excavator",
        "description": "R" * 5001, "quantity": "1", "unit": "unit",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Deskripsi maksimal 5000 karakter" in response.data
    with app.app_context():
        assert RFQ.query.filter_by(title="Kebutuhan excavator").count() == 0



def test_admin_moderation_reason_is_bounded_before_audit_write(client, app):
    with app.app_context():
        company = Company(name="PT Oversized Reason", province="DKI Jakarta", city="Jakarta")
        db.session.add(company)
        db.session.commit()
        company_id = company.id

    client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long",
    })
    response = client.post(f"/admin/company/{company_id}/reject", data={
        "reason": "A" * 401,
    })
    assert response.status_code == 400
    with app.app_context():
        company = db.session.get(Company, company_id)
        assert company.verification_status == "pending"
        assert AuditLog.query.filter_by(
            event="COMPANY_REJECTED", object_id=company_id
        ).count() == 0



@pytest.mark.parametrize("email", [
    "not-an-email",
    "buyer@",
    "@company.test",
    "buyer company.test",
    "x" * 250 + "@example.test",
])
def test_registration_rejects_invalid_or_oversized_email(client, app, email):
    response = client.post("/register", data={
        "company_name": "PT Invalid Email",
        "email": email,
        "password": "correct-horse-battery-staple",
        "role": "buyer",
        "province": "Kalimantan Timur",
        "city": "Balikpapan",
    }, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        assert User.query.filter(User.email.like("%invalid%")).count() == 0
        assert User.query.filter_by(email=email.lower()).first() is None


def test_registration_normalizes_email_for_case_insensitive_login(client, app):
    response = register(client, "buyer", "BUYER@COMPANY.TEST", "PT Case Normalization")
    assert response.status_code == 200
    client.post("/logout")
    login = client.post("/login", data={
        "email": "buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    with app.app_context():
        assert User.query.filter_by(email="buyer@company.test").count() == 1


@pytest.mark.parametrize("email", [
    "not-an-email",
    "admin@",
    "@example.test",
    "admin example.test",
])
def test_create_admin_rejects_invalid_email_before_prompting_for_password(app, email):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["create-admin",
        "--email", email, "--company", "PT Admin", "--province", "DKI Jakarta",
        "--city", "Jakarta",
    ])
    assert result.exit_code != 0
    assert "Email administrator tidak valid" in result.output
    with app.app_context():
        assert User.query.filter_by(role="admin").count() == 1


@pytest.mark.parametrize("company,city,expected", [
    ("C" * 181, "Jakarta", "Nama perusahaan admin wajib diisi"),
    ("PT Admin", "K" * 101, "Kota/Kabupaten wajib diisi"),
])
def test_create_admin_rejects_database_field_overflow(app, company, city, expected):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["create-admin",
        "--email", "new-admin@example.test", "--company", company,
        "--province", "DKI Jakarta", "--city", city,
    ])
    assert result.exit_code != 0
    assert expected in result.output
    with app.app_context():
        assert User.query.filter_by(email="new-admin@example.test").first() is None


def test_create_admin_normalizes_email_and_creates_verified_admin(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["create-admin",
        "--email", "NEW.ADMIN@EXAMPLE.TEST", "--company", "PT New Admin",
        "--province", "DKI Jakarta", "--city", "Jakarta",
    ], input="admin-password-long-123\nadmin-password-long-123\n")
    assert result.exit_code == 0, result.output
    with app.app_context():
        administrator = User.query.filter_by(email="new.admin@example.test").one()
        assert administrator.role == "admin"
        assert administrator.company.verification_status == "verified"
        assert administrator.check_password("admin-password-long-123")
        audit = AuditLog.query.filter_by(
            event="ADMIN_ACCOUNT_CREATED", object_id=administrator.id
        ).one()
        assert audit.actor_user_id is None
        assert audit.object_type == "user"


def test_supplier_cannot_decline_invitation_after_rfq_is_closed(client, app):
    register(client, "buyer", "closed-decline-buyer@company.test", "PT Closed Decline Buyer")
    register(client, "supplier", "closed-decline-supplier@company.test", "PT Closed Decline Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="closed-decline-buyer@company.test").one()
        supplier = User.query.filter_by(email="closed-decline-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Pengadaan Filter",
            category="Sparepart", description="Filter hydraulic excavator",
            quantity=2, unit="pcs", province="Kalimantan Timur", city="Balikpapan",
            status="closed",
        )
        db.session.add(rfq)
        db.session.flush()
        invitation = RFQInvitation(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            invited_by_user_id=buyer.id, status="invited",
        )
        db.session.add(invitation)
        db.session.commit()
        rfq_id = rfq.id
        supplier_company_id = supplier.company_id

    client.post("/login", data={
        "email": "closed-decline-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.post(f"/supplier/rfq/{rfq_id}/invitation/decline")
    assert response.status_code == 409
    with app.app_context():
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq_id, supplier_company_id=supplier_company_id
        ).one()
        assert invitation.status == "invited"
        assert AuditLog.query.filter_by(
            event="RFQ_INVITATION_DECLINED", object_id=rfq_id
        ).count() == 0
        assert Notification.query.filter_by(title="Respons undangan RFQ").count() == 0


def test_quote_award_refreshes_supplier_compliance_state(client, app):
    register(client, "buyer", "award-refresh-buyer@company.test", "PT Award Refresh Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="award-refresh-buyer@company.test").one()
        supplier = Company(
            name="PT Award Refresh Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified",
        )
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Sewa excavator",
            category="Excavator", description="Kebutuhan proyek",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id, supplier_company_id=supplier.id, unit_price=1000000,
            lead_time="3 hari", valid_until=date.today()+timedelta(days=7),
        )
        db.session.add(quote)
        db.session.commit()
        quote_id, supplier_id = quote.id, supplier.id

    # Prime a stale ORM identity-map value, then simulate a compliance suspension
    # committed by the admin before the award transaction checks supplier state.
    with app.app_context():
        stale_company = db.session.get(Company, supplier_id)
        assert stale_company.verification_status == "verified"
        admin_session = db.session.session_factory()
        try:
            admin_company = admin_session.get(Company, supplier_id)
            admin_company.verification_status = "suspended"
            admin_session.commit()
        finally:
            admin_session.close()

    response = client.post(f"/buyer/quote/{quote_id}/accept")
    assert response.status_code == 409
    with app.app_context():
        assert Order.query.count() == 0
        assert RFQ.query.one().status == "open"
        assert Quote.query.one().status == "submitted"


def test_multi_item_rfq_quote_award_preserves_line_totals_in_order_and_invoice(app):
    buyer_company = Company(name="PT Multi Item Buyer", province="Kalimantan Timur",
        city="Balikpapan", verification_status="verified")
    supplier_company = Company(name="PT Multi Item Supplier", province="Kalimantan Timur",
        city="Balikpapan", verification_status="verified")
    buyer = User(email="multi-item-buyer@company.test", role="buyer", company=buyer_company)
    buyer.set_password("correct-horse-battery-staple")
    supplier = User(email="multi-item-supplier@company.test", role="supplier", company=supplier_company)
    supplier.set_password("correct-horse-battery-staple")
    with app.app_context():
        db.session.add_all([buyer_company, supplier_company, buyer, supplier])
        db.session.flush()
        db.session.add(Listing(company_id=supplier_company.id, listing_type="part",
            title="Filter hydraulic", category="Sparepart", description="Filter excavator",
            province="Kalimantan Timur", city="Balikpapan", status="published"))
        rfq = RFQ(buyer_company_id=buyer_company.id, title="Paket sparepart excavator",
            category="Sparepart", description="Pengadaan beberapa item",
            quantity=5, unit="unit", province="Kalimantan Timur", city="Balikpapan")
        db.session.add(rfq)
        db.session.flush()
        db.session.add_all([
            RFQItem(rfq_id=rfq.id, position=1, description="Hydraulic filter",
                quantity=2, unit="pcs"),
            RFQItem(rfq_id=rfq.id, position=2, description="Fuel filter",
                quantity=3, unit="pcs"),
        ])
        rfq_id = rfq.id
        buyer_email, supplier_email = buyer.email, supplier.email
        db.session.commit()

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": supplier_email, "password": "correct-horse-battery-staple",
    })
    rfq_page = supplier_client.get(f"/supplier/rfq/{rfq_id}")
    assert rfq_page.status_code == 200
    fractional_total = supplier_client.post(f"/supplier/rfq/{rfq_id}", data={
        "item_price_1": "100", "item_price_2": "50",
        "tax_amount": "35.50", "delivery_charge": "20",
        "lead_time": "5 hari", "valid_until": (date.today()+timedelta(days=7)).isoformat(),
        "warranty_terms": "Garansi 30 hari",
    })
    assert fractional_total.status_code == 200
    assert "Total penawaran IDR harus berupa rupiah bulat".encode() in fractional_total.data
    with app.app_context():
        assert Quote.query.filter_by(rfq_id=rfq_id).count() == 0

    submitted = supplier_client.post(f"/supplier/rfq/{rfq_id}", data={
        "item_price_1": "100", "item_price_2": "50",
        "tax_amount": "35", "delivery_charge": "20",
        "lead_time": "5 hari", "valid_until": (date.today()+timedelta(days=7)).isoformat(),
        "warranty_terms": "Garansi 30 hari",
    })
    assert submitted.status_code == 302

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": buyer_email, "password": "correct-horse-battery-staple",
    })
    with app.app_context():
        quote = Quote.query.filter_by(rfq_id=rfq_id).one()
        assert sum((line.line_total for line in quote.items), Decimal("0")) == Decimal("350.00")
        quote_id = quote.id
    accepted = buyer_client.post(f"/buyer/quote/{quote_id}/accept")
    assert accepted.status_code == 302

    with app.app_context():
        order = Order.query.filter_by(rfq_id=rfq_id).one()
        assert [(line.description, Decimal(line.quantity), Decimal(line.unit_price),
                 Decimal(line.line_total)) for line in order.items] == [
            ("Hydraulic filter", Decimal("2.00"), Decimal("100.00"), Decimal("200.00")),
            ("Fuel filter", Decimal("3.00"), Decimal("50.00"), Decimal("150.00")),
        ]
        invoice = OrderInvoice.query.filter_by(order_id=order.id).one()
        assert invoice.subtotal == Decimal("350.00")
        assert invoice.total_amount == Decimal("405.00")
        ledger = CommissionLedger.query.filter_by(order_id=order.id).one()
        assert ledger.basis_amount == Decimal("350.00")


def test_refund_reference_is_unique_case_insensitively_at_database_layer(app):
    with app.app_context():
        company = Company(name="PT Refund Index Buyer", province="DKI Jakarta", city="Jakarta")
        supplier = Company(name="PT Refund Index Supplier", province="DKI Jakarta", city="Jakarta")
        buyer = User(email="refund-index-buyer@company.test", role="buyer", company=company)
        buyer.set_password("fixture-password-long")
        rfq = RFQ(buyer_company=company, title="Refund reference uniqueness",
            category="Spare Part", description="Database uniqueness test", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([company, supplier, buyer, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=company.id, supplier_company_id=supplier.id)
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=100000, transaction_reference="REFUND-INDEX-PAYMENT", status="verified")
        db.session.add(payment)
        db.session.flush()
        db.session.add(PaymentRefund(payment_id=payment.id, recorded_by_user_id=buyer.id,
            amount=1000, transaction_reference="BANK-REF-ABC", admin_note="First refund"))
        db.session.commit()

        db.session.add(PaymentRefund(payment_id=payment.id, recorded_by_user_id=buyer.id,
            amount=1000, transaction_reference=" bank-ref-abc ", admin_note="Duplicate normalized ref"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_refund_reference_migration_is_safe_for_metadata_baseline_and_legacy_schema(app):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0010_refund_reference_guard.py"
    )
    spec = importlib.util.spec_from_file_location(
        "alathub_migration_0010_refund_reference_guard", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        with db.engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            index_names = database_index_names(connection, "payment_refund")
            # db.create_all() represents the 0001 metadata baseline on a fresh DB.
            assert migration.INDEX_NAME in index_names
            migration.upgrade()  # Must not attempt to create the existing index twice.

            index_names = database_index_names(connection, "payment_refund")
            assert migration.INDEX_NAME in index_names

            # Legacy databases may have the table but not the newer expression index.
            migration.op.drop_index(
                migration.INDEX_NAME, table_name="payment_refund"
            )
            migration.upgrade()
            migration.upgrade()  # Re-running the revision must remain harmless.

            index_names = database_index_names(connection, "payment_refund")
            assert migration.INDEX_NAME in index_names


def test_company_owner_can_invite_member_and_member_accepts_secure_link(client, app):
    import re

    register(client, "buyer", "team-owner@company.test", "PT Team Owner")
    with app.app_context():
        owner = User.query.filter_by(email="team-owner@company.test").one()
        assert owner.company_role == "owner"

    response = client.post("/company/team/invite", data={
        "email": "procurement@company.test",
        "company_role": "procurement",
    }, follow_redirects=True)
    assert response.status_code == 200
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert match, "The private invitation link should be shown to the inviter."
    token = match.group(1)

    invite_page = app.test_client().get(f"/company/invitation/{token}")
    assert invite_page.status_code == 200
    accepted_client = app.test_client()
    accepted = accepted_client.post(f"/company/invitation/{token}", data={
        "password": "new-member-password-very-long",
    })
    assert accepted.status_code == 302
    assert accepted_client.get("/buyer/rfq/new").status_code == 200
    assert accepted_client.get("/supplier/listing/new").status_code == 403
    assert app.test_client().get(f"/company/invitation/{token}").status_code == 404

    with app.app_context():
        member = User.query.filter_by(email="procurement@company.test").one()
        owner = User.query.filter_by(email="team-owner@company.test").one()
        invitation = CompanyInvitation.query.one()
        assert member.company_id == owner.company_id
        assert member.role == "buyer"
        assert member.company_role == "procurement"
        assert invitation.status == "accepted"
        assert invitation.accepted_by_user_id == member.id
        assert AuditLog.query.filter_by(event="COMPANY_INVITATION_ACCEPTED").count() == 1


def test_company_staff_cannot_invite_or_revoke_team_members(client, app):
    import re

    register(client, "supplier", "team-admin-owner@company.test", "PT Team Admin")
    response = client.post("/company/team/invite", data={
        "email": "staff@company.test", "company_role": "staff",
    }, follow_redirects=True)
    token_match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert token_match
    token = token_match.group(1)
    client.post("/company/team/invite", data={
        "email": "revoke-target@company.test", "company_role": "finance",
    })
    with app.app_context():
        pending = CompanyInvitation.query.filter_by(
            email="revoke-target@company.test", status="pending"
        ).one()
        pending_id = pending.id

    # Accept the invitation using a separate browser session.
    member_client = app.test_client()
    member_client.post(f"/company/invitation/{token}", data={
        "password": "staff-member-password-very-long",
    })
    assert member_client.post("/company/team/invite", data={
        "email": "another@company.test", "company_role": "finance",
    }).status_code == 403
    assert member_client.post(
        f"/company/team/invitation/{pending_id}/revoke"
    ).status_code == 403

    with app.app_context():
        assert CompanyInvitation.query.filter_by(email="another@company.test").count() == 0
        assert CompanyInvitation.query.filter_by(
            id=pending_id, status="pending"
        ).count() == 1


def test_company_invitation_expires_and_cannot_be_reused(client, app):
    import re

    register(client, "buyer", "team-expiry-owner@company.test", "PT Team Expiry")
    response = client.post("/company/team/invite", data={
        "email": "expired@company.test", "company_role": "finance",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert match
    token = match.group(1)
    with app.app_context():
        invitation = CompanyInvitation.query.one()
        invitation.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.session.commit()
    assert app.test_client().get(f"/company/invitation/{token}").status_code == 404
    with app.app_context():
        assert CompanyInvitation.query.one().status == "expired"


def test_company_invitation_cannot_be_accepted_after_company_suspension(client, app):
    import re

    register(client, "buyer", "team-suspended-owner@company.test", "PT Team Suspended")
    response = client.post("/company/team/invite", data={
        "email": "suspended-invitee@company.test", "company_role": "staff",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert match
    token = match.group(1)

    with app.app_context():
        owner = User.query.filter_by(email="team-suspended-owner@company.test").one()
        company = db.session.get(Company, owner.company_id)
        company.verification_status = "suspended"
        db.session.commit()

    acceptance = app.test_client().post(
        f"/company/invitation/{token}",
        data={"password": "suspended-invitee-password"},
    )
    assert acceptance.status_code == 404
    with app.app_context():
        invitation = CompanyInvitation.query.one()
        assert invitation.status == "pending"
        assert User.query.filter_by(email="suspended-invitee@company.test").first() is None


def test_company_team_migration_is_safe_after_metadata_baseline(app):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0011_company_team_members.py"
    )
    spec = importlib.util.spec_from_file_location(
        "alathub_migration_0011_company_team_members", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        with db.engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            assert "company_role" in {
                item["name"] for item in sa.inspect(connection).get_columns("user")
            }
            assert sa.inspect(connection).has_table("company_invitation")
            migration.upgrade()
            migration.upgrade()
            assert "company_role" in {
                item["name"] for item in sa.inspect(connection).get_columns("user")
            }
            assert sa.inspect(connection).has_table("company_invitation")


def test_company_can_reinvite_same_email_after_revoking_previous_invitation(client, app):
    register(client, "buyer", "reinvite-owner@company.test", "PT Reinvite Owner")
    first = client.post("/company/team/invite", data={
        "email": "rejoin@company.test", "company_role": "staff",
    })
    assert first.status_code == 302
    with app.app_context():
        invitation = CompanyInvitation.query.filter_by(status="pending").one()
        invitation_id = invitation.id
    revoked = client.post(f"/company/team/invitation/{invitation_id}/revoke")
    assert revoked.status_code == 302
    second = client.post("/company/team/invite", data={
        "email": "rejoin@company.test", "company_role": "finance",
    })
    assert second.status_code == 302
    with app.app_context():
        invitations = CompanyInvitation.query.order_by(CompanyInvitation.id.asc()).all()
        assert [row.status for row in invitations] == ["revoked", "pending"]
        assert invitations[1].company_role == "finance"


def test_company_finance_member_cannot_create_rfq_or_send_rfq_messages(client, app):
    register(client, "buyer", "finance-owner@company.test", "PT Finance Controls")
    with app.app_context():
        owner = User.query.filter_by(email="finance-owner@company.test").one()
        rfq = RFQ(
            buyer_company_id=owner.company_id,
            title="Kebutuhan Excavator",
            category="Excavator",
            description="Kebutuhan unit untuk proyek.",
            quantity=Decimal("1"),
            unit="unit",
            province="Kalimantan Timur",
            city="Balikpapan",
            status="open",
        )
        finance = User(
            company_id=owner.company_id,
            email="finance-member@company.test",
            role="buyer",
            company_role="finance",
        )
        finance.set_password("finance-member-password-long")
        db.session.add_all([rfq, finance])
        db.session.commit()
        rfq_id = rfq.id

    client.post("/logout")
    login_response = client.post("/login", data={
        "email": "finance-member@company.test",
        "password": "finance-member-password-long",
    })
    assert login_response.status_code == 302
    assert client.get("/buyer/rfq/new").status_code == 403
    buyer_rfq_page = client.get(f"/buyer/rfq/{rfq_id}")
    assert buyer_rfq_page.status_code == 200
    assert f'action="/buyer/rfq/{rfq_id}/close"'.encode() not in buyer_rfq_page.data
    assert b'action="/buyer/rfq/' + str(rfq_id).encode() + b'/close"' not in buyer_rfq_page.data
    assert b'pengelolaan RFQ dilakukan Owner, Admin, atau Procurement' in buyer_rfq_page.data
    message_page = client.get(f"/rfq/{rfq_id}/messages")
    assert message_page.status_code == 200
    assert b"Jabatan akun Anda hanya dapat melihat percakapan RFQ." in message_page.data
    assert b'action="/rfq/' + str(rfq_id).encode() + b'/messages"' not in message_page.data
    assert client.post(f"/rfq/{rfq_id}/messages", data={
        "body": "Mohon konfirmasi kebutuhan unit.",
    }).status_code == 403


def test_company_invitation_cannot_be_accepted_after_company_suspension(client, app):
    import re

    register(client, "supplier", "suspended-invite-owner@company.test", "PT Suspended Invite")
    response = client.post("/company/team/invite", data={
        "email": "future-member@company.test", "company_role": "staff",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert match
    token = match.group(1)

    with app.app_context():
        owner = User.query.filter_by(email="suspended-invite-owner@company.test").one()
        owner.company.verification_status = "suspended"
        db.session.commit()

    assert app.test_client().get(f"/company/invitation/{token}").status_code == 404
    with app.app_context():
        assert User.query.filter_by(email="future-member@company.test").count() == 0
        assert CompanyInvitation.query.one().status == "pending"


def test_inactive_inviter_cannot_redeem_outstanding_company_invitation(client, app):
    import re

    register(client, "buyer", "inactive-inviter@company.test", "PT Inactive Inviter")
    response = client.post("/company/team/invite", data={
        "email": "new-staff@company.test", "company_role": "staff",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert match
    token = match.group(1)

    with app.app_context():
        inviter = User.query.filter_by(email="inactive-inviter@company.test").one()
        inviter.is_active = False
        db.session.commit()

    inactive_client = app.test_client()
    assert inactive_client.get(f"/company/invitation/{token}").status_code == 404
    assert inactive_client.post(f"/company/invitation/{token}", data={
        "password": "new-member-password-very-long",
    }).status_code == 404
    with app.app_context():
        inviter = User.query.filter_by(email="inactive-inviter@company.test").one()
        inviter.is_active = True
        inviter.company_member_active = False
        db.session.commit()
    inactive_member_client = app.test_client()
    assert inactive_member_client.get(f"/company/invitation/{token}").status_code == 404
    assert inactive_member_client.post(f"/company/invitation/{token}", data={
        "password": "new-member-password-very-long",
    }).status_code == 404
    with app.app_context():
        assert User.query.filter_by(email="new-staff@company.test").count() == 0


def test_company_owner_can_deactivate_and_reactivate_member_without_overriding_platform_suspension(client, app):
    import re

    register(client, "buyer", "member-access-owner@company.test", "PT Member Access")
    invitation_response = client.post("/company/team/invite", data={
        "email": "member-access-staff@company.test", "company_role": "staff",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        invitation_response.get_data(as_text=True),
    )
    assert match
    member_client = app.test_client()
    accepted = member_client.post(
        f"/company/invitation/{match.group(1)}",
        data={"password": "member-access-password-long"},
    )
    assert accepted.status_code == 302

    with app.app_context():
        owner = User.query.filter_by(email="member-access-owner@company.test").one()
        member = User.query.filter_by(email="member-access-staff@company.test").one()
        member_id = member.id
        owner_id = owner.id
        outsider_company = Company(name="PT Other Company", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        outsider = User(email="other-owner@company.test", role="buyer",
            company=outsider_company)
        outsider.set_password("other-owner-password-long")
        db.session.add_all([outsider_company, outsider])
        db.session.commit()

    assert client.post(f"/company/team/member/{owner_id}/status", data={
        "action": "deactivate",
    }).status_code == 409

    outsider_client = app.test_client()
    outsider_client.post("/login", data={
        "email": "other-owner@company.test",
        "password": "other-owner-password-long",
    })
    assert outsider_client.post(f"/company/team/member/{member_id}/status", data={
        "action": "deactivate",
    }).status_code == 404

    disabled = client.post(f"/company/team/member/{member_id}/status", data={
        "action": "deactivate",
    })
    assert disabled.status_code == 302

    with app.app_context():
        member = db.session.get(User, member_id)
        assert member.is_active is True
        assert member.company_member_active is False
        app_module.notify_company(
            member.company_id, "Uji notifikasi", "Notifikasi setelah offboarding.", "/dashboard"
        )
        db.session.flush()
        assert Notification.query.filter_by(recipient_user_id=member_id).count() == 0
        assert AuditLog.query.filter_by(
            event="COMPANY_MEMBER_ACCESS_DISABLED", object_id=member_id
        ).count() == 1

    assert client.post(f"/company/team/member/{member_id}/status", data={
        "action": "reactivate",
    }).status_code == 302
    # Reactivation must not resurrect the pre-offboarding browser session.
    assert member_client.get("/dashboard").status_code == 302
    assert member_client.post("/login", data={
        "email": "member-access-staff@company.test",
        "password": "member-access-password-long",
    }).status_code == 302
    assert member_client.get("/dashboard").status_code == 200
    with app.app_context():
        assert db.session.get(User, member_id).company_member_active is True


def test_company_admin_cannot_deactivate_another_company_admin(client, app):
    import re

    register(client, "buyer", "admin-access-owner@company.test", "PT Admin Access")
    invitation_links = []
    for email in ("first-admin@company.test", "second-admin@company.test"):
        response = client.post("/company/team/invite", data={
            "email": email, "company_role": "admin",
        }, follow_redirects=True)
        match = re.search(
            r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
            response.get_data(as_text=True),
        )
        assert match
        invitation_links.append(match.group(1))

    for email, token in zip(("first-admin@company.test", "second-admin@company.test"), invitation_links):
        member_client = app.test_client()
        member_client.post(f"/company/invitation/{token}", data={
            "password": "member-admin-password-long",
        })

    with app.app_context():
        second_admin_id = User.query.filter_by(email="second-admin@company.test").one().id

    first_admin_client = app.test_client()
    first_admin_client.post("/login", data={
        "email": "first-admin@company.test",
        "password": "member-admin-password-long",
    })
    assert first_admin_client.post(
        f"/company/team/member/{second_admin_id}/status",
        data={"action": "deactivate"},
    ).status_code == 403


def test_company_member_access_migration_is_idempotent_after_metadata_baseline(app):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0012_company_member_access.py"
    )
    spec = importlib.util.spec_from_file_location(
        "alathub_migration_0012_company_member_access", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with app.app_context():
        with db.engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            assert "company_member_active" in {
                item["name"] for item in sa.inspect(connection).get_columns("user")
            }
            user_table = db.engine.dialect.identifier_preparer.quote("user")
            connection.exec_driver_sql(
                f"ALTER TABLE {user_table} DROP COLUMN company_member_active"
            )
            migration.upgrade()
            migration.upgrade()
            columns = {item["name"] for item in sa.inspect(connection).get_columns("user")}
            assert "company_member_active" in columns

def test_order_workspace_and_actions_are_isolated_from_unrelated_buyer(client, app, monkeypatch):
    register(client, "buyer", "scope-buyer@company.test", "PT Scope Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="scope-buyer@company.test").one()
        supplier_company = Company(name="PT Scope Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier = User(email="scope-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        outsider_company = Company(name="PT Scope Outsider", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        outsider = User(email="scope-outsider@company.test", role="buyer",
            company=outsider_company)
        outsider.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Scope test rental",
            category="Excavator", description="Unit untuk proyek", quantity=1, unit="unit",
            province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, supplier, outsider_company, outsider, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1500000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7),
            warranty_terms="Garansi 30 hari")
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status="in_progress")
        db.session.add(order)
        db.session.flush()
        delivery = OrderDelivery(order_id=order.id, carrier="Armada internal",
            tracking_reference="SJ-SCOPE-01", status="delivered",
            created_by_user_id=supplier.id)
        document = OrderDocument(order_id=order.id, uploaded_by_user_id=supplier.id,
            uploaded_by_company_id=supplier_company.id, original_name="bukti.pdf",
            storage_name="scope-private-document.pdf", document_type="Bukti transfer",
            size_bytes=128)
        db.session.add_all([delivery, document])
        db.session.commit()
        order_id, delivery_id, document_id = order.id, delivery.id, document.id

    outsider_client = app.test_client()
    login = outsider_client.post("/login", data={
        "email": "scope-outsider@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302

    assert outsider_client.get(f"/orders/{order_id}").status_code == 404
    assert outsider_client.get(f"/orders/{order_id}/invoice").status_code == 404
    assert outsider_client.get(
        f"/orders/{order_id}/documents/{document_id}"
    ).status_code == 404
    assert outsider_client.get(f"/orders/{order_id}/deliveries").status_code == 404
    assert outsider_client.get(f"/orders/{order_id}/warranty").status_code == 404
    assert outsider_client.get(f"/orders/{order_id}/dispute").status_code == 404
    assert outsider_client.post(f"/orders/{order_id}/messages", data={
        "body": "Pesan tidak berhak",
    }).status_code == 404
    assert outsider_client.post(f"/orders/{order_id}/updates", data={
        "milestone": "received", "description": "Tidak berhak",
    }).status_code == 404
    assert outsider_client.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Tidak berhak",
    }).status_code == 404
    assert outsider_client.post(f"/orders/{order_id}/documents", data={
        "document_type": "Dokumen", "document": (BytesIO(b""), ""),
    }, content_type="multipart/form-data").status_code == 404
    assert outsider_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Tidak berhak"},
    ).status_code == 404
    assert outsider_client.post(f"/orders/{order_id}/dispute", data={
        "category": "other", "description": "Tidak berhak",
    }).status_code == 404

def test_bulk_mark_notifications_read_only_updates_current_user(client, app):
    register(client, "buyer", "bulk-read-owner@company.test", "PT Bulk Read Owner")
    register(client, "buyer", "bulk-read-other@company.test", "PT Bulk Read Other")
    with app.app_context():
        owner = User.query.filter_by(email="bulk-read-owner@company.test").one()
        other = User.query.filter_by(email="bulk-read-other@company.test").one()
        own_ids = []
        for title in ("Pemberitahuan 1", "Pemberitahuan 2"):
            item = Notification(recipient_user_id=owner.id, title=title,
                body="Notifikasi privat", target_url="/dashboard", is_read=False)
            db.session.add(item)
            db.session.flush()
            own_ids.append(item.id)
        other_item = Notification(recipient_user_id=other.id, title="Milik akun lain",
            body="Tetap belum dibaca", target_url="/dashboard", is_read=False)
        db.session.add(other_item)
        db.session.commit()
        other_id = other_item.id

    client.post("/login", data={
        "email": "bulk-read-owner@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.post("/notifications/read-all")
    assert response.status_code == 302
    with app.app_context():
        assert Notification.query.filter(
            Notification.id.in_(own_ids), Notification.is_read.is_(True)
        ).count() == 2
        assert db.session.get(Notification, other_id).is_read is False


def test_production_app_config_enables_secure_session_cookie_by_default():
    production_app = create_app({
        "TESTING": True,
        "FLASK_ENV": "production",
        "SECRET_KEY": "test-production-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    assert production_app.config["SESSION_COOKIE_SECURE"] is True

    explicitly_overridden_app = create_app({
        "TESTING": True,
        "FLASK_ENV": "production",
        "SECRET_KEY": "test-production-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "SESSION_COOKIE_SECURE": False,
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    assert explicitly_overridden_app.config["SESSION_COOKIE_SECURE"] is False


def test_user_cannot_read_another_users_notification(client, app):
    register(client, "buyer", "notification-owner@company.test", "PT Notification Owner")
    register(client, "buyer", "notification-outsider@company.test", "PT Notification Outsider")
    with app.app_context():
        owner = User.query.filter_by(email="notification-owner@company.test").one()
        outsider = User.query.filter_by(email="notification-outsider@company.test").one()
        item = Notification(
            recipient_user_id=outsider.id,
            title="Rahasia transaksi perusahaan lain",
            body="Isi notifikasi privat",
            target_url="/dashboard",
            is_read=False,
        )
        db.session.add(item)
        db.session.commit()
        item_id = item.id

    client.post("/login", data={
        "email": "notification-owner@company.test",
        "password": "correct-horse-battery-staple",
    })
    page_response = client.get("/notifications")
    assert page_response.status_code == 200
    assert b"Rahasia transaksi perusahaan lain" not in page_response.data
    assert b"Isi notifikasi privat" not in page_response.data

    denied = client.post(f"/notifications/{item_id}/read")
    assert denied.status_code == 404
    with app.app_context():
        assert db.session.get(Notification, item_id).is_read is False


def test_security_headers_are_present_on_public_responses(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert "object-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"


def test_authenticated_workspace_responses_are_not_cacheable(client):
    register(client, "buyer", "cache-protection@company.test", "PT Cache Protection")
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store, private"
    assert response.headers["Pragma"] == "no-cache"

def test_notification_page_sanitizes_legacy_persisted_target_urls(client, app):
    register(client, "buyer", "legacy-notification@company.test", "PT Legacy Notification")
    with app.app_context():
        owner = User.query.filter_by(email="legacy-notification@company.test").one()
        item = Notification(
            recipient_user_id=owner.id,
            title="Status order",
            body="Order diperbarui",
            target_url="//attacker.example/steal",
            is_read=False,
        )
        db.session.add(item)
        db.session.commit()

    client.post("/login", data={
        "email": "legacy-notification@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.get("/notifications")
    assert response.status_code == 200
    assert b'href="/dashboard"' in response.data
    assert b'attacker.example' not in response.data



def test_admin_dispute_resolution_updates_state_and_audit_trail(client, app):
    register(client, "buyer", "dispute-resolution-buyer@company.test", "PT Dispute Resolution Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="dispute-resolution-buyer@company.test").one()
        supplier = Company(name="PT Dispute Resolution Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ dispute resolution",
            category="Excavator", description="Dispute resolution fixture", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        dispute = Dispute(order_id=order.id, opened_by_user_id=buyer.id,
            category="delivery", description="Pengiriman belum lengkap", status="open")
        db.session.add(dispute)
        db.session.commit()
        order_id, dispute_id = order.id, dispute.id

    # A buyer participant must not be able to impersonate the platform dispute reviewer.
    forbidden = client.post(f"/admin/dispute/{dispute_id}/resolve", data={
        "status": "resolved", "resolution_note": "Unauthorized decision attempt",
    })
    assert forbidden.status_code == 403

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long",
    })
    oversized_resolution = admin_client.post(f"/admin/dispute/{dispute_id}/resolve", data={
        "status": "resolved", "resolution_note": "x" * 5001,
    })
    assert oversized_resolution.status_code == 400
    with app.app_context():
        assert db.session.get(Dispute, dispute_id).status == "open"

    invalid_category = client.post(f"/orders/{order_id}/dispute", data={
        "category": "unsupported-category", "description": "Kategori tidak diizinkan",
    })
    assert invalid_category.status_code == 200
    with app.app_context():
        assert Dispute.query.filter_by(order_id=order_id).count() == 1

    response = admin_client.post(f"/admin/dispute/{dispute_id}/resolve", data={
        "status": "resolved", "resolution_note": "Penyelesaian disepakati dan diverifikasi admin",
    })
    assert response.status_code == 302

    # A resolved dispute is terminal: repeated or stale admin submissions conflict.
    repeated = admin_client.post(f"/admin/dispute/{dispute_id}/resolve", data={
        "status": "rejected", "resolution_note": "Stale conflicting decision",
    })
    assert repeated.status_code == 409

    with app.app_context():
        dispute = db.session.get(Dispute, dispute_id)
        assert dispute.status == "resolved"
        assert dispute.resolved_by_user_id is not None
        assert dispute.resolved_at is not None
        assert AuditLog.query.filter_by(
            event="DISPUTE_STATUS_CHANGED", object_type="dispute", object_id=dispute_id
        ).count() == 1


def test_supplier_finance_staff_and_buyer_procurement_permissions_are_enforced(client, app):
    # Prepare verified buyer/supplier companies and internal members with
    # different company roles. The server must enforce roles, not just hide UI.
    register(client, "supplier", "supplier-owner-roles@company.test", "PT Supplier Roles")
    with app.app_context():
        supplier_owner = User.query.filter_by(email="supplier-owner-roles@company.test").one()
        supplier_owner.company.verification_status = "verified"
        supplier_company_id = supplier_owner.company_id
        supplier_members = []
        for role in ("finance", "staff", "procurement"):
            member = User(
                company_id=supplier_company_id,
                email=f"supplier-{role}-roles@company.test",
                role="supplier",
                company_role=role,
            )
            member.set_password("role-test-password-long")
            supplier_members.append(member)
        db.session.add_all(supplier_members)
        db.session.commit()

    for role in ("finance", "staff"):
        client.post("/logout")
        login = client.post("/login", data={
            "email": f"supplier-{role}-roles@company.test",
            "password": "role-test-password-long",
        })
        assert login.status_code == 302
        assert client.get("/supplier/listing/new").status_code == 403
        assert client.get("/supplier/service-areas").status_code == 403
        if role == "finance":
            assert client.get("/supplier/rentals/calendar").status_code == 403

    client.post("/logout")
    login = client.post("/login", data={
        "email": "supplier-procurement-roles@company.test",
        "password": "role-test-password-long",
    })
    assert login.status_code == 302
    assert client.get("/supplier/listing/new").status_code == 200
    assert client.get("/supplier/service-areas").status_code == 200
    assert client.get("/supplier/rentals/calendar").status_code == 200

    client.post("/logout")
    register(client, "buyer", "buyer-owner-roles@company.test", "PT Buyer Roles")
    with app.app_context():
        buyer_owner = User.query.filter_by(email="buyer-owner-roles@company.test").one()
        buyer_owner.company.verification_status = "verified"
        buyer_company_id = buyer_owner.company_id
        finance = User(
            company_id=buyer_company_id,
            email="buyer-finance-roles@company.test",
            role="buyer",
            company_role="finance",
        )
        finance.set_password("role-test-password-long")
        procurement = User(
            company_id=buyer_company_id,
            email="buyer-procurement-roles@company.test",
            role="buyer",
            company_role="procurement",
        )
        procurement.set_password("role-test-password-long")
        db.session.add_all([finance, procurement])
        db.session.commit()

    client.post("/logout")
    login = client.post("/login", data={
        "email": "buyer-finance-roles@company.test",
        "password": "role-test-password-long",
    })
    assert login.status_code == 302
    assert client.get("/buyer/rfq/new").status_code == 403

    client.post("/logout")
    login = client.post("/login", data={
        "email": "buyer-procurement-roles@company.test",
        "password": "role-test-password-long",
    })
    assert login.status_code == 302
    assert client.get("/buyer/rfq/new").status_code == 200


def test_suspended_supplier_cannot_create_or_resubmit_listing(client, app):
    register(client, "supplier", "suspended-listing-write@company.test", "PT Suspended Listing")
    with app.app_context():
        supplier = User.query.filter_by(email="suspended-listing-write@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(
            company_id=supplier.company_id,
            listing_type="rental",
            title="Paused Excavator",
            category="Excavator",
            description="Listing yang sedang dijeda.",
            province="Kalimantan Timur",
            city="Balikpapan",
            status="paused",
        )
        db.session.add(listing)
        db.session.commit()
        company_id, listing_id = supplier.company_id, listing.id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert admin_client.post(
        f"/admin/company/{company_id}/suspend",
        data={"reason": "Pemeriksaan kepatuhan"},
    ).status_code == 302
    # Keep the member account active in this isolated test so the request
    # reaches the company-compliance guard (normal suspension also disables
    # member accounts and would redirect to login before route execution).
    with app.app_context():
        supplier = User.query.filter_by(email="suspended-listing-write@company.test").one()
        supplier.is_active = True
        db.session.commit()

    # Re-authenticate after the company-level suspension revoked old sessions.
    client.post("/logout")
    client.post("/login", data={
        "email": "suspended-listing-write@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert client.post(f"/supplier/listing/{listing_id}/status", data={
        "action": "resubmit",
    }).status_code == 403
    assert client.post("/supplier/listing/new", data={
        "title": "New excavator",
        "listing_type": "rental",
        "category": "Excavator",
        "description": "Rental unit untuk proyek.",
        "price_amount": "1000000",
        "price_unit": "per hari",
        "stock_qty": "1",
    }).status_code in (403, 409)

    with app.app_context():
        assert db.session.get(Listing, listing_id).status == "paused"
        assert Listing.query.filter_by(title="New excavator").count() == 0



def test_local_private_storage_uses_restrictive_posix_permissions(tmp_path):
    import os
    import stat
    from services.private_storage import save_private_file

    if os.name != "posix":
        pytest.skip("POSIX permission bits are not portable to this platform")

    directory = tmp_path / "private"
    directory.mkdir(mode=0o777)
    os.chmod(directory, 0o777)
    config = {"PRIVATE_UPLOAD_DIR": str(directory)}
    storage_name = "c" * 48 + ".pdf"

    save_private_file(storage_name, b"%PDF-1.7 private evidence", config)

    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert stat.S_IMODE((directory / storage_name).stat().st_mode) == 0o600


def test_private_storage_round_trip_and_delete(tmp_path):
    from services.private_storage import delete_private_file, read_private_file, save_private_file

    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    storage_name = "a" * 48 + ".pdf"
    payload = b"%PDF-1.7 private evidence"

    save_private_file(storage_name, payload, config)
    assert read_private_file(storage_name, config) == payload

    delete_private_file(storage_name, config)
    assert not (tmp_path / "private" / storage_name).exists()
    with pytest.raises(FileNotFoundError):
        read_private_file(storage_name, config)
    delete_private_file(storage_name, config)


@pytest.mark.parametrize("storage_name", [
    "../outside.pdf",
    "/absolute.pdf",
    "not-a-random-object-name.pdf",
    "a" * 48 + ".html",
    "a" * 48 + ".pdf/../../outside",
])
def test_private_storage_rejects_untrusted_object_names(tmp_path, storage_name):
    from services.private_storage import delete_private_file, read_private_file, save_private_file

    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    with pytest.raises(ValueError):
        save_private_file(storage_name, b"payload", config)
    with pytest.raises(ValueError):
        read_private_file(storage_name, config)
    with pytest.raises(ValueError):
        delete_private_file(storage_name, config)


def test_private_storage_rejects_partial_s3_credentials(tmp_path):
    from services.private_storage import save_private_file

    config = {
        "PRIVATE_UPLOAD_DIR": str(tmp_path / "private"),
        "OBJECT_STORAGE_BUCKET": "alathub-private",
        "OBJECT_STORAGE_ACCESS_KEY": "access-key",
    }
    storage_name = "b" * 48 + ".png"
    with pytest.raises(RuntimeError, match="Konfigurasi object storage tidak lengkap"):
        save_private_file(storage_name, b"payload", config)
    assert not (tmp_path / "private").exists()


@pytest.mark.parametrize(("response", "exception"), [
    (b"stream: OK\0", None),
    (b"stream: Eicar-Test-Signature FOUND\0", ValueError),
    (b"stream: ERROR\0", RuntimeError),
    (b"stream: OK", RuntimeError),  # missing NUL terminator must fail closed
])
def test_clamav_instream_response_is_interpreted_fail_closed(monkeypatch, response, exception):
    import io
    from services import malware_scan

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def settimeout(self, timeout):
            assert timeout == 2

        def sendall(self, payload):
            assert isinstance(payload, bytes)

        def makefile(self, mode):
            assert mode == "rb"
            return io.BytesIO(response)

    monkeypatch.setattr(malware_scan.socket, "create_connection",
        lambda address, timeout: FakeConnection())
    config = {"CLAMAV_HOST": "clamav", "CLAMAV_PORT": 3310, "CLAMAV_TIMEOUT": 2}

    if exception is None:
        assert malware_scan.scan_upload(b"safe upload", config) is None
    else:
        with pytest.raises(exception):
            malware_scan.scan_upload(b"test upload", config)


def test_clamav_connection_failure_rejects_upload(monkeypatch):
    from services import malware_scan

    def unavailable(*args, **kwargs):
        raise OSError("scanner offline")

    monkeypatch.setattr(malware_scan.socket, "create_connection", unavailable)
    with pytest.raises(RuntimeError, match="unggahan ditolak"):
        malware_scan.scan_upload(b"upload", {
            "CLAMAV_HOST": "clamav", "CLAMAV_PORT": 3310, "CLAMAV_TIMEOUT": 2,
        })


def test_clamav_is_mandatory_only_in_production():
    from services.malware_scan import scan_upload

    assert scan_upload(b"development upload", {"FLASK_ENV": "development"}) is None
    with pytest.raises(RuntimeError, match="ClamAV wajib"):
        scan_upload(b"production upload", {"FLASK_ENV": "production"})


def test_clamav_instream_wire_protocol_uses_length_prefixed_chunks(monkeypatch):
    import io
    import struct
    from services import malware_scan

    class FakeConnection:
        def __init__(self):
            self.sent = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def settimeout(self, timeout):
            assert timeout == 2

        def sendall(self, payload):
            self.sent.append(payload)

        def makefile(self, mode):
            assert mode == "rb"
            return io.BytesIO(b"stream: OK\0")

    connection = FakeConnection()
    monkeypatch.setattr(malware_scan.socket, "create_connection",
        lambda address, timeout: connection)
    content = b"x" * (64 * 1024 + 17)

    assert malware_scan.scan_upload(content, {
        "CLAMAV_HOST": "clamav", "CLAMAV_PORT": 3310, "CLAMAV_TIMEOUT": 2,
    }) is None

    assert connection.sent[0] == b"zINSTREAM\0"
    assert connection.sent[1] == struct.pack("!I", 64 * 1024) + content[:64 * 1024]
    assert connection.sent[2] == struct.pack("!I", 17) + content[64 * 1024:]
    assert connection.sent[3] == struct.pack("!I", 0)


def test_company_invitation_uses_configured_mail_delivery(client, app, monkeypatch):
    import re
    import app as app_module

    sent = []
    def fake_send(recipient, invitation_url, company_name, company_role):
        sent.append((recipient, invitation_url, company_name, company_role))
        return True

    monkeypatch.setattr(app_module, "send_company_invitation_email", fake_send)
    register(client, "buyer", "smtp-owner@company.test", "PT SMTP Owner")
    response = client.post("/company/team/invite", data={
        "email": "smtp-member@company.test", "company_role": "finance",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert "berhasil dikirim ke email" in response.get_data(as_text=True)
    assert len(sent) == 1
    assert sent[0][0] == "smtp-member@company.test"
    assert sent[0][1].startswith("http://localhost/company/invitation/")
    assert sent[0][2] == "PT SMTP Owner"
    assert sent[0][3] == "finance"
    with app.app_context():
        invitation = CompanyInvitation.query.filter_by(email="smtp-member@company.test").one()
        assert invitation.status == "pending"


def test_company_invitation_uses_canonical_public_origin_not_request_host(
    client, app, monkeypatch
):
    import app as app_module

    sent = []
    def fake_send(recipient, invitation_url, company_name, company_role):
        sent.append(invitation_url)
        return True

    monkeypatch.setattr(app_module, "send_company_invitation_email", fake_send)
    app.config["PUBLIC_BASE_URL"] = "https://market.alathub.id"
    register(client, "buyer", "canonical-host-owner@company.test", "PT Canonical Host")
    client.post("/logout")
    client.post("/login", data={"email": "canonical-host-owner@company.test", "password": "correct-horse-battery-staple"}, headers={"Host": "attacker.example"})
    response = client.post(
        "/company/team/invite",
        data={"email": "canonical-host-member@company.test", "company_role": "staff"},
        headers={"Host": "attacker.example"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert len(sent) == 1
    assert sent[0].startswith("https://market.alathub.id/company/invitation/")
    assert "attacker.example" not in sent[0]


def test_company_invitation_mail_failure_keeps_manual_link_and_hides_error(
    client, app, monkeypatch
):
    import re
    import app as app_module

    def broken_send(*args, **kwargs):
        raise app_module.MailDeliveryError("SMTP password and server detail must stay private")

    monkeypatch.setattr(app_module, "send_company_invitation_email", broken_send)
    register(client, "buyer", "smtp-fallback-owner@company.test", "PT SMTP Fallback")
    response = client.post("/company/team/invite", data={
        "email": "fallback-member@company.test", "company_role": "staff",
    }, follow_redirects=True)
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "bagikan tautan privat" in body
    assert "SMTP password and server detail" not in body
    match = re.search(r"http://localhost/company/invitation/([A-Za-z0-9_-]+)", body)
    assert match
    with app.app_context():
        invitation = CompanyInvitation.query.filter_by(email="fallback-member@company.test").one()
        assert invitation.status == "pending"
        assert invitation.token_hash != match.group(1)


def test_health_liveness_does_not_depend_on_database(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("private database connection detail")

    monkeypatch.setattr(app_module.db.session, "execute", unavailable)
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "service": "alathub"}


def test_health_readiness_checks_database_without_leaking_errors(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("private database connection detail")

    monkeypatch.setattr(app_module.db.session, "execute", unavailable)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.get_json() == {
        "status": "degraded", "service": "alathub", "database": "unavailable"
    }
    assert b"private database connection detail" not in response.data


def test_health_readiness_returns_ready_when_database_is_available(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok", "service": "alathub", "database": "ready"
    }


def test_rental_booking_request_confirmation_and_capacity_conflict(client, app):
    register(client, "buyer", "rental-buyer1@company.test", "PT Rental Buyer One")
    register(client, "buyer", "rental-buyer2@company.test", "PT Rental Buyer Two")
    register(client, "supplier", "rental-supplier@company.test", "PT Rental Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-supplier@company.test").one()
        buyer1 = User.query.filter_by(email="rental-buyer1@company.test").one()
        buyer2 = User.query.filter_by(email="rental-buyer2@company.test").one()
        supplier.company.verification_status = "verified"
        buyer1.company.verification_status = "verified"
        buyer2.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Excavator Rental 20T", category="Excavator", description="Unit rental",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    client.post("/logout")
    client.post("/login", data={"email":"rental-buyer1@company.test","password":"correct-horse-battery-staple"})
    first = client.post(f"/marketplace/listing/{listing_id}/rental-request", data={
        "start_date":"2027-01-10","end_date":"2027-01-15","quantity":"2","buyer_note":"Lokasi proyek A"})
    assert first.status_code == 302
    with app.app_context():
        booking = RentalBooking.query.one()
        assert booking.status == "requested"
        booking_id = booking.id

    client.post("/logout")
    client.post("/login", data={"email":"rental-supplier@company.test","password":"correct-horse-battery-staple"})
    with app.app_context():
        supplier = User.query.filter_by(email="rental-supplier@company.test").one()
        db.session.get(Company, supplier.company_id).verification_status = "pending"
        db.session.commit()
    blocked_confirmation = client.post(f"/supplier/rentals/{booking_id}/decision", data={
        "decision":"confirm", "daily_rate":"2500000", "pricing_period":"weekly",
        "mobilization_fee":"1500000", "demobilization_fee":"1000000",
        "overtime_hourly_rate":"150000", "operator_included":"yes", "fuel_included":"yes",
        "contract_terms":"10 jam kerja per hari; solar termasuk; mobilisasi sesuai lokasi proyek.",
    })
    assert blocked_confirmation.status_code == 409
    with app.app_context():
        supplier = User.query.filter_by(email="rental-supplier@company.test").one()
        db.session.get(Company, supplier.company_id).verification_status = "verified"
        db.session.commit()
    accepted = client.post(f"/supplier/rentals/{booking_id}/decision", data={"decision":"confirm", "daily_rate":"2500000", "pricing_period":"weekly", "mobilization_fee":"1500000", "demobilization_fee":"1000000", "overtime_hourly_rate":"150000", "operator_included":"yes", "fuel_included":"yes", "contract_terms":"10 jam kerja per hari; solar termasuk; mobilisasi sesuai lokasi proyek."})
    assert accepted.status_code == 302
    buyer_client = app.test_client()
    buyer_login = buyer_client.post("/login", data={
        "email": "rental-buyer1@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert buyer_login.status_code == 302
    buyer_summary = buyer_client.get("/rental-bookings")
    assert buyer_summary.status_code == 200
    assert b"Ditagihkan 1 periode" in buyer_summary.data
    assert b"5000000" in buyer_summary.data
    calendar = client.get("/supplier/rentals/calendar?month=2027-01")
    assert calendar.status_code == 200
    assert b"2 terpesan" in calendar.data
    with app.app_context():
        confirmed = db.session.get(RentalBooking, booking_id)
        assert confirmed.status == "confirmed"
        assert confirmed.daily_rate == Decimal("2500000")
        assert confirmed.pricing_period == "weekly"
        assert confirmed.mobilization_fee == Decimal("1500000")
        assert confirmed.demobilization_fee == Decimal("1000000")
        assert confirmed.overtime_hourly_rate == Decimal("150000")
        assert confirmed.operator_included is True and confirmed.fuel_included is True
        assert "10 jam kerja" in confirmed.contract_terms

    client.post("/logout")
    client.post("/login", data={"email":"rental-buyer2@company.test","password":"correct-horse-battery-staple"})
    second = client.post(f"/marketplace/listing/{listing_id}/rental-request", data={
        "start_date":"2027-01-12","end_date":"2027-01-14","quantity":"1","buyer_note":"Proyek B"})
    assert second.status_code == 302
    with app.app_context():
        second_booking = RentalBooking.query.filter_by(buyer_company_id=User.query.filter_by(
            email="rental-buyer2@company.test").one().company_id).one()
        second_id = second_booking.id

    client.post("/logout")
    client.post("/login", data={"email":"rental-supplier@company.test","password":"correct-horse-battery-staple"})
    # Provide valid commercial terms so this assertion isolates overlapping capacity.
    conflict = client.post(f"/supplier/rentals/{second_id}/decision", data={
        "decision":"confirm", "daily_rate":"2500000", "pricing_period":"weekly",
        "mobilization_fee":"1500000", "demobilization_fee":"1000000",
        "overtime_hourly_rate":"150000", "operator_included":"yes",
        "fuel_included":"yes",
        "contract_terms":"10 jam kerja per hari; solar termasuk; mobilisasi sesuai lokasi proyek.",
    })
    assert conflict.status_code == 409
    with app.app_context():
        assert db.session.get(RentalBooking, second_id).status == "requested"
        confirmed = db.session.get(RentalBooking, booking_id)
        confirmed.start_date = date.today()
        confirmed.end_date = date.today()
        db.session.commit()

    handover = client.post(f"/supplier/rentals/{booking_id}/decision", data={
        "decision":"handover", "handover_notes":"Unit 20T, hour meter 4.210, kondisi siap operasi."})
    assert handover.status_code == 302
    with app.app_context():
        handed = db.session.get(RentalBooking, booking_id)
        assert handed.handover_at is not None
        assert "hour meter" in handed.handover_notes
        # A direct ORM write must not mark a rental complete without the
        # recorded return timestamp and non-empty return notes.
        handed.status = "completed"
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        handed = db.session.get(RentalBooking, booking_id)
        assert handed.status == "confirmed"
        assert handed.returned_at is None

    returned = client.post(f"/supplier/rentals/{booking_id}/decision", data={
        "decision":"complete", "return_notes":"Unit kembali, kondisi normal, hour meter 4.235."})
    assert returned.status_code == 302
    with app.app_context():
        completed = db.session.get(RentalBooking, booking_id)
        assert completed.status == "completed"
        assert completed.returned_at is not None
        assert "kondisi normal" in completed.return_notes


def test_suspended_company_member_cannot_read_order_or_private_delivery_evidence(client, app):
    register(client, "buyer", "membership-active-buyer@company.test", "PT Membership Buyer")
    register(client, "supplier", "membership-active-supplier@company.test", "PT Membership Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="membership-active-buyer@company.test").one()
        supplier = User.query.filter_by(email="membership-active-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        suspended = User(
            email="membership-suspended-buyer@company.test",
            role="buyer",
            company=buyer.company,
            company_role="staff",
            company_member_active=True,
        )
        suspended.set_password("correct-horse-battery-staple")
        finance_member = User(
            email="membership-finance-buyer@company.test",
            role="buyer",
            company=buyer.company,
            company_role="finance",
            company_member_active=True,
        )
        finance_member.set_password("correct-horse-battery-staple")
        rfq = RFQ(
            buyer_company_id=buyer.company_id,
            title="Suspended member order",
            category="Excavator",
            description="Membership access regression",
            quantity=1,
            unit="unit",
            province="DKI Jakarta",
            city="Jakarta",
        )
        db.session.add_all([suspended, finance_member, rfq])
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id,
            supplier_company_id=supplier.company_id,
            unit_price=1000000,
            lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id,
            quote_id=quote.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.company_id,
            status="in_progress",
        )
        db.session.add(order)
        db.session.flush()
        delivery = OrderDelivery(
            order_id=order.id,
            carrier="Armada uji",
            tracking_reference="TEST-DELIVERY-001",
            status="in_transit",
            created_by_user_id=supplier.id,
        )
        db.session.add(delivery)
        db.session.flush()
        evidence = DeliveryEvidence(
            delivery_id=delivery.id,
            order_id=order.id,
            uploaded_by_user_id=supplier.id,
            evidence_type="dispatch",
            storage_name="private-test-evidence.pdf",
            original_name="surat-jalan.pdf",
            content_type="application/pdf",
            size_bytes=12,
        )
        document = OrderDocument(
            order_id=order.id,
            uploaded_by_user_id=supplier.id,
            uploaded_by_company_id=supplier.company_id,
            original_name="kontrak-uji.pdf",
            storage_name="private-order-document.pdf",
            document_type="Kontrak",
            size_bytes=12,
        )
        db.session.add_all([evidence, document])
        db.session.commit()
        order_id, delivery_id, evidence_id, document_id = order.id, delivery.id, evidence.id, document.id

    client.post("/logout")
    login = client.post("/login", data={
        "email": "membership-suspended-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    # Revoke membership after authentication to exercise an already-issued
    # session, not the login form's separate inactive-member rejection.
    with app.app_context():
        member = User.query.filter_by(email="membership-suspended-buyer@company.test").one()
        member.company_member_active = False
        db.session.commit()
    upload_response = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/evidence",
        data={"evidence_type": "receipt"},
        content_type="multipart/form-data",
    )
    assert upload_response.status_code == 403

    for path in (
        f"/orders/{order_id}",
        f"/orders/{order_id}/invoice",
        f"/orders/{order_id}/deliveries",
        f"/orders/{order_id}/dispute",
        f"/orders/{order_id}/warranty",
        f"/orders/{order_id}/documents/{document_id}",
        f"/delivery-evidence/{evidence_id}",
    ):
        response = client.get(path)
        assert response.status_code == 403, (path, response.status_code)

    # Finance can access financial order records, but not operational
    # delivery evidence; the download route must match its upload allowlist.
    client.post("/logout")
    finance_login = client.post("/login", data={
        "email": "membership-finance-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert finance_login.status_code == 302
    assert client.get(f"/delivery-evidence/{evidence_id}").status_code == 403
    # Finance receives a redacted read-only progress view, not the private
    # evidence metadata, receipt notes, or operational event notes.
    finance_delivery_view = client.get(f"/orders/{order_id}/deliveries")
    assert finance_delivery_view.status_code == 200
    assert b"surat-jalan.pdf" not in finance_delivery_view.data
    assert b"private-test-evidence.pdf" not in finance_delivery_view.data


def test_rental_booking_rejects_invalid_dates_and_cross_tenant_access(client, app):
    register(client, "buyer", "rental-invalid-buyer@company.test", "PT Rental Invalid Buyer")
    register(client, "supplier", "rental-invalid-supplier@company.test", "PT Rental Invalid Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="rental-invalid-buyer@company.test").one()
        supplier = User.query.filter_by(email="rental-invalid-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental", title="Truck rental",
            category="Dump Truck", description="Rental truck", province="Kalimantan Timur",
            city="Balikpapan", stock_qty=1, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    client.post("/logout")
    client.post("/login", data={"email":"rental-invalid-buyer@company.test","password":"correct-horse-battery-staple"})
    invalid = client.post(f"/marketplace/listing/{listing_id}/rental-request", data={
        "start_date":"2027-02-10","end_date":"2027-02-01","quantity":"1"})
    assert invalid.status_code == 400
    assert client.get("/supplier/rentals").status_code == 403
    assert client.get("/rental-bookings").status_code == 200
    with app.app_context():
        assert RentalBooking.query.count() == 0



def test_midtrans_webhook_reconciles_settlement_and_is_idempotent(client, app, monkeypatch):
    register(client, "buyer", "midtrans-webhook@company.test", "PT Midtrans Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-webhook@company.test").one()
        supplier = Company(name="PT Midtrans Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Midtrans test order",
            category="Spare Part", description="Webhook settlement test", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="created")
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-WEBHOOK-TEST",
            status="submitted", provider_order_id=f"AH-{order.id}-P1", provider_mode="sandbox")
        db.session.add(payment)
        db.session.commit()
        payment_id, order_id = payment.id, order.id
        provider_order_id = payment.provider_order_id

    app.config["MIDTRANS_SERVER_KEY"] = "webhook-test-secret"
    app.config["MIDTRANS_MODE"] = "sandbox"
    canonical = {"order_id": provider_order_id, "gross_amount": "1000000.00",
        "currency": "IDR", "status_code": "200", "transaction_status": "expire"}
    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status", lambda *a, **k: canonical)

    def signed_notification(status_code, transaction_status):
        payload = {"order_id": provider_order_id, "status_code": status_code,
            "gross_amount": "1000000.00", "transaction_status": transaction_status}
        payload["signature_key"] = app_module.hashlib.sha512(
            (provider_order_id + status_code + "1000000.00" + "webhook-test-secret").encode()
        ).hexdigest()
        return payload

    expired_notification = signed_notification("202", "expire")
    first = client.post("/payments/midtrans/notification", json=expired_notification)
    assert first.status_code == 200
    assert first.json["paid"] is False
    with app.app_context():
        expired = db.session.get(PaymentRecord, payment_id)
        assert expired.status == "rejected"
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 1

    # The order may be cancelled after an expiry notification but before a
    # delayed settlement arrives. Real funds must be recorded without reopening
    # the cancelled order or telling either counterparty that fulfilment can start.
    with app.app_context():
        cancelled_order = db.session.get(Order, order_id)
        cancelled_order.status = "cancelled"
        db.session.commit()

    # Provider's canonical status can later reconcile to settlement. A prior
    # terminal notification must not permanently block confirmed funds.
    canonical.update({"status_code": "200", "transaction_status": "settlement"})
    settled_notification = signed_notification("200", "settlement")
    settled = client.post("/payments/midtrans/notification", json=settled_notification)
    assert settled.status_code == 200
    assert settled.json["paid"] is True
    with app.app_context():
        paid = db.session.get(PaymentRecord, payment_id)
        assert paid.status == "verified"
        assert paid.paid_at is not None
        assert db.session.get(Order, order_id).status == "cancelled"
        late_event = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, processing_result="paid_after_cancelled_order"
        ).one()
        assert late_event.provider_status == "settlement"
        admin_notice = Notification.query.filter_by(
            title="Dana diterima setelah order dibatalkan"
        ).one()
        assert admin_notice.recipient_user_id == User.query.filter_by(role="admin").one().id
        admin_email = EmailOutbox.query.filter(
            EmailOutbox.subject.like("%rekonsiliasi pembayaran%")
        ).one()
        assert "Order tetap dibatalkan" in admin_email.body
        assert Notification.query.filter(
            Notification.title.in_(("Pembayaran berhasil", "Pembayaran order terkonfirmasi"))
        ).count() == 0
        assert EmailOutbox.query.filter(
            EmailOutbox.subject.in_([
                f"Pembayaran berhasil · AlatHub #{order_id}",
                f"Pembayaran diterima · AlatHub #{order_id}",
            ])
        ).count() == 0
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 2

    # Admin can reconcile the late settlement through the existing audited
    # refund workflow without reopening the cancelled order.
    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    # Exercise the duplicate-paid alert variant for a late settlement. The
    # note uses sentence case ("Dana ..."), while legacy queue logic compared
    # only an all-uppercase prefix and silently omitted the cancelled-order
    # warning on this branch.
    with app.app_context():
        late_payment = db.session.get(PaymentRecord, payment_id)
        late_payment.admin_note = (
            "Dana Midtrans terkonfirmasi sebagai penerimaan kedua setelah order dibatalkan. "
            "Order tetap dibatalkan; admin wajib meninjau kedua penerimaan dan memproses rekonsiliasi/refund."
        )
        db.session.add(PaymentGatewayEvent(
            event_key="test-duplicate-late-cancelled-receipt",
            payment_id=payment_id,
            provider_order_id=provider_order_id,
            provider_status="settlement",
            processing_result="duplicate_paid_receipt",
        ))
        db.session.commit()

    reconciliation = admin.get("/admin/payments?status=verified")
    assert reconciliation.status_code == 200
    assert b"PERLU TINDAK LANJ" in reconciliation.data
    assert b"Order juga sudah dibatalkan; jangan aktifkan kembali pemenuhan order." in reconciliation.data
    assert b"Metode: midtrans_snap" in reconciliation.data
    assert f"Midtrans: mode sandbox".encode() in reconciliation.data
    assert b"Bukti transfer manual tidak berlaku untuk Midtrans" in reconciliation.data
    assert b"Bukti transfer tidak ditemukan; jangan verifikasi." not in reconciliation.data
    assert provider_order_id.encode() in reconciliation.data
    assert b'name="amount" type="number" min="1"' in reconciliation.data
    assert b'step="1"' in reconciliation.data
    fractional_refund = admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "0.50",
        "transaction_reference": "MIDTRANS-FRACTIONAL-REFUND",
        "admin_note": "Nilai pecahan IDR harus ditolak"
    })
    assert fractional_refund.status_code == 400
    with app.app_context():
        assert PaymentRefund.query.filter_by(payment_id=payment_id).count() == 0

    refund_response = admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "1000000.00",
        "transaction_reference": "MIDTRANS-LATE-SETTLEMENT-REFUND",
        "admin_note": "Dana settlement terlambat telah dikembalikan ke buyer"
    })
    assert refund_response.status_code == 302
    assert refund_response.headers["Location"].endswith("/admin/payments?status=all")
    with app.app_context():
        refund = PaymentRefund.query.filter_by(payment_id=payment_id).one()
        assert refund.amount == Decimal("1000000.00")
        assert db.session.get(Order, order_id).status == "cancelled"
        assert AuditLog.query.filter_by(event="PAYMENT_REFUND_RECORDED",
            object_type="order", object_id=order_id).count() == 1

    duplicate = client.post("/payments/midtrans/notification", json=settled_notification)
    assert duplicate.status_code == 200
    assert duplicate.json["duplicate"] is True

    # A delayed terminal failure arriving after settlement is recorded for
    # audit, but must not downgrade the local payment or misreport its state.
    canonical.update({"status_code": "200", "transaction_status": "expire"})
    stale_failure = client.post(
        "/payments/midtrans/notification",
        json=signed_notification("202", "expire"),
    )
    assert stale_failure.status_code == 200
    assert stale_failure.json["paid"] is True
    with app.app_context():
        assert db.session.get(PaymentRecord, payment_id).status == "verified"
        ignored = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, provider_status="expire",
            processing_result="ignored_terminal",
        ).one()
        assert ignored.payment_id == payment_id
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 3

    # Midtrans documents a genuine reversal transition from settlement to deny.
    # Unlike an impossible/stale expire snapshot, canonical deny after a verified
    # receipt must remove it from retained funds and trigger an urgent admin alert.
    canonical.update({"status_code": "200", "transaction_status": "deny"})
    denied_notification = signed_notification("202", "deny")
    reversed_payment = client.post("/payments/midtrans/notification", json=denied_notification)
    assert reversed_payment.status_code == 200
    assert reversed_payment.json["paid"] is False
    with app.app_context():
        reversed_row = db.session.get(PaymentRecord, payment_id)
        assert reversed_row.status == "rejected"
        assert reversed_row.paid_at is not None  # retain historical confirmation timestamp
        assert "PERINGATAN REVERSAL" in reversed_row.admin_note
        reversal_event = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, provider_status="deny"
        ).one()
        assert reversal_event.processing_result == "provider_reversal_after_paid"
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PAYMENT_REVERSED_AFTER_PAID", object_id=order_id
        ).count() == 1
        assert Notification.query.filter_by(
            title="Reversal pembayaran Midtrans setelah terkonfirmasi"
        ).count() == 1
        assert EmailOutbox.query.filter(
            EmailOutbox.subject.like("%reversal pembayaran%")
        ).count() == 1

    # Re-settlement followed by the same canonical deny must re-apply the
    # reversal even though that provider status was seen earlier (status cycles
    # can revisit a previously observed value).
    canonical.update({"status_code": "200", "transaction_status": "settlement"})
    resettled = client.post(
        "/payments/midtrans/notification",
        json=signed_notification("200", "settlement"),
    )
    assert resettled.status_code == 200
    assert resettled.json["paid"] is True
    # The webhook is only accepted when its signed transaction status matches
    # the provider's current canonical status. Re-settlement above changed the
    # canonical snapshot, so restore deny before replaying the reversal event.
    canonical.update({"status_code": "200", "transaction_status": "deny"})
    repeated_reversal = client.post(
        "/payments/midtrans/notification", json=denied_notification
    )
    assert repeated_reversal.status_code == 200
    assert repeated_reversal.json["paid"] is False
    with app.app_context():
        assert db.session.get(PaymentRecord, payment_id).status == "rejected"
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PAYMENT_REVERSED_AFTER_PAID", object_id=order_id
        ).count() == 2
        assert EmailOutbox.query.filter(EmailOutbox.subject.like("%reversal pembayaran%")).count() == 2
        reversal_event = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, processing_result="provider_reversal_after_paid"
        ).one()
        assert reversal_event.provider_status == "deny"
        # This order was cancelled before either settlement. Both genuine
        # receipts are retained for admin reconciliation, but buyer/supplier
        # fulfilment notices must remain suppressed on a cancelled order.
        # Replayed settlement snapshots must not create any such notices.
        assert EmailOutbox.query.filter(
            EmailOutbox.idempotency_key.like(f"midtrans-paid:{payment_id}:buyer:%")
        ).count() == 0
        assert EmailOutbox.query.filter(
            EmailOutbox.idempotency_key.like(f"midtrans-paid:{payment_id}:supplier:%")
        ).count() == 0
    reversal_queue = admin.get("/admin/payments?status=all")
    assert reversal_queue.status_code == 200
    assert b"REVERSAL PROVIDER MIDTRANS" in reversal_queue.data
    assert b"jangan menganggap pembayaran masih diterima" in reversal_queue.data

    # Midtrans may report a refund/partial refund or chargeback after settlement.
    # Preserve the gross verified receipt and surface a separate provider
    # adjustment; do not silently treat it as a manual bank refund.
    canonical.update({"status_code": "200", "transaction_status": "settlement"})
    restored_after_reversal = client.post(
        "/payments/midtrans/notification",
        json=signed_notification("200", "settlement"),
    )
    assert restored_after_reversal.status_code == 200
    assert restored_after_reversal.json["paid"] is True

    canonical.update({
        "status_code": "200", "transaction_status": "partial_refund",
        "refund_amount": "250000.00",
        "refunds": [{"refund_amount": "250000.00", "refund_key": "MIDTRANS-REFUND-1",
                     "bank_confirmed_at": "2026-12-15 10:00:00"}],
    })
    partial_refund = client.post(
        "/payments/midtrans/notification",
        json=signed_notification("200", "partial_refund"),
    )
    assert partial_refund.status_code == 200
    assert partial_refund.json["paid"] is True
    with app.app_context():
        row = db.session.get(PaymentRecord, payment_id)
        assert row.status == "verified"
        assert "PENYESUAIAN PROVIDER" in row.admin_note
        adjustment = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, provider_status="partial_refund",
            processing_result="provider_adjustment_after_paid",
        ).one()
        assert adjustment.event_key
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PROVIDER_ADJUSTMENT_AFTER_PAID", object_id=order_id
        ).count() == 1
        assert Notification.query.filter_by(
            title="Penyesuaian pembayaran Midtrans perlu rekonsiliasi"
        ).count() == 1

    # The same provider status with a changed cumulative refund amount is a new
    # canonical snapshot, not an idempotent duplicate of the earlier amount.
    canonical.update({
        "refund_amount": "400000.00",
        "refunds": [{"refund_amount": "400000.00", "refund_key": "MIDTRANS-REFUND-1",
                     "bank_confirmed_at": "2026-12-15 10:05:00"}],
    })
    increased_refund = client.post(
        "/payments/midtrans/notification",
        json=signed_notification("200", "partial_refund"),
    )
    assert increased_refund.status_code == 200
    with app.app_context():
        adjustments = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, provider_status="partial_refund",
            processing_result="provider_adjustment_after_paid",
        ).all()
        assert len(adjustments) == 2
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PROVIDER_ADJUSTMENT_AFTER_PAID", object_id=order_id
        ).count() == 2
        assert db.session.get(PaymentRecord, payment_id).status == "verified"

    adjustment_queue = admin.get("/admin/payments?status=all")
    assert adjustment_queue.status_code == 200
    assert b"PENYESUAIAN PROVIDER MIDTRANS" in adjustment_queue.data
    assert b"belum otomatis memasukkan penyesuaian provider" in adjustment_queue.data
    assert b"Tahan pencatatan refund manual" in adjustment_queue.data
    assert f"/admin/payments/{payment_id}/refund".encode() not in adjustment_queue.data

    # The endpoint must enforce the provider hold even when a caller bypasses
    # the hidden form in the admin page.
    blocked_manual_refund = admin.post(f"/admin/payments/{payment_id}/refund", data={
        "amount": "100000", "transaction_reference": "BANK-REFUND-TOO-EARLY",
        "admin_note": "Mencoba refund sebelum rekonsiliasi provider",
    })
    assert blocked_manual_refund.status_code == 409

    reconciled = admin.post(
        f"/admin/payments/{payment_id}/provider-adjustment/reconcile",
        data={"provider_reference": "MIDTRANS-REFUND-1",
              "admin_note": "Dicocokkan dengan detail refund pada dashboard Midtrans."},
        follow_redirects=True,
    )
    assert reconciled.status_code == 200
    with app.app_context():
        provider_adjustment = PaymentProviderAdjustment.query.filter_by(
            payment_id=payment_id
        ).one()
        assert provider_adjustment.status == "reconciled"
        assert provider_adjustment.amount == Decimal("400000.00")
        assert provider_adjustment.provider_reference == "MIDTRANS-REFUND-1"
    reconciled_queue = admin.get("/admin/payments?status=all")
    assert reconciled_queue.status_code == 200
    # The gross payment is Rp1,000,000 and a full Rp1,000,000 bank refund
    # was already recorded earlier in this test. Reconciliation must not
    # reopen a second refund or permit a duplicate refund against the same funds.
    assert f"/admin/payments/{payment_id}/refund".encode() not in reconciled_queue.data
    assert b"Seluruh nominal pembayaran sudah tercatat direfund" in reconciled_queue.data


def test_late_midtrans_settlement_after_another_verified_receipt_alerts_admin(client, app, monkeypatch):
    register(client, "buyer", "midtrans-duplicate-settlement@company.test",
        "PT Midtrans Duplicate Settlement Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-duplicate-settlement@company.test").one()
        supplier = Company(name="PT Midtrans Duplicate Settlement Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Duplicate settlement review",
            category="Spare Part", description="Late Midtrans settlement after newer receipt",
            quantity=1, unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id,
            status="cancelled")
        db.session.add(order)
        db.session.flush()
        first_paid = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-FIRST-PAID",
            status="verified", provider_order_id=f"AH-{order.id}-P1",
            provider_mode="sandbox", paid_at=datetime.now(timezone.utc))
        late_attempt = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-LATE-ATTEMPT",
            status="rejected", provider_order_id=f"AH-{order.id}-P2",
            provider_mode="sandbox")
        db.session.add_all([first_paid, late_attempt])
        db.session.commit()
        order_id, payment_id = order.id, late_attempt.id
        provider_order_id = late_attempt.provider_order_id
        first_payment_id = first_paid.id

    app.config["MIDTRANS_SERVER_KEY"] = "duplicate-settlement-test-secret"
    app.config["MIDTRANS_MODE"] = "sandbox"
    canonical = {"order_id": provider_order_id, "gross_amount": "1000000.00",
        "currency": "IDR", "status_code": "200", "transaction_status": "settlement"}
    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status",
        lambda *args, **kwargs: canonical)
    payload = {"order_id": provider_order_id, "status_code": "200",
        "gross_amount": "1000000.00", "transaction_status": "settlement"}
    payload["signature_key"] = app_module.hashlib.sha512(
        (provider_order_id + "200" + "1000000.00" +
         "duplicate-settlement-test-secret").encode()
    ).hexdigest()

    response = client.post("/payments/midtrans/notification", json=payload)
    assert response.status_code == 200
    assert response.json["paid"] is True
    with app.app_context():
        assert db.session.get(PaymentRecord, payment_id).status == "verified"
        assert db.session.get(PaymentRecord, first_payment_id).status == "verified"
        event = PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, processing_result="duplicate_paid_receipt"
        ).one()
        assert event.provider_status == "settlement"
        assert event.processing_result == "duplicate_paid_receipt"
        assert db.session.get(Order, order_id).status == "cancelled"
        assert db.session.get(PaymentRecord, payment_id).admin_note.startswith(
            "Dana Midtrans terkonfirmasi sebagai penerimaan kedua setelah order dibatalkan."
        )
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PAYMENT_RECEIVED_AFTER_ORDER_CANCELLATION",
            object_type="order", object_id=order_id,
        ).count() == 1
        assert AuditLog.query.filter_by(
            event="MIDTRANS_DUPLICATE_SETTLEMENT_REQUIRES_REFUND",
            object_type="order", object_id=order_id,
        ).count() == 1
        admin = User.query.filter_by(role="admin").one()
        notice = Notification.query.filter_by(
            recipient_user_id=admin.id,
            title="Kemungkinan pembayaran ganda Midtrans",
        ).one()
        assert f"pembayaran #{first_payment_id}" in notice.body
        assert "status=all" in notice.target_url
        email = EmailOutbox.query.filter(
            EmailOutbox.idempotency_key.like(f"midtrans-duplicate-paid:{payment_id}:%")
        ).one()
        assert f"pembayaran #{first_payment_id}" in email.body
        assert Notification.query.filter(
            Notification.title.in_(("Pembayaran berhasil", "Pembayaran order terkonfirmasi"))
        ).count() == 0

    admin_login = client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    }, follow_redirects=False)
    assert admin_login.status_code in (302, 303)
    queue = client.get("/admin/payments?status=all")
    assert queue.status_code == 200
    assert b"PERLU TINDAK LANJ" in queue.data
    assert b"Kemungkinan pembayaran ganda" in queue.data
    assert b"Order juga sudah dibatalkan" in queue.data
    assert b"Pembayaran terverifikasi lain pada order ini" in queue.data
    assert f"Pembayaran #{first_payment_id}".encode() in queue.data

def test_midtrans_checkout_persists_attempt_before_redirect(client, app, monkeypatch):
    register(client, "buyer", "midtrans-checkout@company.test", "PT Midtrans Checkout Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-checkout@company.test").one()
        supplier = Company(name="PT Midtrans Checkout Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Excavator checkout",
            category="Excavator", description="Checkout flow", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=2500000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="created")
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    app.config["MIDTRANS_SERVER_KEY"] = "checkout-test-secret"
    provider_calls = []

    def create_checkout_with_transient_failure(**kwargs):
        provider_calls.append(kwargs["payment_id"])
        if len(provider_calls) == 1:
            raise app_module.payment_gateway.PaymentGatewayError(
                "Simulated temporary Midtrans timeout."
            )
        return {
            "provider_order_id": f"AH-{order_id}-P{kwargs['payment_id']}",
            "redirect_url": "https://app.sandbox.midtrans.com/snap/v2/vtweb/test-token",
            "mode": "sandbox", "token": "test-token",
        }

    monkeypatch.setattr(
        app_module.payment_gateway, "create_snap_checkout",
        create_checkout_with_transient_failure,
    )
    with app.app_context():
        buyer_company = Company.query.filter_by(name="PT Midtrans Checkout Buyer").one()
        buyer_company.verification_status = "pending"
        db.session.commit()
    revoked_checkout = client.post(f"/orders/{order_id}/payments/midtrans")
    assert revoked_checkout.status_code == 404
    with app.app_context():
        buyer_company = Company.query.filter_by(name="PT Midtrans Checkout Buyer").one()
        buyer_company.verification_status = "verified"
        db.session.commit()

    failed_attempt = client.post(f"/orders/{order_id}/payments/midtrans")
    assert failed_attempt.status_code == 503
    with app.app_context():
        payment = PaymentRecord.query.filter_by(order_id=order_id).one()
        assert payment.method == "midtrans_snap"
        assert payment.status == "submitted"
        assert payment.provider_order_id == f"AH-{order_id}-P{payment.id}"
        assert payment.provider_redirect_url is None
        first_payment_id = payment.id

    # Retry after a provider timeout must reuse the persisted attempt and its
    # deterministic provider order ID rather than creating another charge.
    response = client.post(f"/orders/{order_id}/payments/midtrans")
    assert response.status_code == 303
    assert response.headers["Location"].startswith("https://app.sandbox.midtrans.com/")
    assert provider_calls == [first_payment_id, first_payment_id]
    with app.app_context():
        payments = PaymentRecord.query.filter_by(order_id=order_id).all()
        assert len(payments) == 1
        payment = payments[0]
        assert payment.id == first_payment_id
        assert payment.method == "midtrans_snap"
        assert payment.status == "submitted"
        assert payment.provider_order_id == f"AH-{order_id}-P{payment.id}"
        assert payment.provider_redirect_url.startswith("https://app.sandbox.midtrans.com/")



def test_transactional_email_outbox_is_idempotent_and_delivered_by_cli(client, app, monkeypatch):
    with app.app_context():
        company = Company(name="PT Email Outbox", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        member = User(email="outbox-member@company.test", role="buyer", company=company)
        member.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member])
        db.session.commit()
        company_id = company.id
        member_id = member.id

    with app.test_request_context("/", base_url="https://marketplace.test"):
        app_module.enqueue_company_email(
            company_id, "test-order-created:123", "Order baru AlatHub",
            "Order #123 telah dibuat.", "/orders/123",
        )
        app_module.enqueue_company_email(
            company_id, "test-order-created:123", "Order baru AlatHub",
            "Order #123 telah dibuat.", "/orders/123",
        )
        db.session.commit()

    with app.app_context():
        queued = EmailOutbox.query.filter_by(recipient_email="outbox-member@company.test").one()
        assert queued.status == "pending"
        assert queued.attempt_count == 0
        assert "https://marketplace.test/orders/123" in queued.body
        queued_id = queued.id

    sent_messages = []
    monkeypatch.setattr(app_module, "send_transactional_email",
        lambda recipient, subject, body: sent_messages.append((recipient, subject, body)) or True)
    result = app.test_cli_runner().invoke(args=["process-mail-outbox", "--limit", "10"])
    assert result.exit_code == 0, result.output
    assert "Email terkirim: 1" in result.output
    assert len(sent_messages) == 1
    with app.app_context():
        queued = db.session.get(EmailOutbox, queued_id)
        assert queued.status == "sent"
        assert queued.sent_at is not None
        assert queued.attempt_count == 1



def test_admin_email_outbox_is_paginated_and_preserves_status_filter(client, app):
    with app.app_context():
        for index in range(51):
            db.session.add(EmailOutbox(
                idempotency_key=f"{index + 1:064x}",
                recipient_email=f"recipient-{index:02d}@company.test",
                subject=f"Queue page {index:02d}", body="Private message",
                status="dead", attempt_count=8,
                next_attempt_at=app_module.utcnow(),
            ))
        db.session.add(EmailOutbox(
            idempotency_key="f" * 64, recipient_email="pending@company.test",
            subject="Pending item", body="Private message", status="pending",
            next_attempt_at=app_module.utcnow(),
        ))
        db.session.commit()

    client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    first = client.get("/admin/email-outbox?status=dead")
    assert first.status_code == 200
    assert b"51" in first.data
    assert b"Queue page 50" in first.data
    assert b"Queue page 00" not in first.data
    assert b"Pending item" not in first.data
    assert b"status=dead&amp;page=2" in first.data

    second = client.get("/admin/email-outbox?status=dead&page=2")
    assert second.status_code == 200
    assert b"Queue page 00" in second.data
    assert b"Queue page 50" not in second.data
    assert b"Halaman 2 dari 2" in second.data

    invalid = client.get("/admin/email-outbox?status=dead&page=999")
    assert invalid.status_code == 200
    assert b"Halaman 2 dari 2" in invalid.data


def test_transactional_email_outbox_keeps_queue_when_smtp_not_configured(client, app, monkeypatch):
    with app.app_context():
        company = Company(name="PT Email Pending", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        member = User(email="outbox-pending@company.test", role="buyer", company=company)
        member.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member])
        db.session.commit()
        company_id = company.id

    with app.test_request_context("/", base_url="https://marketplace.test"):
        app_module.enqueue_company_email(company_id, "smtp-disabled:1", "Pembaruan",
            "Pesan transaksi.", "/dashboard")
        db.session.commit()

    monkeypatch.setattr(app_module, "send_transactional_email", lambda *args: False)
    result = app.test_cli_runner().invoke(args=["process-mail-outbox"])
    assert result.exit_code == 0
    assert "SMTP belum dikonfigurasi" in result.output
    with app.app_context():
        queued = EmailOutbox.query.filter_by(recipient_email="outbox-pending@company.test").one()
        assert queued.status == "pending"
        assert queued.attempt_count == 0



def test_admin_can_inspect_and_retry_dead_transactional_email(client, app):
    with app.app_context():
        row = EmailOutbox(
            idempotency_key="a" * 64, recipient_email="failed-recipient@company.test",
            subject="Pemberitahuan transaksi", body="Isi privat tidak ditampilkan.",
            status="dead", attempt_count=8, last_error="SMTP delivery failed.",
            next_attempt_at=app_module.utcnow(),
        )
        db.session.add(row)
        db.session.commit()
        row_id = row.id

    login = client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert login.status_code == 302
    page = client.get("/admin/email-outbox?status=dead")
    assert page.status_code == 200
    assert b"failed-recipient@company.test" in page.data
    assert b"Isi privat tidak ditampilkan" not in page.data

    retried = client.post(f"/admin/email-outbox/{row_id}/retry")
    assert retried.status_code == 302
    with app.app_context():
        row = db.session.get(EmailOutbox, row_id)
        assert row.status == "pending"
        assert row.attempt_count == 0
        assert row.last_error == ""
        audit = AuditLog.query.filter_by(event="EMAIL_OUTBOX_MANUAL_RETRY", object_id=row_id).one()
        assert audit.actor_user_id is not None
        assert "Percobaan sebelumnya: 8" in audit.details
        assert "SMTP delivery failed." in audit.details



def test_spare_part_stock_is_reserved_on_award_and_released_on_cancel(client, app):
    register(client, "buyer", "parts-buyer@company.test", "PT Parts Buyer")
    register(client, "supplier", "parts-supplier@company.test", "PT Parts Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Hydraulic Filter Excavator", category="Spare Part",
            description="Filter hydraulic original", province="Kalimantan Timur",
            city="Balikpapan", stock_qty=5, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Hydraulic Filter",
            category="Spare Part", description="Filter excavator", quantity=3,
            unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        rfq_line = RFQItem(rfq_id=rfq.id, position=1, description="Hydraulic Filter",
            quantity=3, unit="pcs")
        db.session.add(rfq_line)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=150000, lead_time="Tersedia", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        quote_line = QuoteItem(quote_id=quote.id, rfq_item_id=rfq_line.id, position=1,
            description=rfq_line.description, quantity=3, unit="pcs",
            unit_price=150000, line_total=450000, listing_id=listing.id)
        db.session.add(quote_line)
        db.session.commit()
        quote_id, listing_id = quote.id, listing.id

    client.post("/login", data={
        "email": "parts-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    accepted = client.post(f"/buyer/quote/{quote_id}/accept")
    assert accepted.status_code == 302
    with app.app_context():
        listing = db.session.get(Listing, listing_id)
        order = Order.query.one()
        reservation = OrderInventoryReservation.query.filter_by(order_id=order.id).one()
        assert listing.stock_qty == 2
        assert reservation.quantity == 3
        assert reservation.status == "reserved"
        order_id = order.id

    cancelled = client.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Buyer membatalkan sebelum pelaksanaan",
    })
    assert cancelled.status_code == 302
    with app.app_context():
        listing = db.session.get(Listing, listing_id)
        reservation = OrderInventoryReservation.query.filter_by(order_id=order_id).one()
        assert listing.stock_qty == 5
        assert reservation.status == "released"
        assert reservation.released_at is not None

    # A repeated cancellation must not release the same reservation twice or
    # inflate the supplier's available inventory.
    repeated_cancel = client.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Duplicate cancellation request",
    })
    assert repeated_cancel.status_code == 409
    with app.app_context():
        assert db.session.get(Listing, listing_id).stock_qty == 5
        reservation = OrderInventoryReservation.query.filter_by(order_id=order_id).one()
        assert reservation.status == "released"
        assert OrderInventoryReservation.query.filter_by(order_id=order_id, status="reserved").count() == 0


def test_spare_part_quote_award_rejects_insufficient_live_stock(client, app):
    register(client, "buyer", "parts-short-buyer@company.test", "PT Parts Short Buyer")
    register(client, "supplier", "parts-short-supplier@company.test", "PT Parts Short Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-short-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-short-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Bearing Excavator", category="Spare Part", description="Bearing",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Bearing Excavator",
            category="Spare Part", description="Bearing", quantity=3, unit="pcs",
            province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        rfq_line = RFQItem(rfq_id=rfq.id, position=1, description="Bearing",
            quantity=3, unit="pcs")
        db.session.add(rfq_line)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=200000, lead_time="Tersedia", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        db.session.add(QuoteItem(quote_id=quote.id, rfq_item_id=rfq_line.id, position=1,
            description="Bearing", quantity=3, unit="pcs", unit_price=200000,
            line_total=600000, listing_id=listing.id))
        db.session.commit()
        quote_id, listing_id = quote.id, listing.id

    client.post("/login", data={
        "email": "parts-short-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    rejected = client.post(f"/buyer/quote/{quote_id}/accept")
    assert rejected.status_code == 409
    with app.app_context():
        assert db.session.get(Listing, listing_id).stock_qty == 2
        assert Order.query.count() == 0
        assert OrderInventoryReservation.query.count() == 0



def test_spare_part_stock_is_consumed_when_order_is_completed(client, app):
    register(client, "buyer", "parts-complete-buyer@company.test", "PT Parts Complete Buyer")
    register(client, "supplier", "parts-complete-supplier@company.test", "PT Parts Complete Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-complete-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-complete-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Excavator Seal Kit", category="Spare Part", description="Seal kit",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=4, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Seal Kit",
            category="Spare Part", description="Seal kit excavator", quantity=2,
            unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        rfq_line = RFQItem(rfq_id=rfq.id, position=1, description="Seal Kit",
            quantity=2, unit="pcs")
        db.session.add(rfq_line)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=300000, lead_time="Tersedia", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        db.session.add(QuoteItem(quote_id=quote.id, rfq_item_id=rfq_line.id, position=1,
            description="Seal Kit", quantity=2, unit="pcs", unit_price=300000,
            line_total=600000, listing_id=listing.id))
        db.session.commit()
        quote_id, listing_id, buyer_id, supplier_id = quote.id, listing.id, buyer.id, supplier.id

    client.post("/login", data={
        "email": "parts-complete-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert client.post(f"/buyer/quote/{quote_id}/accept").status_code == 302
    with app.app_context():
        order = Order.query.one()
        order_id = order.id
        db.session.add(PaymentRecord(order_id=order_id, submitted_by_user_id=buyer_id,
            amount=600000, method="bank_transfer_manual",
            transaction_reference="PARTS-COMPLETE-PAID", status="verified"))
        db.session.commit()

    client.post("/logout")
    client.post("/login", data={
        "email": "parts-complete-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert client.post(f"/orders/{order_id}/status", data={"status": "supplier_confirmed"}).status_code == 302
    assert client.post(f"/orders/{order_id}/status", data={"status": "in_progress"}).status_code == 302

    client.post("/logout")
    client.post("/login", data={
        "email": "parts-complete-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    # Physical deliveries require a buyer's accepted goods receipt before
    # final completion, even when the payment is already verified.
    with app.app_context():
        delivery = OrderDelivery(order_id=order_id, carrier="Armada PT Supplier",
            tracking_reference="PARTS-DELIVERY-ACCEPTANCE", status="delivered",
            created_by_user_id=buyer_id)
        db.session.add(delivery)
        db.session.commit()
        delivery_id = delivery.id
    blocked_completion = client.post(f"/orders/{order_id}/status", data={"status": "completed"})
    assert blocked_completion.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"
    accepted_receipt = client.post(f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Barang diterima lengkap dan sesuai."})
    assert accepted_receipt.status_code == 302
    completed = client.post(f"/orders/{order_id}/status", data={"status": "completed"})
    assert completed.status_code == 302
    with app.app_context():
        reservation = OrderInventoryReservation.query.filter_by(order_id=order_id).one()
        assert reservation.status == "consumed"
        assert db.session.get(Listing, listing_id).stock_qty == 2
        assert db.session.get(Order, order_id).status == "completed"



def test_supplier_can_link_spare_part_listing_to_quote_line(client, app):
    register(client, "buyer", "parts-link-buyer@company.test", "PT Parts Link Buyer")
    register(client, "supplier", "parts-link-supplier@company.test", "PT Parts Link Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-link-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-link-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Hydraulic Pump Seal", category="Spare Part",
            description="Seal hydraulic pump", province="Kalimantan Timur",
            city="Balikpapan", stock_qty=8, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Seal hydraulic pump",
            category="Spare Part", description="Kebutuhan seal pump", quantity=3,
            unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        rfq_line = RFQItem(rfq_id=rfq.id, position=1, description="Seal hydraulic pump",
            quantity=3, unit="pcs")
        db.session.add(rfq_line)
        db.session.commit()
        rfq_id, line_id, listing_id = rfq.id, rfq_line.id, listing.id

    client.post("/login", data={
        "email": "parts-link-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    page = client.get(f"/supplier/rfq/{rfq_id}")
    assert page.status_code == 200
    assert b"Hubungkan ke stok spare part" in page.data
    submitted = client.post(f"/supplier/rfq/{rfq_id}", data={
        f"item_price_{line_id}": "150000",
        f"item_listing_id_{line_id}": str(listing_id),
        "tax_amount": "0",
        "delivery_charge": "0",
        "lead_time": "Tersedia",
        "valid_until": (date.today()+timedelta(days=7)).isoformat(),
        "warranty_terms": "Tidak ada garansi",
        "notes": "",
    })
    assert submitted.status_code == 302
    with app.app_context():
        quote = Quote.query.filter_by(rfq_id=rfq_id).one()
        quote_line = QuoteItem.query.filter_by(quote_id=quote.id).one()
        assert quote_line.listing_id == listing_id
        assert db.session.get(Listing, listing_id).stock_qty == 8





def test_public_seo_metadata_robots_and_sitemap_include_only_public_listing(client, app):
    with app.app_context():
        app.config["PUBLIC_BASE_URL"] = "https://www.alathub.id"
        supplier = Company(name="PT SEO Verified Supplier", province="Jawa Barat",
            city="Bekasi", verification_status="verified")
        pending = Company(name="PT SEO Pending Supplier", province="Jawa Barat",
            city="Bekasi", verification_status="pending")
        db.session.add_all([supplier, pending])
        db.session.flush()
        public_listing = Listing(company_id=supplier.id, listing_type="equipment",
            title="SEO Public Excavator", category="Excavator", description="Public detail",
            province="Jawa Barat", city="Bekasi", stock_qty=1, status="published")
        hidden_listing = Listing(company_id=pending.id, listing_type="equipment",
            title="SEO Hidden Listing", category="Excavator", description="Private pending",
            province="Jawa Barat", city="Bekasi", stock_qty=1, status="published")
        db.session.add_all([public_listing, hidden_listing])
        db.session.commit()
        public_id = public_listing.id

    home = client.get("/")
    assert home.status_code == 200
    assert b'<meta name="robots" content="index,follow">' in home.data
    assert b'https://www.alathub.id/' in home.data
    # The root landing page must expose the same catalog experience as /marketplace.
    assert b"Temukan peralatan proyek" in home.data
    assert b'class="primary-nav"' in home.data
    assert b">Alat Berat</a>" in home.data
    assert b">Spare Part</a>" in home.data
    assert b">Rental</a>" in home.data
    # Navigation destinations must preserve the intended marketplace filters.
    assert b'href="/marketplace?type=equipment"' in home.data
    assert b'href="/marketplace?type=part"' in home.data
    assert b'href="/marketplace?business_type=rental"' in home.data
    marketplace = client.get("/marketplace")
    assert marketplace.status_code == 200
    assert b"Temukan peralatan proyek" in marketplace.data
    assert b'class="primary-nav"' in marketplace.data
    assert b'rel="canonical"' in marketplace.data
    rental_page = client.get("/marketplace?business_type=rental")
    assert rental_page.status_code == 200
    assert b'class="active" href="/marketplace?business_type=rental">Rental</a>' in rental_page.data
    assert b'class="" href="/marketplace">Semua produk</a>' in rental_page.data
    equipment_page = client.get("/marketplace?type=equipment")
    assert equipment_page.status_code == 200
    assert b"SEO Public Excavator" in equipment_page.data
    assert b"SEO Hidden Listing" not in equipment_page.data
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert b"Disallow: /admin/" in robots.data
    assert b"Sitemap: https://www.alathub.id/sitemap.xml" in robots.data
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert sitemap.mimetype == "application/xml"
    assert f"https://www.alathub.id/marketplace/listing/{public_id}".encode() in sitemap.data
    assert b"SEO Hidden Listing" not in sitemap.data


def test_public_listing_detail_only_exposes_verified_published_inventory(client, app):
    register(client, "buyer", "listing-detail-buyer@company.test", "PT Listing Detail Buyer")
    register(client, "supplier", "listing-detail-supplier@company.test", "PT Listing Detail Supplier")
    register(client, "supplier", "listing-detail-pending@company.test", "PT Listing Detail Pending")
    with app.app_context():
        buyer = User.query.filter_by(email="listing-detail-buyer@company.test").one()
        supplier = User.query.filter_by(email="listing-detail-supplier@company.test").one()
        pending = User.query.filter_by(email="listing-detail-pending@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        pending.company.verification_status = "pending"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Detail Page Hydraulic Pump", category="Spare Part",
            description="Hydraulic pump for excavator, ready for quotation.",
            brand="Komatsu", model="PC200", province="Jawa Barat", city="Bekasi",
            price_amount=12500000, price_unit="per unit", stock_qty=3, status="published")
        hidden = Listing(company_id=pending.company_id, listing_type="part",
            title="Hidden Pending Supplier Listing", category="Spare Part",
            description="Must never be public.", province="Jawa Barat", city="Bekasi",
            stock_qty=1, status="published")
        db.session.add_all([listing, hidden])
        db.session.commit()
        listing_id, hidden_id = listing.id, hidden.id

    anonymous_client = app.test_client()
    public_page = anonymous_client.get(f"/marketplace/listing/{listing_id}")
    assert public_page.status_code == 200
    assert b"Detail Page Hydraulic Pump" in public_page.data
    assert b"Hydraulic pump for excavator" in public_page.data
    assert b"Komatsu" in public_page.data
    assert b"Rp 12500000" in public_page.data
    assert b"Masuk sebagai buyer" in public_page.data
    assert client.get(f"/marketplace/listing/{hidden_id}").status_code == 404

    client.post("/login", data={"email":"listing-detail-buyer@company.test",
        "password":"correct-horse-battery-staple"})
    buyer_page = client.get(f"/marketplace/listing/{listing_id}")
    assert buyer_page.status_code == 200
    assert b"Minta penawaran untuk listing ini" in buyer_page.data


def test_marketplace_spare_part_listing_prefills_buyer_rfq(client, app):
    register(client, "buyer", "parts-prefill-buyer@company.test", "PT Parts Prefill Buyer")
    register(client, "supplier", "parts-prefill-supplier@company.test", "PT Parts Prefill Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-prefill-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-prefill-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Komatsu Hydraulic Return Filter", category="Spare Part",
            description="Filter return hydraulic untuk excavator Komatsu.",
            brand="Komatsu", model="PC200", province="Kalimantan Timur",
            city="Balikpapan", price_amount=850000, price_unit="per pcs",
            stock_qty=12, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    client.post("/login", data={
        "email": "parts-prefill-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    marketplace = client.get("/marketplace?type=part")
    assert marketplace.status_code == 200
    assert f"/buyer/rfq/new?listing_id={listing_id}".encode() in marketplace.data
    prefilled = client.get(f"/buyer/rfq/new?listing_id={listing_id}")
    assert prefilled.status_code == 200
    assert b"Permintaan penawaran: Komatsu Hydraulic Return Filter" in prefilled.data
    assert b"Komatsu Hydraulic Return Filter" in prefilled.data
    assert b"Spare Part" in prefilled.data



def test_expired_unpaid_part_reservation_is_cancelled_and_released_by_worker(client, app):
    register(client, "buyer", "parts-expiry-buyer@company.test", "PT Parts Expiry Buyer")
    register(client, "supplier", "parts-expiry-supplier@company.test", "PT Parts Expiry Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-expiry-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-expiry-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Oil Filter Heavy Equipment", category="Spare Part",
            description="Oil filter", province="Kalimantan Timur", city="Balikpapan",
            stock_qty=6, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Oil Filter",
            category="Spare Part", description="Oil filter", quantity=2,
            unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        line = RFQItem(rfq_id=rfq.id, position=1, description="Oil Filter", quantity=2, unit="pcs")
        db.session.add(line)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=100000, lead_time="Tersedia", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        db.session.add(QuoteItem(quote_id=quote.id, rfq_item_id=line.id, position=1,
            description="Oil Filter", quantity=2, unit="pcs", unit_price=100000,
            line_total=200000, listing_id=listing.id))
        db.session.commit()
        quote_id, listing_id = quote.id, listing.id

    client.post("/login", data={
        "email": "parts-expiry-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert client.post(f"/buyer/quote/{quote_id}/accept").status_code == 302
    with app.app_context():
        order = Order.query.one()
        order_id = order.id
        reservation = OrderInventoryReservation.query.filter_by(order_id=order_id).one()
        reservation.expires_at = app_module.utcnow() - timedelta(hours=1)
        db.session.commit()

    result = app.test_cli_runner().invoke(args=["expire-part-stock-reservations", "--limit", "10"])
    assert result.exit_code == 0, result.output
    assert "Order kedaluwarsa: 1" in result.output
    with app.app_context():
        assert db.session.get(Order, order_id).status == "cancelled"
        assert db.session.get(Listing, listing_id).stock_qty == 6
        reservation = OrderInventoryReservation.query.filter_by(order_id=order_id).one()
        assert reservation.status == "released"
        assert reservation.released_at is not None
        assert AuditLog.query.filter_by(event="ORDER_PART_STOCK_RESERVATION_EXPIRED", object_id=order_id).count() == 1


def test_expiry_worker_does_not_release_part_stock_while_payment_is_pending(client, app):
    register(client, "buyer", "parts-pending-buyer@company.test", "PT Parts Pending Buyer")
    register(client, "supplier", "parts-pending-supplier@company.test", "PT Parts Pending Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-pending-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-pending-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Fuel Filter Heavy Equipment", category="Spare Part",
            description="Fuel filter", province="Kalimantan Timur", city="Balikpapan",
            stock_qty=4, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Fuel Filter",
            category="Spare Part", description="Fuel filter", quantity=1,
            unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        line = RFQItem(rfq_id=rfq.id, position=1, description="Fuel Filter", quantity=1, unit="pcs")
        db.session.add(line)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=90000, lead_time="Tersedia", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        db.session.add(QuoteItem(quote_id=quote.id, rfq_item_id=line.id, position=1,
            description="Fuel Filter", quantity=1, unit="pcs", unit_price=90000,
            line_total=90000, listing_id=listing.id))
        db.session.commit()
        quote_id, listing_id, buyer_id = quote.id, listing.id, buyer.id

    client.post("/login", data={
        "email": "parts-pending-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert client.post(f"/buyer/quote/{quote_id}/accept").status_code == 302
    with app.app_context():
        order = Order.query.one()
        order_id = order.id
        payment = PaymentRecord(order_id=order_id, submitted_by_user_id=buyer_id,
            amount=90000, transaction_reference="PARTS-PENDING-TRANSFER", status="submitted")
        db.session.add(payment)
        reservation = OrderInventoryReservation.query.filter_by(order_id=order_id).one()
        reservation.expires_at = app_module.utcnow() - timedelta(hours=1)
        db.session.commit()

    result = app.test_cli_runner().invoke(args=["expire-part-stock-reservations"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert db.session.get(Order, order_id).status == "created"
        assert db.session.get(Listing, listing_id).stock_qty == 3
        assert OrderInventoryReservation.query.filter_by(order_id=order_id, status="reserved").count() == 1




def test_expiry_worker_skips_active_payment_rows_before_batch_limit(client, app):
    """Pending payments must not starve later unpaid reservations in bounded batches."""
    register(client, "buyer", "parts-fair-queue-buyer@company.test", "PT Parts Fair Queue Buyer")
    register(client, "supplier", "parts-fair-queue-supplier@company.test", "PT Parts Fair Queue Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="parts-fair-queue-buyer@company.test").one()
        supplier = User.query.filter_by(email="parts-fair-queue-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Fair Queue Hydraulic Filter", category="Spare Part",
            description="Hydraulic filter", province="Kalimantan Timur", city="Balikpapan",
            stock_qty=5, status="published")
        db.session.add(listing)
        db.session.flush()
        quote_ids = []
        for number in (1, 2):
            rfq = RFQ(buyer_company_id=buyer.company_id,
                title=f"Fair queue filter {number}", category="Spare Part",
                description="Reservation expiry fairness", quantity=1, unit="pcs",
                province="Kalimantan Timur", city="Balikpapan")
            db.session.add(rfq)
            db.session.flush()
            line = RFQItem(rfq_id=rfq.id, position=1,
                description=f"Filter {number}", quantity=1, unit="pcs")
            db.session.add(line)
            db.session.flush()
            quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
                unit_price=90000, lead_time="Tersedia",
                valid_until=date.today()+timedelta(days=7))
            db.session.add(quote)
            db.session.flush()
            db.session.add(QuoteItem(quote_id=quote.id, rfq_item_id=line.id,
                position=1, description=line.description, quantity=1, unit="pcs",
                unit_price=90000, line_total=90000, listing_id=listing.id))
            quote_ids.append(quote.id)
        db.session.commit()
        listing_id, buyer_id = listing.id, buyer.id

    client.post("/login", data={
        "email": "parts-fair-queue-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    for quote_id in quote_ids:
        assert client.post(f"/buyer/quote/{quote_id}/accept").status_code == 302

    with app.app_context():
        orders = Order.query.order_by(Order.id.asc()).all()
        assert len(orders) == 2
        pending_order, unpaid_order = orders
        db.session.add(PaymentRecord(order_id=pending_order.id,
            submitted_by_user_id=buyer_id, amount=90000,
            transaction_reference="PARTS-FAIR-QUEUE-PENDING", status="submitted"))
        for order in orders:
            reservation = OrderInventoryReservation.query.filter_by(order_id=order.id).one()
            reservation.expires_at = app_module.utcnow() - timedelta(hours=1)
        pending_order_id, unpaid_order_id = pending_order.id, unpaid_order.id
        db.session.commit()

    result = app.test_cli_runner().invoke(
        args=["expire-part-stock-reservations", "--limit", "1"]
    )
    assert result.exit_code == 0, result.output
    assert "Order kedaluwarsa: 1" in result.output
    with app.app_context():
        assert db.session.get(Order, pending_order_id).status == "created"
        assert db.session.get(Order, unpaid_order_id).status == "cancelled"
        assert db.session.get(Listing, listing_id).stock_qty == 4
        assert OrderInventoryReservation.query.filter_by(
            order_id=pending_order_id, status="reserved"
        ).count() == 1
        assert OrderInventoryReservation.query.filter_by(
            order_id=unpaid_order_id, status="released"
        ).count() == 1


def test_supplier_spare_part_stock_adjustment_is_atomic_and_audited(client, app):
    register(client, "supplier", "inventory-adjust@company.test", "PT Inventory Adjust")
    with app.app_context():
        supplier = User.query.filter_by(email="inventory-adjust@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Hydraulic Seal Kit", category="Spare Part", description="Seal kit",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=8, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id, company_id = listing.id, supplier.company_id

    client.post("/login", data={
        "email": "inventory-adjust@company.test",
        "password": "correct-horse-battery-staple",
    })
    page = client.get("/supplier/inventory")
    assert page.status_code == 200
    assert b"Hydraulic Seal Kit" in page.data
    response = client.post(f"/supplier/listing/{listing_id}/stock-adjustment", data={
        "quantity_delta": "5", "reason": "Penerimaan PO pemasok INV-2026-001",
    })
    assert response.status_code == 302
    with app.app_context():
        listing = db.session.get(Listing, listing_id)
        assert listing.stock_qty == 13
        adjustment = InventoryAdjustment.query.filter_by(listing_id=listing_id).one()
        assert (adjustment.quantity_before, adjustment.quantity_delta, adjustment.quantity_after) == (8, 5, 13)
        assert adjustment.company_id == company_id
        assert AuditLog.query.filter_by(event="SPARE_PART_STOCK_ADJUSTED", object_id=listing_id).count() == 1


def test_supplier_stock_adjustment_cannot_make_inventory_negative(client, app):
    register(client, "supplier", "inventory-negative@company.test", "PT Inventory Negative")
    with app.app_context():
        supplier = User.query.filter_by(email="inventory-negative@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Fuel Pump Seal", category="Spare Part", description="Seal",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id
    client.post("/login", data={
        "email": "inventory-negative@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.post(f"/supplier/listing/{listing_id}/stock-adjustment", data={
        "quantity_delta": "-3", "reason": "Koreksi stok",
    })
    assert response.status_code == 400
    with app.app_context():
        assert db.session.get(Listing, listing_id).stock_qty == 2
        assert InventoryAdjustment.query.filter_by(listing_id=listing_id).count() == 0


def test_supplier_inventory_adjustment_is_tenant_scoped(client, app):
    register(client, "supplier", "inventory-owner@company.test", "PT Inventory Owner")
    register(client, "supplier", "inventory-outsider@company.test", "PT Inventory Outsider")
    with app.app_context():
        owner = User.query.filter_by(email="inventory-owner@company.test").one()
        owner.company.verification_status = "verified"
        listing = Listing(company_id=owner.company_id, listing_type="part",
            title="Private Spare Part", category="Spare Part", description="Part",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=4, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id
    client.post("/login", data={
        "email": "inventory-outsider@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.post(f"/supplier/listing/{listing_id}/stock-adjustment", data={
        "quantity_delta": "1", "reason": "Tidak berhak",
    })
    assert response.status_code == 404
    with app.app_context():
        assert db.session.get(Listing, listing_id).stock_qty == 4
        assert InventoryAdjustment.query.filter_by(listing_id=listing_id).count() == 0



def test_rental_availability_rejects_invalid_date_range(client):
    response = client.get('/marketplace/rental-availability', query_string={'start_date': 'not-a-date'})
    assert response.status_code == 400
    start = date.today() + timedelta(days=1)
    response = client.get('/marketplace/rental-availability', query_string={
        'start_date': start.isoformat(),
        'end_date': (start + timedelta(days=90)).isoformat(),
    })
    assert response.status_code == 400



def test_rental_availability_paginates_results_and_preserves_date_filters(client, app):
    with app.app_context():
        company = Company(name="PT Rental Pagination", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified")
        db.session.add(company)
        db.session.flush()
        rows = [Listing(company_id=company.id, listing_type="rental",
            title=f"Pagination Excavator Rental {index:02d}", category="Excavator",
            description="Rental excavator untuk proyek", province="Kalimantan Timur",
            city="Balikpapan", stock_qty=5, status="published")
            for index in range(26)]
        db.session.add_all(rows)
        db.session.commit()

    start = date.today() + timedelta(days=10)
    params = {"q": "Pagination Excavator", "province": "Kalimantan Timur",
        "start_date": start.isoformat(), "end_date": (start + timedelta(days=3)).isoformat(),
        "quantity": "2"}
    first = client.get("/marketplace/rental-availability", query_string=params)
    assert first.status_code == 200
    assert b"Pagination Excavator Rental 25" in first.data
    assert b"Pagination Excavator Rental 01" not in first.data
    assert b"Menampilkan 24 dari 26 listing rental" in first.data
    assert b"page=2" in first.data
    second = client.get("/marketplace/rental-availability", query_string={**params, "page": 2})
    assert second.status_code == 200
    assert b"Pagination Excavator Rental 01" in second.data
    assert b"Pagination Excavator Rental 00" in second.data
    assert b"Menampilkan 2 dari 26 listing rental" in second.data
    assert start.isoformat().encode() in second.data
    assert b"quantity=2" in second.data


def test_buyer_rental_availability_uses_peak_confirmed_capacity(client, app):
    register(client, 'supplier', 'rental-availability-supplier@company.test', 'PT Rental Availability')
    register(client, 'buyer', 'rental-availability-buyer@company.test', 'PT Rental Availability Buyer')
    with app.app_context():
        supplier = User.query.filter_by(email='rental-availability-supplier@company.test').one()
        supplier.company.verification_status = 'verified'
        buyer = User.query.filter_by(email='rental-availability-buyer@company.test').one()
        buyer.company.verification_status = 'verified'
        listing = Listing(company_id=supplier.company_id, listing_type='rental',
            title='Excavator 20 Ton', category='Excavator', description='Excavator rental',
            province='Kalimantan Timur', city='Balikpapan', stock_qty=5, status='published')
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=10)
        db.session.add(RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start + timedelta(days=2),
            end_date=start + timedelta(days=4), quantity=2, status='confirmed',
            daily_rate=Decimal("1500000")))
        db.session.commit()
    response = client.get('/marketplace/rental-availability', query_string={
        'start_date': start.isoformat(), 'end_date': (start + timedelta(days=6)).isoformat(),
        'quantity': '4', 'province': 'Kalimantan Timur'})
    assert response.status_code == 200
    assert b'Excavator 20 Ton' in response.data
    assert b'3 unit tersedia sepanjang rentang' in response.data
    assert b'Unit tidak mencukupi' in response.data


def test_supplier_confirmation_uses_peak_not_sum_of_separate_rental_periods(client, app):
    register(client, "supplier", "rental-peak-supplier@company.test", "PT Rental Peak Supplier")
    register(client, "buyer", "rental-peak-buyer-a@company.test", "PT Rental Peak Buyer A")
    register(client, "buyer", "rental-peak-buyer-b@company.test", "PT Rental Peak Buyer B")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-peak-supplier@company.test").one()
        buyer_a = User.query.filter_by(email="rental-peak-buyer-a@company.test").one()
        buyer_b = User.query.filter_by(email="rental-peak-buyer-b@company.test").one()
        supplier.company.verification_status = "verified"
        buyer_a.company.verification_status = "verified"
        buyer_b.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Excavator Peak Capacity Test", category="Excavator",
            description="Capacity overlap regression", province="Jawa Barat",
            city="Bekasi", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=30)
        db.session.add_all([
            RentalBooking(listing_id=listing.id, buyer_company_id=buyer_a.company_id,
                requested_by_user_id=buyer_a.id, start_date=start,
                end_date=start + timedelta(days=1), quantity=1, status="confirmed",
                daily_rate=Decimal("2000000")),
            RentalBooking(listing_id=listing.id, buyer_company_id=buyer_a.company_id,
                requested_by_user_id=buyer_a.id, start_date=start + timedelta(days=3),
                end_date=start + timedelta(days=4), quantity=1, status="confirmed",
                daily_rate=Decimal("2000000")),
            RentalBooking(listing_id=listing.id, buyer_company_id=buyer_b.company_id,
                requested_by_user_id=buyer_b.id, start_date=start,
                end_date=start + timedelta(days=4), quantity=1, status="requested"),
        ])
        db.session.commit()
        pending = RentalBooking.query.filter_by(
            buyer_company_id=buyer_b.company_id, status="requested").one()
        pending_id = pending.id

    client.post("/logout")
    client.post("/login", data={"email": "rental-peak-supplier@company.test",
        "password": "correct-horse-battery-staple"})
    response = client.post(f"/supplier/rentals/{pending_id}/decision", data={
        "decision": "confirm", "daily_rate": "2500000",
        "pricing_period": "daily", "contract_terms": "Unit tersedia sesuai jadwal kontrak."})
    assert response.status_code == 302
    with app.app_context():
        confirmed = db.session.get(RentalBooking, pending_id)
        assert confirmed.status == "confirmed"


def test_buyer_rental_availability_excludes_pending_bookings(client, app):
    register(client, 'supplier', 'rental-pending-supplier@company.test', 'PT Rental Pending')
    register(client, 'buyer', 'rental-pending-buyer@company.test', 'PT Rental Pending Buyer')
    with app.app_context():
        supplier = User.query.filter_by(email='rental-pending-supplier@company.test').one()
        supplier.company.verification_status = 'verified'
        buyer = User.query.filter_by(email='rental-pending-buyer@company.test').one()
        buyer.company.verification_status = 'verified'
        start = date.today() + timedelta(days=12)
        listing = Listing(company_id=supplier.company_id, listing_type='rental',
            title='Bulldozer D6', category='Bulldozer', description='Rental bulldozer',
            province='Jawa Barat', city='Bekasi', stock_qty=3, status='published')
        db.session.add(listing)
        db.session.flush()
        db.session.add(RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start, end_date=start + timedelta(days=2),
            quantity=3, status='requested'))
        db.session.commit()
    response = client.get('/marketplace/rental-availability', query_string={
        'start_date': start.isoformat(), 'end_date': (start + timedelta(days=2)).isoformat(),
        'quantity': '3'})
    assert response.status_code == 200
    assert b'3 unit tersedia sepanjang rentang' in response.data


def test_supplier_can_cancel_confirmed_rental_before_start_with_reason(client, app):
    register(client, "supplier", "rental-cancel-supplier@company.test", "PT Rental Cancel Supplier")
    register(client, "buyer", "rental-cancel-buyer@company.test", "PT Rental Cancel Buyer")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-cancel-supplier@company.test").one()
        buyer = User.query.filter_by(email="rental-cancel-buyer@company.test").one()
        supplier.company.verification_status = "verified"
        buyer.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Excavator Cancellation Test", category="Excavator", description="Rental unit",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=14)
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start, end_date=start + timedelta(days=2),
            quantity=1, status="confirmed", daily_rate=Decimal("2000000"),
            contract_terms="2.000.000 per hari, operator tidak termasuk.")
        db.session.add(booking)
        db.session.commit()
        booking_id, listing_id, buyer_company_id, buyer_user_id = booking.id, listing.id, buyer.company_id, buyer.id

    client.post("/logout")
    client.post("/login", data={"email": "rental-cancel-supplier@company.test",
        "password": "correct-horse-battery-staple"})
    page = client.get("/supplier/rentals")
    assert page.status_code == 200
    assert b"Batalkan booking sebelum mulai" in page.data
    response = client.post(f"/supplier/rentals/{booking_id}/decision", data={
        "decision": "cancel", "supplier_note": "Unit mengalami kerusakan dan perlu perbaikan."
    })
    assert response.status_code == 302
    with app.app_context():
        booking = db.session.get(RentalBooking, booking_id)
        assert booking.status == "cancelled"
        assert "kerusakan" in booking.supplier_note
        assert AuditLog.query.filter_by(event="RENTAL_BOOKING_CANCELLED_BY_SUPPLIER",
            object_type="rental_booking", object_id=booking_id).count() == 1
        notice = Notification.query.filter_by(recipient_user_id=buyer_user_id).first()
        assert notice is not None
    client.post("/logout")
    client.post("/login", data={"email": "rental-cancel-buyer@company.test",
        "password": "correct-horse-battery-staple"})
    assert client.get("/rental-bookings").status_code == 200
    availability = client.get("/marketplace/rental-availability", query_string={
        "start_date": start.isoformat(), "end_date": (start + timedelta(days=2)).isoformat(),
        "quantity": "2"})
    assert availability.status_code == 200
    assert b"2 unit tersedia sepanjang rentang" in availability.data



def test_rental_handover_evidence_is_private_scanned_and_tenant_scoped(client, app, monkeypatch):
    register(client, "supplier", "rental-evidence-supplier@company.test", "PT Rental Evidence Supplier")
    register(client, "buyer", "rental-evidence-buyer@company.test", "PT Rental Evidence Buyer")
    register(client, "buyer", "rental-evidence-outsider@company.test", "PT Rental Evidence Outsider")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-evidence-supplier@company.test").one()
        buyer = User.query.filter_by(email="rental-evidence-buyer@company.test").one()
        supplier.company.verification_status = "verified"
        buyer.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Evidence Excavator", category="Excavator", description="Rental unit",
            province="Jawa Barat", city="Bekasi", stock_qty=1, status="published")
        db.session.add(listing)
        db.session.flush()
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=date.today()+timedelta(days=1),
            end_date=date.today()+timedelta(days=3), quantity=1, status="confirmed",
            daily_rate=Decimal("2000000"), handover_at=app_module.utcnow())
        db.session.add(booking)
        db.session.commit()
        booking_id, buyer_id = booking.id, buyer.id

    monkeypatch.setattr(app_module, "scan_upload", lambda raw, config: None)
    client.post("/login", data={"email":"rental-evidence-supplier@company.test",
        "password":"correct-horse-battery-staple"})
    page = client.get("/supplier/rentals")
    assert page.status_code == 200
    assert b"Bukti serah-terima" in page.data
    invalid = client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"handover", "evidence":(BytesIO(b"not a pdf"), "spoof.pdf")})
    assert invalid.status_code == 400
    contact_filename = client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"handover",
        "evidence":(BytesIO(b"%PDF-1.7 rental handover"), "supplier@example.com.pdf")})
    assert contact_filename.status_code == 400
    uploaded = client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"handover", "evidence":(BytesIO(b"%PDF-1.7 rental handover"), "handover.pdf")})
    assert uploaded.status_code == 302
    with app.app_context():
        evidence = RentalEvidence.query.filter_by(rental_booking_id=booking_id).one()
        evidence_id = evidence.id
        assert evidence.evidence_type == "handover"
        assert AuditLog.query.filter_by(event="RENTAL_EVIDENCE_UPLOADED",
            object_type="rental_booking", object_id=booking_id).count() == 1
        assert Notification.query.filter_by(recipient_user_id=buyer_id).count() >= 1
    client.post("/logout")
    client.post("/login", data={"email":"rental-evidence-buyer@company.test",
        "password":"correct-horse-battery-staple"})
    buyer_page = client.get("/rental-bookings")
    assert buyer_page.status_code == 200
    assert b"handover.pdf" in buyer_page.data
    private_download = client.get(f"/rental-evidence/{evidence_id}")
    assert private_download.status_code == 200
    assert private_download.headers.get("Cache-Control") == "private, no-store"
    assert private_download.headers.get("X-Content-Type-Options") == "nosniff"
    # A finance-only company member may view financial records but cannot
    # download operational handover/return evidence, matching upload policy.
    with app.app_context():
        buyer = User.query.filter_by(email="rental-evidence-buyer@company.test").one()
        buyer.company_role = "finance"
        db.session.commit()
    # Finance-only users can review financial records, not the rental
    # operations workspace containing handover/return notes and evidence.
    assert client.get("/rental-bookings").status_code == 403
    assert client.get(f"/rental-evidence/{evidence_id}").status_code == 403
    with app.app_context():
        buyer = User.query.filter_by(email="rental-evidence-buyer@company.test").one()
        buyer.company_role = "owner"
        db.session.commit()
    buyer_condition = client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"condition", "evidence":(BytesIO(b"%PDF-1.7 buyer condition"), "condition.pdf")})
    assert buyer_condition.status_code == 302
    with app.app_context():
        assert RentalEvidence.query.filter_by(rental_booking_id=booking_id, evidence_type="condition").count() == 1
        booking = db.session.get(RentalBooking, booking_id)
        booking.status = "completed"
        booking.returned_at = app_module.utcnow()
        booking.return_notes = "Unit kembali dan diperiksa."
        db.session.commit()
    client.post("/logout")
    client.post("/login", data={"email":"rental-evidence-supplier@company.test",
        "password":"correct-horse-battery-staple"})
    with app.app_context():
        supplier = User.query.filter_by(email="rental-evidence-supplier@company.test").one()
        supplier.company_role = "finance"
        db.session.commit()
    assert client.get("/supplier/rentals").status_code == 403
    with app.app_context():
        supplier = User.query.filter_by(email="rental-evidence-supplier@company.test").one()
        supplier.company_role = "owner"
        db.session.commit()
    return_page = client.get("/supplier/rentals")
    assert return_page.status_code == 200
    return_upload = client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"return", "evidence":(BytesIO(b"%PDF-1.7 return condition"), "return.pdf")})
    assert return_upload.status_code == 302
    with app.app_context():
        assert RentalEvidence.query.filter_by(rental_booking_id=booking_id, evidence_type="return").count() == 1
        assert AuditLog.query.filter_by(event="RENTAL_EVIDENCE_UPLOADED",
            object_type="rental_booking", object_id=booking_id).count() == 3
    # Revoking supplier verification must also revoke access to private rental evidence.
    with app.app_context():
        supplier = User.query.filter_by(email="rental-evidence-supplier@company.test").one()
        supplier.company.verification_status = "pending"
        db.session.commit()
    # Revoking verification must hide the private booking dashboard and its
    # availability calendar, not only block evidence upload/download.
    assert client.get("/supplier/rentals").status_code == 404
    assert client.get("/supplier/rentals/calendar?month=2027-01").status_code == 404
    assert client.get(f"/rental-evidence/{evidence_id}").status_code == 404
    assert client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"return", "evidence":(BytesIO(b"%PDF-1.7 revoked"), "revoked.pdf")}).status_code == 404
    client.post("/logout")
    client.post("/login", data={"email":"rental-evidence-outsider@company.test",
        "password":"correct-horse-battery-staple"})
    assert client.get(f"/rental-evidence/{evidence_id}").status_code == 404
    assert client.post(f"/rental-bookings/{booking_id}/evidence", data={
        "evidence_type":"condition", "evidence":(BytesIO(b"%PDF-1.7 forged"), "x.pdf")}).status_code == 404


def test_buyer_rental_cancellation_requires_reason_and_notifies_supplier(client, app):
    register(client, "supplier", "rental-buyer-cancel-supplier@company.test", "PT Buyer Cancel Supplier")
    register(client, "buyer", "rental-buyer-cancel@company.test", "PT Buyer Cancel Buyer")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-buyer-cancel-supplier@company.test").one()
        buyer = User.query.filter_by(email="rental-buyer-cancel@company.test").one()
        supplier.company.verification_status = "verified"
        buyer.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Buyer Cancellation Excavator", category="Excavator", description="Rental unit",
            province="Jawa Barat", city="Bekasi", stock_qty=1, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=12)
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start, end_date=start + timedelta(days=4),
            quantity=1, status="confirmed", daily_rate=Decimal("1800000"))
        db.session.add(booking)
        db.session.commit()
        booking_id, supplier_user_id = booking.id, supplier.id

    client.post("/logout")
    client.post("/login", data={"email":"rental-buyer-cancel@company.test",
        "password":"correct-horse-battery-staple"})
    page = client.get("/rental-bookings")
    assert page.status_code == 200
    assert b"Alasan pembatalan (wajib)" in page.data
    missing_reason = client.post(f"/rental-bookings/{booking_id}/cancel", data={"cancellation_reason":""})
    assert missing_reason.status_code == 400
    cancelled = client.post(f"/rental-bookings/{booking_id}/cancel", data={
        "cancellation_reason":"Jadwal proyek berubah dan unit tidak lagi diperlukan."
    })
    assert cancelled.status_code == 302
    with app.app_context():
        booking = db.session.get(RentalBooking, booking_id)
        assert booking.status == "cancelled"
        assert "Jadwal proyek berubah" in booking.cancellation_reason
        assert AuditLog.query.filter_by(event="RENTAL_BOOKING_CANCELLED",
            object_type="rental_booking", object_id=booking_id).count() == 1
        notice = Notification.query.filter_by(recipient_user_id=supplier_user_id).first()
        assert notice is not None and "Jadwal proyek berubah" in notice.body
    client.post("/logout")
    client.post("/login", data={"email":"rental-buyer-cancel-supplier@company.test",
        "password":"correct-horse-battery-staple"})
    supplier_page = client.get("/supplier/rentals")
    assert supplier_page.status_code == 200
    assert b"Jadwal proyek berubah" in supplier_page.data




def test_cancelled_rental_cannot_have_handover_or_return_timestamp_at_database_level(client, app):
    with app.app_context():
        supplier = Company(name="PT Cancelled Rental Constraint Supplier",
            province="DKI Jakarta", city="Jakarta")
        buyer = Company(name="PT Cancelled Rental Constraint Buyer",
            province="DKI Jakarta", city="Jakarta")
        buyer_user = User(email="cancelled-rental-constraint@company.test",
            role="buyer", company=buyer)
        buyer_user.set_password("correct-horse-battery-staple")
        listing = Listing(company=supplier, listing_type="rental",
            title="Cancelled Rental Constraint Unit", category="Excavator",
            description="Unit", province="DKI Jakarta", city="Jakarta",
            stock_qty=1, status="published")
        db.session.add_all([supplier, buyer, buyer_user, listing])
        db.session.flush()
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.id,
            requested_by_user_id=buyer_user.id, start_date=date.today()+timedelta(days=2),
            end_date=date.today()+timedelta(days=4), quantity=1, status="cancelled",
            handover_at=app_module.utcnow())
        db.session.add(booking)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_buyer_cannot_cancel_rental_after_handover_even_before_scheduled_start(client, app):
    register(client, "supplier", "rental-buyer-handover-guard-supplier@company.test",
        "PT Buyer Handover Guard Supplier")
    register(client, "buyer", "rental-buyer-handover-guard@company.test",
        "PT Buyer Handover Guard Buyer")
    with app.app_context():
        supplier = User.query.filter_by(
            email="rental-buyer-handover-guard-supplier@company.test").one()
        buyer = User.query.filter_by(email="rental-buyer-handover-guard@company.test").one()
        supplier.company.verification_status = "verified"
        buyer.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Buyer Handover Guard Excavator", category="Excavator",
            description="Rental unit", province="Jawa Barat", city="Bekasi",
            stock_qty=1, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=7)
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start, end_date=start + timedelta(days=3),
            quantity=1, status="confirmed", daily_rate=Decimal("1800000"),
            handover_at=app_module.utcnow())
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id

    client.post("/logout")
    client.post("/login", data={"email": "rental-buyer-handover-guard@company.test",
        "password": "correct-horse-battery-staple"})
    response = client.post(f"/rental-bookings/{booking_id}/cancel", data={
        "cancellation_reason": "Proyek berubah."
    })
    assert response.status_code == 409
    with app.app_context():
        booking = db.session.get(RentalBooking, booking_id)
        assert booking.status == "confirmed"
        assert not booking.cancellation_reason  # Model default is an empty string; no cancellation reason was saved.



def test_supplier_cannot_cancel_rental_after_handover_or_start(client, app):
    register(client, "supplier", "rental-cancel-guard@company.test", "PT Rental Cancel Guard")
    register(client, "buyer", "rental-cancel-guard-buyer@company.test", "PT Rental Cancel Guard Buyer")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-cancel-guard@company.test").one()
        buyer = User.query.filter_by(email="rental-cancel-guard-buyer@company.test").one()
        supplier.company.verification_status = "verified"
        buyer.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Rental Guard Unit", category="Excavator", description="Rental unit",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=1, status="published")
        db.session.add(listing)
        db.session.flush()
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=date.today() + timedelta(days=1),
            end_date=date.today() + timedelta(days=3), quantity=1, status="confirmed",
            daily_rate=Decimal("2000000"), handover_at=app_module.utcnow())
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id
    client.post("/logout")
    client.post("/login", data={"email": "rental-cancel-guard@company.test",
        "password": "correct-horse-battery-staple"})
    response = client.post(f"/supplier/rentals/{booking_id}/decision", data={
        "decision": "cancel", "supplier_note": "Tidak jadi."
    })
    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(RentalBooking, booking_id).status == "confirmed"



def test_admin_company_verification_queue_is_paginated_and_only_shows_pending(client, app):
    with app.app_context():
        for index in range(51):
            db.session.add(Company(
                name=f"PT Pending Queue {index:02d}",
                province="DKI Jakarta", city="Jakarta",
                verification_status="pending",
            ))
        db.session.add(Company(
            name="PT Already Verified Queue",
            province="DKI Jakarta", city="Jakarta",
            verification_status="verified",
        ))
        db.session.commit()

    login = client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert login.status_code == 302

    first_page = client.get("/admin/verifications")
    assert first_page.status_code == 200
    assert b"51" in first_page.data
    assert b"PT Pending Queue 00" in first_page.data
    assert b"PT Pending Queue 49" in first_page.data
    assert b"PT Pending Queue 50" not in first_page.data
    assert b"PT Already Verified Queue" not in first_page.data
    assert b'href="/admin/verifications?page=2"' in first_page.data

    second_page = client.get("/admin/verifications?page=2")
    assert second_page.status_code == 200
    assert b"PT Pending Queue 50" in second_page.data
    assert b"PT Pending Queue 49" not in second_page.data
    assert b"Halaman 2 dari 2" in second_page.data

    invalid_page = client.get("/admin/verifications?page=999")
    assert invalid_page.status_code == 200
    assert b"Halaman 2 dari 2" in invalid_page.data


def test_company_verification_requires_admin_and_pending_status(client, app):
    register(client, "supplier", "verification-gate@company.test", "PT Verification Gate", verified=False)
    with app.app_context():
        supplier = User.query.filter_by(email="verification-gate@company.test").one()
        company_id = supplier.company_id
        assert supplier.company.verification_status == "pending"

    # A company owner cannot approve its own registration.
    self_approval = client.post(f"/admin/company/{company_id}/verify")
    assert self_approval.status_code == 403
    with app.app_context():
        assert db.session.get(Company, company_id).verification_status == "pending"

    client.post("/logout")
    admin_login = client.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert admin_login.status_code == 302
    approval = client.post(f"/admin/company/{company_id}/verify")
    assert approval.status_code == 302
    with app.app_context():
        company = db.session.get(Company, company_id)
        assert company.verification_status == "verified"
        assert AuditLog.query.filter_by(
            event="COMPANY_VERIFIED", object_id=company_id
        ).count() == 1
        approval_notice = Notification.query.filter_by(
            recipient_user_id=supplier.id,
            title="Perusahaan berhasil diverifikasi",
        ).one()
        assert "fitur marketplace" in approval_notice.body.lower()
        assert approval_notice.target_url == "/dashboard"
        approval_email = EmailOutbox.query.filter_by(
            subject="Perusahaan berhasil diverifikasi · AlatHub",
        ).one()
        assert approval_email.recipient_email == "verification-gate@company.test"
        assert "fitur marketplace" in approval_email.body.lower()
        assert "/dashboard" in approval_email.body
        assert approval_email.status == "pending"

    # A repeated approval cannot silently reprocess a non-pending company.
    repeated = client.post(f"/admin/company/{company_id}/verify")
    assert repeated.status_code == 409
    with app.app_context():
        assert db.session.get(Company, company_id).verification_status == "verified"


def test_unverified_company_dashboards_explain_verification_gate(client, app):
    register(client, "buyer", "pending-dashboard-buyer@company.test", "PT Pending Dashboard Buyer", verified=False)
    with app.app_context():
        buyer = User.query.filter_by(email="pending-dashboard-buyer@company.test").one()
        assert buyer.company.verification_status == "pending"
    buyer_dashboard = client.get("/dashboard")
    assert buyer_dashboard.status_code == 200
    assert b"Verifikasi perusahaan sedang diproses" in buyer_dashboard.data
    assert b'href="/buyer/rfq/new"' not in buyer_dashboard.data
    assert client.get("/buyer/rfq/new").status_code == 403

    client.post("/logout")
    register(client, "supplier", "pending-dashboard-supplier@company.test", "PT Pending Dashboard Supplier", verified=False)
    with app.app_context():
        supplier = User.query.filter_by(email="pending-dashboard-supplier@company.test").one()
        assert supplier.company.verification_status == "pending"
    supplier_dashboard = client.get("/dashboard")
    assert supplier_dashboard.status_code == 200
    assert b"Verifikasi perusahaan sedang diproses" in supplier_dashboard.data
    assert b'href="/supplier/listing/new"' not in supplier_dashboard.data
    assert client.get("/supplier/listing/new").status_code == 403


def test_demo_seed_preserves_existing_company_status_and_blocks_production(monkeypatch, app):
    from scripts.seed_demo import seed as seed_demo

    with app.app_context():
        demo_supplier = Company(
            name="PT Demo Alat", province="Kalimantan Timur", city="Balikpapan",
            verification_status="suspended",
        )
        db.session.add(demo_supplier)
        db.session.commit()
        company_id = demo_supplier.id

    monkeypatch.setenv("FLASK_ENV", "development")
    with pytest.raises(RuntimeError, match="Nama PT Demo Alat sudah digunakan perusahaan lain"):
        seed_demo(app)
    with app.app_context():
        assert db.session.get(Company, company_id).verification_status == "suspended"

    monkeypatch.setenv("FLASK_ENV", "production")
    with pytest.raises(RuntimeError, match="tidak boleh dijalankan pada environment production"):
        seed_demo(app)


def test_admin_order_cancellation_releases_inventory_and_notifies_both_companies(client, app):
    register(client, "buyer", "admin-cancel-buyer@company.test", "PT Admin Cancel Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="admin-cancel-buyer@company.test").one()
        supplier_company = Company(name="PT Admin Cancel Supplier", province="Jawa Barat",
            city="Bekasi", verification_status="verified")
        supplier = User(email="admin-cancel-supplier@company.test", role="supplier",
            company=supplier_company)
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Spare part order",
            category="Spare Part", description="Order spare part", quantity=2, unit="pcs",
            province="Jawa Barat", city="Bekasi")
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        rfq_item = RFQItem(rfq_id=rfq.id, position=1, description="Filter",
            quantity=2, unit="pcs")
        db.session.add(rfq_item)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        listing = Listing(company_id=supplier_company.id, listing_type="part",
            title="Admin Cancel Filter", category="Spare Part", description="Filter",
            province="Jawa Barat", city="Bekasi", stock_qty=0, status="published")
        db.session.add(listing)
        db.session.flush()
        quote_item = QuoteItem(quote_id=quote.id, rfq_item_id=rfq_item.id, position=1,
            description="Filter", quantity=2, unit="pcs", unit_price=100000,
            line_total=200000, listing_id=listing.id)
        db.session.add(quote_item)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id, status="created")
        db.session.add(order)
        db.session.flush()
        reservation = OrderInventoryReservation(order_id=order.id, quote_item_id=quote_item.id,
            listing_id=listing.id, quantity=2, status="reserved",
            expires_at=app_module.utcnow()+timedelta(hours=12))
        db.session.add(reservation)
        db.session.commit()
        order_id, listing_id, reservation_id = order.id, listing.id, reservation.id
        buyer_company_id, supplier_company_id = buyer.company_id, supplier_company.id

    admin = app.test_client()
    admin.post("/login", data={"email":"admin@alathub.test",
        "password":"admin-password-very-long"})
    response = admin.post(f"/orders/{order_id}/status", data={
        "status":"cancelled", "reason":"Pembatalan administratif untuk pemeriksaan."
    })
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == "cancelled"
        assert db.session.get(Listing, listing_id).stock_qty == 2
        assert db.session.get(OrderInventoryReservation, reservation_id).status == "released"
        for company_id in (buyer_company_id, supplier_company_id):
            assert Notification.query.filter_by(
                recipient_user_id=User.query.filter_by(company_id=company_id).first().id,
                title="Status order diperbarui",
            ).count() == 1
            recipient = User.query.filter_by(company_id=company_id).first()
            assert EmailOutbox.query.filter_by(
                recipient_email=recipient.email,
                subject=f"Status order berubah · AlatHub #{order_id}",
            ).count() == 1




def test_admin_cannot_cancel_order_with_delivery_record_without_stock_reservation(client, app):
    register(client, "buyer", "admin-nonstock-delivery-buyer@company.test",
        "PT Admin Nonstock Delivery Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="admin-nonstock-delivery-buyer@company.test").one()
        supplier = Company(name="PT Admin Nonstock Delivery Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Rental fulfillment order",
            category="Rental", description="Admin cancellation delivery guard",
            quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=2500000, lead_time="1 hari",
            valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        delivery = OrderDelivery(order_id=order.id, carrier="Armada proyek",
            tracking_reference="RENTAL-DELIVERY-GUARD", status="prepared",
            created_by_user_id=buyer.id)
        db.session.add(delivery)
        db.session.commit()
        order_id = order.id

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    response = admin.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Uji pembatalan order dengan pengiriman."
    })
    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"


def test_admin_cannot_cancel_stock_reserved_order_after_delivery_record_exists(client, app):
    register(client, "buyer", "admin-delivery-cancel-buyer@company.test",
        "PT Admin Delivery Cancel Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="admin-delivery-cancel-buyer@company.test").one()
        supplier = Company(name="PT Admin Delivery Cancel Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Delivered spare part order",
            category="Spare Part", description="Cancellation shipment guard",
            quantity=1, unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        rfq_item = RFQItem(rfq_id=rfq.id, position=1, description="Hydraulic Filter",
            quantity=1, unit="pcs")
        db.session.add(rfq_item)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=250000, lead_time="1 hari",
            valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        listing = Listing(company_id=supplier.id, listing_type="part",
            title="Delivery Guard Filter", category="Spare Part",
            description="Filter", province="DKI Jakarta", city="Jakarta",
            stock_qty=0, status="published")
        db.session.add(listing)
        db.session.flush()
        quote_item = QuoteItem(quote_id=quote.id, rfq_item_id=rfq_item.id,
            position=1, description="Hydraulic Filter", quantity=1, unit="pcs",
            unit_price=250000, line_total=250000, listing_id=listing.id)
        db.session.add(quote_item)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        reservation = OrderInventoryReservation(order_id=order.id,
            quote_item_id=quote_item.id, listing_id=listing.id, quantity=1,
            status="reserved")
        delivery = OrderDelivery(order_id=order.id, carrier="Kurir proyek",
            tracking_reference="TRACK-DELIVERY-GUARD", status="in_transit",
            created_by_user_id=buyer.id)
        db.session.add_all([reservation, delivery])
        db.session.commit()
        order_id, listing_id, reservation_id = order.id, listing.id, reservation.id

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    response = admin.post(f"/orders/{order_id}/status", data={
        "status": "cancelled", "reason": "Uji pembatalan administratif."
    })
    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"
        assert db.session.get(Listing, listing_id).stock_qty == 0
        assert db.session.get(OrderInventoryReservation, reservation_id).status == "reserved"



def test_manual_payment_cannot_be_verified_without_buyer_transfer_proof(client, app):
    register(client, "buyer", "proof-required@company.test", "PT Proof Required Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="proof-required@company.test").one()
        supplier = Company(name="PT Proof Required Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Proof required order",
            category="Spare Part", description="Manual transfer proof", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=125000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id)
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=125000, method="bank_transfer_manual",
            transaction_reference="PROOF-REQUIRED-001", status="submitted")
        db.session.add(payment)
        db.session.commit()
        payment_id = payment.id

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    response = admin_client.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Mutasi bank dicocokkan"
    })
    assert response.status_code == 409
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        assert payment.status == "submitted"
        assert payment.reviewed_at is None


def test_midtrans_checkout_timeout_retries_same_persisted_payment_attempt(client, app, monkeypatch):
    register(client, "buyer", "midtrans-retry@company.test", "PT Midtrans Retry Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-retry@company.test").one()
        supplier = Company(name="PT Midtrans Retry Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Midtrans retry order",
            category="Excavator", description="Retry provider timeout", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=2500000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id)
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    app.config["MIDTRANS_SERVER_KEY"] = "retry-test-secret"
    calls = []
    def flaky_checkout(**kwargs):
        assert not db.session().in_transaction()
        calls.append(kwargs["payment_id"])
        if len(calls) == 1:
            raise app_module.payment_gateway.PaymentGatewayError("Simulated provider timeout")
        return {
            "provider_order_id": f"AH-{order_id}-P{kwargs['payment_id']}",
            "redirect_url": "https://app.sandbox.midtrans.com/snap/v2/vtweb/retry-token",
            "mode": "sandbox", "token": "retry-token",
        }
    monkeypatch.setattr(app_module.payment_gateway, "create_snap_checkout", flaky_checkout)

    first = client.post(f"/orders/{order_id}/payments/midtrans")
    assert first.status_code == 503
    with app.app_context():
        payment = PaymentRecord.query.filter_by(order_id=order_id).one()
        payment_id = payment.id
        assert payment.status == "submitted"
        assert payment.provider_order_id == f"AH-{order_id}-P{payment_id}"
        assert payment.provider_redirect_url is None

    second = client.post(f"/orders/{order_id}/payments/midtrans")
    assert second.status_code == 303
    assert second.headers["Location"].endswith("/retry-token")
    assert calls == [payment_id, payment_id]
    with app.app_context():
        payments = PaymentRecord.query.filter_by(order_id=order_id).all()
        assert len(payments) == 1
        assert payments[0].id == payment_id
        assert payments[0].provider_redirect_url.endswith("/retry-token")



def test_email_outbox_duplicate_key_conflict_does_not_abort_business_transaction(app, monkeypatch):
    with app.app_context():
        company = Company(name="PT Outbox Race", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        member = User(email="outbox-race@company.test", role="buyer", company=company)
        member.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member])
        db.session.commit()

        original_query_class = EmailOutbox.query_class

        class ConcurrentMissQuery(original_query_class):
            def first(self):
                # Simulate two concurrent requests both missing the idempotency row.
                return None

        key = "b" * 64
        with monkeypatch.context() as patch:
            patch.setattr(EmailOutbox, "query_class", ConcurrentMissQuery)
            assert app_module._enqueue_email_once(key, member.email, "Subject", "Body") is True
            # The pre-insert SELECT again reports no row; the unique constraint
            # wins at flush and must roll back only the nested savepoint.
            assert app_module._enqueue_email_once(key, member.email, "Subject", "Body") is False

        db.session.add(AuditLog(actor_user_id=member.id, event="OUTBOX_DUPLICATE_TEST",
            object_type="email_outbox", object_id=0))
        db.session.commit()
        assert EmailOutbox.query.filter_by(idempotency_key=key).count() == 1
        assert AuditLog.query.filter_by(event="OUTBOX_DUPLICATE_TEST").count() == 1

def test_listing_photo_upload_rejects_additional_photos_at_cap(client, app):
    register(client, "supplier", "listing-photo-cap@company.test", "PT Listing Photo Cap")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-photo-cap@company.test").one()
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Photo cap listing", category="Spare Part", description="Cap test",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=1, status="paused")
        db.session.add(listing)
        db.session.flush()
        for number in range(5):
            db.session.add(ListingPhoto(listing_id=listing.id,
                storage_name=f"cap-photo-{number}.jpg", original_name=f"{number}.jpg",
                content_type="image/jpeg", size_bytes=10))
        db.session.commit()
        listing_id = listing.id

    response = client.post(f"/supplier/listing/{listing_id}/photos", data={
        "photos": (BytesIO(b"not-read-because-cap-is-reached"), "sixth.jpg"),
    }, content_type="multipart/form-data")
    assert response.status_code == 400
    with app.app_context():
        assert ListingPhoto.query.filter_by(listing_id=listing_id).count() == 5


def test_published_listing_photo_changes_require_admin_moderation(client, app, monkeypatch):
    register(client, "supplier", "published-photo-review@company.test", "PT Published Photo Review")
    with app.app_context():
        supplier = User.query.filter_by(email="published-photo-review@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Published photo review", category="Spare Part",
            description="Live listing photo moderation", province="DKI Jakarta",
            city="Jakarta", stock_qty=1, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    def unexpected_upload(*args, **kwargs):
        raise AssertionError("Published listing photo upload must stop before scanning or storage.")

    monkeypatch.setattr(app_module, "scan_upload", unexpected_upload)
    monkeypatch.setattr(app_module, "save_private_file", unexpected_upload)
    response = client.post(f"/supplier/listing/{listing_id}/photos", data={
        "photos": (BytesIO(b"\\x89PNG\\r\\n\\x1a\\nvalid image bytes"), "new-photo.png"),
    }, content_type="multipart/form-data")
    assert response.status_code == 409
    assert b"Jeda listing" in response.data
    with app.app_context():
        listing = db.session.get(Listing, listing_id)
        assert listing.status == "published"
        assert ListingPhoto.query.filter_by(listing_id=listing_id).count() == 0


def test_listing_photo_upload_rejects_contact_details_in_filename(client, app, monkeypatch):
    register(client, "supplier", "listing-photo-contact@company.test", "PT Listing Photo Contact")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-photo-contact@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Contact filename listing", category="Spare Part",
            description="Contact filename screening", province="DKI Jakarta",
            city="Jakarta", stock_qty=1, status="paused")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id
    monkeypatch.setattr(app_module, "scan_upload", lambda raw, config: None)
    monkeypatch.setattr(app_module, "save_private_file", lambda *args, **kwargs: None)
    response = client.post(f"/supplier/listing/{listing_id}/photos", data={
        "photos": (BytesIO(b"\\x89PNG\\r\\n\\x1a\\nvalid image bytes"), "sales@example.com.png"),
    }, content_type="multipart/form-data")
    assert response.status_code == 400
    with app.app_context():
        assert ListingPhoto.query.filter_by(listing_id=listing_id).count() == 0


def test_unverified_supplier_cannot_upload_listing_photos(client, app):
    register(client, "supplier", "unverified-photo-supplier@company.test", "PT Unverified Photo")
    with app.app_context():
        supplier = User.query.filter_by(email="unverified-photo-supplier@company.test").one()
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Unverified photo listing", category="Spare Part", description="Draft",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=1, status="pending")
        db.session.add(listing)
        supplier.company.verification_status = "pending"
        db.session.commit()
        listing_id = listing.id
        assert supplier.company.verification_status == "pending"

    response = client.post(f"/supplier/listing/{listing_id}/photos", data={
        "photos": (BytesIO(b"\x89PNG\r\n\x1a\nvalid image bytes"), "photo.png"),
    }, content_type="multipart/form-data")
    assert response.status_code == 409
    with app.app_context():
        assert ListingPhoto.query.filter_by(listing_id=listing_id).count() == 0


def test_deactivated_supplier_member_cannot_view_private_listing_photo_after_login(client, app, monkeypatch):
    register(client, "supplier", "private-photo-supplier@company.test", "PT Private Photo")
    with app.app_context():
        supplier = User.query.filter_by(email="private-photo-supplier@company.test").one()
        finance_member = User(
            email="private-photo-finance@company.test",
            role="supplier",
            company=supplier.company,
            company_role="finance",
            company_member_active=True,
        )
        finance_member.set_password("correct-horse-battery-staple")
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Private draft listing", category="Spare Part", description="Draft",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="paused")
        db.session.add_all([listing, finance_member])
        db.session.flush()
        photo = ListingPhoto(listing_id=listing.id, storage_name="private-photo-object.jpg",
            original_name="draft.jpg", content_type="image/jpeg", size_bytes=3)
        db.session.add(photo)
        db.session.commit()
        listing_id, photo_id, supplier_id = listing.id, photo.id, supplier.id

    monkeypatch.setattr(app_module, "read_private_file", lambda storage_name, config: b"jpg")
    login = client.post("/login", data={
        "email": "private-photo-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    private_response = client.get(f"/listing-photos/{photo_id}")
    assert private_response.status_code == 200
    assert private_response.headers["Cache-Control"] == "private, no-store"

    # Finance-only membership is not authorized to view private draft assets.
    client.post("/logout")
    finance_login = client.post("/login", data={
        "email": "private-photo-finance@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert finance_login.status_code == 302
    assert client.get(f"/listing-photos/{photo_id}").status_code == 403
    client.post("/logout")
    client.post("/login", data={
        "email": "private-photo-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })

    # Verification loss must revoke private photo reads even while the
    # supplier's membership and authenticated session remain active.
    with app.app_context():
        member = db.session.get(User, supplier_id)
        member.company.verification_status = "pending"
        db.session.commit()
    assert client.get(f"/listing-photos/{photo_id}").status_code == 404

    # Restore verification, then separately exercise stale-session membership revocation.
    with app.app_context():
        member = db.session.get(User, supplier_id)
        member.company.verification_status = "verified"
        db.session.commit()
        member.company_member_active = False
        db.session.commit()
    assert client.get(f"/listing-photos/{photo_id}").status_code == 404


def test_published_verified_listing_photo_remains_public(client, app, monkeypatch):
    register(client, "supplier", "public-photo-supplier@company.test", "PT Public Photo")
    with app.app_context():
        supplier = User.query.filter_by(email="public-photo-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="Published listing", category="Spare Part", description="Published",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.flush()
        photo = ListingPhoto(listing_id=listing.id, storage_name="public-photo-object.jpg",
            original_name="public.jpg", content_type="image/jpeg", size_bytes=3)
        db.session.add(photo)
        db.session.commit()
        photo_id = photo.id
    monkeypatch.setattr(app_module, "read_private_file", lambda storage_name, config: b"jpg")
    response = client.get(f"/listing-photos/{photo_id}")
    assert response.status_code == 200
    assert response.data == b"jpg"
    assert response.headers["Cache-Control"] == "public, max-age=300"


def test_company_admin_cannot_invite_peer_admin(client, app):
    import re

    register(client, "buyer", "owner-invite-admin@company.test", "PT Owner Invite Admin")
    owner_invite = client.post("/company/team/invite", data={
        "email": "first-company-admin@company.test", "company_role": "admin",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        owner_invite.get_data(as_text=True),
    )
    assert match

    admin_client = app.test_client()
    accepted = admin_client.post(
        f"/company/invitation/{match.group(1)}",
        data={"password": "company-admin-password-long"},
    )
    assert accepted.status_code == 302

    admin_client.get("/logout")
    login = admin_client.post("/login", data={
        "email": "first-company-admin@company.test",
        "password": "company-admin-password-long",
    })
    assert login.status_code == 302

    denied = admin_client.post("/company/team/invite", data={
        "email": "second-company-admin@company.test", "company_role": "admin",
    })
    assert denied.status_code == 403
    with app.app_context():
        assert CompanyInvitation.query.filter_by(
            email="second-company-admin@company.test"
        ).count() == 0


def test_legacy_admin_invitation_from_company_admin_is_revoked_on_acceptance(client, app):
    import re
    import hashlib

    register(client, "buyer", "legacy-owner@company.test", "PT Legacy Invitation")
    owner_invite = client.post("/company/team/invite", data={
        "email": "legacy-admin@company.test", "company_role": "admin",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        owner_invite.get_data(as_text=True),
    )
    assert match
    admin_client = app.test_client()
    assert admin_client.post(
        f"/company/invitation/{match.group(1)}",
        data={"password": "legacy-admin-password-long"},
    ).status_code == 302

    legacy_token = "legacy-admin-grant-created-before-policy-change"
    with app.app_context():
        admin = User.query.filter_by(email="legacy-admin@company.test").one()
        invitation = CompanyInvitation(
            company_id=admin.company_id,
            invited_by_user_id=admin.id,
            email="legacy-second-admin@company.test",
            company_role="admin",
            token_hash=hashlib.sha256(legacy_token.encode("utf-8")).hexdigest(),
            expires_at=app_module.utcnow() + app_module.timedelta(days=2),
        )
        db.session.add(invitation)
        db.session.commit()
        invitation_id = invitation.id

    invitee = app.test_client()
    response = invitee.post(
        f"/company/invitation/{legacy_token}",
        data={"password": "legacy-invitee-password-long"},
    )
    assert response.status_code == 404
    with app.app_context():
        invitation = db.session.get(CompanyInvitation, invitation_id)
        assert invitation.status == "revoked"
        assert User.query.filter_by(email="legacy-second-admin@company.test").first() is None
        assert AuditLog.query.filter_by(
            event="COMPANY_INVITATION_REVOKED",
            object_id=invitation_id,
        ).count() == 1


def test_registration_rejects_password_over_maximum_length(client, app):
    response = client.post("/register", data={
        "company_name": "PT Password Bound",
        "email": "password-bound@company.test",
        "password": "x" * (app_module.MAX_PASSWORD_LENGTH + 1),
        "role": "buyer",
        "province": "DKI Jakarta",
        "city": "Jakarta",
    }, follow_redirects=True)
    assert "Password maksimal" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(email="password-bound@company.test").first() is None


def test_login_rejects_oversized_password_without_authenticating(client, app):
    register(client, "buyer", "oversized-login@company.test", "PT Oversized Login")
    client.post("/logout")
    response = client.post("/login", data={
        "email": "oversized-login@company.test",
        "password": "x" * (app_module.MAX_PASSWORD_LENGTH + 1),
    })
    assert response.status_code == 200
    assert "Email atau password tidak valid." in response.get_data(as_text=True)
    assert b"Dashboard" not in response.data


def test_company_invitation_rejects_password_over_maximum_length(client, app):
    import re
    register(client, "buyer", "bounded-inviter@company.test", "PT Bounded Invitation")
    created = client.post("/company/team/invite", data={
        "email": "bounded-invitee@company.test", "company_role": "staff",
    }, follow_redirects=True)
    match = re.search(r"http://localhost/company/invitation/([A-Za-z0-9_-]+)", created.get_data(as_text=True))
    assert match
    invitee = app.test_client()
    response = invitee.post(f"/company/invitation/{match.group(1)}",
        data={"password": "x" * (app_module.MAX_PASSWORD_LENGTH + 1)}, follow_redirects=True)
    assert "Password maksimal" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(email="bounded-invitee@company.test").first() is None
        invitation = CompanyInvitation.query.filter_by(email="bounded-invitee@company.test").one()
        assert invitation.status == "pending"


def test_password_reset_uses_single_use_hashed_token_and_transactional_outbox(client, app):
    import re

    register(client, "buyer", "reset-account@company.test", "PT Reset Account")
    client.post("/logout")
    concurrent_session = app.test_client()
    concurrent_login = concurrent_session.post("/login", data={
        "email": "reset-account@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert concurrent_login.status_code == 302
    requested = client.post("/password-reset", data={
        "email": "reset-account@company.test",
    }, follow_redirects=True)
    assert requested.status_code == 200
    assert "Jika email terdaftar dan akun aktif" in requested.get_data(as_text=True)

    with app.app_context():
        queued = EmailOutbox.query.filter_by(
            recipient_email="reset-account@company.test",
            subject="Atur ulang password AlatHub",
        ).one()
        token_match = re.search(r"/password-reset/([A-Za-z0-9_-]+)", queued.body)
        assert token_match
        raw_token = token_match.group(1)
        token_hash = app_module.hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        token_row = PasswordResetToken.query.filter_by(token_hash=token_hash).one()
        assert raw_token not in token_row.token_hash
        assert token_row.used_at is None
        assert token_row.expires_at is not None

    reset_url = f"/password-reset/{raw_token}"
    assert client.get(reset_url).status_code == 200
    invalid = client.post(reset_url, data={"password": "short"})
    assert invalid.status_code == 200
    assert "Password minimal 12 karakter" in invalid.get_data(as_text=True)
    invalid_long = client.post(reset_url, data={
        "password": "x" * (app_module.MAX_PASSWORD_LENGTH + 1),
    })
    assert "Password maksimal" in invalid_long.get_data(as_text=True)
    assert client.get(reset_url).status_code == 200

    changed = client.post(reset_url, data={
        "password": "a-new-secure-password-2026",
    }, follow_redirects=True)
    assert changed.status_code == 200
    assert "Password berhasil diperbarui" in changed.get_data(as_text=True)
    assert client.get(reset_url).status_code == 404
    # A reset invalidates other browser sessions for the same account.
    stale_session_response = concurrent_session.get("/dashboard")
    assert stale_session_response.status_code == 302
    assert "/login" in stale_session_response.headers["Location"]

    login = client.post("/login", data={
        "email": "reset-account@company.test",
        "password": "a-new-secure-password-2026",
    }, follow_redirects=True)
    assert login.status_code == 200
    assert b"Dashboard Buyer" in login.data


def test_password_reset_uses_canonical_public_origin_not_request_host(client, app):
    import re

    app.config["PUBLIC_BASE_URL"] = "https://market.alathub.id"
    register(client, "buyer", "canonical-reset@company.test", "PT Canonical Reset")
    client.post("/logout")
    response = client.post(
        "/password-reset",
        data={"email": "canonical-reset@company.test"},
        headers={"Host": "attacker.example"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        queued = EmailOutbox.query.filter_by(
            recipient_email="canonical-reset@company.test",
            subject="Atur ulang password AlatHub",
        ).one()
        match = re.search(r"https://market\.alathub\.id/password-reset/[A-Za-z0-9_-]+", queued.body)
        assert match
        assert "attacker.example" not in queued.body


def test_password_reset_request_does_not_disclose_unknown_email(client, app):
    unknown = client.post("/password-reset", data={
        "email": "not-registered@company.test",
    }, follow_redirects=True)
    assert unknown.status_code == 200
    assert "Jika email terdaftar dan akun aktif" in unknown.get_data(as_text=True)
    with app.app_context():
        assert EmailOutbox.query.filter_by(
            recipient_email="not-registered@company.test"
        ).count() == 0


def test_password_reset_expired_token_is_rejected(client, app):
    import re
    from datetime import timedelta

    register(client, "buyer", "expired-reset@company.test", "PT Expired Reset")
    client.post("/logout")
    client.post("/password-reset", data={"email": "expired-reset@company.test"})
    with app.app_context():
        queued = EmailOutbox.query.filter_by(
            recipient_email="expired-reset@company.test",
            subject="Atur ulang password AlatHub",
        ).one()
        token = re.search(r"/password-reset/([A-Za-z0-9_-]+)", queued.body).group(1)
        token_hash = app_module.hashlib.sha256(token.encode("utf-8")).hexdigest()
        reset = PasswordResetToken.query.filter_by(token_hash=token_hash).one()
        reset.expires_at = app_module.utcnow() - timedelta(minutes=1)
        db.session.commit()
    assert client.get(f"/password-reset/{token}").status_code == 404



def test_password_reset_pages_are_not_cached_or_used_as_referrers(client):
    response = client.get("/password-reset")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store, private"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_new_password_reset_request_revokes_previous_token(client, app):
    import re

    register(client, "buyer", "rotating-reset@company.test", "PT Rotating Reset")
    client.post("/logout")
    client.post("/password-reset", data={"email": "rotating-reset@company.test"})
    with app.app_context():
        first_email = EmailOutbox.query.filter_by(
            recipient_email="rotating-reset@company.test",
            subject="Atur ulang password AlatHub",
        ).order_by(EmailOutbox.id.asc()).first()
        first_token = re.search(r"/password-reset/([A-Za-z0-9_-]+)", first_email.body).group(1)

    client.post("/password-reset", data={"email": "rotating-reset@company.test"})
    assert client.get(f"/password-reset/{first_token}").status_code == 404
    with app.app_context():
        rows = PasswordResetToken.query.join(User).filter(
            User.email == "rotating-reset@company.test"
        ).order_by(PasswordResetToken.id.asc()).all()
        assert len(rows) == 2
        assert all(row.used_at is not None for row in rows[:-1])
        assert rows[-1].used_at is None



def test_platform_admin_cannot_use_company_owner_membership_permissions(client, app):
    register(client, "buyer", "platform-admin-tenant-guard@company.test",
        "PT Platform Admin Tenant Guard")
    with app.app_context():
        admin = User.query.filter_by(
            email="platform-admin-tenant-guard@company.test"
        ).one()
        admin.role = "admin"
        # Admin bootstrap defaults company_role to owner. That label must not
        # grant tenant-owner capabilities to a platform administrator.
        admin.company_role = "owner"
        admin.company.verification_status = "verified"
        supplier_company = Company(name="PT Tenant Guard Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=admin.company_id, title="Tenant guard RFQ",
            category="Excavator", description="Private RFQ thread", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000000, lead_time="2 hari",
            valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=admin.company_id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.commit()
        rfq_id, order_id = rfq.id, order.id

    # Platform admins must not read or mutate tenant membership, RFQ or dispute
    # workflows even if a company_id and owner label are present on the account.
    assert client.get("/company/team").status_code == 403
    assert client.get(f"/rfq/{rfq_id}/messages").status_code == 403
    assert client.post(f"/rfq/{rfq_id}/messages", data={
        "body": "Pesan tenant yang tidak boleh dikirim."
    }).status_code == 403
    assert client.get(f"/orders/{order_id}/dispute").status_code == 404
    assert client.post(f"/orders/{order_id}/dispute", data={
        "category": "other", "description": "Aksi tenant yang tidak boleh dilakukan."
    }).status_code == 404

    denied = client.post("/company/team/invite", data={
        "email": "must-not-be-invited@company.test",
        "company_role": "staff",
    })
    assert denied.status_code == 403
    with app.app_context():
        assert CompanyInvitation.query.filter_by(
            email="must-not-be-invited@company.test"
        ).count() == 0


def test_mismatched_tenant_role_cannot_access_other_side_order_or_rfq(client, app):
    buyer_client = app.test_client()
    supplier_client = app.test_client()
    register(buyer_client, "buyer", "tenant-role-buyer@company.test",
        "PT Tenant Role Buyer")
    register(supplier_client, "supplier", "tenant-role-supplier@company.test",
        "PT Tenant Role Supplier")

    with app.app_context():
        buyer = User.query.filter_by(email="tenant-role-buyer@company.test").one()
        supplier = User.query.filter_by(email="tenant-role-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ role-boundary",
            category="Excavator", description="Private buyer RFQ", quantity=1,
            unit="unit", province="Kalimantan Timur", city="Balikpapan")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=1000000, lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.company_id)
        db.session.add(order)
        db.session.flush()
        dispute = Dispute(order_id=order.id, opened_by_user_id=buyer.id,
            category="other", description="Private dispute")
        db.session.add(dispute)
        rental_listing = Listing(company_id=supplier.company_id,
            title="Tenant boundary rental unit", listing_type="rental",
            category="Excavator", description="Private rental evidence fixture",
            province="DKI Jakarta", city="Jakarta", stock_qty=1, status="published")
        db.session.add(rental_listing)
        db.session.flush()
        rental_booking = RentalBooking(listing_id=rental_listing.id,
            buyer_company_id=buyer.company_id, requested_by_user_id=buyer.id,
            start_date=date.today() + timedelta(days=1),
            end_date=date.today() + timedelta(days=2), quantity=1,
            status="confirmed", daily_rate=Decimal("2000000"), handover_at=app_module.utcnow())
        db.session.add(rental_booking)
        db.session.flush()
        rental_evidence = RentalEvidence(
            rental_booking_id=rental_booking.id, uploaded_by_user_id=supplier.id,
            evidence_type="handover", storage_name=("a" * 48) + ".pdf",
            original_name="private-handover.pdf", content_type="application/pdf",
            size_bytes=128,
        )
        db.session.add(rental_evidence)
        db.session.flush()
        # Simulate an inconsistent/legacy account role: the account still
        # belongs to the supplier tenant but now carries the buyer platform role.
        supplier.role = "buyer"
        db.session.commit()
        rfq_id, order_id, dispute_id, rental_booking_id, rental_evidence_id = (
            rfq.id, order.id, dispute.id, rental_booking.id, rental_evidence.id
        )

    assert supplier_client.get(f"/rfq/{rfq_id}/messages").status_code == 404
    assert supplier_client.get(f"/orders/{order_id}").status_code == 404
    assert supplier_client.get(f"/orders/{order_id}/invoice").status_code == 404
    assert supplier_client.get(f"/orders/{order_id}/dispute").status_code == 404
    assert supplier_client.get(f"/orders/{order_id}/warranty").status_code == 404
    assert supplier_client.post(f"/rental-bookings/{rental_booking_id}/evidence", data={
        "evidence_type": "handover",
    }).status_code == 404
    assert supplier_client.get(f"/rental-evidence/{rental_evidence_id}").status_code == 404
    assert supplier_client.post(f"/orders/{order_id}/warranty", data={
        "action": "supplier_response",
        "claim_id": "1",
        "status": "under_review",
        "resolution": "Akun dengan role buyer tidak boleh bertindak sebagai supplier.",
    }).status_code == 404
    assert supplier_client.post(f"/orders/{order_id}/messages", data={
        "body": "Tidak boleh menulis sebagai buyer pada tenant supplier."
    }).status_code == 404
    assert supplier_client.post(f"/orders/{order_id}/dispute", data={
        "category": "other", "description": "Tidak boleh membuka sengketa sebagai buyer."
    }).status_code == 404
    assert supplier_client.post(f"/disputes/{dispute_id}/messages", data={
        "body": "Tidak boleh membalas sengketa sebagai buyer pada tenant supplier."
    }).status_code == 404



@pytest.mark.parametrize("eligibility_change", ["listing_unpublished", "province_coverage_removed"])
def test_quote_award_rechecks_current_supplier_marketplace_eligibility(client, app, eligibility_change):
    register(client, "buyer", f"award-eligibility-buyer-{eligibility_change}@company.test",
        "PT Award Eligibility Buyer")
    register(client, "supplier", f"award-eligibility-supplier-{eligibility_change}@company.test",
        "PT Award Eligibility Supplier")
    with app.app_context():
        buyer = User.query.filter_by(
            email=f"award-eligibility-buyer-{eligibility_change}@company.test"
        ).one()
        supplier = User.query.filter_by(
            email=f"award-eligibility-supplier-{eligibility_change}@company.test"
        ).one()
        buyer.company.province = "DKI Jakarta"
        buyer.company.city = "Jakarta"
        buyer.company.verification_status = "verified"
        supplier.company.province = "Jawa Barat"
        supplier.company.city = "Bekasi"
        supplier.company.verification_status = "verified"
        service_area = CompanyServiceArea(
            company_id=supplier.company_id, province="DKI Jakarta"
        )
        listing = Listing(
            company_id=supplier.company_id, listing_type="equipment",
            title="Excavator 20 Ton", category="Excavator",
            description="Unit untuk proyek buyer", province="Jawa Barat",
            city="Bekasi", stock_qty=1, status="published",
        )
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Excavator Jakarta",
            category="Excavator", description="Kebutuhan excavator",
            quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta",
        )
        db.session.add_all([service_area, listing, rfq])
        db.session.flush()
        rfq_item = RFQItem(
            rfq_id=rfq.id, position=1, description="Excavator 20 Ton",
            quantity=1, unit="unit",
        )
        db.session.add(rfq_item)
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=250000000, lead_time="7 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        db.session.add(QuoteItem(
            quote_id=quote.id, rfq_item_id=rfq_item.id, position=1,
            description=rfq_item.description, quantity=1, unit="unit",
            unit_price=250000000, line_total=250000000,
        ))
        if eligibility_change == "listing_unpublished":
            listing.status = "pending_review"
        db.session.commit()
        quote_id, rfq_id = quote.id, rfq.id
        supplier_id = supplier.id

    if eligibility_change == "province_coverage_removed":
        supplier_client = app.test_client()
        supplier_client.post("/login", data={
            "email": f"award-eligibility-supplier-{eligibility_change}@company.test",
            "password": "correct-horse-battery-staple",
        })
        changed = supplier_client.post("/supplier/service-areas", data={"provinces": ""})
        assert changed.status_code == 302
        with app.app_context():
            assert CompanyServiceArea.query.filter_by(
                company_id=db.session.get(User, supplier_id).company_id,
                province="DKI Jakarta",
            ).count() == 0

    client.post("/login", data={
        "email": f"award-eligibility-buyer-{eligibility_change}@company.test",
        "password": "correct-horse-battery-staple",
    })
    response = client.post(f"/buyer/quote/{quote_id}/accept")
    assert response.status_code == 409
    with app.app_context():
        assert Order.query.filter_by(rfq_id=rfq_id).count() == 0
        assert db.session.get(RFQ, rfq_id).status == "open"
        assert db.session.get(Quote, quote_id).status == "submitted"



@pytest.mark.parametrize(
    ("record_type", "amount"),
    [(PaymentRecord, Decimal("0.00")), (PaymentRecord, Decimal("-1.00")),
     (PaymentRefund, Decimal("0.00")), (PaymentRefund, Decimal("-1.00"))],
)
def test_payment_and_refund_amounts_must_be_positive_at_database_layer(app, record_type, amount):
    with app.app_context():
        buyer_company = Company(name="PT Positive Amount Buyer", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Positive Amount Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        buyer = User(email="positive-amount-buyer@company.test", role="buyer",
            company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer_company.id, title="Positive amount guard",
            category="Spare Part", description="Database constraint test",
            quantity=1, unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=1000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()
        if record_type is PaymentRecord:
            invalid_record = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
                amount=amount, transaction_reference=f"INVALID-PAYMENT-{amount}")
        else:
            payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
                amount=Decimal("1000.00"), transaction_reference="POSITIVE-REFUND-PAYMENT",
                status="verified")
            db.session.add(payment)
            db.session.flush()
            invalid_record = PaymentRefund(payment_id=payment.id, recorded_by_user_id=buyer.id,
                amount=amount, transaction_reference=f"INVALID-REFUND-{amount}",
                admin_note="Constraint test")
        db.session.add(invalid_record)
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()


@pytest.mark.parametrize(
    ("price_field", "invalid_value"),
    [
        ("mobilization_fee", Decimal("-0.01")),
        ("demobilization_fee", Decimal("-0.01")),
        ("daily_rate", Decimal("0.00")),
        ("daily_rate", Decimal("-1.00")),
        ("overtime_hourly_rate", Decimal("-0.01")),
    ],
)
def test_rental_booking_rejects_invalid_price_values_at_database_layer(
    app, price_field, invalid_value
):
    with app.app_context():
        buyer_company = Company(name="PT Rental Price Guard Buyer",
            province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Rental Price Guard Supplier",
            province="DKI Jakarta", city="Jakarta")
        buyer = User(email="rental-price-guard-buyer@company.test",
            role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        listing = Listing(company=supplier_company,
            title="Rental price constraint unit", listing_type="rental",
            category="Excavator", description="Constraint fixture",
            province="DKI Jakarta", city="Jakarta", stock_qty=1,
            status="published")
        db.session.add_all([buyer_company, supplier_company, buyer, listing])
        db.session.flush()
        values = {
            "listing_id": listing.id,
            "buyer_company_id": buyer_company.id,
            "requested_by_user_id": buyer.id,
            "start_date": date.today() + timedelta(days=2),
            "end_date": date.today() + timedelta(days=3),
            "quantity": 1,
            "status": "requested",
            "mobilization_fee": Decimal("0.00"),
            "demobilization_fee": Decimal("0.00"),
            "daily_rate": None,
            "overtime_hourly_rate": None,
        }
        values[price_field] = invalid_value
        db.session.add(RentalBooking(**values))
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()



def test_confirmed_rental_booking_requires_agreed_positive_rate_at_database_layer(app):
    with app.app_context():
        buyer_company = Company(name="PT Confirmed Rate Guard Buyer",
            province="DKI Jakarta", city="Jakarta")
        supplier_company = Company(name="PT Confirmed Rate Guard Supplier",
            province="DKI Jakarta", city="Jakarta")
        buyer = User(email="confirmed-rate-guard-buyer@company.test",
            role="buyer", company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        listing = Listing(company=supplier_company,
            title="Confirmed rate guard unit", listing_type="rental",
            category="Excavator", description="Constraint fixture",
            province="DKI Jakarta", city="Jakarta", stock_qty=1,
            status="published")
        db.session.add_all([buyer_company, supplier_company, buyer, listing])
        db.session.flush()
        booking = RentalBooking(listing_id=listing.id,
            buyer_company_id=buyer_company.id, requested_by_user_id=buyer.id,
            start_date=date.today() + timedelta(days=2),
            end_date=date.today() + timedelta(days=3), quantity=1,
            status="confirmed", daily_rate=None)
        db.session.add(booking)
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()


def test_stock_reserved_spare_part_order_cannot_complete_without_delivery_and_receipt(client, app):
    register(client, "buyer", "stock-completion-buyer@company.test", "PT Stock Completion Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="stock-completion-buyer@company.test").one()
        supplier = Company(name="PT Stock Completion Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        listing = Listing(company=supplier, listing_type="part", title="Hydraulic Filter",
            category="Filter", description="Spare part", province="DKI Jakarta",
            city="Jakarta", stock_qty=8, status="published")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Hydraulic filter order",
            category="Spare part", description="Filter for excavator", quantity=2,
            unit="pcs", province="DKI Jakarta", city="Jakarta", status="awarded")
        db.session.add_all([supplier, listing, rfq])
        db.session.flush()
        rfq_item = RFQItem(rfq_id=rfq.id, position=1, description="Hydraulic Filter",
            quantity=2, unit="pcs")
        db.session.add(rfq_item)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=500000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7),
            status="accepted")
        db.session.add(quote)
        db.session.flush()
        quote_item = QuoteItem(quote_id=quote.id, rfq_item_id=rfq_item.id, position=1,
            description="Hydraulic Filter", quantity=2, unit="pcs", unit_price=500000,
            line_total=1000000, listing_id=listing.id)
        db.session.add(quote_item)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="in_progress")
        db.session.add(order)
        db.session.flush()
        db.session.add_all([
            OrderInventoryReservation(order_id=order.id, quote_item_id=quote_item.id,
                listing_id=listing.id, quantity=2, status="reserved"),
            PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
                amount=1000000, transaction_reference="TRX-STOCK-COMPLETION-001",
                status="verified"),
        ])
        db.session.commit()
        order_id = order.id

    response = client.post(f"/orders/{order_id}/status", data={"status": "completed"})
    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"


def test_admin_dashboard_displays_company_verification_decision_provenance(client, app):
    register(client, "buyer", "provenance@company.test", "PT Provenance", verified=False)
    with app.app_context():
        company_id = User.query.filter_by(email="provenance@company.test").one().company_id
    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })
    approved = admin_client.post(f"/admin/company/{company_id}/verify")
    assert approved.status_code == 302
    with app.app_context():
        admin_user = User.query.filter_by(email="admin@alathub.test").one()
        db.session.add_all([
            AuditLog(
                actor_user_id=admin_user.id, event="COMPANY_SUSPENDED",
                object_type="company", object_id=company_id,
                details=f"Historical verification decision {index}",
                created_at=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=index),
            )
            for index in range(40)
        ])
        db.session.commit()
    dashboard = admin_client.get("/admin")
    assert dashboard.status_code == 200
    assert b"COMPANY_VERIFIED" in dashboard.data
    assert b"admin@alathub.test" in dashboard.data
    with app.app_context():
        company = db.session.get(Company, company_id)
        assert company.verification_status == "verified"
        assert AuditLog.query.filter_by(
            event="COMPANY_VERIFIED", object_id=company_id
        ).count() == 1


def test_company_restore_preserves_rejected_compliance_state_and_member_lock(client, app):
    register(client, "supplier", "rejected-restore@company.test", "PT Rejected Restore", verified=False)
    with app.app_context():
        member = User.query.filter_by(email="rejected-restore@company.test").one()
        company_id = member.company_id

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert admin.post(f"/admin/company/{company_id}/reject", data={
        "reason": "Dokumen legal belum memenuhi persyaratan",
    }).status_code == 302
    assert admin.post(f"/admin/company/{company_id}/suspend", data={
        "reason": "Pemeriksaan lanjutan",
    }).status_code == 302
    assert admin.post(f"/admin/company/{company_id}/restore").status_code == 302

    with app.app_context():
        member = User.query.filter_by(email="rejected-restore@company.test").one()
        assert member.company.verification_status == "rejected"
        assert member.company.suspended_from_status is None
        # Company restoration must not turn rejected registration into an
        # approved marketplace tenant or reactivate its login.
        assert member.is_active is False
        restored = AuditLog.query.filter_by(
            event="COMPANY_RESTORED", object_id=company_id,
        ).one()
        assert "rejected" in restored.details


def test_admin_dashboard_distinguishes_platform_account_and_company_membership_status(client, app):
    register(client, "buyer", "admin-account-disabled@company.test", "PT Admin Member Status")
    with app.app_context():
        disabled_by_platform = User.query.filter_by(
            email="admin-account-disabled@company.test"
        ).one()
        company = disabled_by_platform.company
        company.verification_status = "verified"
        disabled_by_platform.is_active = False
        membership_disabled = User(
            email="admin-membership-disabled@company.test",
            role="buyer",
            company=company,
            company_member_active=False,
        )
        membership_disabled.set_password("correct-horse-battery-staple")
        db.session.add(membership_disabled)
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    response = admin.get("/admin")
    assert response.status_code == 200
    assert b"Nonaktif oleh AlatHub (akun)" in response.data
    assert b"Nonaktif oleh pengelola perusahaan (keanggotaan)" in response.data
    assert b"Ditangguhkan AlatHub/perusahaan" not in response.data



def test_company_restore_does_not_reenable_company_managed_membership(client, app):
    register(client, "buyer", "company-managed-lock@company.test", "PT Membership Lock")
    with app.app_context():
        member = User.query.filter_by(email="company-managed-lock@company.test").one()
        company = member.company
        company.verification_status = "verified"
        member.company_member_active = False
        # Populate a realistic member set with account-history rows. Company
        # restoration must resolve each member's latest platform action in a
        # bounded query, while preserving the latest-event precedence.
        members = [
            User(email=f"company-restore-bulk-{index}@company.test",
                role="buyer", company=company)
            for index in range(12)
        ]
        for extra_member in members:
            extra_member.set_password("correct-horse-battery-staple")
        db.session.add_all(members)
        db.session.flush()
        event_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
        db.session.add_all([
            AuditLog(event="USER_ACCOUNT_RESTORED", object_type="user",
                object_id=members[0].id, created_at=event_time),
            # Same timestamp: the larger audit ID is the latest event.
            AuditLog(event="USER_ACCOUNT_SUSPENDED", object_type="user",
                object_id=members[0].id, created_at=event_time),
            *[
                AuditLog(event="USER_ACCOUNT_RESTORED", object_type="user",
                    object_id=extra_member.id, created_at=event_time)
                for extra_member in members[1:]
            ],
        ])
        db.session.commit()
        company_id = company.id
        suspended_member_id = members[0].id
        restored_member_ids = [row.id for row in members[1:]]

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    assert admin.post(f"/admin/company/{company_id}/suspend", data={
        "reason": "Audit akses anggota",
    }).status_code == 302
    assert admin.post(f"/admin/company/{company_id}/restore").status_code == 302

    with app.app_context():
        member = User.query.filter_by(email="company-managed-lock@company.test").one()
        assert member.company.verification_status == "verified"
        assert member.is_active is True
        # Platform restoration must not override the separate company-level
        # membership decision made by the company's own administrator.
        assert member.company_member_active is False
        # The latest individual platform suspension remains authoritative;
        # later-ID tie-breaking is deterministic even at identical timestamps.
        assert db.session.get(User, suspended_member_id).is_active is False
        assert all(db.session.get(User, user_id).is_active for user_id in restored_member_ids)



def test_admin_company_control_center_paginates_without_dropping_search_filters(client, app):
    register(client, "buyer", "admin-pagination@company.test", "PT Admin Pagination Seed")
    with app.app_context():
        db.session.add_all([
            Company(name=f"PT Pagination {number:02d}", province="DKI Jakarta",
                city="Jakarta", verification_status="pending")
            for number in range(1, 52)
        ])
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    first_page = admin.get("/admin?company_status=pending&company_page=1")
    second_page = admin.get("/admin?company_status=pending&company_page=2")

    assert first_page.status_code == 200
    assert second_page.status_code == 200
    assert b"Halaman 1 dari 2" in first_page.data
    assert b"Halaman 2 dari 2" in second_page.data
    assert b"PT Pagination 51" in first_page.data
    assert b"PT Pagination 01" in second_page.data
    assert b"company_status=pending" in first_page.data
    assert b"company_status=pending" in second_page.data


def test_admin_listing_review_queue_paginates_and_preserves_filters(client, app):
    register(client, "supplier", "admin-listing-pagination@company.test", "PT Listing Pagination")
    with app.app_context():
        supplier = User.query.filter_by(email="admin-listing-pagination@company.test").one()
        db.session.add_all([
            Listing(company_id=supplier.company_id, listing_type="part",
                title=f"Spare Part Pagination {number:02d}", category="Spare Part",
                description="Seed listing untuk uji pagination admin.",
                province="DKI Jakarta", city="Jakarta", status="pending_review")
            for number in range(1, 52)
        ])
        db.session.commit()

    admin = app.test_client()
    admin.post("/login", data={
        "email": "admin@alathub.test",
        "password": "admin-password-very-long",
    })
    first_page = admin.get("/admin?listing_status=pending_review&listing_page=1")
    second_page = admin.get("/admin?listing_status=pending_review&listing_page=2")

    assert first_page.status_code == 200
    assert second_page.status_code == 200
    assert b"Halaman 1 dari 2" in first_page.data
    assert b"Halaman 2 dari 2" in second_page.data
    assert b"Spare Part Pagination 51" in first_page.data
    assert b"Spare Part Pagination 01" in second_page.data
    assert b"listing_status=pending_review" in first_page.data
    assert b"listing_status=pending_review" in second_page.data



@pytest.mark.parametrize(
    ("initial_attempts", "expected_attempts", "expected_status", "expected_delay_minutes"),
    [
        (2, 3, "retry", 20),
        (7, 8, "dead", None),
    ],
)
def test_transactional_email_worker_applies_backoff_and_dead_letter_limit(
    client, app, monkeypatch, initial_attempts, expected_attempts,
    expected_status, expected_delay_minutes,
):
    with app.app_context():
        row = EmailOutbox(
            idempotency_key=f"{initial_attempts:064x}",
            recipient_email="retry-policy@company.test",
            subject="Retry policy test",
            body="Private transaction notification",
            status="retry" if initial_attempts else "pending",
            attempt_count=initial_attempts,
            next_attempt_at=app_module.utcnow() - timedelta(minutes=1),
        )
        db.session.add(row)
        db.session.commit()
        row_id = row.id

    def fail_delivery(*args):
        raise app_module.MailDeliveryError("Sanitized SMTP failure")

    monkeypatch.setattr(app_module, "send_transactional_email", fail_delivery)
    before = app_module.utcnow()
    result = app.test_cli_runner().invoke(args=["process-mail-outbox", "--limit", "10"])
    assert result.exit_code == 0, result.output
    assert "gagal/ditunda: 1" in result.output

    with app.app_context():
        row = db.session.get(EmailOutbox, row_id)
        assert row.attempt_count == expected_attempts
        assert row.status == expected_status
        assert row.last_error == "SMTP delivery failed."
        # SQLite drops timezone metadata from DateTime(timezone=True) values;
        # PostgreSQL returns an aware UTC timestamp. Normalize the retrieved
        # value so this assertion checks the same UTC instant on both engines.
        retry_at = row.next_attempt_at
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        if expected_delay_minutes is not None:
            assert before + timedelta(minutes=expected_delay_minutes - 1) <= retry_at
            assert retry_at <= before + timedelta(minutes=expected_delay_minutes + 1)
        else:
            assert retry_at <= before


def test_pending_companies_can_exit_existing_rfq_lifecycle_but_not_negotiate(client, app):
    register(client, "buyer", "pending-rfq-owner@company.test", "PT Pending RFQ Owner")
    register(client, "supplier", "pending-rfq-supplier@company.test", "PT Pending RFQ Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="pending-rfq-owner@company.test").one()
        supplier = User.query.filter_by(email="pending-rfq-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="RFQ pending compliance",
            category="Excavator", description="Pengujian status verifikasi",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=1000000, lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        invitation = RFQInvitation(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            invited_by_user_id=buyer.id, status="invited",
        )
        supplier_exit_rfq = RFQ(
            buyer_company_id=buyer.company_id, title="RFQ supplier decline",
            category="Excavator", description="Undangan yang dapat ditolak",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add_all([quote, invitation, supplier_exit_rfq])
        db.session.flush()
        supplier_exit_invitation = RFQInvitation(
            rfq_id=supplier_exit_rfq.id, supplier_company_id=supplier.company_id,
            invited_by_user_id=buyer.id, status="invited",
        )
        db.session.add(supplier_exit_invitation)
        db.session.commit()
        rfq_id, quote_id = rfq.id, quote.id
        supplier_exit_rfq_id = supplier_exit_rfq.id
        buyer_company_id, supplier_company_id = buyer.company_id, supplier.company_id

    client.post("/login", data={
        "email": "pending-rfq-owner@company.test",
        "password": "correct-horse-battery-staple",
    })
    with app.app_context():
        buyer_company = db.session.get(Company, buyer_company_id)
        buyer_company.verification_status = "pending"
        db.session.commit()

    # Commercial negotiation is gated, but declining/closing/withdrawing are
    # safe exits that prevent new exposure on an already-open RFQ.
    assert client.post(f"/buyer/quote/{quote_id}/decision", data={
        "decision": "revision_requested",
    }).status_code == 409
    assert client.post(f"/buyer/quote/{quote_id}/decision", data={
        "decision": "declined",
    }).status_code == 302
    assert client.post(
        f"/buyer/rfq/{rfq_id}/invite/{supplier_company_id}/withdraw"
    ).status_code == 302
    assert client.post(f"/buyer/rfq/{rfq_id}/close").status_code == 302

    client.post("/logout")
    client.post("/login", data={
        "email": "pending-rfq-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    with app.app_context():
        supplier_company = db.session.get(Company, supplier_company_id)
        supplier_company.verification_status = "pending"
        db.session.commit()
    assert client.post(
        f"/supplier/rfq/{supplier_exit_rfq_id}/invitation/decline"
    ).status_code == 302

    with app.app_context():
        assert db.session.get(RFQ, rfq_id).status == "closed"
        assert db.session.get(Quote, quote_id).status == "declined"
        assert db.session.get(RFQ, supplier_exit_rfq_id).status == "open"
        invitations = RFQInvitation.query.filter(
            RFQInvitation.supplier_company_id == supplier_company_id
        ).order_by(RFQInvitation.rfq_id.asc()).all()
        assert {row.status for row in invitations} == {"withdrawn", "declined"}
        events = AuditLog.query.filter(
            AuditLog.event.in_((
                "RFQ_CLOSED", "RFQ_INVITATION_WITHDRAWN",
                "QUOTE_DECLINED", "RFQ_INVITATION_DECLINED",
            ))
        ).count()
        assert events == 4


@pytest.mark.parametrize("unsafe_target", [
    "//external.example/path",
    "/\\external.example/path",
    "/orders/123\\@external.example",
    "/orders/123\r\nBcc: attacker@example.test",
    "/orders/123\x00",
])
def test_transactional_email_rejects_unsafe_internal_targets(app, unsafe_target):
    with app.app_context():
        company = Company(name="PT Email Target Guard", province="DKI Jakarta", city="Jakarta",
            verification_status="verified")
        member = User(email="email-target-guard@company.test", role="buyer", company=company)
        member.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member])
        db.session.commit()
        company_id = company.id

    with app.test_request_context("/", base_url="https://marketplace.test"):
        with pytest.raises(ValueError, match="safe internal path"):
            app_module.enqueue_company_email(
                company_id, "unsafe-target:1", "Pembaruan AlatHub",
                "Ada pembaruan transaksi.", unsafe_target,
            )

    with app.app_context():
        assert EmailOutbox.query.filter_by(
            recipient_email="email-target-guard@company.test"
        ).count() == 0

    with app.test_request_context("/", base_url="https://marketplace.test"):
        with pytest.raises(ValueError, match="safe internal path"):
            app_module.enqueue_admin_email(
                "unsafe-admin-target:1", "Pembaruan AlatHub",
                "Ada pembaruan operasional.", "/\\external.example/path",
            )


def test_pending_companies_cannot_advance_order_status(client, app):
    register(client, "buyer", "pending-order-buyer@company.test", "PT Pending Order Buyer")
    register(client, "supplier", "pending-order-supplier@company.test", "PT Pending Order Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="pending-order-buyer@company.test").one()
        supplier = User.query.filter_by(email="pending-order-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Order status verification gate",
            category="Excavator", description="Regression test", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=1500000, lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.company_id,
        )
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(
            order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1500000, transaction_reference="TRX-PENDING-ORDER-STATUS",
            status="verified",
        )
        ledger = CommissionLedger(
            order_id=order.id, supplier_company_id=supplier.company_id,
            rate_bps=250, basis_amount=1500000, commission_amount=37500,
            status="pending_completion",
        )
        db.session.add_all([payment, ledger])
        db.session.commit()
        order_id = order.id
        buyer_company_id = buyer.company_id
        supplier_company_id = supplier.company_id

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "pending-order-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    with app.app_context():
        supplier_company = db.session.get(Company, supplier_company_id)
        supplier_company.verification_status = "pending"
        db.session.commit()
    assert supplier_client.post(
        f"/orders/{order_id}/status", data={"status": "supplier_confirmed"}
    ).status_code == 409
    assert supplier_client.post(
        f"/orders/{order_id}/updates",
        data={"milestone": "mobilization", "description": "Persiapan mobilisasi unit."},
    ).status_code == 409

    with app.app_context():
        supplier_company = db.session.get(Company, supplier_company_id)
        supplier_company.verification_status = "verified"
        order = db.session.get(Order, order_id)
        order.status = "in_progress"
        buyer_company = db.session.get(Company, buyer_company_id)
        buyer_company.verification_status = "pending"
        db.session.commit()

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": "pending-order-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert buyer_client.post(
        f"/orders/{order_id}/status", data={"status": "completed"}
    ).status_code == 409
    assert buyer_client.post(
        f"/orders/{order_id}/updates",
        data={"milestone": "acceptance", "description": "Persetujuan penerimaan barang."},
    ).status_code == 409

    with app.app_context():
        assert db.session.get(Order, order_id).status == "in_progress"
        assert OrderUpdate.query.filter_by(order_id=order_id).count() == 0
        assert db.session.query(CommissionLedger).filter_by(
            order_id=order_id
        ).one().status == "pending_completion"
        assert AuditLog.query.filter_by(
            event="ORDER_STATUS_CHANGED", object_id=order_id
        ).count() == 0


def test_order_invoice_rejects_cross_tenant_quote_links(app):
    buyer_company = Company(name="PT Invoice Buyer", province="DKI Jakarta", city="Jakarta",
        verification_status="verified")
    supplier_company = Company(name="PT Invoice Supplier", province="DKI Jakarta", city="Jakarta",
        verification_status="verified")
    other_buyer = Company(name="PT Other Invoice Buyer", province="Jawa Barat", city="Bandung")
    other_supplier = Company(name="PT Other Invoice Supplier", province="Jawa Barat", city="Bandung")
    buyer = User(email="invoice-tenant-buyer@company.test", role="buyer", company=buyer_company)
    buyer.set_password("correct-horse-battery-staple")
    with app.app_context():
        db.session.add_all([buyer_company, supplier_company, other_buyer, other_supplier, buyer])
        db.session.flush()
        order_rfq = RFQ(buyer_company_id=buyer_company.id, title="Order tenant RFQ",
            category="Spare Part", description="RFQ milik buyer order", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        quote_rfq = RFQ(buyer_company_id=other_buyer.id, title="Other tenant RFQ",
            category="Spare Part", description="RFQ milik tenant lain", quantity=1,
            unit="unit", province="Jawa Barat", city="Bandung")
        db.session.add_all([order_rfq, quote_rfq])
        db.session.flush()
        quote = Quote(rfq_id=quote_rfq.id, supplier_company_id=other_supplier.id,
            unit_price=100000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=order_rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()
        order_id = order.id
        db.session.add(CommissionLedger(
            order_id=order.id, supplier_company_id=other_supplier.id,
            rate_bps=500, basis_amount=100000, commission_amount=500,
            status="pending_completion",
        ))
        db.session.flush()
        assert app_module.ensure_commission_snapshot(order) is None
        assert CommissionLedger.query.filter_by(order_id=order.id).count() == 1

        valid_rfq = RFQ(buyer_company_id=buyer_company.id, title="Valid tenant RFQ",
            category="Spare Part", description="RFQ valid untuk order", quantity=1,
            unit="unit", province="DKI Jakarta", city="Jakarta")
        db.session.add(valid_rfq)
        db.session.flush()
        valid_quote = Quote(rfq_id=valid_rfq.id, supplier_company_id=supplier_company.id,
            unit_price=200000, lead_time="3 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(valid_quote)
        db.session.flush()
        valid_order = Order(rfq_id=valid_rfq.id, quote_id=valid_quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id)
        db.session.add(valid_order)
        db.session.flush()
        db.session.add(CommissionLedger(
            order_id=valid_order.id, supplier_company_id=other_supplier.id,
            rate_bps=500, basis_amount=200000, commission_amount=1000,
            status="pending_completion",
        ))
        db.session.flush()
        assert app_module.ensure_commission_snapshot(valid_order) is None
        assert CommissionLedger.query.filter_by(order_id=valid_order.id).one().supplier_company_id == other_supplier.id

        db.session.add(OrderInvoice(
            order_id=order.id, invoice_number="AH-LEGACY-CROSS-TENANT",
            buyer_name="PT Other Invoice Buyer", supplier_name="PT Other Invoice Supplier",
            description="Snapshot from mismatched quote", quantity=1, unit="unit",
            unit_price=100000, subtotal=100000, total_amount=100000,
        ))
        db.session.commit()

    buyer_client = app.test_client()
    login = buyer_client.post("/login", data={
        "email": "invoice-tenant-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    response = buyer_client.get(f"/orders/{order_id}/invoice")
    assert response.status_code == 404
    with app.app_context():
        assert OrderInvoice.query.filter_by(order_id=order_id).count() == 1



def test_rental_booking_request_rechecks_locked_listing_and_supplier_eligibility(client, app):
    register(client, "buyer", "rental-eligibility-buyer@company.test", "PT Rental Eligibility Buyer")
    register(client, "supplier", "rental-eligibility-supplier@company.test", "PT Rental Eligibility Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="rental-eligibility-buyer@company.test").one()
        supplier = User.query.filter_by(email="rental-eligibility-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Eligibility Excavator", category="Excavator", description="Rental unit",
            province="Jawa Barat", city="Bekasi", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id
        supplier_company_id = supplier.company_id

    client.post("/logout")
    client.post("/login", data={"email":"rental-eligibility-buyer@company.test",
        "password":"correct-horse-battery-staple"})
    payload = {"start_date": (date.today()+timedelta(days=10)).isoformat(),
        "end_date": (date.today()+timedelta(days=12)).isoformat(),
        "quantity":"1", "buyer_note":"Project rental request"}
    with app.app_context():
        db.session.get(Company, supplier_company_id).verification_status = "pending"
        db.session.commit()
    blocked_supplier = client.post(
        f"/marketplace/listing/{listing_id}/rental-request", data=payload)
    assert blocked_supplier.status_code == 403
    with app.app_context():
        assert RentalBooking.query.count() == 0
        db.session.get(Company, supplier_company_id).verification_status = "verified"
        db.session.get(Listing, listing_id).status = "draft"
        db.session.commit()
    blocked_listing = client.post(
        f"/marketplace/listing/{listing_id}/rental-request", data=payload)
    assert blocked_listing.status_code == 404
    with app.app_context():
        assert RentalBooking.query.count() == 0


def test_completed_order_rejects_further_buyer_and_supplier_milestone_updates(client, app):
    register(client, "buyer", "closed-order-buyer@company.test", "PT Closed Order Buyer")
    register(client, "supplier", "closed-order-supplier@company.test", "PT Closed Order Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="closed-order-buyer@company.test").one()
        supplier = User.query.filter_by(email="closed-order-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="Completed order update guard",
            category="Excavator", description="Regression test", quantity=1, unit="unit",
            province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id, supplier_company_id=supplier.company_id,
            unit_price=1500000, lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.company_id,
            status="completed",
        )
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "closed-order-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    supplier_response = supplier_client.post(f"/orders/{order_id}/updates", data={
        "milestone": "handover", "description": "Serah terima susulan setelah order selesai.",
    })
    assert supplier_response.status_code == 409

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": "closed-order-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    buyer_response = buyer_client.post(f"/orders/{order_id}/updates", data={
        "milestone": "acceptance", "description": "Penerimaan susulan setelah order selesai.",
    })
    assert buyer_response.status_code == 409

    with app.app_context():
        assert db.session.get(Order, order_id).status == "completed"
        assert OrderUpdate.query.filter_by(order_id=order_id).count() == 0
        assert AuditLog.query.filter_by(
            event="ORDER_MILESTONE_RECORDED", object_type="order", object_id=order_id
        ).count() == 0



def test_refund_aware_payment_state_is_consistent_on_order_and_csv(client, app):
    register(client, "buyer", "payment-summary@company.test", "PT Payment Summary Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="payment-summary@company.test").one()
        admin_user = User.query.filter_by(email="admin@alathub.test").one()
        supplier = Company(name="PT Payment Summary Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Payment summary order",
            category="Spare Part", description="Refund summary test", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="created")
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-SUMMARY-TEST",
            status="verified", provider_order_id=f"AH-{order.id}-P1", provider_mode="sandbox",
            paid_at=datetime.now(timezone.utc))
        db.session.add(payment)
        db.session.flush()
        db.session.add(PaymentRefund(payment_id=payment.id, recorded_by_user_id=admin_user.id,
            amount=250000, transaction_reference="BANK-REFUND-SUMMARY-TEST",
            admin_note="Partial refund already transferred"))
        second_payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=500000, method="bank_transfer_manual", transaction_reference="BANK-SECOND-RECEIPT",
            status="verified", paid_at=datetime.now(timezone.utc))
        db.session.add(second_payment)
        db.session.flush()
        db.session.add(PaymentRefund(payment_id=second_payment.id,
            recorded_by_user_id=admin_user.id, amount=100000,
            transaction_reference="BANK-SECOND-REFUND",
            admin_note="Second receipt partially refunded"))
        db.session.commit()
        order_id = order.id

    detail = client.get(f"/orders/{order_id}")
    assert detail.status_code == 200
    assert detail.data.count(b"partially_refunded") == 2
    assert b"MIDTRANS-SUMMARY-TEST" in detail.data
    assert b"BANK-SECOND-RECEIPT" in detail.data
    assert b"750.00" in detail.data
    assert b"400.00" in detail.data
    assert b"Refund pembayaran #" in detail.data
    assert b"BANK-REFUND-SUMMARY-TEST" in detail.data
    assert b"BANK-SECOND-REFUND" in detail.data

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    report = admin.get("/admin/reports/export.csv")
    assert report.status_code == 200
    assert b"gross_paid_idr" in report.data
    assert b"refunded_idr" in report.data
    assert b"net_retained_idr" in report.data
    assert b"effective_payment_status" in report.data
    assert report.data.count(b"partially_refunded") >= 2
    assert b"MIDTRANS-SUMMARY-TEST" in report.data
    assert b"BANK-SECOND-RECEIPT" in report.data
    assert b"750.00" in report.data
    assert b"400.00" in report.data



def test_admin_midtrans_reconciliation_recovers_settlement_without_webhook(client, app, monkeypatch):
    register(client, "buyer", "midtrans-reconcile@company.test", "PT Midtrans Reconcile Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-reconcile@company.test").one()
        supplier = Company(name="PT Midtrans Reconcile Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Midtrans reconciliation order",
            category="Spare Part", description="Recover lost webhook", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="created")
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-RECONCILE-TEST",
            status="submitted", provider_order_id=f"AH-{order.id}-P1", provider_mode="sandbox")
        db.session.add(payment)
        db.session.commit()
        payment_id, order_id = payment.id, order.id
        provider_order_id = payment.provider_order_id

    canonical = {"order_id": provider_order_id, "gross_amount": "1000000.00",
        "currency": "IDR", "status_code": "200", "transaction_status": "pending"}
    def fetch_without_open_read_transaction(*args, **kwargs):
        assert not db.session().in_transaction()
        return dict(canonical)

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status",
        fetch_without_open_read_transaction)
    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})

    first = admin.post(f"/admin/payments/{payment_id}/midtrans/reconcile")
    assert first.status_code == 302
    with app.app_context():
        assert db.session.get(PaymentRecord, payment_id).status == "submitted"
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 1

    # A repeated identical inquiry is idempotent and does not create a second event.
    repeated = admin.post(f"/admin/payments/{payment_id}/midtrans/reconcile")
    assert repeated.status_code == 302
    with app.app_context():
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 1

    # A provider expiry first closes the local attempt. A later settlement
    # must still be recoverable by admin inquiry when the webhook was missed.
    canonical.update({"status_code": "200", "transaction_status": "expire"})
    expired = admin.post(f"/admin/payments/{payment_id}/midtrans/reconcile")
    assert expired.status_code == 302
    with app.app_context():
        assert db.session.get(PaymentRecord, payment_id).status == "rejected"
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 2

    # A fresh retry may already exist after the earlier attempt expired.
    # The late settlement must still be recorded as a second real payment rather
    # than failing the old "one submitted OR verified" partial unique index.
    with app.app_context():
        retry = PaymentRecord(order_id=order_id,
            submitted_by_user_id=User.query.filter_by(email="midtrans-reconcile@company.test").one().id,
            amount=1000000, method="midtrans_snap",
            transaction_reference="MIDTRANS-RETRY-AFTER-EXPIRE",
            status="submitted", provider_order_id=f"AH-{order_id}-P99999",
            provider_mode="sandbox")
        db.session.add(retry)
        db.session.commit()
        retry_payment_id = retry.id

    # Settlement is recovered through the admin status inquiry; no webhook is sent.
    canonical.update({"status_code": "200", "transaction_status": "settlement"})
    settled = admin.post(f"/admin/payments/{payment_id}/midtrans/reconcile")
    assert settled.status_code == 302
    with app.app_context():
        paid = db.session.get(PaymentRecord, payment_id)
        assert paid.status == "verified"
        assert paid.paid_at is not None
        assert db.session.get(PaymentRecord, retry_payment_id).status == "submitted"
        assert db.session.get(Order, order_id).status == "created"
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 3
        assert AuditLog.query.filter_by(event="MIDTRANS_PAYMENT_RECONCILED",
            object_id=order_id).count() == 3

    # Admin must be able to re-query an already verified payment too. This is
    # the recovery path when Midtrans reverses a settlement but its webhook was
    # not delivered to AlatHub.
    canonical.update({"status_code": "200", "transaction_status": "deny"})
    reversal = admin.post(f"/admin/payments/{payment_id}/midtrans/reconcile")
    assert reversal.status_code == 302
    with app.app_context():
        reversed_payment = db.session.get(PaymentRecord, payment_id)
        assert reversed_payment.status == "rejected"
        assert reversed_payment.paid_at is not None
        assert PaymentGatewayEvent.query.filter_by(
            payment_id=payment_id, processing_result="provider_reversal_after_paid"
        ).count() == 1
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PAYMENT_REVERSED_AFTER_PAID", object_id=order_id
        ).count() == 1


def test_multi_item_order_invoice_payment_and_commission_snapshots_reconcile(app):
    with app.app_context():
        buyer_company = Company(name="PT Multi Item Buyer", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Multi Item Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        db.session.add_all([buyer_company, supplier_company])
        db.session.flush()

        rfq = RFQ(buyer_company_id=buyer_company.id, title="Multi item procurement",
            category="Spare Part", description="Two line items", quantity=5, unit="pcs",
            province="DKI Jakarta", city="Jakarta")
        db.session.add(rfq)
        db.session.flush()
        first_rfq_item = RFQItem(rfq_id=rfq.id, position=1,
            description="Hydraulic filter", quantity=2, unit="pcs")
        second_rfq_item = RFQItem(rfq_id=rfq.id, position=2,
            description="Fuel filter", quantity=3, unit="pcs")
        db.session.add_all([first_rfq_item, second_rfq_item])
        db.session.flush()

        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=800, tax_amount=80, delivery_charge=20,
            lead_time="5 hari", valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        db.session.add_all([
            QuoteItem(quote_id=quote.id, rfq_item_id=first_rfq_item.id, position=1,
                description="Hydraulic filter", quantity=2, unit="pcs",
                unit_price=100, line_total=200),
            QuoteItem(quote_id=quote.id, rfq_item_id=second_rfq_item.id, position=2,
                description="Fuel filter", quantity=3, unit="pcs",
                unit_price=200, line_total=600),
        ])
        db.session.add(PlatformSetting(key="commission_rate_bps", value="250"))
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id)
        db.session.add(order)
        db.session.flush()

        invoice = app_module.ensure_order_invoice(order)
        commission = app_module.ensure_commission_snapshot(order)
        assert invoice is not None
        assert commission is not None
        assert Decimal(str(invoice.subtotal)) == Decimal("800.00")
        assert Decimal(str(invoice.tax_amount)) == Decimal("80.00")
        assert Decimal(str(invoice.delivery_charge)) == Decimal("20.00")
        assert Decimal(str(invoice.total_amount)) == Decimal("900.00")
        assert invoice.currency == "IDR"

        order_lines = OrderItem.query.filter_by(order_id=order.id).order_by(
            OrderItem.position.asc()).all()
        assert [Decimal(str(line.line_total)) for line in order_lines] == [
            Decimal("200.00"), Decimal("600.00")]
        assert sum((Decimal(str(line.line_total)) for line in order_lines),
            Decimal("0.00")) == Decimal(str(invoice.subtotal))

        assert Decimal(str(commission.basis_amount)) == Decimal("800.00")
        assert commission.rate_bps == 250
        assert Decimal(str(commission.commission_amount)) == Decimal("20.00")
        assert commission.supplier_company_id == order.supplier_company_id

        # Later platform-rate changes must not rewrite the financial snapshot
        # already attached to this accepted order.
        setting = PlatformSetting.query.filter_by(key="commission_rate_bps").one()
        setting.value = "500"
        db.session.flush()
        assert app_module.ensure_commission_snapshot(order).rate_bps == 250
        assert Decimal(str(app_module.ensure_commission_snapshot(order).commission_amount)) == Decimal("20.00")
        assert Decimal(str(app_module.ensure_order_invoice(order).total_amount)) == Decimal("900.00")



def test_midtrans_checkout_is_blocked_when_late_verified_payment_coexists_with_retry(client, app, monkeypatch):
    register(client, "buyer", "midtrans-double-receipt@company.test",
        "PT Midtrans Double Receipt Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-double-receipt@company.test").one()
        supplier = Company(name="PT Midtrans Double Receipt Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Late settlement duplicate guard",
            category="Spare Part", description="Prevent another checkout", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.id, status="created")
        db.session.add(order)
        db.session.flush()
        paid = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-LATE-PAID",
            status="verified", provider_order_id=f"AH-{order.id}-P1", provider_mode="sandbox",
            paid_at=datetime.now(timezone.utc))
        retry = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, method="midtrans_snap", transaction_reference="MIDTRANS-NEW-RETRY",
            status="submitted", provider_order_id=f"AH-{order.id}-P2", provider_mode="sandbox")
        db.session.add_all([paid, retry])
        db.session.commit()
        order_id = order.id

    app.config["MIDTRANS_SERVER_KEY"] = "checkout-test-secret"
    provider_calls = []
    monkeypatch.setattr(app_module.payment_gateway, "create_snap_checkout",
        lambda **kwargs: provider_calls.append(kwargs) or {
            "provider_order_id": kwargs["order_id"], "redirect_url":
            "https://app.sandbox.midtrans.com/snap/v2/vtweb/should-not-run",
            "mode": "sandbox", "token": "unused",
        })
    response = client.post(f"/orders/{order_id}/payments/midtrans")
    assert response.status_code == 409
    assert b"pembayaran terverifikasi" in response.data.lower()
    assert provider_calls == []
    with app.app_context():
        assert PaymentRecord.query.filter_by(order_id=order_id).count() == 2

    # The order detail must show both the late verified receipt and the newer
    # pending retry independently, rather than presenting only the newest row.
    detail = client.get(f"/orders/{order_id}")
    assert detail.status_code == 200
    assert b"Riwayat pembayaran" in detail.data
    assert b"MIDTRANS-LATE-PAID" in detail.data
    assert b"MIDTRANS-NEW-RETRY" in detail.data

def test_admin_operational_report_adds_order_level_settlement_reconciliation(client, app):
    with app.app_context():
        admin_user = User.query.filter_by(email="admin@alathub.test").one()
        buyer_company = Company(name="PT Settlement Buyer", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Settlement Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        buyer = User(email="settlement-buyer@company.test", role="buyer",
            company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        rfq = RFQ(buyer_company=buyer_company, title="Settlement reconciliation RFQ",
            category="Spare Part", description="Aggregate every receipt and refund",
            quantity=1, unit="lot", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([buyer_company, supplier_company, buyer, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=800000, lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id,
            status="completed")
        db.session.add(order)
        db.session.flush()
        invoice = OrderInvoice(order_id=order.id, invoice_number="AH-SETTLEMENT-TEST",
            buyer_name=buyer_company.name, supplier_name=supplier_company.name,
            description=rfq.title, quantity=1, unit="lot", unit_price=800000,
            tax_amount=150000, delivery_charge=50000, subtotal=800000,
            total_amount=1000000, currency="IDR")
        first = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=600000, method="midtrans_snap", transaction_reference="SETTLE-MIDTRANS-1",
            status="verified", provider_order_id=f"AH-{order.id}-SETTLE-1",
            provider_mode="sandbox", paid_at=datetime.now(timezone.utc),
            created_at=datetime.now(timezone.utc) - timedelta(days=30))
        second = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=700000, method="bank_transfer_manual",
            transaction_reference="SETTLE-BANK-2", status="verified",
            paid_at=datetime.now(timezone.utc))
        pending = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=150000, method="bank_transfer_manual",
            transaction_reference="SETTLE-PENDING-3", status="submitted")
        db.session.add_all([invoice, first, second, pending])
        db.session.flush()
        db.session.add_all([
            # Simulate a legacy/imported refund overrun: receipt-level net
            # must floor at zero and the excess must remain visible separately.
            PaymentRefund(payment_id=first.id, recorded_by_user_id=admin_user.id,
                amount=700000, transaction_reference="SETTLE-REFUND-1",
                admin_note="Refund historis melebihi nilai receipt"),
            PaymentRefund(payment_id=second.id, recorded_by_user_id=admin_user.id,
                amount=100000, transaction_reference="SETTLE-REFUND-2",
                admin_note="Refund kedua sudah ditransfer"),
            CommissionLedger(order_id=order.id, supplier_company_id=supplier_company.id,
                rate_bps=250, basis_amount=800000, commission_amount=20000,
                status="due"),
        ])
        # A separate overpaid order verifies that receivable and excess cash
        # are reported in separate non-overlapping columns.
        overpaid_rfq = RFQ(buyer_company_id=buyer_company.id,
            title="Settlement overpaid RFQ", category="Spare Part",
            description="Separate order for excess cash reporting",
            quantity=1, unit="lot", province="DKI Jakarta", city="Jakarta")
        db.session.add(overpaid_rfq)
        db.session.flush()
        overpaid_quote = Quote(rfq_id=overpaid_rfq.id,
            supplier_company_id=supplier_company.id, unit_price=800000,
            lead_time="3 hari", valid_until=date.today() + timedelta(days=7))
        db.session.add(overpaid_quote)
        db.session.flush()
        overpaid_order = Order(rfq_id=overpaid_rfq.id, quote_id=overpaid_quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id,
            status="completed")
        db.session.add(overpaid_order)
        db.session.flush()
        overpaid_invoice = OrderInvoice(order_id=overpaid_order.id,
            invoice_number="AH-SETTLEMENT-OVERPAID-TEST",
            buyer_name=buyer_company.name, supplier_name=supplier_company.name,
            description=rfq.title, quantity=1, unit="lot", unit_price=800000,
            tax_amount=150000, delivery_charge=50000, subtotal=800000,
            total_amount=1000000, currency="IDR")
        overpaid_payment = PaymentRecord(order_id=overpaid_order.id,
            submitted_by_user_id=buyer.id, amount=1100000,
            method="bank_transfer_manual", transaction_reference="SETTLE-OVERPAID-1",
            status="verified", paid_at=datetime.now(timezone.utc))
        db.session.add_all([overpaid_invoice, overpaid_payment])
        db.session.commit()
        order_id = order.id
        overpaid_order_id = overpaid_order.id

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    response = admin.get(f"/admin/reports/export.csv?date_from={date.today().isoformat()}")
    assert response.status_code == 200
    rows = list(csv.DictReader(StringIO(response.get_data(as_text=True).lstrip("\ufeff"))))
    settlement = next(row for row in rows
        if row["record_type"] == "order_settlement" and row["order_id"] == str(order_id))

    assert settlement["invoice_total_idr"] == "1000000.00"
    assert settlement["verified_gross_received_idr"] == "1300000.00"
    assert settlement["verified_refunded_idr"] == "800000.00"
    assert settlement["verified_refund_overrun_idr"] == "100000.00"
    assert settlement["verified_net_retained_idr"] == "600000.00"
    assert settlement["pending_payment_idr"] == "150000.00"
    assert settlement["outstanding_balance_idr"] == "400000.00"
    assert settlement["overpayment_idr"] == "0.00"
    assert len(settlement) == 31
    assert settlement["outstanding_balance_idr"].replace(".", "", 1).lstrip("-").isdigit()
    assert settlement["commission_basis_idr"] == "800000.00"
    assert settlement["commission_rate_bps"] == "250"
    assert settlement["commission_amount_idr"] == "20000.00"
    assert settlement["commission_status"] == "due"
    assert settlement["commission_payment_reference"] == ""
    assert settlement["commission_paid_at"] == ""
    assert settlement["commission_waived_at"] == ""
    overpaid_settlement = next(row for row in rows
        if row["record_type"] == "order_settlement"
        and row["order_id"] == str(overpaid_order_id))
    assert overpaid_settlement["invoice_total_idr"] == "1000000.00"
    assert overpaid_settlement["verified_net_retained_idr"] == "1100000.00"
    assert overpaid_settlement["outstanding_balance_idr"] == "0.00"
    assert overpaid_settlement["overpayment_idr"] == "100000.00"
    # The first receipt predates the selected report window but is still part
    # of the full settlement history for an order created inside that window.
    payment_rows = [row for row in rows if row["record_type"] == "payment"
        and row["order_id"] == str(order_id)]
    assert not any(row["reference_or_category"] == "SETTLE-MIDTRANS-1"
        for row in payment_rows)



def test_manual_transfer_verified_after_order_cancellation_is_flagged_for_refund(client, app):
    register(client, "buyer", "manual-late-cancel@company.test", "PT Manual Late Cancel Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="manual-late-cancel@company.test").one()
        supplier = Company(name="PT Manual Late Cancel Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Manual transfer after cancellation",
            category="Spare Part", description="Late manual bank transfer review",
            quantity=1, unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=250000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id,
            status="cancelled")
        db.session.add(order)
        db.session.flush()
        invoice = OrderInvoice(order_id=order.id, invoice_number="AH-MANUAL-LATE-001",
            buyer_name=buyer.company.name, supplier_name=supplier.name,
            description=rfq.title, quantity=1, unit="pcs", unit_price=250000,
            tax_amount=0, delivery_charge=0, subtotal=250000, total_amount=250000,
            currency="IDR")
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="bank_transfer_manual",
            transaction_reference="MANUAL-LATE-CANCEL-001", status="submitted")
        proof = OrderDocument(order_id=order.id, uploaded_by_user_id=buyer.id,
            uploaded_by_company_id=buyer.company_id, original_name="bukti-transfer.pdf",
            storage_name="manual-late-cancel-proof", document_type="Bukti transfer",
            size_bytes=100)
        db.session.add_all([invoice, payment, proof])
        db.session.commit()
        order_id, payment_id = order.id, payment.id

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    response = admin.post(f"/admin/payments/{payment_id}/review", data={
        "decision": "verified", "admin_note": "Mutasi bank telah dicocokkan"
    })
    assert response.status_code == 302
    assert "status=all" in response.headers["Location"]
    queue = admin.get("/admin/payments?status=all")
    assert queue.status_code == 200
    assert b"Transfer manual diverifikasi setelah order dibatalkan" in queue.data
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        assert payment.status == "verified"
        assert payment.admin_note.startswith("DANA DITERIMA SETELAH ORDER DIBATALKAN")
        assert db.session.get(Order, order_id).status == "cancelled"
        assert AuditLog.query.filter_by(
            event="MANUAL_PAYMENT_RECEIVED_AFTER_ORDER_CANCELLATION",
            object_type="order", object_id=order_id,
        ).count() == 1
        admin_user = User.query.filter_by(role="admin").one()
        notice = Notification.query.filter_by(
            recipient_user_id=admin_user.id,
            title="Transfer diterima setelah order dibatalkan",
        ).one()
        assert "status=all" in notice.target_url
        email = EmailOutbox.query.filter_by(
            idempotency_key=f"manual-payment-late-cancelled:{payment_id}"
        ).one()
        assert "Order tetap dibatalkan" in email.body
        assert Notification.query.filter(
            Notification.title == "Hasil verifikasi pembayaran"
        ).count() == 0



def test_manual_transfer_second_verified_receipt_is_recorded_and_flagged(client, app):
    register(client, "buyer", "manual-duplicate-receipt@company.test",
        "PT Manual Duplicate Receipt Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="manual-duplicate-receipt@company.test").one()
        admin_user = User.query.filter_by(role="admin").one()
        supplier = Company(name="PT Manual Duplicate Receipt Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Manual duplicate payment",
            category="Spare Part", description="Two separate bank receipts",
            quantity=1, unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=250000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id,
            status="created")
        db.session.add(order)
        db.session.flush()
        invoice = OrderInvoice(order_id=order.id, invoice_number="AH-MANUAL-DUP-001",
            buyer_name=buyer.company.name, supplier_name=supplier.name,
            description=rfq.title, quantity=1, unit="pcs", unit_price=250000,
            tax_amount=0, delivery_charge=0, subtotal=250000, total_amount=250000,
            currency="IDR")
        first = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="bank_transfer_manual",
            transaction_reference="MANUAL-DUP-FIRST-001", status="verified",
            paid_at=datetime.now(timezone.utc))
        second = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="bank_transfer_manual",
            transaction_reference="MANUAL-DUP-SECOND-002", status="submitted")
        proof = OrderDocument(order_id=order.id, uploaded_by_user_id=buyer.id,
            uploaded_by_company_id=buyer.company_id, original_name="bukti-transfer-kedua.pdf",
            storage_name="manual-duplicate-proof", document_type="Bukti transfer",
            size_bytes=100)
        db.session.add_all([invoice, first, second, proof])
        db.session.commit()
        order_id, first_id, second_id = order.id, first.id, second.id
        admin_user_id = admin_user.id

    admin = app.test_client()
    admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"})
    response = admin.post(f"/admin/payments/{second_id}/review", data={
        "decision": "verified", "admin_note": "Mutasi kedua benar-benar diterima"
    })
    assert response.status_code == 302
    assert "status=all" in response.headers["Location"]
    with app.app_context():
        second = db.session.get(PaymentRecord, second_id)
        assert second.status == "verified"
        assert second.admin_note.startswith("DUPLIKAT PEMBAYARAN")
        assert db.session.get(PaymentRecord, first_id).status == "verified"
        assert db.session.get(Order, order_id).status == "created"
        assert AuditLog.query.filter_by(
            event="MANUAL_DUPLICATE_PAYMENT_REQUIRES_REFUND",
            object_type="order", object_id=order_id,
        ).count() == 1
        admin_user = db.session.get(User, admin_user_id)
        notice = Notification.query.filter_by(
            recipient_user_id=admin_user.id,
            title="Kemungkinan pembayaran ganda transfer manual",
        ).one()
        assert f"pembayaran #{first_id}" in notice.body
        email = EmailOutbox.query.filter_by(
            idempotency_key=f"manual-duplicate-paid:{second_id}"
        ).one()
        assert f"pembayaran #{first_id}" in email.body
        assert Notification.query.filter(
            Notification.title == "Hasil verifikasi pembayaran"
        ).count() == 0

    queue = admin.get("/admin/payments?status=all")
    assert queue.status_code == 200
    assert b"Kemungkinan pembayaran ganda" in queue.data
    assert b"Pembayaran terverifikasi lain pada order ini" in queue.data
    assert f"Pembayaran #{first_id}".encode() in queue.data


def test_payment_attempt_index_downgrade_refuses_multiple_verified_receipts_without_dropping_guard():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, inspect, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0033_payment_attempt_active_index.py"
    )
    spec = importlib.util.spec_from_file_location(
        "alathub_migration_0033_payment_attempt_active_index_downgrade",
        migration_path,
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE payment_record (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                status VARCHAR(20) NOT NULL
            )
        """))
        connection.execute(text("""
            CREATE UNIQUE INDEX uq_payment_record_active_order
            ON payment_record (order_id)
            WHERE status = 'submitted'
        """))
        connection.execute(text("""
            INSERT INTO payment_record (id, order_id, status) VALUES
            (1, 77, 'verified'),
            (2, 77, 'verified')
        """))
        migration.op = Operations(MigrationContext.configure(connection))

        with pytest.raises(RuntimeError, match="multiple submitted/verified receipts"):
            migration.downgrade()

        assert migration.INDEX_NAME in {
            index["name"] for index in inspect(connection).get_indexes("payment_record")
        }
        assert connection.execute(text(
            "SELECT count(*) FROM payment_record WHERE order_id = 77"
        )).scalar_one() == 2
    engine.dispose()


def test_midtrans_reconciliation_model_index_includes_verified_receipts():
    index = next(
        item for item in PaymentRecord.__table__.indexes
        if item.name == "ix_payment_record_midtrans_reconcile_queue"
    )
    for dialect in ("sqlite", "postgresql"):
        predicate = str(index.dialect_options[dialect]["where"]).lower()
        assert "method = 'midtrans_snap'" in predicate
        assert "submitted" in predicate
        assert "rejected" in predicate
        assert "verified" in predicate


def test_payment_attempt_index_upgrade_allows_verified_history_and_one_submitted_retry():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.exc import IntegrityError
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations" / "versions" / "0033_payment_attempt_active_index.py"
    )
    spec = importlib.util.spec_from_file_location("alathub_migration_0033_upgrade", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE payment_record (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                status VARCHAR(20) NOT NULL
            )
        """))
        connection.execute(text(
            "INSERT INTO payment_record (id, order_id, status) VALUES (1, 77, 'verified')"
        ))
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()

        indexes = {item["name"]: item for item in inspect(connection).get_indexes("payment_record")}
        assert migration.INDEX_NAME in indexes
        assert bool(indexes[migration.INDEX_NAME]["unique"]) is True
        assert "submitted" in str(
            indexes[migration.INDEX_NAME]["dialect_options"]["sqlite_where"]
        ).lower()

        # Multiple historical verified receipts are retained; only one new
        # submitted attempt is allowed for the same order.
        connection.execute(text(
            "INSERT INTO payment_record (id, order_id, status) VALUES (2, 77, 'verified')"
        ))
        connection.execute(text(
            "INSERT INTO payment_record (id, order_id, status) VALUES (3, 77, 'submitted')"
        ))
        with pytest.raises(IntegrityError):
            with connection.begin_nested():
                connection.execute(text(
                    "INSERT INTO payment_record (id, order_id, status) VALUES (4, 77, 'submitted')"
                ))
    engine.dispose()


def test_payment_attempt_index_upgrade_refuses_duplicate_submitted_attempts():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, inspect, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations" / "versions" / "0033_payment_attempt_active_index.py"
    )
    spec = importlib.util.spec_from_file_location("alathub_migration_0033_upgrade_duplicates", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE payment_record (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                status VARCHAR(20) NOT NULL
            )
        """))
        connection.execute(text("""
            INSERT INTO payment_record (id, order_id, status) VALUES
            (1, 77, 'submitted'),
            (2, 77, 'submitted')
        """))
        migration.op = Operations(MigrationContext.configure(connection))

        with pytest.raises(RuntimeError, match="duplicate rows exist for order IDs 77"):
            migration.upgrade()
        assert migration.INDEX_NAME not in {
            item["name"] for item in inspect(connection).get_indexes("payment_record")
        }
        assert connection.execute(text(
            "SELECT count(*) FROM payment_record WHERE order_id = 77"
        )).scalar_one() == 2
    engine.dispose()


def test_scheduled_midtrans_cli_reconciles_stale_attempts_and_recent_verified_receipts(app, monkeypatch):
    with app.app_context():
        buyer_company = Company(name="PT Scheduled Reconcile Buyer",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Scheduled Reconcile Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        buyer = User(email="scheduled-reconcile@company.test", role="buyer",
            company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer_company.id,
            title="Scheduled Midtrans reconciliation", category="Spare Part",
            description="Recover delayed provider notification", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=250000, lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id,
            status="created")
        db.session.add(order)
        db.session.flush()
        stale = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-STALE", status="submitted",
            provider_order_id=f"AH-{order.id}-STALE", provider_mode="sandbox",
            created_at=datetime.now(timezone.utc) - timedelta(minutes=30))
        rejected = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-REJECTED-OLDER", status="rejected",
            provider_order_id=f"AH-{order.id}-REJECTED", provider_mode="sandbox",
            created_at=datetime.now(timezone.utc) - timedelta(days=3))
        verified = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-VERIFIED-REVERSAL", status="verified",
            provider_order_id=f"AH-{order.id}-VERIFIED", provider_mode="sandbox",
            paid_at=datetime.now(timezone.utc) - timedelta(days=4),
            created_at=datetime.now(timezone.utc) - timedelta(days=4))
        fresh = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-FRESH", status="rejected",
            provider_order_id=f"AH-{order.id}-FRESH", provider_mode="sandbox",
            created_at=datetime.now(timezone.utc))
        db.session.add_all([stale, fresh, rejected, verified])
        db.session.commit()
        stale_id, fresh_id, rejected_id, verified_id = stale.id, fresh.id, rejected.id, verified.id
        provider_order_id = stale.provider_order_id
        rejected_provider_order_id = rejected.provider_order_id
        verified_provider_order_id = verified.provider_order_id

    calls = []
    canonical = {"order_id": provider_order_id, "gross_amount": "250000.00",
        "currency": "IDR", "status_code": "200",
        "transaction_status": "settlement"}
    def fake_status(order_id, config=None):
        assert not db.session().in_transaction()
        calls.append(order_id)
        status = (
            "deny" if order_id == verified_provider_order_id
            else ("settlement" if order_id == provider_order_id else "pending")
        )
        return dict(canonical, order_id=order_id, transaction_status=status)

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status", fake_status)
    result = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "1"
    ])
    assert result.exit_code == 0, result.output
    assert calls == [provider_order_id]
    # Submitted attempts take priority over rejected attempts; verified receipts
    # remain in the queue after both states so provider reversals are still found.
    with app.app_context():
        assert db.session.get(PaymentRecord, stale_id).status == "verified"
        assert PaymentGatewayEvent.query.filter_by(payment_id=stale_id).count() == 1

    # The oldest unchecked rejected attempt is selected next, followed by the
    # verified receipt that is monitored for a provider-side reversal.
    second = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "1"
    ])
    assert second.exit_code == 0, second.output
    assert calls == [provider_order_id, rejected_provider_order_id]
    third = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "1"
    ])
    assert third.exit_code == 0, third.output
    assert calls == [provider_order_id, rejected_provider_order_id, verified_provider_order_id]
    with app.app_context():
        assert db.session.get(PaymentRecord, stale_id).provider_checked_at is not None
        assert db.session.get(PaymentRecord, rejected_id).provider_checked_at is not None
        assert db.session.get(PaymentRecord, verified_id).provider_checked_at is not None
        assert db.session.get(PaymentRecord, stale_id).status == "verified"
        assert db.session.get(PaymentRecord, fresh_id).status == "rejected"
        assert db.session.get(PaymentRecord, rejected_id).status == "rejected"
        reversed_row = db.session.get(PaymentRecord, verified_id)
        assert reversed_row.status == "rejected"
        assert reversed_row.paid_at is not None
        assert PaymentGatewayEvent.query.filter_by(
            payment_id=verified_id, processing_result="provider_reversal_after_paid"
        ).count() == 1
        assert PaymentGatewayEvent.query.filter_by(payment_id=stale_id).count() == 1
        assert PaymentGatewayEvent.query.filter_by(payment_id=rejected_id).count() == 1
        assert AuditLog.query.filter_by(event="MIDTRANS_PAYMENT_RECONCILED",
            object_id=db.session.get(PaymentRecord, stale_id).order_id).count() == 3


    # A failed provider inquiry for a still-verified receipt must advance its
    # cursor as well; otherwise the same unavailable receipt monopolizes the
    # bounded queue and prevents other attempts from being checked.
    with app.app_context():
        retry_verified = PaymentRecord(
            order_id=db.session.get(PaymentRecord, verified_id).order_id,
            submitted_by_user_id=User.query.filter_by(
                email="scheduled-reconcile@company.test"
            ).one().id,
            amount=250000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-VERIFIED-RETRY",
            status="verified",
            provider_order_id=f"AH-{db.session.get(PaymentRecord, verified_id).order_id}-VERIFIED-RETRY",
            provider_mode="sandbox",
            paid_at=datetime.now(timezone.utc) - timedelta(days=2),
            created_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
        db.session.add(retry_verified)
        db.session.commit()
        retry_verified_id = retry_verified.id
        retry_verified_provider_id = retry_verified.provider_order_id

    failed_calls = []
    def unavailable_status(order_id, config=None):
        failed_calls.append(order_id)
        raise app_module.payment_gateway.PaymentGatewayError("temporary provider outage")

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status", unavailable_status)
    failed = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "1"
    ])
    assert failed.exit_code != 0
    assert failed_calls == [retry_verified_provider_id]
    with app.app_context():
        checked_at = db.session.get(PaymentRecord, retry_verified_id).provider_checked_at
        assert checked_at is not None
        assert db.session.get(PaymentRecord, retry_verified_id).status == "verified"

    # The failed row is not immediately eligible again, so the next worker
    # cycle can proceed to another due item instead of retrying it in a tight loop.
    failed_calls.clear()
    second_attempt = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "1"
    ])
    assert second_attempt.exit_code == 0, second_attempt.output
    assert failed_calls == []

def test_scheduled_midtrans_duplicate_snapshot_releases_database_transaction(app, monkeypatch):
    import json
    from sqlalchemy.orm import Session

    with app.app_context():
        buyer_company = Company(name="PT Duplicate Snapshot Buyer",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Duplicate Snapshot Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        buyer = User(email="duplicate-snapshot@company.test", role="buyer",
            company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer_company.id,
            title="Duplicate Midtrans snapshot", category="Spare Part",
            description="Ensure duplicate polling releases row locks", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=175000, lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id,
            status="created")
        db.session.add(order)
        db.session.flush()
        first = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=175000, method="midtrans_snap",
            transaction_reference="DUPLICATE-SNAPSHOT-PAYMENT",
            status="submitted", provider_order_id=f"AH-{order.id}-P1",
            provider_mode="sandbox",
            created_at=datetime.now(timezone.utc) - timedelta(minutes=31))
        second = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=175000, method="midtrans_snap",
            transaction_reference="NEXT-SNAPSHOT-PAYMENT",
            # A rejected historical attempt can coexist with the one active
            # submitted attempt under the database's partial unique index.
            status="rejected", provider_order_id=f"AH-{order.id}-P2",
            provider_mode="sandbox",
            created_at=datetime.now(timezone.utc) - timedelta(minutes=30))
        db.session.add_all([first, second])
        db.session.flush()
        canonical_first = {"order_id": first.provider_order_id,
            "gross_amount": "175000.00", "currency": "IDR",
            "status_code": "200", "transaction_status": "pending",
            "fraud_status": None}
        semantic_status = {key: canonical_first.get(key) for key in (
            "order_id", "gross_amount", "currency", "status_code",
            "transaction_status", "fraud_status",
        )}
        event_key = hashlib.sha256(json.dumps({
            "payment_id": first.id, "canonical_status": semantic_status,
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        db.session.add(PaymentGatewayEvent(event_key=event_key,
            payment_id=first.id, provider_order_id=first.provider_order_id,
            provider_status="pending", processing_result="not_paid"))
        first_id, second_id = first.id, second.id
        first_provider_id, second_provider_id = first.provider_order_id, second.provider_order_id
        db.session.commit()

    provider_calls = []

    def fake_status(order_id, config=None):
        provider_calls.append(order_id)
        return {"order_id": order_id, "gross_amount": "175000.00",
            "currency": "IDR", "status_code": "200",
            "transaction_status": "pending", "fraud_status": None}

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status", fake_status)
    commit_calls = []
    original_commit = Session.commit

    def tracked_commit(session):
        commit_calls.append(True)
        return original_commit(session)

    monkeypatch.setattr(Session, "commit", tracked_commit)
    result = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "25"
    ])
    assert result.exit_code == 0, result.output
    assert "duplicate=True" in result.output
    assert "duplicate=False" in result.output
    assert provider_calls == [first_provider_id, second_provider_id]
    # The duplicate fast path commits/releases its locks before the next item is
    # queried and processed in the same scheduled reconciliation batch.
    # Duplicate fast path (one), next snapshot transition (one), then
    # its CLI audit record (one).
    assert len(commit_calls) == 3
    with app.app_context():
        assert db.session.get(PaymentRecord, first_id).status == "submitted"
        assert db.session.get(PaymentRecord, second_id).status == "rejected"
        assert PaymentGatewayEvent.query.filter_by(payment_id=first_id).count() == 1
        assert PaymentGatewayEvent.query.filter_by(payment_id=second_id).count() == 1


def test_scheduled_midtrans_cli_fails_closed_when_provider_lookup_fails(app, monkeypatch):
    with app.app_context():
        buyer_company = Company(name="PT Reconcile Failure Buyer",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Reconcile Failure Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        buyer = User(email="reconcile-failure@company.test", role="buyer",
            company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer_company.id,
            title="Midtrans provider failure", category="Spare Part",
            description="Ensure failed inquiry remains retryable", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=175000, lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id,
            status="created")
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=175000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-LOOKUP-FAILURE",
            status="submitted", provider_order_id=f"AH-{order.id}-LOOKUP-FAIL",
            provider_mode="sandbox",
            created_at=datetime.now(timezone.utc) - timedelta(minutes=30))
        db.session.add(payment)
        db.session.commit()
        payment_id, order_id = payment.id, order.id

    def fail_status_lookup(*args, **kwargs):
        raise RuntimeError("simulated provider timeout")

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status",
        fail_status_lookup)
    result = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "25"
    ])
    assert result.exit_code != 0
    assert "could not be reconciled" in result.output
    assert "simulated provider timeout" in result.output
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        assert payment.status == "submitted"
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 0
        assert AuditLog.query.filter_by(event="MIDTRANS_PAYMENT_RECONCILED",
            object_id=order_id).count() == 0


@pytest.mark.parametrize("final_status", ["completed", "cancelled"])
def test_goods_receipt_rejected_after_order_finalization(client, app, final_status):
    register(client, "buyer", f"final-receipt-{final_status}@company.test", "PT Final Receipt Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email=f"final-receipt-{final_status}@company.test").one()
        supplier_company = Company(name="PT Final Receipt Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Pengadaan final receipt",
            category="Spare Part", description="Uji finalisasi penerimaan", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier_company, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=100000, lead_time="1 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier_company.id,
            status=final_status)
        db.session.add(order)
        db.session.flush()
        delivery = OrderDelivery(order_id=order.id, carrier="Armada internal",
            tracking_reference="FINAL-RECEIPT-1", status="delivered", created_by_user_id=buyer.id)
        db.session.add(delivery)
        db.session.commit()
        order_id, delivery_id = order.id, delivery.id

    response = client.post(f"/orders/{order_id}/deliveries/{delivery_id}/receipt", data={
        "receipt_status": "accepted",
        "notes": "Penerimaan tidak boleh ditambahkan setelah finalisasi order.",
    })
    assert response.status_code == 409
    with app.app_context():
        assert GoodsReceipt.query.filter_by(delivery_id=delivery_id).count() == 0
        assert OrderDeliveryEvent.query.filter_by(
            delivery_id=delivery_id, event_type="goods_receipt_recorded"
        ).count() == 0
        assert AuditLog.query.filter_by(
            event="GOODS_RECEIPT_RECORDED", object_id=order_id
        ).count() == 0



def test_rental_confirmation_rechecks_buyer_verification(client, app):
    register(client, "buyer", "rental-compliance-buyer@company.test", "PT Rental Compliance Buyer")
    register(client, "supplier", "rental-compliance-supplier@company.test", "PT Rental Compliance Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="rental-compliance-buyer@company.test").one()
        supplier = User.query.filter_by(email="rental-compliance-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Excavator Rental Compliance", category="Excavator",
            description="Unit rental untuk uji verifikasi buyer",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=20)
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start,
            end_date=start + timedelta(days=2), quantity=1,
            buyer_note="Jadwal proyek", status="requested")
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id
        buyer_company_id = buyer.company_id

    with app.app_context():
        db.session.get(Company, buyer_company_id).verification_status = "suspended"
        db.session.commit()

    supplier_client = app.test_client()
    login = supplier_client.post("/login", data={
        "email": "rental-compliance-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    response = supplier_client.post(f"/supplier/rentals/{booking_id}/decision", data={
        "decision": "confirm", "daily_rate": "2500000",
        "pricing_period": "daily", "contract_terms": "Unit tersedia sesuai jadwal kontrak.",
    })
    assert response.status_code == 409
    with app.app_context():
        booking = db.session.get(RentalBooking, booking_id)
        assert booking.status == "requested"
        assert booking.daily_rate is None
        assert AuditLog.query.filter_by(
            event="RENTAL_BOOKING_CONFIRMED", object_id=booking_id
        ).count() == 0


@pytest.mark.parametrize(("amount_field", "fractional_amount"), [
    ("daily_rate", "2500000.50"),
    ("mobilization_fee", "1500000.50"),
    ("demobilization_fee", "1000000.50"),
    ("overtime_hourly_rate", "150000.50"),
])
def test_rental_confirmation_rejects_fractional_idr_amounts(
    client, app, amount_field, fractional_amount
):
    suffix = amount_field.replace("_", "-")
    buyer_email = f"rental-fractional-buyer-{suffix}@company.test"
    supplier_email = f"rental-fractional-supplier-{suffix}@company.test"
    register(client, "buyer", buyer_email, f"PT Fractional Buyer {suffix}")
    register(client, "supplier", supplier_email, f"PT Fractional Supplier {suffix}")
    with app.app_context():
        buyer = User.query.filter_by(email=buyer_email).one()
        supplier = User.query.filter_by(email=supplier_email).one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title=f"Rental fractional {suffix}", category="Excavator",
            description="Unit rental untuk pengujian nominal rupiah bulat",
            province="Kalimantan Timur", city="Balikpapan", stock_qty=2, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=25)
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.company_id,
            requested_by_user_id=buyer.id, start_date=start,
            end_date=start + timedelta(days=2), quantity=1, status="requested")
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id

    supplier_client = app.test_client()
    login = supplier_client.post("/login", data={
        "email": supplier_email, "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    form = {
        "decision": "confirm", "daily_rate": "2500000",
        "mobilization_fee": "0", "demobilization_fee": "0",
        "overtime_hourly_rate": "", "pricing_period": "daily",
        "contract_terms": "Unit tersedia sesuai jadwal kontrak.",
    }
    form[amount_field] = fractional_amount
    response = supplier_client.post(
        f"/supplier/rentals/{booking_id}/decision", data=form
    )
    assert response.status_code == 400
    with app.app_context():
        booking = db.session.get(RentalBooking, booking_id)
        assert booking.status == "requested"
        assert booking.daily_rate is None
        assert AuditLog.query.filter_by(
            event="RENTAL_BOOKING_CONFIRMED", object_id=booking_id
        ).count() == 0


@pytest.mark.parametrize(("price_amount", "expected_message"), [
    ("2500000.50", "Harga indikatif harus berupa nominal rupiah bulat"),
    ("bukan-angka", "Harga indikatif harus berupa nominal rupiah bulat"),
    ("NaN", "Harga indikatif harus berupa nominal rupiah bulat"),
])
def test_supplier_listing_rejects_invalid_or_fractional_idr_price(
    client, app, price_amount, expected_message
):
    register(client, "supplier", "listing-invalid-price@company.test", "PT Listing Invalid Price")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-invalid-price@company.test").one()
        supplier.company.verification_status = "verified"
        db.session.commit()
    response = client.post("/supplier/listing/new", data={
        "title": "Listing dengan harga tidak valid", "listing_type": "rental",
        "category": "Excavator", "description": "Uji validasi harga listing.",
        "price_amount": price_amount, "price_unit": "per hari", "stock_qty": "1",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert expected_message.encode() in response.data
    with app.app_context():
        assert Listing.query.filter_by(title="Listing dengan harga tidak valid").count() == 0


@pytest.mark.parametrize(("fractional_field", "fractional_value", "other_amounts"), [
    ("item_price_1", "100.50", {"tax_amount": "0", "delivery_charge": "0"}),
    ("tax_amount", "0.50", {"item_price_1": "100", "delivery_charge": "0.50"}),
    ("delivery_charge", "0.50", {"item_price_1": "100", "tax_amount": "0.50"}),
])
def test_rfq_quote_rejects_fractional_component_even_when_invoice_total_is_whole(
    client, app, fractional_field, fractional_value, other_amounts
):
    register(client, "supplier", "rfq-fractional-idr@company.test", "PT RFQ Fractional IDR")
    with app.app_context():
        supplier = User.query.filter_by(email="rfq-fractional-idr@company.test").one()
        supplier.company.verification_status = "verified"
        supplier_company_id = supplier.company_id
        buyer_company = Company(name="PT RFQ Fractional Buyer",
            province="Kalimantan Timur", city="Balikpapan", verification_status="verified")
        db.session.add(buyer_company)
        db.session.flush()
        listing = Listing(company_id=supplier_company_id, listing_type="part",
            title="Filter untuk RFQ fractional", category="Sparepart",
            description="Listing untuk pengujian nominal rupiah",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        rfq = RFQ(buyer_company_id=buyer_company.id, title="RFQ harga rupiah bulat",
            category="Sparepart", description="Pengujian setiap komponen harga",
            quantity=2, unit="pcs", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([listing, rfq])
        db.session.flush()
        db.session.add(RFQItem(rfq_id=rfq.id, position=1,
            description="Filter hydraulic", quantity=2, unit="pcs"))
        rfq_id = rfq.id
        db.session.commit()

    supplier_client = app.test_client()
    login = supplier_client.post("/login", data={
        "email": "rfq-fractional-idr@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    form = {
        "item_price_1": "100", "tax_amount": "0", "delivery_charge": "0",
        "lead_time": "3 hari",
        "valid_until": (date.today() + timedelta(days=7)).isoformat(),
        "warranty_terms": "Garansi 30 hari",
    }
    form.update(other_amounts)
    form[fractional_field] = fractional_value
    response = supplier_client.post(f"/supplier/rfq/{rfq_id}", data=form)
    assert response.status_code == 200
    assert b"Total penawaran IDR harus berupa rupiah bulat" in response.data
    with app.app_context():
        assert Quote.query.filter_by(rfq_id=rfq_id).count() == 0


def test_pending_buyer_company_cannot_award_existing_quote(client, app):
    register(client, "buyer", "pending-award-buyer@company.test", "PT Pending Award Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="pending-award-buyer@company.test").one()
        supplier = Company(name="PT Verified Award Supplier",
            province="Kalimantan Timur", city="Balikpapan", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="RFQ buyer pending verification",
            category="Excavator", description="Buyer must remain verified to award",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        listing = Listing(company_id=supplier.id, listing_type="equipment",
            title="Excavator verified supplier", category="Excavator",
            description="Listing aktif supplier terverifikasi",
            province="Kalimantan Timur", city="Balikpapan", status="published")
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add_all([listing, quote])
        db.session.commit()
        quote_id, rfq_id = quote.id, rfq.id
        buyer.company.verification_status = "pending"
        db.session.commit()

    response = client.post(f"/buyer/quote/{quote_id}/accept")
    assert response.status_code == 409
    with app.app_context():
        assert Order.query.filter_by(rfq_id=rfq_id).count() == 0
        assert db.session.get(RFQ, rfq_id).status == "open"
        assert db.session.get(Quote, quote_id).status == "submitted"


def test_supplier_rental_price_form_uses_whole_rupiah_steps(client, app):
    register(client, "supplier", "rental-price-form@company.test", "PT Rental Price Form")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-price-form@company.test").one()
        supplier.company.verification_status = "verified"
        buyer_company = Company(
            name="PT Rental Price Form Buyer", province="DKI Jakarta",
            city="Jakarta", verification_status="verified",
        )
        db.session.add(buyer_company)
        db.session.flush()
        buyer = User(
            email="rental-price-form-buyer@company.test", role="buyer",
            company_id=buyer_company.id, company_role="owner",
        )
        buyer.set_password("correct-horse-battery-staple")
        db.session.add(buyer)
        db.session.flush()
        listing = Listing(
            company_id=supplier.company_id, listing_type="rental",
            title="Rental Price Form Excavator", category="Excavator",
            description="Unit untuk pengujian form tarif", province="DKI Jakarta",
            city="Jakarta", stock_qty=2, status="published",
        )
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=5)
        db.session.add(RentalBooking(
            listing_id=listing.id, buyer_company_id=buyer_company.id,
            requested_by_user_id=buyer.id, start_date=start,
            end_date=start + timedelta(days=2), quantity=1, status="requested",
        ))
        db.session.commit()

    response = client.get("/supplier/rentals")
    assert response.status_code == 200
    # The server rejects fractional rupiah for all four price components;
    # the browser controls must advertise the same whole-rupiah increment.
    assert response.data.count(b'step="1"') >= 4
    assert b'name="daily_rate" type="number" min="1" step="1"' in response.data
    assert b'name="mobilization_fee" type="number" min="0" step="1"' in response.data
    assert b'name="demobilization_fee" type="number" min="0" step="1"' in response.data
    assert b'name="overtime_hourly_rate" type="number" min="0" step="1"' in response.data


def test_buyer_rental_booking_history_is_paginated_and_tenant_scoped(client, app):
    register(client, "supplier", "rental-history-supplier@company.test",
        "PT Rental History Supplier")
    register(client, "buyer", "rental-history-buyer@company.test",
        "PT Rental History Buyer")
    with app.app_context():
        supplier = User.query.filter_by(email="rental-history-supplier@company.test").one()
        buyer = User.query.filter_by(email="rental-history-buyer@company.test").one()
        supplier.company.verification_status = "verified"
        buyer.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="rental",
            title="Rental History Excavator", category="Excavator",
            description="Unit for pagination regression", province="DKI Jakarta",
            city="Jakarta", stock_qty=30, status="published")
        db.session.add(listing)
        db.session.flush()
        start = date.today() + timedelta(days=30)
        for index in range(27):
            db.session.add(RentalBooking(
                listing_id=listing.id, buyer_company_id=buyer.company_id,
                requested_by_user_id=buyer.id, start_date=start,
                end_date=start + timedelta(days=2), quantity=1,
                buyer_note=f"history-page-{index:02d}", status="requested",
            ))
        db.session.commit()

    client.post("/logout")
    client.post("/login", data={"email": "rental-history-buyer@company.test",
        "password": "correct-horse-battery-staple"})
    first = client.get("/rental-bookings")
    assert first.status_code == 200
    assert b"27 permintaan" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"history-page-26" in first.data
    assert b"history-page-02" in first.data
    assert b"history-page-01" not in first.data
    assert b"page=2" in first.data

    second = client.get("/rental-bookings?page=2")
    assert second.status_code == 200
    assert b"27 permintaan" in second.data
    assert b"Halaman 2 dari 2" in second.data
    assert b"history-page-01" in second.data
    assert b"history-page-00" in second.data
    assert b"history-page-02" not in second.data
    assert b"page=1" in second.data

    # Supplier-side booking management has the same bounded pagination.
    client.post("/logout")
    client.post("/login", data={"email": "rental-history-supplier@company.test",
        "password": "correct-horse-battery-staple"})
    supplier_first = client.get("/supplier/rentals")
    assert supplier_first.status_code == 200
    assert b"27 booking" in supplier_first.data
    assert b"Halaman 1 dari 2" in supplier_first.data
    assert b"history-page-26" in supplier_first.data
    assert b"history-page-01" not in supplier_first.data
    supplier_second = client.get("/supplier/rentals?page=2")
    assert supplier_second.status_code == 200
    assert b"Halaman 2 dari 2" in supplier_second.data
    assert b"history-page-01" in supplier_second.data
    assert b"history-page-00" in supplier_second.data

    # A different buyer must never see another tenant's booking history.
    register(client, "buyer", "rental-history-other@company.test",
        "PT Other Rental History Buyer")
    client.post("/logout")
    client.post("/login", data={"email": "rental-history-other@company.test",
        "password": "correct-horse-battery-staple"})
    other = client.get("/rental-bookings")
    assert other.status_code == 200
    assert b"0 permintaan" in other.data
    assert b"history-page-" not in other.data


def test_notification_inbox_paginates_and_remains_recipient_scoped(client, app):
    with app.app_context():
        company = Company(name="PT Notification Pagination",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        member = User(email="notification-pagination@company.test",
            role="buyer", company=company)
        member.set_password("correct-horse-battery-staple")
        other_company = Company(name="PT Other Notification Pagination",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        other = User(email="notification-pagination-other@company.test",
            role="buyer", company=other_company)
        other.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member, other_company, other])
        db.session.flush()
        for index in range(27):
            db.session.add(Notification(
                recipient_user_id=member.id,
                title=f"Notification page {index:02d}",
                body=f"Private inbox item {index:02d}",
                target_url="/dashboard",
            ))
        db.session.add(Notification(
            recipient_user_id=other.id, title="Other tenant secret",
            body="Must never be visible", target_url="/dashboard",
        ))
        db.session.commit()

    client.post("/logout")
    client.post("/login", data={"email": "notification-pagination@company.test",
        "password": "correct-horse-battery-staple"})
    first = client.get("/notifications")
    assert first.status_code == 200
    assert b"27 notifikasi" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Notification page 26" in first.data
    assert b"Notification page 02" in first.data
    assert b"Notification page 01" not in first.data
    assert b"page=2" in first.data
    assert b"Other tenant secret" not in first.data

    second = client.get("/notifications?page=2")
    assert second.status_code == 200
    assert b"Halaman 2 dari 2" in second.data
    assert b"Notification page 01" in second.data
    assert b"Notification page 00" in second.data
    assert b"Notification page 02" not in second.data
    assert b"page=1" in second.data
    assert b"Other tenant secret" not in second.data


def test_admin_audit_trail_paginates_all_filtered_events(client, app):
    with app.app_context():
        db.session.add_all([
            AuditLog(event="AUDIT_PAGINATION_TEST", object_type="test",
                object_id=index, details=f"audit-row-{index:03d}")
            for index in range(205)
        ])
        db.session.commit()

    admin_client = app.test_client()
    admin_client.post("/login", data={
        "email": "admin@alathub.test", "password": "admin-password-very-long"
    })

    first_page = admin_client.get("/admin/audit?event=AUDIT_PAGINATION_TEST")
    assert first_page.status_code == 200
    assert b"205 aktivitas sesuai filter" in first_page.data
    assert b"Halaman 1 dari 5" in first_page.data
    assert b"audit-row-204" in first_page.data
    assert b"audit-row-155" in first_page.data
    assert b"audit-row-154" not in first_page.data
    assert b"page=2" in first_page.data

    last_page = admin_client.get("/admin/audit?event=AUDIT_PAGINATION_TEST&page=5")
    assert last_page.status_code == 200
    assert b"Halaman 5 dari 5" in last_page.data
    assert b"audit-row-004" in last_page.data
    assert b"audit-row-000" in last_page.data
    assert b"audit-row-005" not in last_page.data
    assert b"AUDIT_PAGINATION_TEST" in last_page.data

    clamped_page = admin_client.get("/admin/audit?event=AUDIT_PAGINATION_TEST&page=999")
    assert clamped_page.status_code == 200
    assert b"Halaman 5 dari 5" in clamped_page.data


def test_rfq_message_history_is_paginated_and_scoped_to_current_rfq(client, app):
    register(client, "buyer", "rfq-pagination-buyer@company.test", "PT RFQ Pagination Buyer")
    with app.app_context():
        from app import RFQMessage
        buyer = User.query.filter_by(email="rfq-pagination-buyer@company.test").one()
        supplier_company = Company(
            name="PT RFQ Pagination Supplier", province="Kalimantan Timur",
            city="Balikpapan", verification_status="verified",
        )
        rfq = RFQ(
            buyer_company_id=buyer.company_id, title="RFQ Pagination",
            category="Excavator", description="Kebutuhan unit",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        other_rfq = RFQ(
            buyer_company_id=buyer.company_id, title="RFQ Lain",
            category="Excavator", description="RFQ terpisah",
            quantity=1, unit="unit", province="Kalimantan Timur", city="Balikpapan",
        )
        db.session.add_all([supplier_company, rfq, other_rfq])
        db.session.flush()
        for index in range(27):
            db.session.add(RFQMessage(
                rfq_id=rfq.id, sender_user_id=buyer.id,
                sender_company_id=buyer.company_id,
                recipient_company_id=supplier_company.id,
                body=f"Pesan negosiasi {index:02d}",
            ))
        db.session.add(RFQMessage(
            rfq_id=other_rfq.id, sender_user_id=buyer.id,
            sender_company_id=buyer.company_id,
            recipient_company_id=supplier_company.id,
            body="Pesan dari RFQ lain yang tidak boleh tercampur",
        ))
        db.session.commit()
        rfq_id = rfq.id

    first = client.get(f"/rfq/{rfq_id}/messages")
    assert first.status_code == 200
    assert b"27 pesan" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Pesan negosiasi 00" in first.data
    assert b"Pesan negosiasi 24" in first.data
    assert b"Pesan negosiasi 25" not in first.data
    assert b"RFQ lain yang tidak boleh tercampur" not in first.data

    second = client.get(f"/rfq/{rfq_id}/messages?page=2")
    assert second.status_code == 200
    assert b"Halaman 2 dari 2" in second.data
    assert b"Pesan negosiasi 25" in second.data
    assert b"Pesan negosiasi 26" in second.data
    assert b"Pesan negosiasi 00" not in second.data

    clamped = client.get(f"/rfq/{rfq_id}/messages?page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data
    assert b"Pesan negosiasi 26" in clamped.data


def test_company_team_members_and_pending_invitations_are_paginated_and_tenant_scoped(client, app):
    register(client, "buyer", "team-pagination-owner@company.test", "PT Team Pagination")
    with app.app_context():
        owner = User.query.filter_by(email="team-pagination-owner@company.test").one()
        company_id = owner.company_id
        other_company = Company(
            name="PT Tenant Lain", province="DKI Jakarta", city="Jakarta",
            verification_status="verified",
        )
        db.session.add(other_company)
        db.session.flush()
        for index in range(26):
            member = User(
                email=f"team-member-{index:02d}@company.test",
                role="buyer", company_id=company_id, company_role="staff",
            )
            member.set_password("correct-horse-battery-staple")
            db.session.add(member)
        for index in range(27):
            db.session.add(CompanyInvitation(
                company_id=company_id, invited_by_user_id=owner.id,
                email=f"invite-{index:02d}@company.test", company_role="staff",
                token_hash=hashlib.sha256(f"team-invite-{index}".encode()).hexdigest(),
                status="pending", expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            ))
        other_member = User(
            email="other-tenant-member@company.test", role="supplier",
            company_id=other_company.id, company_role="staff",
        )
        other_member.set_password("correct-horse-battery-staple")
        db.session.add(other_member)
        db.session.flush()
        db.session.add(CompanyInvitation(
            company_id=other_company.id, invited_by_user_id=other_member.id,
            email="private-other-tenant@company.test", company_role="staff",
            token_hash=hashlib.sha256(b"other-tenant-invite").hexdigest(),
            status="pending", expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        ))
        db.session.commit()

    first = client.get("/company/team")
    assert first.status_code == 200
    assert b"27 anggota" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"27 undangan" in first.data
    assert b"Undangan lebih lama" in first.data
    assert b"private-other-tenant@company.test" not in first.data

    second_members = client.get("/company/team?member_page=2&invitation_page=1")
    assert second_members.status_code == 200
    assert b"Halaman 2 dari 2" in second_members.data
    assert b"team-member-25@company.test" in second_members.data
    assert b"team-member-00@company.test" not in second_members.data
    assert b"Halaman 1 dari 2" in second_members.data

    second_invitations = client.get("/company/team?member_page=1&invitation_page=2")
    assert second_invitations.status_code == 200
    assert b"Halaman 2 dari 2" in second_invitations.data
    assert b"invite-26@company.test" in second_invitations.data
    assert b"invite-00@company.test" not in second_invitations.data

    clamped = client.get("/company/team?member_page=999&invitation_page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data


def test_buyer_dashboard_rfq_history_is_paginated_and_tenant_scoped(client, app):
    register(client, "buyer", "dashboard-page-buyer@company.test", "PT Dashboard Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="dashboard-page-buyer@company.test").one()
        other_company = Company(
            name="PT Dashboard Other", province="DKI Jakarta", city="Jakarta",
            verification_status="verified",
        )
        db.session.add(other_company)
        db.session.flush()
        for index in range(27):
            db.session.add(RFQ(
                buyer_company_id=buyer.company_id, title=f"RFQ Dashboard {index:02d}",
                category="Excavator", description="Kebutuhan proyek",
                quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta",
            ))
        db.session.add(RFQ(
            buyer_company_id=other_company.id, title="RFQ tenant lain",
            category="Excavator", description="Tidak boleh tampil",
            quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta",
        ))
        db.session.commit()

    first = client.get("/dashboard")
    assert first.status_code == 200
    assert b"27 RFQ" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"RFQ Dashboard 26" in first.data
    assert b"RFQ Dashboard 01" in first.data
    assert b"RFQ Dashboard 00" not in first.data
    assert b"RFQ tenant lain" not in first.data

    second = client.get("/dashboard?rfq_page=2")
    assert second.status_code == 200
    assert b"Halaman 2 dari 2" in second.data
    assert b"RFQ Dashboard 00" in second.data
    assert b"RFQ Dashboard 26" not in second.data

    clamped = client.get("/dashboard?rfq_page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data


def test_supplier_dashboard_rfq_and_listing_lists_are_paginated(client, app):
    register(client, "supplier", "dashboard-page-supplier@company.test", "PT Dashboard Supplier")
    with app.app_context():
        supplier = User.query.filter_by(email="dashboard-page-supplier@company.test").one()
        supplier_company = supplier.company
        supplier_company.verification_status = "verified"
        supplier_company.province = "DKI Jakarta"
        for index in range(27):
            db.session.add(Listing(
                company_id=supplier_company.id, listing_type="equipment",
                title=f"Dashboard Listing {index:02d}", category="Excavator",
                description="Unit untuk proyek", province="DKI Jakarta",
                city="Jakarta", stock_qty=1, status="published",
            ))
            buyer_company = Company(
                name=f"PT Dashboard Buyer {index:02d}", province="DKI Jakarta",
                city="Jakarta", verification_status="verified",
            )
            db.session.add(buyer_company)
            db.session.flush()
            db.session.add(RFQ(
                buyer_company_id=buyer_company.id, title=f"Supplier Match RFQ {index:02d}",
                category="Excavator", description="Kebutuhan unit",
                quantity=1, unit="unit", province="DKI Jakarta", city="Jakarta",
            ))
        db.session.commit()

    first = client.get("/dashboard")
    assert first.status_code == 200
    assert b"27 RFQ cocok" in first.data
    assert b"27 listing" in first.data
    assert b"Halaman 1 dari 2" in first.data
    assert b"Supplier Match RFQ 26" in first.data
    assert b"Dashboard Listing 26" in first.data
    assert b"Supplier Match RFQ 00" not in first.data
    assert b"Dashboard Listing 00" not in first.data

    second_rfqs = client.get("/dashboard?rfq_page=2&listing_page=1")
    assert second_rfqs.status_code == 200
    assert b"Supplier Match RFQ 00" in second_rfqs.data
    assert b"Supplier Match RFQ 26" not in second_rfqs.data
    assert b"Dashboard Listing 26" in second_rfqs.data

    second_listings = client.get("/dashboard?rfq_page=1&listing_page=2")
    assert second_listings.status_code == 200
    assert b"Supplier Match RFQ 26" in second_listings.data
    assert b"Dashboard Listing 00" in second_listings.data
    assert b"Dashboard Listing 26" not in second_listings.data

    clamped = client.get("/dashboard?rfq_page=999&listing_page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data



def test_supplier_rental_calendar_paginates_assets_and_scopes_bookings(client, app):
    supplier_email = "calendar-supplier@alathub.test"
    register(client, "supplier", supplier_email, "Calendar Supplier")

    with app.app_context():
        supplier = User.query.filter_by(email=supplier_email).first()
        buyer_company = Company(
            name="Calendar Buyer", province="DKI Jakarta", city="Jakarta"
        )
        buyer_company.verification_status = "verified"
        buyer = User(
            email="calendar-buyer@alathub.test",
            role="buyer",
            company=buyer_company,
        )
        buyer.set_password("correct-horse-battery-staple")
        db.session.add_all([buyer_company, buyer])
        db.session.flush()

        assets = []
        for index in range(27):
            asset = Listing(
                company_id=supplier.company_id,
                listing_type="rental",
                title=f"Calendar Asset {index:02d}",
                category="Excavator",
                description="Rental calendar pagination test asset",
                province="DKI Jakarta",
                city="Jakarta",
                stock_qty=5,
                status="published",
            )
            db.session.add(asset)
            assets.append(asset)
        db.session.flush()

        first_booking = RentalBooking(
            listing_id=assets[0].id,
            buyer_company_id=buyer_company.id,
            requested_by_user_id=buyer.id,
            start_date=date(2026, 12, 5),
            end_date=date(2026, 12, 15),
            quantity=2,
            daily_rate=Decimal("100"),
            pricing_period="daily",
            status="confirmed",
        )
        last_booking = RentalBooking(
            listing_id=assets[-1].id,
            buyer_company_id=buyer_company.id,
            requested_by_user_id=buyer.id,
            start_date=date(2026, 12, 5),
            end_date=date(2026, 12, 15),
            quantity=3,
            daily_rate=Decimal("100"),
            pricing_period="daily",
            status="confirmed",
        )
        overlapping_booking = RentalBooking(
            listing_id=assets[0].id,
            buyer_company_id=buyer_company.id,
            requested_by_user_id=buyer.id,
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 20),
            quantity=1,
            daily_rate=Decimal("100"),
            pricing_period="daily",
            status="confirmed",
        )
        unconfirmed_booking = RentalBooking(
            listing_id=assets[0].id,
            buyer_company_id=buyer_company.id,
            requested_by_user_id=buyer.id,
            start_date=date(2026, 12, 5),
            end_date=date(2026, 12, 15),
            quantity=4,
            daily_rate=Decimal("100"),
            pricing_period="daily",
            status="requested",
        )
        db.session.add_all([
            first_booking, last_booking, overlapping_booking, unconfirmed_booking
        ])
        db.session.commit()

    page_one = client.get("/supplier/rentals/calendar?month=2026-12&page=1")
    assert page_one.status_code == 200
    assert b"27 aset rental" in page_one.data
    assert b"Halaman 1 dari 2" in page_one.data
    assert b"Calendar Asset 00" in page_one.data
    assert b"Calendar Asset 24" in page_one.data
    assert b"Calendar Asset 26" not in page_one.data
    assert b"2 terpesan" in page_one.data
    # Confirmed overlapping bookings are summed per day; requested bookings
    # do not consume rental capacity.
    assert b"3 terpesan" in page_one.data

    page_two = client.get("/supplier/rentals/calendar?month=2026-12&page=2")
    assert page_two.status_code == 200
    assert b"Halaman 2 dari 2" in page_two.data
    assert b"Calendar Asset 25" in page_two.data
    assert b"Calendar Asset 26" in page_two.data
    assert b"3 terpesan" in page_two.data
    assert b"Calendar Asset 00" not in page_two.data

    clamped = client.get("/supplier/rentals/calendar?month=2026-12&page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data
    assert b"Calendar Asset 26" in clamped.data



def test_order_detail_conversation_is_paginated_and_scoped_to_order(client, app):
    buyer_email = "order-chat-pagination-buyer@alathub.test"
    register(client, "buyer", buyer_email, "PT Order Chat Pagination Buyer")

    with app.app_context():
        buyer = User.query.filter_by(email=buyer_email).one()
        supplier_company = Company(
            name="PT Order Chat Pagination Supplier",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        supplier = User(
            email="order-chat-pagination-supplier@alathub.test",
            role="supplier",
            company=supplier_company,
        )
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(
            buyer_company_id=buyer.company_id,
            title="Order chat pagination RFQ",
            category="Excavator",
            description="Test conversation pagination",
            quantity=1,
            unit="unit",
            province="DKI Jakarta",
            city="Jakarta",
        )
        db.session.add_all([supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id,
            supplier_company_id=supplier_company.id,
            unit_price=1000000,
            lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id,
            quote_id=quote.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id,
        )
        db.session.add(order)
        db.session.flush()
        other_rfq = RFQ(
            buyer_company_id=buyer.company_id,
            title="Other order chat RFQ",
            category="Excavator",
            description="Tenant/order isolation test",
            quantity=1,
            unit="unit",
            province="DKI Jakarta",
            city="Jakarta",
        )
        db.session.add(other_rfq)
        db.session.flush()
        other_quote = Quote(
            rfq_id=other_rfq.id,
            supplier_company_id=supplier_company.id,
            unit_price=1000000,
            lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(other_quote)
        db.session.flush()
        other_order = Order(
            rfq_id=other_rfq.id,
            quote_id=other_quote.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id,
        )
        db.session.add(other_order)
        db.session.flush()

        base_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
        for index in range(27):
            db.session.add(OrderMessage(
                order_id=order.id,
                sender_user_id=buyer.id,
                sender_company_id=buyer.company_id,
                recipient_company_id=supplier_company.id,
                body=f"Order message {index:02d}",
                created_at=base_time + timedelta(minutes=index),
            ))
        db.session.add(OrderMessage(
            order_id=other_order.id,
            sender_user_id=buyer.id,
            sender_company_id=buyer.company_id,
            recipient_company_id=supplier_company.id,
            body="Private message for another order",
        ))
        payment_base_time = datetime(2026, 12, 3, tzinfo=timezone.utc)
        for index in range(27):
            payment = PaymentRecord(
                order_id=order.id, submitted_by_user_id=buyer.id,
                amount=Decimal("1000.00"), method="bank_transfer_manual",
                transaction_reference=f"ORDER-PAYMENT-PAGE-{index:02d}",
                status="verified", created_at=payment_base_time + timedelta(minutes=index),
            )
            db.session.add(payment)
            db.session.flush()
            db.session.add(PaymentRefund(
                payment_id=payment.id, recorded_by_user_id=buyer.id,
                amount=Decimal("100.00"),
                transaction_reference=f"ORDER-REFUND-PAGE-{index:02d}",
                admin_note=f"Refund record {index:02d}",
                created_at=payment_base_time + timedelta(minutes=index),
            ))
        order_id = order.id
        db.session.commit()

    first_page = client.get(f"/orders/{order_id}?message_page=1")
    assert first_page.status_code == 200
    assert b"27 pesan" in first_page.data
    assert b"Halaman 1 dari 2" in first_page.data
    assert b"Order message 00" in first_page.data
    assert b"Order message 24" in first_page.data
    assert b"Order message 25" not in first_page.data
    assert b"Private message for another order" not in first_page.data

    second_page = client.get(f"/orders/{order_id}?message_page=2")
    assert second_page.status_code == 200
    assert b"Halaman 2 dari 2" in second_page.data
    assert b"Order message 25" in second_page.data
    assert b"Order message 26" in second_page.data
    assert b"Order message 24" not in second_page.data

    with app.app_context():
        order = db.session.get(Order, order_id)
        buyer = User.query.filter_by(email=buyer_email).one()
        base_time = datetime(2026, 12, 2, tzinfo=timezone.utc)
        for index in range(27):
            db.session.add(AuditLog(
                actor_user_id=buyer.id, event=f"ORDER_EVENT_{index:02d}",
                object_type="order", object_id=order.id, details=f"Timeline event {index:02d}",
                created_at=base_time + timedelta(minutes=index),
            ))
            db.session.add(OrderUpdate(
                order_id=order.id, actor_user_id=buyer.id, actor_company_id=buyer.company_id,
                milestone=f"milestone_{index:02d}", description=f"Order update {index:02d}",
                created_at=base_time + timedelta(minutes=index),
            ))
        db.session.commit()

    payments_first = client.get(f"/orders/{order_id}?payment_page=1")
    assert payments_first.status_code == 200
    assert b"27 pembayaran" in payments_first.data
    assert b"Halaman 1 dari 2" in payments_first.data
    assert b"ORDER-PAYMENT-PAGE-26" in payments_first.data
    assert b"ORDER-PAYMENT-PAGE-02" in payments_first.data
    assert b"ORDER-PAYMENT-PAGE-01" not in payments_first.data
    assert b"Refund tercatat: 100.00" in payments_first.data
    payments_second = client.get(f"/orders/{order_id}?payment_page=2")
    assert b"ORDER-PAYMENT-PAGE-01" in payments_second.data
    assert b"ORDER-PAYMENT-PAGE-00" in payments_second.data

    refunds_first = client.get(f"/orders/{order_id}?refund_page=1")
    assert refunds_first.status_code == 200
    assert b"27 refund" in refunds_first.data
    assert b"ORDER-REFUND-PAGE-26" in refunds_first.data
    assert b"ORDER-REFUND-PAGE-02" in refunds_first.data
    assert b"ORDER-REFUND-PAGE-01" not in refunds_first.data
    refunds_second = client.get(f"/orders/{order_id}?refund_page=2")
    assert b"ORDER-REFUND-PAGE-01" in refunds_second.data
    assert b"ORDER-REFUND-PAGE-00" in refunds_second.data

    timeline_first = client.get(f"/orders/{order_id}?timeline_page=1")
    assert b"27 aktivitas" in timeline_first.data
    assert b"Timeline event 00" in timeline_first.data
    assert b"Timeline event 24" in timeline_first.data
    assert b"Timeline event 25" not in timeline_first.data
    timeline_second = client.get(f"/orders/{order_id}?timeline_page=2")
    assert b"Timeline event 25" in timeline_second.data
    assert b"Timeline event 26" in timeline_second.data

    updates_first = client.get(f"/orders/{order_id}?update_page=1")
    assert b"27 update" in updates_first.data
    assert b"Order update 26" in updates_first.data
    assert b"Order update 02" in updates_first.data
    assert b"Order update 01" not in updates_first.data
    updates_second = client.get(f"/orders/{order_id}?update_page=2")
    assert b"Order update 01" in updates_second.data
    assert b"Order update 00" in updates_second.data

    clamped = client.get(f"/orders/{order_id}?message_page=999")
    assert clamped.status_code == 200
    assert b"Halaman 2 dari 2" in clamped.data
    assert b"Order message 26" in clamped.data


def test_admin_payment_reconciliation_aggregates_all_refunds_and_renders_only_five_latest(client, app):
    register(client, "buyer", "refund-pagination-buyer@company.test", "PT Refund Pagination Buyer")
    with app.app_context():
        buyer = User.query.filter_by(email="refund-pagination-buyer@company.test").one()
        admin_user = User.query.filter_by(email="admin@alathub.test").one()
        supplier = Company(name="PT Refund Pagination Supplier", province="DKI Jakarta",
            city="Jakarta", verification_status="verified")
        rfq = RFQ(buyer_company_id=buyer.company_id, title="Refund pagination order",
            category="Spare Part", description="Refund history bounded loading", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add_all([supplier, rfq])
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier.id,
            unit_price=1000000, lead_time="2 hari", valid_until=date.today()+timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer.company_id, supplier_company_id=supplier.id)
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=1000000, transaction_reference="REFUND-PAGINATION-PAYMENT", status="verified")
        db.session.add(payment)
        db.session.flush()
        db.session.add_all([
            PaymentGatewayEvent(
                event_key=hashlib.sha256(b"refund-pagination-duplicate-alert").hexdigest(),
                payment_id=payment.id, provider_order_id="AH-REFUND-PAGINATION",
                provider_status="settlement", processing_result="duplicate_paid_receipt",
            ),
            PaymentGatewayEvent(
                event_key=hashlib.sha256(b"refund-pagination-late-alert").hexdigest(),
                payment_id=payment.id, provider_order_id="AH-REFUND-PAGINATION",
                provider_status="settlement", processing_result="paid_after_cancelled_order",
            ),
        ])
        base_time = datetime(2026, 12, 4, tzinfo=timezone.utc)
        sibling_payments = []
        for index in range(7):
            sibling = PaymentRecord(
                order_id=order.id, submitted_by_user_id=buyer.id,
                amount=1000000, transaction_reference=f"REFUND-PAGINATION-SIBLING-{index:02d}",
                status="verified", created_at=base_time + timedelta(minutes=index),
            )
            db.session.add(sibling)
            sibling_payments.append(sibling)
        db.session.flush()
        oldest_sibling_id = sibling_payments[0].id
        latest_sibling_id = sibling_payments[-1].id
        for index in range(7):
            db.session.add(PaymentRefund(
                payment_id=payment.id, recorded_by_user_id=admin_user.id,
                amount=Decimal("10.00"), transaction_reference=f"REFUND-PAGINATION-{index:02d}",
                admin_note=f"Refund item {index:02d}",
                created_at=base_time + timedelta(minutes=index),
            ))
        # The admin queue only needs the latest proof per order; older files
        # remain accessible from the order document history.
        proof_documents = []
        for index in range(7):
            proof = OrderDocument(
                order_id=order.id, uploaded_by_user_id=buyer.id,
                uploaded_by_company_id=buyer.company_id,
                original_name=f"proof-{index:02d}.pdf",
                storage_name=f"refund-pagination-proof-{index:02d}",
                document_type="bukti transfer", size_bytes=100,
                created_at=base_time + timedelta(minutes=index),
            )
            db.session.add(proof)
            proof_documents.append(proof)
        db.session.flush()
        latest_proof_id = proof_documents[-1].id
        oldest_proof_id = proof_documents[0].id
        order_id = order.id
        db.session.commit()

    admin = app.test_client()
    assert admin.post("/login", data={"email": "admin@alathub.test",
        "password": "admin-password-very-long"}).status_code == 302
    response = admin.get("/admin/payments?status=verified")
    assert response.status_code == 200
    assert b"Refund tercatat: Rp 70.00" in response.data
    for index in range(2, 7):
        assert f"REFUND-PAGINATION-{index:02d}".encode() in response.data
    assert b"REFUND-PAGINATION-00" not in response.data
    assert b"REFUND-PAGINATION-01" not in response.data
    assert f"/orders/{order_id}/documents/{latest_proof_id}".encode() in response.data
    assert f"/orders/{order_id}/documents/{oldest_proof_id}".encode() not in response.data
    assert f"Pembayaran #{latest_sibling_id}".encode() in response.data
    assert f"Pembayaran #{oldest_sibling_id}".encode() not in response.data
    assert b"Menampilkan 5 pembayaran terverifikasi terbaru dari 8" in response.data
    assert b"Kemungkinan pembayaran ganda" in response.data

def test_scheduled_midtrans_cli_rejects_fractional_rupiah_settlement(app, monkeypatch):
    with app.app_context():
        buyer_company = Company(name="PT Fractional Midtrans Buyer",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        supplier_company = Company(name="PT Fractional Midtrans Supplier",
            province="DKI Jakarta", city="Jakarta", verification_status="verified")
        buyer = User(email="fractional-midtrans@company.test", role="buyer",
            company=buyer_company)
        buyer.set_password("correct-horse-battery-staple")
        db.session.add_all([buyer_company, supplier_company, buyer])
        db.session.flush()
        rfq = RFQ(buyer_company_id=buyer_company.id,
            title="Fractional Midtrans settlement", category="Spare Part",
            description="Reject non-whole rupiah provider settlement", quantity=1,
            unit="pcs", province="DKI Jakarta", city="Jakarta")
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(rfq_id=rfq.id, supplier_company_id=supplier_company.id,
            unit_price=175000, lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7))
        db.session.add(quote)
        db.session.flush()
        order = Order(rfq_id=rfq.id, quote_id=quote.id,
            buyer_company_id=buyer_company.id, supplier_company_id=supplier_company.id,
            status="created")
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=Decimal("175000.50"), method="midtrans_snap",
            transaction_reference="FRACTIONAL-MIDTRANS-SETTLEMENT",
            status="submitted", provider_order_id="pending",
            provider_mode="sandbox",
            created_at=datetime.now(timezone.utc) - timedelta(minutes=30))
        db.session.add(payment)
        db.session.flush()
        payment.provider_order_id = f"AH-{order.id}-P{payment.id}"
        db.session.commit()
        payment_id = payment.id
        provider_order_id = payment.provider_order_id

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status",
        lambda order_id, config=None: {
            "order_id": order_id, "gross_amount": "175000.50",
            "currency": "IDR", "status_code": "200",
            "transaction_status": "settlement",
        })
    result = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "25"
    ])
    assert result.exit_code != 0
    with app.app_context():
        payment = db.session.get(PaymentRecord, payment_id)
        assert payment.status == "submitted"
        assert PaymentGatewayEvent.query.filter_by(payment_id=payment_id).count() == 0
        assert AuditLog.query.filter_by(
            event="MIDTRANS_PAYMENT_RECONCILED",
            object_id=payment.order_id,
        ).count() == 0


def test_supplier_inventory_workspace_is_limited_to_operational_roles(client, app):
    register(client, "supplier", "inventory-role-owner@company.test", "PT Inventory Role")
    with app.app_context():
        owner = User.query.filter_by(email="inventory-role-owner@company.test").one()
        owner.company.verification_status = "verified"
        finance = User(email="inventory-role-finance@company.test", role="supplier",
            company_id=owner.company_id, company_role="finance", company_member_active=True)
        finance.set_password("correct-horse-battery-staple")
        procurement = User(email="inventory-role-procurement@company.test", role="supplier",
            company_id=owner.company_id, company_role="procurement", company_member_active=True)
        procurement.set_password("correct-horse-battery-staple")
        listing = Listing(company_id=owner.company_id, listing_type="part",
            title="Operational Inventory Role Test", category="Spare Part",
            description="Role access fixture", province="Kalimantan Timur",
            city="Balikpapan", stock_qty=7, status="published")
        db.session.add_all([finance, procurement, listing])
        db.session.commit()

    finance_client = app.test_client()
    assert finance_client.post("/login", data={
        "email": "inventory-role-finance@company.test",
        "password": "correct-horse-battery-staple",
    }).status_code == 302
    assert finance_client.get("/supplier/inventory").status_code == 403

    procurement_client = app.test_client()
    assert procurement_client.post("/login", data={
        "email": "inventory-role-procurement@company.test",
        "password": "correct-horse-battery-staple",
    }).status_code == 302
    response = procurement_client.get("/supplier/inventory")
    assert response.status_code == 200
    assert b"Operational Inventory Role Test" in response.data


def test_finance_members_cannot_view_rfq_site_visit_workspace(client, app):
    register(client, "buyer", "visit-buyer-owner@company.test", "PT Visit Buyer")
    buyer_owner_password = "correct-horse-battery-staple"
    register(client, "supplier", "visit-supplier-owner@company.test", "PT Visit Supplier")
    supplier_owner_password = "correct-horse-battery-staple"

    with app.app_context():
        buyer_owner = User.query.filter_by(email="visit-buyer-owner@company.test").one()
        supplier_owner = User.query.filter_by(email="visit-supplier-owner@company.test").one()
        buyer_company = buyer_owner.company
        supplier_company = supplier_owner.company
        buyer_finance = User(
            company_id=buyer_company.id,
            email="visit-buyer-finance@company.test",
            role="buyer",
            company_role="finance",
        )
        supplier_finance = User(
            company_id=supplier_company.id,
            email="visit-supplier-finance@company.test",
            role="supplier",
            company_role="finance",
        )
        buyer_finance.set_password("finance-visit-password-long")
        supplier_finance.set_password("supplier-finance-visit-password-long")
        rfq = RFQ(
            buyer_company_id=buyer_company.id,
            title="Kebutuhan Excavator untuk kunjungan",
            category="Excavator",
            description="RFQ untuk pengujian hak akses jadwal kunjungan.",
            quantity=Decimal("1"),
            unit="unit",
            province="Kalimantan Timur",
            city="Balikpapan",
            status="open",
        )
        db.session.add_all([buyer_finance, supplier_finance, rfq])
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id,
            supplier_company_id=supplier_company.id,
            unit_price=Decimal("1000000"),
            lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.commit()
        rfq_id = rfq.id

    client.post("/logout")
    assert client.post("/login", data={
        "email": "visit-buyer-finance@company.test",
        "password": "finance-visit-password-long",
    }).status_code == 302
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 403

    client.post("/logout")
    assert client.post("/login", data={
        "email": "visit-supplier-finance@company.test",
        "password": "supplier-finance-visit-password-long",
    }).status_code == 302
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 403

    client.post("/logout")
    assert client.post("/login", data={
        "email": "visit-supplier-owner@company.test",
        "password": supplier_owner_password,
    }).status_code == 302
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 200

    client.post("/logout")
    assert client.post("/login", data={
        "email": "visit-buyer-owner@company.test",
        "password": buyer_owner_password,
    }).status_code == 302
    assert client.get(f"/rfq/{rfq_id}/site-visits").status_code == 200


def test_finance_member_cannot_read_order_conversation_but_can_review_financial_order_data(client, app):
    buyer_email = "order-finance-privacy-buyer@alathub.test"
    register(client, "buyer", buyer_email, "PT Order Finance Privacy Buyer")

    with app.app_context():
        buyer = User.query.filter_by(email=buyer_email).one()
        finance = User(
            email="order-finance-privacy-member@alathub.test",
            role="buyer",
            company_id=buyer.company_id,
            company_role="finance",
            company_member_active=True,
        )
        finance.set_password("correct-horse-battery-staple")
        supplier_company = Company(
            name="PT Order Finance Privacy Supplier",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        supplier = User(
            email="order-finance-privacy-supplier@alathub.test",
            role="supplier",
            company=supplier_company,
        )
        supplier.set_password("correct-horse-battery-staple")
        rfq = RFQ(
            buyer_company_id=buyer.company_id,
            title="Order finance privacy RFQ",
            category="Spare Part",
            description="Financial role access boundary",
            quantity=1,
            unit="unit",
            province="DKI Jakarta",
            city="Jakarta",
        )
        db.session.add_all([finance, supplier_company, supplier, rfq])
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id,
            supplier_company_id=supplier_company.id,
            unit_price=1000000,
            lead_time="3 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id,
            quote_id=quote.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier_company.id,
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(OrderMessage(
            order_id=order.id,
            sender_user_id=buyer.id,
            sender_company_id=buyer.company_id,
            recipient_company_id=supplier_company.id,
            body="INTERNAL_OPERATIONAL_DETAIL_SHOULD_NOT_BE_VISIBLE_TO_FINANCE",
        ))
        order_id = order.id
        db.session.commit()

    finance_client = app.test_client()
    assert finance_client.post("/login", data={
        "email": "order-finance-privacy-member@alathub.test",
        "password": "correct-horse-battery-staple",
    }).status_code == 302
    response = finance_client.get(f"/orders/{order_id}")
    assert response.status_code == 200
    assert b"INTERNAL_OPERATIONAL_DETAIL_SHOULD_NOT_BE_VISIBLE_TO_FINANCE" not in response.data
    assert b"Rincian item order" in response.data
    assert b"Dokumen order (akses terbatas)" in response.data
    denied = finance_client.post(f"/orders/{order_id}/messages", data={
        "body": "Finance tidak boleh mengirim pesan operasional."
    })
    assert denied.status_code == 403
    with app.app_context():
        assert OrderMessage.query.filter_by(order_id=order_id).count() == 1

def test_listing_photo_upload_strips_exif_metadata_before_publication(client, app, monkeypatch):
    register(client, "supplier", "listing-photo-exif@company.test", "PT Listing Photo EXIF")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-photo-exif@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="EXIF sanitization listing", category="Spare Part",
            description="Public photo must not expose camera metadata.",
            province="DKI Jakarta", city="Jakarta", stock_qty=1, status="paused")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    original = Image.new("RGB", (16, 12), (40, 80, 120))
    exif = Image.Exif()
    exif[0x010F] = "Private Camera Manufacturer"
    exif[0x010E] = "Private location metadata"
    exif[0x0112] = 6  # Rotate pixels and remove the orientation tag on publication.
    source = BytesIO()
    original.save(source, format="JPEG", exif=exif)
    stored = {}
    monkeypatch.setattr(app_module, "scan_upload", lambda raw, config: None)
    monkeypatch.setattr(app_module, "save_private_file",
        lambda name, raw, config: stored.__setitem__(name, raw))

    response = client.post(f"/supplier/listing/{listing_id}/photos", data={
        "photos": (BytesIO(source.getvalue()), "excavator.jpg"),
    }, content_type="multipart/form-data")
    assert response.status_code == 302
    assert len(stored) == 1
    sanitized = Image.open(BytesIO(next(iter(stored.values()))))
    assert sanitized.format == "JPEG"
    assert sanitized.size == (12, 16)
    assert not sanitized.getexif()
    assert b"Private Camera Manufacturer" not in next(iter(stored.values()))

def test_listing_png_upload_strips_text_metadata(client, app, monkeypatch):
    from PIL.PngImagePlugin import PngInfo

    register(client, "supplier", "listing-photo-png-meta@company.test", "PT Listing PNG Metadata")
    with app.app_context():
        supplier = User.query.filter_by(email="listing-photo-png-meta@company.test").one()
        supplier.company.verification_status = "verified"
        listing = Listing(company_id=supplier.company_id, listing_type="part",
            title="PNG metadata listing", category="Spare Part",
            description="PNG text chunks must not be published.",
            province="DKI Jakarta", city="Jakarta", stock_qty=1, status="paused")
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    source = BytesIO()
    metadata = PngInfo()
    metadata.add_text("Comment", "Private supplier contact and location notes")
    Image.new("RGBA", (10, 10), (20, 40, 60, 128)).save(
        source, format="PNG", pnginfo=metadata
    )
    stored = {}
    monkeypatch.setattr(app_module, "scan_upload", lambda raw, config: None)
    monkeypatch.setattr(app_module, "save_private_file",
        lambda name, raw, config: stored.__setitem__(name, raw))

    response = client.post(f"/supplier/listing/{listing_id}/photos", data={
        "photos": (BytesIO(source.getvalue()), "excavator.png"),
    }, content_type="multipart/form-data")
    assert response.status_code == 302
    sanitized = Image.open(BytesIO(next(iter(stored.values()))))
    assert sanitized.format == "PNG"
    assert sanitized.mode == "RGBA"
    assert "Comment" not in sanitized.info




def test_company_invitation_token_page_is_not_cached_or_sent_as_referrer(client):
    import re

    register(client, "buyer", "invite-header-owner@company.test", "PT Invite Header")
    response = client.post("/company/team/invite", data={
        "email": "invite-header-member@company.test",
        "company_role": "staff",
    }, follow_redirects=True)
    match = re.search(
        r"http://localhost/company/invitation/([A-Za-z0-9_-]+)",
        response.get_data(as_text=True),
    )
    assert match
    invitation_page = client.get(f"/company/invitation/{match.group(1)}")
    assert invitation_page.status_code == 200
    assert invitation_page.headers["Cache-Control"] == "no-store, private"
    assert invitation_page.headers["Pragma"] == "no-cache"
    assert invitation_page.headers["Referrer-Policy"] == "no-referrer"


def test_delivery_evidence_rejects_cross_order_delivery_association(client, app):
    register(client, "buyer", "evidence-owner@company.test", "PT Evidence Owner")
    register(client, "buyer", "evidence-other@company.test", "PT Evidence Other")
    register(client, "supplier", "evidence-supplier@company.test", "PT Evidence Supplier")
    with app.app_context():
        owner = User.query.filter_by(email="evidence-owner@company.test").one()
        other = User.query.filter_by(email="evidence-other@company.test").one()
        supplier = User.query.filter_by(email="evidence-supplier@company.test").one()
        supplier.company.verification_status = "verified"

        def make_order(buyer, suffix):
            rfq = RFQ(
                buyer_company_id=buyer.company_id,
                title=f"Evidence isolation {suffix}",
                category="Excavator",
                description="Delivery evidence tenant isolation",
                quantity=1,
                unit="unit",
                province="DKI Jakarta",
                city="Jakarta",
            )
            db.session.add(rfq)
            db.session.flush()
            quote = Quote(
                rfq_id=rfq.id,
                supplier_company_id=supplier.company_id,
                unit_price=1000000,
                lead_time="2 hari",
                valid_until=date.today() + timedelta(days=7),
            )
            db.session.add(quote)
            db.session.flush()
            order = Order(
                rfq_id=rfq.id,
                quote_id=quote.id,
                buyer_company_id=buyer.company_id,
                supplier_company_id=supplier.company_id,
                status="in_progress",
            )
            db.session.add(order)
            db.session.flush()
            delivery = OrderDelivery(
                order_id=order.id,
                carrier="Armada uji",
                status="in_transit",
                created_by_user_id=supplier.id,
            )
            db.session.add(delivery)
            db.session.flush()
            return order, delivery

        owner_order, owner_delivery = make_order(owner, "owner")
        other_order, other_delivery = make_order(other, "other")
        # Simulate malformed cross-order rows that normal application routes
        # must never authorize as proof for the wrong order.
        malformed_receipt = GoodsReceipt(
            delivery_id=owner_delivery.id,
            order_id=other_order.id,
            buyer_company_id=other.company_id,
            supplier_company_id=supplier.company_id,
            received_by_user_id=other.id,
            receipt_status="accepted",
            notes="Receipt belongs to another order",
        )
        db.session.add(malformed_receipt)
        # The reverse mismatch must not unlock warranty claims either.
        owner_quote = db.session.get(Quote, owner_order.quote_id)
        owner_quote.warranty_terms = "Garansi 12 bulan"
        db.session.add(GoodsReceipt(
            delivery_id=other_delivery.id,
            order_id=owner_order.id,
            buyer_company_id=owner.company_id,
            supplier_company_id=supplier.company_id,
            received_by_user_id=owner.id,
            receipt_status="accepted",
            notes="Delivery belongs to another order",
        ))
        evidence = DeliveryEvidence(
            delivery_id=other_delivery.id,
            order_id=owner_order.id,
            uploaded_by_user_id=supplier.id,
            evidence_type="dispatch",
            storage_name="cross-order-evidence.pdf",
            original_name="bukti-rahasia.pdf",
            content_type="application/pdf",
            size_bytes=12,
        )
        db.session.add(evidence)
        db.session.commit()
        evidence_id = evidence.id
        owner_order_id, owner_delivery_id = owner_order.id, owner_delivery.id

    client.post("/logout")
    login = client.post("/login", data={
        "email": "evidence-owner@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login.status_code == 302
    assert client.get(f"/delivery-evidence/{evidence_id}").status_code == 404
    # A receipt attached to this delivery but owned by another order must not
    # unlock buyer-only receipt evidence uploads.
    response = client.post(
        f"/orders/{owner_order_id}/deliveries/{owner_delivery_id}/evidence",
        data={"evidence_type": "receipt"},
    )
    assert response.status_code == 409
    # A receipt with this order_id but another order's delivery cannot unlock
    # the warranty claim workflow.
    warranty_response = client.post(
        f"/orders/{owner_order.id}/warranty",
        data={
            "action": "open_claim",
            "category": "defect",
            "description": "Barang mengalami cacat.",
        },
    )
    assert warranty_response.status_code == 409


@pytest.mark.parametrize("initial_receipt_status", ["partial", "rejected"])
def test_buyer_can_confirm_supplier_follow_up_after_partial_or_rejected_receipt(
    client, app, initial_receipt_status
):
    register(client, "buyer", "receipt-followup-buyer@company.test", "PT Receipt Followup Buyer")
    register(client, "supplier", "receipt-followup-supplier@company.test", "PT Receipt Followup Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="receipt-followup-buyer@company.test").one()
        supplier = User.query.filter_by(email="receipt-followup-supplier@company.test").one()
        supplier_company = db.session.get(Company, supplier.company_id)
        supplier_company.verification_status = "verified"
        rfq = RFQ(
            buyer_company_id=buyer.company_id,
            title="Pengadaan komponen pengganti",
            category="Spare Part",
            description="Pengiriman tindak lanjut penerimaan",
            quantity=1,
            unit="pcs",
            province="Kalimantan Timur",
            city="Balikpapan",
        )
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id,
            supplier_company_id=supplier.company_id,
            unit_price=1000000,
            lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id,
            quote_id=quote.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.company_id,
            status="in_progress",
        )
        db.session.add(order)
        db.session.flush()
        delivery = OrderDelivery(
            order_id=order.id,
            carrier="Armada tindak lanjut",
            status="delivered",
            created_by_user_id=supplier.id,
        )
        db.session.add(delivery)
        db.session.flush()
        receipt = GoodsReceipt(
            delivery_id=delivery.id,
            order_id=order.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.company_id,
            received_by_user_id=buyer.id,
            receipt_status=initial_receipt_status,
            notes="Pemeriksaan awal menemukan kekurangan.",
        )
        db.session.add(receipt)
        db.session.commit()
        order_id, delivery_id = order.id, delivery.id

    response = client.get(f"/orders/{order_id}/deliveries")
    assert response.status_code == 200
    assert b"Konfirmasi tindak lanjut dan terima barang" in response.data
    amended = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={
            "receipt_status": "accepted",
            "notes": "Supplier telah melengkapi kekurangan dan buyer memeriksa ulang.",
        },
    )
    assert amended.status_code == 302
    with app.app_context():
        receipt = GoodsReceipt.query.filter_by(delivery_id=delivery_id).one()
        assert receipt.receipt_status == "accepted"
        assert receipt.notes == "Pemeriksaan awal menemukan kekurangan."
        event = OrderDeliveryEvent.query.filter_by(
            delivery_id=delivery_id, event_type="goods_receipt_reassessed"
        ).one()
        assert event.from_status == initial_receipt_status
        assert event.to_status == "accepted"
        assert "memeriksa ulang" in event.note
        assert AuditLog.query.filter_by(
            event="GOODS_RECEIPT_REASSESSED", object_id=order_id
        ).count() == 1

    duplicate = client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/receipt",
        data={"receipt_status": "accepted", "notes": "Penerimaan tidak boleh diubah lagi."},
    )
    assert duplicate.status_code == 409



def test_pending_supplier_can_cancel_confirmed_rental_before_handover(client, app):
    register(client, "buyer", "rental-cancel-buyer@company.test", "PT Rental Cancel Buyer")
    register(client, "supplier", "rental-cancel-supplier@company.test", "PT Rental Cancel Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="rental-cancel-buyer@company.test").one()
        supplier = User.query.filter_by(email="rental-cancel-supplier@company.test").one()
        buyer.company.verification_status = "verified"
        supplier.company.verification_status = "verified"
        listing = Listing(
            company_id=supplier.company_id, listing_type="rental",
            title="Dump Truck Rental", category="Dump Truck",
            description="Unit angkutan proyek", province="Kalimantan Timur",
            city="Balikpapan", stock_qty=1, status="published",
        )
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.id

    buyer_client = app.test_client()
    buyer_client.post("/login", data={
        "email": "rental-cancel-buyer@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert buyer_client.post(
        f"/marketplace/listing/{listing_id}/rental-request",
        data={"start_date": "2027-01-10", "end_date": "2027-01-12",
              "quantity": "1", "buyer_note": "Kebutuhan proyek."},
    ).status_code == 302
    with app.app_context():
        booking = RentalBooking.query.one()
        booking_id = booking.id

    supplier_client = app.test_client()
    supplier_client.post("/login", data={
        "email": "rental-cancel-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert supplier_client.post(
        f"/supplier/rentals/{booking_id}/decision",
        data={"decision": "confirm", "daily_rate": "1000000",
              "pricing_period": "daily", "mobilization_fee": "0",
              "demobilization_fee": "0", "overtime_hourly_rate": "",
              "operator_included": "yes", "fuel_included": "no",
              "contract_terms": "Tarif harian untuk kebutuhan proyek."},
    ).status_code == 302
    with app.app_context():
        supplier = User.query.filter_by(email="rental-cancel-supplier@company.test").one()
        db.session.get(Company, supplier.company_id).verification_status = "pending"
        db.session.commit()

    cancelled = supplier_client.post(
        f"/supplier/rentals/{booking_id}/decision",
        data={"decision": "cancel", "supplier_note": "Operasional dihentikan sementara."},
    )
    assert cancelled.status_code == 302
    with app.app_context():
        booking = db.session.get(RentalBooking, booking_id)
        assert booking.status == "cancelled"
        assert AuditLog.query.filter_by(
            event="RENTAL_BOOKING_CANCELLED_BY_SUPPLIER",
            object_id=booking_id,
        ).count() == 1


def test_pending_midtrans_provider_adjustment_blocks_order_and_delivery_progression(client, app):
    register(client, "buyer", "midtrans-hold-buyer@company.test", "PT Midtrans Hold Buyer")
    register(client, "supplier", "midtrans-hold-supplier@company.test", "PT Midtrans Hold Supplier")
    with app.app_context():
        buyer = User.query.filter_by(email="midtrans-hold-buyer@company.test").one()
        supplier = User.query.filter_by(email="midtrans-hold-supplier@company.test").one()
        supplier.company.verification_status = "verified"
        rfq = RFQ(
            buyer_company_id=buyer.company_id,
            title="Order hold after provider adjustment",
            category="Spare Part",
            description="Pending provider refund must stop fulfillment.",
            quantity=1,
            unit="pcs",
            province="DKI Jakarta",
            city="Jakarta",
        )
        db.session.add(rfq)
        db.session.flush()
        quote = Quote(
            rfq_id=rfq.id,
            supplier_company_id=supplier.company_id,
            unit_price=1000000,
            lead_time="2 hari",
            valid_until=date.today() + timedelta(days=7),
        )
        db.session.add(quote)
        db.session.flush()
        order = Order(
            rfq_id=rfq.id,
            quote_id=quote.id,
            buyer_company_id=buyer.company_id,
            supplier_company_id=supplier.company_id,
            status="supplier_confirmed",
        )
        db.session.add(order)
        db.session.flush()
        payment = PaymentRecord(
            order_id=order.id,
            submitted_by_user_id=buyer.id,
            amount=1000000,
            method="midtrans_snap",
            transaction_reference="MIDTRANS-PENDING-ADJUSTMENT",
            status="verified",
            provider_order_id=f"AH-{order.id}-P1",
            provider_mode="sandbox",
            paid_at=datetime.now(timezone.utc),
        )
        db.session.add(payment)
        db.session.flush()
        adjustment = PaymentProviderAdjustment(
            payment_id=payment.id,
            provider_event_key="midtrans-provider-adjustment-pending",
            provider_status="partial_refund",
            amount=Decimal("400000.00"),
            currency="IDR",
            status="pending",
        )
        delivery = OrderDelivery(
            order_id=order.id,
            carrier="Armada uji",
            status="prepared",
            created_by_user_id=supplier.id,
        )
        db.session.add_all([adjustment, delivery])
        db.session.commit()
        order_id, delivery_id = order.id, delivery.id

    supplier_client = app.test_client()
    login_response = supplier_client.post("/login", data={
        "email": "midtrans-hold-supplier@company.test",
        "password": "correct-horse-battery-staple",
    })
    assert login_response.status_code == 302

    order_progression = supplier_client.post(
        f"/orders/{order_id}/status",
        data={"status": "in_progress", "reason": "Mulai pekerjaan"},
    )
    assert order_progression.status_code == 409

    delivery_progression = supplier_client.post(
        f"/orders/{order_id}/deliveries/{delivery_id}/status",
        data={"status": "in_transit"},
    )
    assert delivery_progression.status_code == 409

    with app.app_context():
        assert db.session.get(Order, order_id).status == "supplier_confirmed"
        assert db.session.get(OrderDelivery, delivery_id).status == "prepared"
        adjustment = PaymentProviderAdjustment.query.one()
        assert adjustment.status == "pending"
        assert AuditLog.query.filter(
            AuditLog.object_id == order_id,
            AuditLog.event.in_(("ORDER_STATUS_CHANGED", "ORDER_DELIVERY_STATUS_CHANGED")),
        ).count() == 0
