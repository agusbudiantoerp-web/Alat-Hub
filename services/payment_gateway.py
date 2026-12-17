"""Secure Midtrans Snap API adapter for AlatHub payment checkout.

This module is intentionally isolated from order state transitions. Callers must
persist a payment attempt and its provider order ID before invoking checkout, and
must only mark money received after verifying a signed notification and reconciling
the provider's transaction status. Never treat the browser redirect as proof.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse


class PaymentGatewayError(RuntimeError):
    """Provider checkout could not be created or validated."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never forward provider credentials or payment payloads through redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_provider_request(request, *, timeout):
    """Open a fixed-provider request without following HTTP redirects."""
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(request, timeout=timeout)


def _settings(config=None):
    config = os.environ if config is None else config
    server_key = (config.get("MIDTRANS_SERVER_KEY") or "").strip()
    mode = (config.get("MIDTRANS_MODE") or "sandbox").strip().lower()
    if not server_key:
        raise PaymentGatewayError("MIDTRANS_SERVER_KEY belum dikonfigurasi.")
    if mode not in {"sandbox", "production"}:
        raise PaymentGatewayError("MIDTRANS_MODE harus sandbox atau production.")
    host = "app.sandbox.midtrans.com" if mode == "sandbox" else "app.midtrans.com"
    return server_key, mode, host


def rupiah_integer(amount) -> int:
    """Convert an IDR amount to exact whole rupiah; reject floats/fractions."""
    # Reject binary floats at the money boundary: precision may already have
    # been lost before conversion. Callers must pass Decimal or exact text/integer.
    if isinstance(amount, float):
        raise ValueError("Nominal pembayaran harus memakai representasi desimal eksak.")
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Nominal pembayaran tidak valid.") from exc
    if not value.is_finite() or value <= 0 or value != value.to_integral_value():
        raise ValueError("Nominal pembayaran harus berupa rupiah bulat positif.")
    if value > Decimal("999999999999"):
        raise ValueError("Nominal pembayaran melebihi batas provider.")
    return int(value)


