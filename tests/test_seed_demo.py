"""Regression tests for safe demo seeding in customer databases."""
import pytest

from app import Company, Listing, RFQ, create_app, db
from scripts.seed_demo import seed


@pytest.fixture()
def seed_app():
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "demo-seed-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.mark.parametrize(
    ("company_name", "legal_name", "expected_message"),
    [
        (
            "PT Demo Alat",
            "PT Pelanggan yang memakai nama serupa",
            "Nama PT Demo Alat sudah digunakan",
        ),
        (
            "PT Kontraktor Demo",
            "PT Pelanggan pembeli yang memakai nama serupa",
            "Nama PT Kontraktor Demo sudah digunakan",
        ),
    ],
)
def test_demo_seed_refuses_to_attach_showcase_data_to_customer_company(
    seed_app, company_name, legal_name, expected_message
):
    with seed_app.app_context():
        customer = Company(
            name=company_name,
            legal_name=legal_name,
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        db.session.add(customer)
        db.session.commit()

        with pytest.raises(RuntimeError, match=expected_message):
            seed(seed_app)

        # A failed seed must not leave partially-created showcase records.
        db.session.rollback()
        assert Company.query.count() == 1
        assert Listing.query.count() == 0
        assert RFQ.query.count() == 0
        assert db.session.get(Company, customer.id).legal_name == legal_name
