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


def _settings(config=None):
    config = config or os.environ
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
    if not isinstance(payment_id, int) or payment_id < 1:
        raise ValueError("ID pembayaran tidak valid.")
    item_name = str(item_name or "Order AlatHub").strip()[:50]
    customer_email = str(customer_email or "").strip()
    if len(customer_email) > 254 or not customer_email or "\\r" in customer_email or "\\n" in customer_email:
        raise ValueError("Email pelanggan tidak valid.")
    total = rupiah_integer(amount)
    payload = {
        "transaction_details": {"order_id": f"AH-{order_id}-P{payment_id}", "gross_amount": total},
        "item_details": [{"id": str(order_id), "price": total, "quantity": 1, "name": item_name}],
        "customer_details": {"email": customer_email},
        "callbacks": {"finish": "https://alathub.id/payment/return"},
    }
    endpoint = f"https://{host}/snap/v1/transactions"
    token = base64.b64encode((server_key + ":").encode()).decode("ascii")
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Basic " + token, "Content-Type": "application/json",
                 "Accept": "application/json", "Idempotency-Key": f"alathub-payment-{payment_id}"},
        method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status not in (200, 201):
                raise PaymentGatewayError("Provider tidak menerima permintaan checkout.")
            result = json.loads(response.read(128 * 1024).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise PaymentGatewayError("Checkout provider gagal; status pembayaran belum berubah.") from exc
    token_url = result.get("redirect_url")
    parsed = urlparse(token_url or "")
    allowed = {host, "app.sandbox.midtrans.com", "app.midtrans.com"}
    if parsed.scheme != "https" or parsed.hostname not in allowed or parsed.username or parsed.password:
        raise PaymentGatewayError("Provider mengembalikan URL checkout yang tidak aman.")
    if not result.get("token"):
        raise PaymentGatewayError("Provider tidak mengembalikan token checkout.")
    return {"token": str(result["token"]), "redirect_url": token_url,
            "provider_order_id": payload["transaction_details"]["order_id"], "mode": mode}


def verify_midtrans_notification(notification: dict, *, server_key: str | None = None,
                                config=None) -> bool:
    """Verify Midtrans SHA512 signature; caller must separately query/reconcile status."""
    if not isinstance(notification, dict):
        return False
    key = (server_key or (config or os.environ).get("MIDTRANS_SERVER_KEY") or "").strip()
    fields = [notification.get(name) for name in ("order_id", "status_code", "gross_amount", "signature_key")]
    if not key or any(not isinstance(value, str) or not value for value in fields):
        return False
    expected = hashlib.sha512(
        (fields[0] + fields[1] + fields[2] + key).encode("utf-8")
    ).hexdigest()
    return hmac.compare_digest(expected, fields[3].lower())
