"""Shared refund-aware payment presentation and reporting semantics.

PaymentRecord.status remains the immutable gross-payment lifecycle fact. This
module derives the effective funds position from that fact plus recorded refunds;
it never initiates or records a bank transfer.
"""
from decimal import Decimal, InvalidOperation

ZERO = Decimal("0.00")


def _money(value, field):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} bukan nominal yang valid.") from exc
    if not amount.is_finite() or amount < ZERO:
        raise ValueError(f"{field} harus berupa nominal finite non-negatif.")
    try:
        cents = amount.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"{field} melebihi presisi nominal yang didukung.") from exc
    if amount != cents:
        raise ValueError(f"{field} tidak boleh memiliki pecahan di bawah satu sen.")
    return cents


def summarize_payment_state(gross_amount, refunded_amount, payment_status):
    """Derive gross/refunded/net/refundable totals and an effective payment state."""
    gross = _money(gross_amount, "Nominal bruto")
    refunded = _money(refunded_amount, "Nominal refund")
    original = str(payment_status or "unknown").strip().lower()
    overrun = refunded > gross
    net = max(ZERO, gross - refunded)
    # Refunds may only be recorded against verified receipts. A submitted or
    # rejected attempt must never advertise refundable funds to admin UI/API.
    remaining = max(ZERO, gross - refunded) if original == "verified" else ZERO

    if overrun:
        effective = "refund_overrun"
    elif original == "verified" and refunded == gross and gross > ZERO:
        effective = "refunded"
    elif original == "verified" and refunded > ZERO:
        effective = "partially_refunded"
    elif original == "verified":
        effective = "paid"
    elif original == "submitted":
        effective = "pending"
    elif original == "rejected":
        effective = "failed"
    else:
        effective = "unknown"

    return {
        "gross": gross,
        "refunded": refunded,
        "net": net,
        "remaining_refundable": remaining,
        "original_status": original,
        "effective_status": effective,
        "refund_overrun": overrun,
    }
