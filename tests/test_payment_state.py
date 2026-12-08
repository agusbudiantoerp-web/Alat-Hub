from decimal import Decimal
import pytest

from services.payment_state import summarize_payment_state


def test_verified_payment_without_refund_is_paid():
    state = summarize_payment_state("1000", "0", "verified")
    assert state["effective_status"] == "paid"
    assert state["gross"] == Decimal("1000.00")
    assert state["net"] == Decimal("1000.00")
    assert state["remaining_refundable"] == Decimal("1000.00")


def test_partial_refund_preserves_gross_fact_and_derives_net_state():
    state = summarize_payment_state("1000", "250", "verified")
    assert state["original_status"] == "verified"
    assert state["effective_status"] == "partially_refunded"
    assert state["gross"] == Decimal("1000.00")
    assert state["refunded"] == Decimal("250.00")
    assert state["net"] == Decimal("750.00")
    assert state["remaining_refundable"] == Decimal("750.00")


def test_full_refund_is_not_reported_as_paid_funds():
    state = summarize_payment_state("1000", "1000", "verified")
    assert state["effective_status"] == "refunded"
    assert state["net"] == Decimal("0.00")
    assert state["remaining_refundable"] == Decimal("0.00")


def test_refund_overrun_is_visible_and_net_never_negative():
    state = summarize_payment_state("1000", "1000.01", "verified")
    assert state["effective_status"] == "refund_overrun"
    assert state["refund_overrun"] is True
    assert state["net"] == Decimal("0.00")
    assert state["remaining_refundable"] == Decimal("0.00")


@pytest.mark.parametrize("gross,refunded,status,effective", [
    ("100", "0", "submitted", "pending"),
    ("100", "0", "rejected", "failed"),
    ("100", "0", "unknown-status", "unknown"),
])
def test_non_paid_lifecycle_states(gross, refunded, status, effective):
    assert summarize_payment_state(gross, refunded, status)["effective_status"] == effective


@pytest.mark.parametrize("status", ["submitted", "rejected", "unknown-status"])
def test_unverified_receipts_never_expose_refundable_balance(status):
    state = summarize_payment_state("1000", "250", status)
    assert state["remaining_refundable"] == Decimal("0.00")
    assert state["net"] == Decimal("750.00")


@pytest.mark.parametrize("gross,refunded", [
    ("NaN", "0"), ("Infinity", "0"), ("-1", "0"), ("100", "-1"),
])
def test_invalid_money_is_rejected(gross, refunded):
    with pytest.raises(ValueError):
        summarize_payment_state(gross, refunded, "verified")


@pytest.mark.parametrize("gross,refunded", [
    ("100.001", "0"),
    ("100", "0.009"),
])
def test_sub_cent_money_is_rejected_instead_of_silently_rounded(gross, refunded):
    with pytest.raises(ValueError, match="pecahan di bawah satu sen"):
        summarize_payment_state(gross, refunded, "verified")


def test_money_exceeding_decimal_precision_is_rejected_cleanly():
    with pytest.raises(ValueError, match="presisi nominal"):
        summarize_payment_state("9" * 40, "0", "verified")
