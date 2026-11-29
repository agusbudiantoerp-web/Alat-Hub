from decimal import Decimal
import base64
import hashlib
import json
from urllib.parse import urlparse

import pytest

from services.payment_gateway import (
    PaymentGatewayError, create_snap_checkout, rupiah_integer,
    verify_midtrans_notification,
)


def test_idr_amount_requires_exact_positive_whole_rupiah():
    assert rupiah_integer(Decimal("1250000")) == 1250000
    for invalid in ("0", "-1", "10.50", "NaN", "1e100"):
        with pytest.raises(ValueError):
            rupiah_integer(invalid)


def test_checkout_uses_server_auth_idempotency_and_validates_provider_url(monkeypatch):
    captured = {}

    class Response:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size):
            return json.dumps({"token": "tok_test", "redirect_url": "https://app.sandbox.midtrans.com/snap/v2/vtweb/tok_test"}).encode()

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data)
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = create_snap_checkout(order_id="123", payment_id=8, amount=Decimal("99000"),
        item_name="Rental Excavator", customer_email="buyer@example.test",
        config={"MIDTRANS_SERVER_KEY":"secret-server-key", "MIDTRANS_MODE":"sandbox"})
    assert result["token"] == "tok_test"
    assert captured["body"]["transaction_details"]["gross_amount"] == 99000
    assert captured["headers"]["Idempotency-key"] == "alathub-payment-8"
    assert captured["headers"]["Authorization"] == "Basic " + base64.b64encode(b"secret-server-key:").decode()


def test_checkout_rejects_non_provider_redirect(monkeypatch):
    class Response:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size):
            return b'{"token":"tok","redirect_url":"https://evil.example/phish"}'
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: Response())
    with pytest.raises(PaymentGatewayError, match="URL checkout"):
        create_snap_checkout(order_id="123", payment_id=1, amount=1000,
            item_name="test", customer_email="a@b.test",
            config={"MIDTRANS_SERVER_KEY":"secret", "MIDTRANS_MODE":"sandbox"})


def test_notification_signature_is_constant_time_compatible_and_detects_tampering():
    notification = {"order_id":"AH-1-P2","status_code":"200","gross_amount":"100000.00"}
    notification["signature_key"] = hashlib.sha512(
        "AH-1-P2200100000.00server-secret".encode()
    ).hexdigest()
    assert verify_midtrans_notification(notification, server_key="server-secret")
    notification["gross_amount"] = "1.00"
    assert not verify_midtrans_notification(notification, server_key="server-secret")


def test_checkout_rejects_invalid_order_and_missing_provider_secret():
    with pytest.raises(ValueError):
        create_snap_checkout(order_id="../bad", payment_id=1, amount=1000,
            item_name="x", customer_email="a@b.test",
            config={"MIDTRANS_SERVER_KEY":"secret","MIDTRANS_MODE":"sandbox"})
    with pytest.raises(PaymentGatewayError, match="belum dikonfigurasi"):
        create_snap_checkout(order_id="1", payment_id=1, amount=1000,
            item_name="x", customer_email="a@b.test", config={})
