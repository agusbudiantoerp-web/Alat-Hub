from datetime import date, timedelta

import pytest

from app import Company, Listing, Order, Quote, RFQ, User, create_app, db


@pytest.fixture()
def app():
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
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


def register(client, role, email, company):
    return client.post("/register", data={
        "company_name": company,
        "email": email,
        "password": "correct-horse-battery-staple",
        "role": role,
        "province": "Kalimantan Timur",
        "city": "Balikpapan",
    }, follow_redirects=True)


def test_registration_and_role_scoped_dashboard(client):
    response = register(client, "buyer", "buyer@company.test", "PT Buyer")
    assert response.status_code == 200
    assert b"Dashboard Buyer" in response.data
    assert client.get("/supplier/listing/new").status_code == 403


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