def create_snap_checkout(*, order_id: str, payment_id: int, amount, item_name: str,
                         customer_email: str, config=None, timeout: float = 12) -> dict:
    """Create a Snap transaction with deterministic idempotency and strict URL checks."""
    server_key, mode, host = _settings(config)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", str(order_id)):
        raise ValueError("ID order provider tidak valid.")
    if isinstance(payment_id, bool) or not isinstance(payment_id, int) or payment_id < 1:
        raise ValueError("ID pembayaran tidak valid.")
    item_name = str(item_name or "Order AlatHub").strip()[:50]
    customer_email = str(customer_email or "").strip()
    if len(customer_email) > 254 or not customer_email or "\r" in customer_email or "\n" in customer_email:
        raise ValueError("Email pelanggan tidak valid.")
    total = rupiah_integer(amount)
    payload = {
        "transaction_details": {"order_id": f"AH-{order_id}-P{payment_id}", "gross_amount": total},
        "item_details": [{"id": str(order_id), "price": total, "quantity": 1, "name": item_name}],
        "customer_details": {"email": customer_email},
    }
    endpoint = f"https://{host}/snap/v1/transactions"
    token = base64.b64encode((server_key + ":").encode()).decode("ascii")
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Basic " + token, "Content-Type": "application/json",
                 "Accept": "application/json", "Idempotency-Key": f"alathub-payment-{payment_id}"},
        method="POST")
    try:
        with _open_provider_request(request, timeout=timeout) as response:
            if response.status not in (200, 201):
                raise PaymentGatewayError("Provider tidak menerima permintaan checkout.")
            result = json.loads(response.read(128 * 1024).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise PaymentGatewayError("Checkout provider gagal; status pembayaran belum berubah.") from exc
    if not isinstance(result, dict):
        raise PaymentGatewayError("Respons checkout provider tidak valid.")
    token_url = result.get("redirect_url")
    if not isinstance(token_url, str) or not token_url:
        raise PaymentGatewayError("Provider mengembalikan URL checkout yang tidak aman.")
    parsed = urlparse(token_url)
    try:
        safe_port = parsed.port in (None, 443)
    except ValueError:
        safe_port = False
    if (parsed.scheme != "https" or parsed.hostname != host or not safe_port
            or parsed.username or parsed.password or parsed.fragment):
        raise PaymentGatewayError("Provider mengembalikan URL checkout yang tidak aman.")
    if not isinstance(result.get("token"), str) or not result.get("token"):
        raise PaymentGatewayError("Provider tidak mengembalikan token checkout.")
    return {"token": str(result["token"]), "redirect_url": token_url,
            "provider_order_id": payload["transaction_details"]["order_id"], "mode": mode}


def verify_midtrans_notification(notification: dict, *, server_key: str | None = None,
                                config=None) -> bool:
    """Verify Midtrans SHA512 signature; caller must separately query/reconcile status."""
    if not isinstance(notification, dict):
        return False
    key = (server_key or (os.environ if config is None else config).get("MIDTRANS_SERVER_KEY") or "").strip()
    fields = [notification.get(name) for name in ("order_id", "status_code", "gross_amount", "signature_key")]
    if not key or any(not isinstance(value, str) or not value for value in fields):
        return False
    # Midtrans SHA-512 signatures are exactly 128 hexadecimal ASCII characters.
    # Validate before compare_digest: Python raises TypeError when comparing
    # non-ASCII str values, which would turn a malformed webhook into HTTP 500.
    if not re.fullmatch(r"[0-9a-fA-F]{128}", fields[3]):
        return False
    expected = hashlib.sha512(
        (fields[0] + fields[1] + fields[2] + key).encode("utf-8")
    ).hexdigest()
    return hmac.compare_digest(expected, fields[3].lower())


def fetch_midtrans_status(provider_order_id: str, *, config=None, timeout: float = 12) -> dict:
    """Fetch canonical transaction status from Midtrans; webhook payload alone is not truth."""
    server_key, mode, host = _settings(config)
    if not isinstance(provider_order_id, str) or not re.fullmatch(r"AH-[A-Za-z0-9_-]{1,50}-P[1-9][0-9]{0,11}", provider_order_id):
        raise ValueError("ID transaksi provider tidak valid.")
    api_host = "api.sandbox.midtrans.com" if mode == "sandbox" else "api.midtrans.com"
    token = base64.b64encode((server_key + ":").encode()).decode("ascii")
    endpoint = f"https://{api_host}/v2/{provider_order_id}/status"
    request = urllib.request.Request(endpoint, headers={
        "Authorization": "Basic " + token, "Accept": "application/json",
    }, method="GET")
    try:
        with _open_provider_request(request, timeout=timeout) as response:
            if getattr(response, "status", None) != 200:
                raise PaymentGatewayError("Provider tidak mengembalikan status transaksi HTTP 200.")
            result = json.loads(response.read(128 * 1024).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise PaymentGatewayError("Rekonsiliasi status transaksi provider gagal.") from exc
    if not isinstance(result, dict) or result.get("order_id") != provider_order_id:
        raise PaymentGatewayError("Provider status tidak cocok dengan ID transaksi.")
    # HTTP 200 only confirms transport success. Midtrans status_code describes
    # the Get Status API action and must independently confirm that the lookup
    # found the transaction before its transaction_status can be trusted.
    if str(result.get("status_code") or "") != "200":
        raise PaymentGatewayError("Midtrans tidak mengonfirmasi keberhasilan status inquiry (status_code bukan 200).")
    return result


def notification_matches_provider(notification: dict, provider_status: dict) -> bool:
    """Cross-check signed webhook fields against provider's status API response."""
    if not isinstance(notification, dict) or not isinstance(provider_status, dict):
        return False
    if notification.get("order_id") != provider_status.get("order_id"):
        return False
    try:
        webhook_amount = Decimal(str(notification.get("gross_amount")))
        canonical_amount = Decimal(str(provider_status.get("gross_amount")))
    except (InvalidOperation, ValueError, TypeError):
        return False
    # IDR transactions must be positive whole rupiah. Decimal equality alone
    # would otherwise allow matching NaN/Infinity edge cases or sub-rupiah
    # amounts to pass this trust boundary.
    if (not webhook_amount.is_finite() or not canonical_amount.is_finite()
            or webhook_amount <= 0 or canonical_amount <= 0
            or webhook_amount != webhook_amount.to_integral_value()
            or canonical_amount != canonical_amount.to_integral_value()
            or webhook_amount != canonical_amount):
        return False
    # Webhook status_code is part of the signed notification payload; the
    # Get Status API status_code describes the lookup action itself. They are
    # different API contexts and must not be compared. Match transaction_status.
    webhook_transaction_status = notification.get("transaction_status")
    canonical_transaction_status = provider_status.get("transaction_status")
    if (not isinstance(webhook_transaction_status, str) or not webhook_transaction_status
            or webhook_transaction_status.lower() != str(canonical_transaction_status or "").lower()):
        return False
    webhook_currency = notification.get("currency")
    if webhook_currency is not None and webhook_currency != "IDR":
        return False
    webhook_fraud_status = notification.get("fraud_status")
    canonical_fraud_status = provider_status.get("fraud_status")
    # If either payload carries a fraud decision, require both sides to carry
    # the same non-empty decision. Do not silently accept an omitted webhook
    # field when the canonical provider response contains a fraud state.
    if webhook_fraud_status is not None or canonical_fraud_status is not None:
        if (not isinstance(webhook_fraud_status, str) or not webhook_fraud_status
                or not isinstance(canonical_fraud_status, str) or not canonical_fraud_status
                or webhook_fraud_status.lower() != canonical_fraud_status.lower()):
            return False
    return provider_status.get("currency") == "IDR"


def provider_status_is_paid(status: dict) -> bool:
    """Accept only provider-confirmed final successful statuses for IDR."""
    if not isinstance(status, dict) or status.get("currency") != "IDR":
        return False
    transaction_status = str(status.get("transaction_status") or "").lower()
    if transaction_status == "settlement":
        return True
    # Midtrans card capture is paid only when its fraud review is explicitly accepted.
    return transaction_status == "capture" and str(status.get("fraud_status") or "").lower() == "accept"
