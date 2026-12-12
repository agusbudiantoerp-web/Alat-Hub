    def reconcile_midtrans_command(older_than_minutes, limit):
        """Reconcile stale submitted/rejected Midtrans attempts against canonical provider status."""
        cutoff = utcnow() - timedelta(minutes=older_than_minutes)
        rows = db.session.query(
            PaymentRecord.id, PaymentRecord.order_id, PaymentRecord.provider_order_id
        ).filter(
            PaymentRecord.method == "midtrans_snap", PaymentRecord.status.in_(("submitted", "rejected")),
            PaymentRecord.provider_order_id.isnot(None), PaymentRecord.created_at <= cutoff,
        ).order_by(
            # For the two eligible statuses, descending lexical order puts
            # "submitted" ahead of "rejected" without dialect-specific SQL.
            PaymentRecord.status.desc(),
            PaymentRecord.created_at.asc(), PaymentRecord.id.asc(),
        ).limit(limit).all()
        # Snapshot only immutable identifiers, then release the read transaction
        # before waiting on Midtrans. Each attempt is revalidated under row locks
        # by apply_midtrans_provider_status after the provider response arrives.
        db.session.rollback()
        click.echo(f"Found {len(rows)} stale Midtrans payment attempt(s).")
        failures = 0
        for payment_id, order_id, provider_order_id in rows:
            try:
                canonical = payment_gateway.fetch_midtrans_status(provider_order_id, config=app.config)
                result = apply_midtrans_provider_status(
                    payment_id, order_id, provider_order_id,
                    canonical, source="scheduled_reconciliation",
                )
                if not result["duplicate"]: