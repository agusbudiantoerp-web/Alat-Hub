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


def patch_provider_opener(monkeypatch, fake_open):
    class FakeOpener:
        def open(self, request, timeout):
            return fake_open(request, timeout)
    monkeypatch.setattr("urllib.request.build_opener", lambda *handlers: FakeOpener())


def test_provider_requests_never_follow_redirects():
    from services.payment_gateway import _NoRedirectHandler
    handler = _NoRedirectHandler()
    assert handler.redirect_request(
        None, None, 302, "Found", {}, "https://attacker.example/steal"
    ) is None


def test_provider_opener_installs_no_redirect_handler(monkeypatch):
    from services.payment_gateway import _NoRedirectHandler, _open_provider_request

    captured = {}

    class FakeOpener:
        def open(self, request, timeout):
            return "provider-response"

    def fake_build_opener(*handlers):
        captured["handlers"] = handlers
        return FakeOpener()

    monkeypatch.setattr("urllib.request.build_opener", fake_build_opener)
    result = _open_provider_request(object(), timeout=3)

    assert result == "provider-response"
    assert any(isinstance(handler, _NoRedirectHandler)
               for handler in captured["handlers"])


def test_idr_amount_requires_exact_positive_whole_rupiah():
    assert rupiah_integer(Decimal("1250000")) == 1250000
    for invalid in ("0", "-1", "10.50", "NaN", "1e100"):
        with pytest.raises(ValueError):
            rupiah_integer(invalid)

    # Binary floats are rejected even when their current decimal rendering is
    # integral; money must enter the provider adapter exactly.
    with pytest.raises(ValueError, match="representasi desimal eksak"):
        rupiah_integer(1000.0)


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

    patch_provider_opener(monkeypatch, fake_urlopen)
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
    patch_provider_opener(monkeypatch, lambda *a, **k: Response())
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


@pytest.mark.parametrize("signature", [
    "x" * 127,
    "x" * 129,
    "g" * 128,
    "a" * 127 + "é",
])
def test_notification_signature_rejects_malformed_hex_without_raising(signature):
    notification = {
        "order_id": "AH-1-P1",
        "status_code": "200",
        "gross_amount": "1000.00",
        "signature_key": signature,
    }
    assert not verify_midtrans_notification(notification, server_key="server-secret")


def test_checkout_rejects_crlf_in_customer_email_before_network_call(monkeypatch):
    def unexpected_network_call(*args, **kwargs):
        pytest.fail("Provider must not be called for an invalid customer email")

    patch_provider_opener(monkeypatch, unexpected_network_call)
    for email in ("buyer@example.test\rInjected: x", "buyer@example.test\nInjected: x"):
        with pytest.raises(ValueError, match="Email pelanggan tidak valid"):
            create_snap_checkout(
                order_id="123", payment_id=1, amount=1000,
                item_name="test", customer_email=email,
                config={"MIDTRANS_SERVER_KEY": "secret", "MIDTRANS_MODE": "sandbox"},
            )


def test_checkout_rejects_boolean_payment_id():
    with pytest.raises(ValueError, match="ID pembayaran tidak valid"):
        create_snap_checkout(
            order_id="123", payment_id=True, amount=1000,
            item_name="test", customer_email="a@b.test",
            config={"MIDTRANS_SERVER_KEY": "secret", "MIDTRANS_MODE": "sandbox"},
        )


def test_explicit_empty_config_never_falls_back_to_process_environment(monkeypatch):
    monkeypatch.setenv("MIDTRANS_SERVER_KEY", "ambient-secret")
    monkeypatch.setenv("MIDTRANS_MODE", "production")

    with pytest.raises(PaymentGatewayError, match="belum dikonfigurasi"):
        create_snap_checkout(
            order_id="1", payment_id=1, amount=1000,
            item_name="test", customer_email="buyer@example.test", config={},
        )

    notification = {
        "order_id": "AH-1-P1",
        "status_code": "200",
        "gross_amount": "1000.00",
        "signature_key": "not-a-valid-signature",
    }
    assert not verify_midtrans_notification(notification, config={})


def test_checkout_rejects_invalid_order_and_missing_provider_secret():
    with pytest.raises(ValueError):
        create_snap_checkout(order_id="../bad", payment_id=1, amount=1000,
            item_name="x", customer_email="a@b.test",
            config={"MIDTRANS_SERVER_KEY":"secret","MIDTRANS_MODE":"sandbox"})
    with pytest.raises(PaymentGatewayError, match="belum dikonfigurasi"):
        create_snap_checkout(order_id="1", payment_id=1, amount=1000,
            item_name="x", customer_email="a@b.test", config={})


def test_notification_must_match_canonical_provider_status():
    from services.payment_gateway import notification_matches_provider
    webhook = {"order_id":"AH-17-P4","gross_amount":"10000.00","transaction_status":"settlement"}
    status = {"order_id":"AH-17-P4","gross_amount":"10000.00","transaction_status":"settlement","currency":"IDR"}
    assert notification_matches_provider(webhook, status)
    status["gross_amount"] = "9999.00"
    assert not notification_matches_provider(webhook, status)


def test_notification_status_must_match_canonical_provider_state():
    from services.payment_gateway import notification_matches_provider
    webhook = {
        "order_id": "AH-17-P4", "gross_amount": "10000.00",
        "status_code": "202", "transaction_status": "expire",
    }
    canonical = {
        "order_id": "AH-17-P4", "gross_amount": "10000.00",
        "status_code": "200", "transaction_status": "pending", "currency": "IDR",
    }
    # A differing transaction state must fail even though both API codes are
    # individually valid in their respective webhook/Get Status contexts.
    assert not notification_matches_provider(webhook, canonical)
    missing_state = dict(webhook)
    missing_state.pop("transaction_status")
    canonical["transaction_status"] = "expire"
    assert not notification_matches_provider(missing_state, canonical)
    # Webhook status_code 202 is not compared with Get Status API status_code
    # 200: the transaction state and amount are the authoritative comparison.
    assert notification_matches_provider(webhook, canonical)
    canonical["currency"] = "USD"
    assert not notification_matches_provider(webhook, canonical)


def test_status_lookup_uses_api_host_and_auth_and_checks_order_id(monkeypatch):
    captured = {}
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size): return b'{"order_id":"AH-17-P4","gross_amount":"10000.00","status_code":"200","transaction_status":"settlement","currency":"IDR"}'
    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        return Response()
    patch_provider_opener(monkeypatch, fake_urlopen)
    from services.payment_gateway import fetch_midtrans_status
    status = fetch_midtrans_status("AH-17-P4", config={"MIDTRANS_SERVER_KEY":"secret","MIDTRANS_MODE":"sandbox"})
    assert captured["url"] == "https://api.sandbox.midtrans.com/v2/AH-17-P4/status"
    assert captured["auth"] == "Basic " + base64.b64encode(b"secret:").decode()
    assert status["transaction_status"] == "settlement"


def test_status_lookup_rejects_non_200_even_if_body_claims_settlement(monkeypatch):
    class Response:
        status = 503
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size):
            return b'{"order_id":"AH-17-P4","gross_amount":"10000.00","transaction_status":"settlement","currency":"IDR"}'

    patch_provider_opener(monkeypatch, lambda *a, **k: Response())
    from services.payment_gateway import fetch_midtrans_status
    with pytest.raises(PaymentGatewayError, match="HTTP 200"):
        fetch_midtrans_status(
            "AH-17-P4",
            config={"MIDTRANS_SERVER_KEY":"secret","MIDTRANS_MODE":"sandbox"},
        )




def test_status_lookup_rejects_api_error_code_even_with_settlement_fields(monkeypatch):
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size):
            return b'{"order_id":"AH-17-P4","gross_amount":"10000.00","status_code":"404","transaction_status":"settlement","currency":"IDR"}'

    patch_provider_opener(monkeypatch, lambda *a, **k: Response())
    from services.payment_gateway import fetch_midtrans_status
    with pytest.raises(PaymentGatewayError, match="status_code bukan 200"):
        fetch_midtrans_status(
            "AH-17-P4",
            config={"MIDTRANS_SERVER_KEY":"secret","MIDTRANS_MODE":"sandbox"},
        )


def test_status_lookup_rejects_response_without_http_status(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size):
            return b'{"order_id":"AH-17-P4","gross_amount":"10000.00","transaction_status":"settlement","currency":"IDR"}'

    patch_provider_opener(monkeypatch, lambda *a, **k: Response())
    from services.payment_gateway import fetch_midtrans_status
    with pytest.raises(PaymentGatewayError, match="HTTP 200"):
        fetch_midtrans_status(
            "AH-17-P4",
            config={"MIDTRANS_SERVER_KEY":"secret","MIDTRANS_MODE":"sandbox"},
        )

def test_only_final_provider_settlement_or_accepted_capture_is_paid():
    from services.payment_gateway import provider_status_is_paid
    assert provider_status_is_paid({"transaction_status":"settlement","currency":"IDR"})
    assert provider_status_is_paid({"transaction_status":"capture","fraud_status":"accept","currency":"IDR"})
    assert not provider_status_is_paid({"transaction_status":"pending","currency":"IDR"})
    assert not provider_status_is_paid({"transaction_status":"capture","fraud_status":"challenge","currency":"IDR"})
    assert not provider_status_is_paid({"transaction_status":"settlement","currency":"USD"})



@pytest.mark.parametrize("redirect_url", [
    "https://app.midtrans.com/snap/v2/vtweb/live-token",
    "https://app.sandbox.midtrans.com:444/snap/v2/vtweb/token",
    "https://user@app.sandbox.midtrans.com/snap/v2/vtweb/token",
    "https://app.sandbox.midtrans.com/snap/v2/vtweb/token#fragment",
])
def test_checkout_rejects_wrong_environment_or_nonstandard_provider_url(monkeypatch, redirect_url):
    class Response:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size):
            return json.dumps({"token": "tok", "redirect_url": redirect_url}).encode()
    patch_provider_opener(monkeypatch, lambda *a, **k: Response())
    with pytest.raises(PaymentGatewayError, match="URL checkout"):
        create_snap_checkout(
            order_id="123", payment_id=1, amount=1000, item_name="test",
            customer_email="buyer@example.test",
            config={"MIDTRANS_SERVER_KEY": "secret", "MIDTRANS_MODE": "sandbox"},
        )


def test_checkout_rejects_non_object_provider_response(monkeypatch):
    class Response:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size): return b'["not-an-object"]'
    patch_provider_opener(monkeypatch, lambda *a, **k: Response())
    with pytest.raises(PaymentGatewayError, match="Respons checkout provider"):
        create_snap_checkout(
            order_id="123", payment_id=1, amount=1000, item_name="test",
            customer_email="buyer@example.test",
            config={"MIDTRANS_SERVER_KEY": "secret", "MIDTRANS_MODE": "sandbox"},
        )

@pytest.mark.parametrize("webhook_fraud,canonical_fraud,expected", [
    ("accept", "accept", True),
    ("challenge", "accept", False),
    ("accept", "challenge", False),
    ("deny", "deny", True),
    (None, "accept", False),
    ("accept", None, False),
    ("", "accept", False),
])
def test_notification_fraud_status_must_match_canonical_provider(webhook_fraud, canonical_fraud, expected):
    from services.payment_gateway import notification_matches_provider

    notification = {
        "order_id": "AH-17-P4",
        "gross_amount": "10000.00",
        "transaction_status": "capture",
        "fraud_status": webhook_fraud,
    }
    canonical = {
        "order_id": "AH-17-P4",
        "gross_amount": "10000.00",
        "transaction_status": "capture",
        "fraud_status": canonical_fraud,
        "currency": "IDR",
    }

    assert notification_matches_provider(notification, canonical) is expected

@pytest.mark.parametrize("webhook_amount,canonical_amount", [
    ("NaN", "10000.00"),
    ("Infinity", "10000.00"),
    ("-Infinity", "10000.00"),
    ("10000.00", "NaN"),
    ("10000.00", "Infinity"),
    ("10000.00", "-Infinity"),
])
def test_notification_rejects_non_finite_gross_amounts(webhook_amount, canonical_amount):
    from services.payment_gateway import notification_matches_provider

    notification = {
        "order_id": "AH-17-P4",
        "gross_amount": webhook_amount,
        "transaction_status": "settlement",
    }
    canonical = {
        "order_id": "AH-17-P4",
        "gross_amount": canonical_amount,
        "transaction_status": "settlement",
        "currency": "IDR",
    }

    assert not notification_matches_provider(notification, canonical)

@pytest.mark.parametrize("amount", [
    "NaN", "Infinity", "-Infinity", "0", "-1", "10000.5", "0.001",
])
@pytest.mark.parametrize("field", ["webhook", "canonical"])
def test_notification_reconciliation_rejects_nonpositive_nonfinite_or_fractional_idr(amount, field):
    from services.payment_gateway import notification_matches_provider

    webhook = {
        "order_id": "AH-17-P4",
        "gross_amount": "10000.00",
        "transaction_status": "settlement",
    }
    canonical = {
        "order_id": "AH-17-P4",
        "gross_amount": "10000.00",
        "transaction_status": "settlement",
        "currency": "IDR",
    }
    if field == "webhook":
        webhook["gross_amount"] = amount
    else:
        canonical["gross_amount"] = amount
    assert not notification_matches_provider(webhook, canonical)
