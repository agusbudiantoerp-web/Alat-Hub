    engine.dispose()


def test_scheduled_midtrans_cli_reconciles_only_stale_attempts(app, monkeypatch):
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
        fresh = PaymentRecord(order_id=order.id, submitted_by_user_id=buyer.id,
            amount=250000, method="midtrans_snap",
            transaction_reference="SCHEDULED-MIDTRANS-FRESH", status="submitted",
            provider_order_id=f"AH-{order.id}-FRESH", provider_mode="sandbox",
            created_at=datetime.now(timezone.utc))
        db.session.add_all([stale, fresh, rejected])
        db.session.commit()
        stale_id, fresh_id, rejected_id = stale.id, fresh.id, rejected.id
        provider_order_id = stale.provider_order_id

    calls = []
    canonical = {"order_id": provider_order_id, "gross_amount": "250000.00",
        "currency": "IDR", "status_code": "200",
        "transaction_status": "settlement"}
    def fake_status(order_id, config=None):
        assert not db.session.in_transaction()
        calls.append(order_id)
        return dict(canonical)

    monkeypatch.setattr(app_module.payment_gateway, "fetch_midtrans_status", fake_status)
    result = app.test_cli_runner().invoke(args=[
        "reconcile-midtrans", "--older-than-minutes", "10", "--limit", "1"
    ])
    assert result.exit_code == 0, result.output
    assert calls == [provider_order_id]
    with app.app_context():
        assert db.session.get(PaymentRecord, stale_id).status == "verified"
        assert db.session.get(PaymentRecord, fresh_id).status == "submitted"
        assert db.session.get(PaymentRecord, rejected_id).status == "rejected"
        assert PaymentGatewayEvent.query.filter_by(payment_id=stale_id).count() == 1
        assert AuditLog.query.filter_by(event="MIDTRANS_PAYMENT_RECONCILED",
            object_id=db.session.get(PaymentRecord, stale_id).order_id).count() == 1


def test_scheduled_midtrans_duplicate_snapshot_releases_database_transaction(app, monkeypatch):
    import json
    from sqlalchemy.orm import Session