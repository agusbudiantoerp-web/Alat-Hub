from datetime import datetime, timedelta, timezone

import pytest

from app import Company, InventoryAdjustment, Listing, User, create_app, db


@pytest.fixture()
def inventory_history_context():
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "inventory-history-test",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        supplier_company = Company(
            name="Inventory Supplier",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        other_company = Company(
            name="Other Supplier",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        db.session.add_all([supplier_company, other_company])
        db.session.flush()
        supplier = User(
            email="inventory-supplier@test.invalid",
            role="supplier",
            company_id=supplier_company.id,
        )
        supplier.set_password("test-password-long-enough")
        listing = Listing(
            company_id=supplier_company.id,
            listing_type="part",
            title="Hydraulic Filter",
            category="Spare Part",
            description="Inventory pagination test",
            province="DKI Jakarta",
            city="Jakarta",
            stock_qty=100,
            status="published",
        )
        db.session.add_all([supplier, listing])
        db.session.flush()
        db.session.add_all([
            Listing(
                company_id=supplier_company.id,
                listing_type="part",
                title=f"Spare Part {index:02d}",
                category="Spare Part",
                description="Inventory listing pagination test",
                province="DKI Jakarta",
                city="Jakarta",
                stock_qty=index + 1,
                status="published",
            )
            for index in range(26)
        ])
        db.session.flush()
        base = datetime.now(timezone.utc)
        db.session.add_all([
            InventoryAdjustment(
                listing_id=listing.id,
                company_id=supplier_company.id,
                actor_user_id=supplier.id,
                quantity_before=100 + index,
                quantity_delta=1,
                quantity_after=101 + index,
                reason=f"stock audit {index:02d}",
                created_at=base + timedelta(minutes=index),
            )
            for index in range(27)
        ])
        db.session.add(InventoryAdjustment(
            listing_id=listing.id,
            company_id=other_company.id,
            actor_user_id=supplier.id,
            quantity_before=1,
            quantity_delta=1,
            quantity_after=2,
            reason="other tenant private adjustment",
            created_at=base + timedelta(days=1),
        ))
        db.session.commit()
    client = app.test_client()
    yield app, client
    with app.app_context():
        db.session.remove()
        db.drop_all()


def login(client):
    response = client.post("/login", data={
        "email": "inventory-supplier@test.invalid",
        "password": "test-password-long-enough",
    })
    assert response.status_code == 302


def test_supplier_inventory_adjustment_history_is_paginated_and_tenant_scoped(
    inventory_history_context,
):
    _app, client = inventory_history_context
    login(client)

    first_page = client.get("/supplier/inventory")
    assert first_page.status_code == 200
    assert b"27 perubahan stok" in first_page.data
    assert b"27 listing spare part" in first_page.data
    assert b"Halaman 1 dari 2" in first_page.data
    assert b"Listing berikutnya" in first_page.data
    assert b"Spare Part 00" in first_page.data
    assert b"Spare Part 24" in first_page.data
    assert b"Spare Part 25" not in first_page.data
    assert b"stock audit 26" in first_page.data
    assert b"stock audit 02" in first_page.data
    assert b"stock audit 01" not in first_page.data
    assert b"other tenant private adjustment" not in first_page.data
    assert b"Berikutnya" in first_page.data

    second_page = client.get("/supplier/inventory?page=2&listing_page=2")
    assert second_page.status_code == 200
    assert b"Halaman 2 dari 2" in second_page.data
    assert b"Spare Part 25" in second_page.data
    assert b"Hydraulic Filter" in second_page.data
    assert b"Spare Part 00" not in second_page.data
    assert b"stock audit 01" in second_page.data
    assert b"stock audit 00" in second_page.data
    assert b"Sebelumnya" in second_page.data
    assert b"other tenant private adjustment" not in second_page.data

    out_of_range = client.get("/supplier/inventory?page=999&listing_page=999")
    assert out_of_range.status_code == 200
    assert b"Halaman 2 dari 2" in out_of_range.data
    assert b"Spare Part 25" in out_of_range.data

def test_inventory_history_hides_cross_tenant_listing_associations(inventory_history_context):
    app, client = inventory_history_context
    with app.app_context():
        supplier_company = Company.query.filter_by(name="Inventory Supplier").one()
        other_company = Company.query.filter_by(name="Other Supplier").one()
        supplier = User.query.filter_by(email="inventory-supplier@test.invalid").one()
        foreign_listing = Listing(
            company_id=other_company.id,
            listing_type="part",
            title="PRIVATE OTHER TENANT STOCK ITEM",
            category="Spare Part",
            description="Must never appear in another tenant history",
            province="DKI Jakarta",
            city="Jakarta",
            stock_qty=9,
            status="published",
        )
        db.session.add(foreign_listing)
        db.session.flush()
        db.session.add(InventoryAdjustment(
            listing_id=foreign_listing.id,
            company_id=supplier_company.id,
            actor_user_id=supplier.id,
            quantity_before=1,
            quantity_delta=1,
            quantity_after=2,
            reason="malformed cross-tenant association",
        ))
        db.session.commit()

    login(client)
    response = client.get("/supplier/inventory")
    assert response.status_code == 200
    assert b"PRIVATE OTHER TENANT STOCK ITEM" not in response.data
    assert b"malformed cross-tenant association" not in response.data
