from __future__ import annotations

import os
import json
import math
import secrets
import hashlib
import re
import csv
import warnings
import calendar as calendar_module
from pathlib import Path
from io import BytesIO, StringIO
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from xml.sax.saxutils import escape as xml_escape

import click
from PIL import Image, ImageOps, UnidentifiedImageError

from flask import Flask, Response, abort, flash, redirect, render_template_string, request, url_for, send_file, current_app, has_request_context, session
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from sqlalchemy import and_, case, func, or_, text
from sqlalchemy.exc import IntegrityError
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash
from email_validator import EmailNotValidError, validate_email
from werkzeug.middleware.proxy_fix import ProxyFix

from services.contact_guard import require_platform_safe_text
from services.private_storage import delete_private_file, read_private_file, save_private_file
from services.malware_scan import scan_upload
from services.mail_delivery import send_company_invitation_email, send_transactional_email, MailDeliveryError
import services.payment_gateway as payment_gateway
from services.payment_state import summarize_payment_state

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, default_limits=[])


def sanitize_listing_image(raw: bytes, content_type: str) -> bytes:
    """Decode and re-encode listing photos so private EXIF/XMP/text metadata never becomes public."""
    expected_format = {"image/jpeg": "JPEG", "image/png": "PNG"}.get(content_type)
    if expected_format is None:
        raise ValueError("Format foto listing tidak didukung.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
                if source.format != expected_format:
                    raise ValueError("Isi gambar tidak sesuai dengan format file.")
                if source.width * source.height > 40_000_000:
                    raise ValueError("Resolusi foto terlalu besar; maksimal 40 megapiksel.")
                source.verify()
            with Image.open(BytesIO(raw)) as source:
                image = ImageOps.exif_transpose(source)
                if image.width * image.height > 40_000_000:
                    raise ValueError("Resolusi foto terlalu besar; maksimal 40 megapiksel.")
                output = BytesIO()
                if expected_format == "JPEG":
                    image.convert("RGB").save(output, format="JPEG", quality=90, optimize=True)
                else:
                    has_alpha = "A" in image.getbands() or "transparency" in source.info
                    image.convert("RGBA" if has_alpha else "RGB").save(
                        output, format="PNG", optimize=True
                    )
                sanitized = output.getvalue()
                if not sanitized:
                    raise ValueError("Foto tidak dapat diproses.")
                if len(sanitized) > 5 * 1024 * 1024:
                    raise ValueError("Hasil pemrosesan foto melebihi batas 5 MB.")
                return sanitized
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError("Foto bukan gambar JPG/PNG yang valid atau resolusinya terlalu besar.") from exc


def utcnow():
    return datetime.now(timezone.utc)


def is_future_utc(value):
    if value is None:
        return False
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value > utcnow()


def safe_form_text(field: str, default: str = "", maximum: int = 400) -> str:
    """Read, contact-screen, and bound moderation text before audit persistence."""
    value = request.form.get(field, default).strip()
    try:
        return bounded_platform_text(value, field.replace("_", " ").capitalize(), maximum)
    except ValueError as exc:
        abort(400, description=str(exc))


def bounded_platform_text(value: str | None, field: str, maximum: int, *, required: bool = False) -> str:
    """Contact-screen a free-text value and enforce its database field limit."""
    cleaned = require_platform_safe_text((value or "").strip())
    if len(cleaned) > maximum:
        raise ValueError(f"{field} maksimal {maximum} karakter.")
    if required and not cleaned:
        raise ValueError(f"{field} wajib diisi.")
    return cleaned


def safe_upload_filename(value: str | None, field: str = "Nama file") -> str:
    """Strip client-supplied path components and screen filenames for contact leaks."""
    filename = (value or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return bounded_platform_text(filename, field, 255, required=True)

class Company(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    legal_name = db.Column(db.String(220))
    province = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    verification_status = db.Column(db.String(24), nullable=False, default="pending")
    suspended_from_status = db.Column(db.String(24))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class CompanyServiceArea(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    province = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint("company_id", "province", name="uq_company_service_province"),)


MAX_PASSWORD_LENGTH = 256
# Finance members may handle payment/invoice paperwork, not general fulfillment
# evidence. Normalize labels at every read/write boundary because this field is
# user-supplied metadata rather than a trusted document classification.
FINANCE_ORDER_DOCUMENT_TYPES = frozenset({
    "bukti transfer", "bukti pembayaran", "invoice", "faktur pajak",
    "kwitansi", "nota kredit", "credit note",
})




INDONESIAN_PROVINCES = ["Aceh","Sumatera Utara","Sumatera Barat","Riau","Kepulauan Riau","Jambi","Sumatera Selatan","Kepulauan Bangka Belitung","Bengkulu","Lampung","DKI Jakarta","Jawa Barat","Banten","Jawa Tengah","DI Yogyakarta","Jawa Timur","Bali","Nusa Tenggara Barat","Nusa Tenggara Timur","Kalimantan Barat","Kalimantan Tengah","Kalimantan Selatan","Kalimantan Timur","Kalimantan Utara","Sulawesi Utara","Gorontalo","Sulawesi Tengah","Sulawesi Barat","Sulawesi Selatan","Sulawesi Tenggara","Maluku","Maluku Utara","Papua Barat","Papua Barat Daya","Papua","Papua Selatan","Papua Tengah","Papua Pegunungan"]
PROVINCE_ALIASES = {
    "diy": "DI Yogyakarta", "yogyakarta": "DI Yogyakarta",
    "babel": "Kepulauan Bangka Belitung", "kep. bangka belitung": "Kepulauan Bangka Belitung",
    "ntb": "Nusa Tenggara Barat", "ntt": "Nusa Tenggara Timur",
}


def normalize_province(value):
    """Return the canonical Indonesian province name or None for unknown input."""
    normalized = " ".join((value or "").strip().split())
    if not normalized:
        return None
    folded = normalized.casefold()
    aliases = {key.casefold(): value for key, value in PROVINCE_ALIASES.items()}
    if folded in aliases:
        return aliases[folded]
    return next((province for province in INDONESIAN_PROVINCES
                 if province.casefold() == folded), None)


def supplier_covers_province(company_id, base_province, target_province):
    if base_province.strip().casefold() == target_province.strip().casefold():
        return True
    return CompanyServiceArea.query.filter(
        CompanyServiceArea.company_id == company_id,
        func.lower(CompanyServiceArea.province) == target_province.strip().lower(),
    ).first() is not None


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    company = db.relationship("Company", backref="users")
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # buyer, supplier, admin: platform/business role
    company_role = db.Column(db.String(20), nullable=False, default="owner")  # owner/admin/procurement/finance/staff
    company_member_active = db.Column(db.Boolean, default=True, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    auth_version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


def registration_email_exists(email):
    """Check normalized account email; database uniqueness remains authoritative."""
    return User.query.filter_by(email=email).first() is not None


class CompanyInvitation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    invited_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    email = db.Column(db.String(255), nullable=False, index=True)
    company_role = db.Column(db.String(20), nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default="pending")
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    accepted_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.Index(
            "uq_company_invitation_pending_email",
            "company_id", "email",
            unique=True,
            sqlite_where=db.text("status = 'pending'"),
            postgresql_where=db.text("status = 'pending'"),
        ),
    )


class PasswordResetToken(db.Model):
    """Single-use, short-lived password reset capability; only its hash is stored."""
    __tablename__ = "password_reset_token"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    used_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.Index("ix_password_reset_user_active", "user_id", "used_at", "expires_at"),
    )


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    recipient_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.String(500), nullable=False)
    target_url = db.Column(db.String(500), nullable=False, default="/dashboard")
    is_read = db.Column(db.Boolean, default=False, nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


def _safe_notification_payload(title, body, target_url):
    # Notifications are a secondary display surface: never let them become a
    # contact/URL leak even when a future workflow forgets to screen its source field.
    try:
        safe_title = require_platform_safe_text(str(title or "").strip())
        safe_body = require_platform_safe_text(str(body or "").strip())
    except ValueError:
        safe_title = "Pembaruan AlatHub"
        safe_body = "Ada pembaruan transaksi. Silakan buka detail melalui dashboard AlatHub."
    safe_target = (target_url if isinstance(target_url, str)
        and target_url.startswith("/") and not target_url.startswith("//")
        and "\\" not in target_url
        and not any(ord(char) < 32 or ord(char) == 127 for char in target_url)
        else "/dashboard")
    return safe_title[:160], safe_body[:500], safe_target[:500]


def notify_company(company_id, title, body, target_url, exclude_user_id=None):
    title, body, target_url = _safe_notification_payload(title, body, target_url)
    recipients = User.query.filter_by(
        company_id=company_id, is_active=True, company_member_active=True
    ).all()
    for recipient in recipients:
        if recipient.id != exclude_user_id:
            db.session.add(Notification(recipient_user_id=recipient.id, title=title,
                body=body, target_url=target_url))


def notify_admins(title, body, target_url):
    title, body, target_url = _safe_notification_payload(title, body, target_url)
    # Platform administrators are not tenant members. Their platform
    # notification eligibility must depend on the platform account being
    # active, not on the tenant-membership switch used for buyer/supplier staff.
    # Retain risk alerts for every platform-admin account, including temporarily
    # inactive accounts; the notification is only visible after reactivation.
    recipients = User.query.filter_by(role="admin").all()
    for recipient in recipients:
        db.session.add(Notification(recipient_user_id=recipient.id, title=title,
            body=body, target_url=target_url))


class EmailOutbox(db.Model):
    """Durable transactional email queue; messages are sent only by an explicit worker."""
    __tablename__ = "email_outbox"
    id = db.Column(db.Integer, primary_key=True)
    idempotency_key = db.Column(db.String(64), nullable=False, unique=True, index=True)
    recipient_email = db.Column(db.String(255), nullable=False, index=True)
    subject = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    attempt_count = db.Column(db.Integer, nullable=False, default=0)
    next_attempt_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    sent_at = db.Column(db.DateTime(timezone=True))
    last_error = db.Column(db.String(300), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("status IN ('pending','retry','sent','dead')", name="ck_email_outbox_status"),
        db.CheckConstraint("attempt_count >= 0", name="ck_email_outbox_attempts"),
        db.Index("ix_email_outbox_due", "status", "next_attempt_at", "id"),
    )


def _enqueue_email_once(idempotency_key, recipient_email, subject, body):
    """Insert one outbox message without aborting its caller on a concurrent duplicate."""
    if EmailOutbox.query.filter_by(idempotency_key=idempotency_key).first():
        return False
    try:
        with db.session.begin_nested():
            db.session.add(EmailOutbox(
                idempotency_key=idempotency_key,
                recipient_email=recipient_email,
                subject=subject,
                body=body,
            ))
            db.session.flush()
    except IntegrityError:
        # A concurrent transaction may insert the unique key after the check.
        # Roll back only this savepoint, preserving the caller's business work.
        return False
    return True


def enqueue_company_email(company_id, event_key, subject, message, target_path):
    """Enqueue one idempotent transactional email per active company member."""
    if (not isinstance(target_path, str)
            or not target_path.startswith("/")
            or target_path.startswith("//")
            or "\\" in target_path
            or any(ord(char) < 32 or ord(char) == 127 for char in target_path)):
        raise ValueError("Transactional email target must be a safe internal path.")
    # Query strings and path segments are included verbatim in the outgoing
    # email link; screen them too so contact details cannot bypass the message
    # and subject checks through an otherwise-internal URL.
    safe_target_path = require_platform_safe_text(target_path)
    try:
        safe_subject = require_platform_safe_text(str(subject or "").strip())
        safe_message = require_platform_safe_text(str(message or "").strip())
    except ValueError:
        safe_subject = "Pembaruan transaksi AlatHub"
        safe_message = "Ada pembaruan transaksi. Silakan masuk ke AlatHub untuk melihat detailnya."
    base_url = (current_app.config.get("PUBLIC_BASE_URL") or (request.url_root if has_request_context() else "")).rstrip("/")
    body = safe_message[:5000] + "\n\nBuka AlatHub: " + base_url + safe_target_path
    recipients = User.query.filter_by(company_id=company_id, is_active=True, company_member_active=True).all()
    for recipient in recipients:
        digest = hashlib.sha256(f"{event_key}:{recipient.id}".encode("utf-8")).hexdigest()
        _enqueue_email_once(digest, recipient.email, safe_subject[:200], body)


def enqueue_admin_email(event_key, subject, message, target_path):
    """Queue operational alerts to active platform administrators."""
    if (not isinstance(target_path, str)
            or not target_path.startswith("/")
            or target_path.startswith("//")
            or "\\" in target_path
            or any(ord(char) < 32 or ord(char) == 127 for char in target_path)):
        raise ValueError("Transactional email target must be a safe internal path.")
    # Keep admin alert links under the same contact-screening rule as company emails.
    safe_target_path = require_platform_safe_text(target_path)
    try:
        safe_subject = require_platform_safe_text(str(subject or "").strip())
        safe_message = require_platform_safe_text(str(message or "").strip())
    except ValueError:
        safe_subject = "Pembaruan operasional AlatHub"
        safe_message = "Ada pembaruan operasional. Silakan masuk ke AlatHub."
    base_url = (current_app.config.get("PUBLIC_BASE_URL") or (request.url_root if has_request_context() else "")).rstrip("/")
    body = safe_message[:5000] + "\n\nBuka AlatHub: " + base_url + safe_target_path
    # Platform administrators are not tenant members; company_member_active
    # must never suppress platform-level payment risk email alerts.
    recipients = User.query.filter_by(role="admin", is_active=True).order_by(User.id.asc()).all()
    for recipient in recipients:
        # Preserve the event key when there is one platform administrator so
        # operational reconciliation can query the durable idempotency key.
        # For multiple admins, derive a recipient-specific key without losing
        # uniqueness across recipients.
        if len(recipients) == 1 and len(event_key) <= 64:
            idempotency_key = event_key
        else:
            suffix = f":{recipient.id}"
            digest = hashlib.sha256(event_key.encode("utf-8")).hexdigest()[:16]
            idempotency_key = f"{event_key[:64-len(suffix)-17]}:{digest}{suffix}"
        _enqueue_email_once(idempotency_key, recipient.email, safe_subject[:200], body)




class Listing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    company = db.relationship("Company")
    photos = db.relationship("ListingPhoto", backref="listing", cascade="all, delete-orphan",
        order_by="ListingPhoto.id")
    listing_type = db.Column(db.String(20), nullable=False)  # equipment, rental, truck, part
    business_type = db.Column(
        db.String(12), nullable=False,
        default=lambda context: "rental" if context.get_current_parameters().get("listing_type") == "rental" else "sale",
        server_default="sale",
    )
    title = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    brand = db.Column(db.String(100))
    model = db.Column(db.String(100))
    capacity = db.Column(db.String(100))
    unit_year = db.Column(db.Integer)
    condition = db.Column(db.String(40))
    province = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    price_amount = db.Column(db.Numeric(18, 2))
    price_unit = db.Column(db.String(40))
    stock_qty = db.Column(db.Integer, default=1, nullable=False)
    status = db.Column(db.String(24), default="pending_review", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class InventoryAdjustment(db.Model):
    """Immutable audit record for supplier-initiated spare-part stock changes."""
    __tablename__ = "inventory_adjustment"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listing.id"), nullable=False, index=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    quantity_before = db.Column(db.Integer, nullable=False)
    quantity_delta = db.Column(db.Integer, nullable=False)
    quantity_after = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    listing = db.relationship("Listing")
    __table_args__ = (
        db.CheckConstraint("quantity_before >= 0 AND quantity_after >= 0", name="ck_inventory_adjustment_nonnegative"),
        db.CheckConstraint("quantity_delta <> 0", name="ck_inventory_adjustment_nonzero_delta"),
        db.CheckConstraint("quantity_before + quantity_delta = quantity_after", name="ck_inventory_adjustment_balance"),
    )


class ListingPhoto(db.Model):
    """Private listing image served only through an authorization-checked route."""
    __tablename__ = "listing_photo"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listing.id"), nullable=False, index=True)
    storage_name = db.Column(db.String(80), unique=True, nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(32), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class RentalBooking(db.Model):
    """Date-bounded rental request; capacity is reserved only after supplier confirmation."""
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listing.id"), nullable=False, index=True)
    buyer_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    requested_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    buyer_note = db.Column(db.String(1000), nullable=False, default="")
    supplier_note = db.Column(db.String(1000), nullable=False, default="")
    daily_rate = db.Column(db.Numeric(18, 2))
    pricing_period = db.Column(db.String(12), nullable=False, default="daily")
    cancellation_reason = db.Column(db.String(1000), nullable=False, default="")
    mobilization_fee = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    demobilization_fee = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    overtime_hourly_rate = db.Column(db.Numeric(18, 2))
    operator_included = db.Column(db.Boolean, nullable=False, default=False)
    fuel_included = db.Column(db.Boolean, nullable=False, default=False)
    contract_terms = db.Column(db.String(2000), nullable=False, default="")
    handover_notes = db.Column(db.String(1500), nullable=False, default="")
    handover_at = db.Column(db.DateTime(timezone=True))
    return_notes = db.Column(db.String(1500), nullable=False, default="")
    returned_at = db.Column(db.DateTime(timezone=True))
    status = db.Column(db.String(24), nullable=False, default="requested")
    reviewed_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    reviewed_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    listing = db.relationship("Listing")
    evidence = db.relationship("RentalEvidence", backref="booking", order_by="RentalEvidence.created_at.asc()")
    __table_args__ = (
        db.CheckConstraint("end_date >= start_date", name="ck_rental_booking_date_order"),
        db.CheckConstraint("quantity > 0", name="ck_rental_booking_quantity_positive"),
        db.CheckConstraint("pricing_period IN ('daily','weekly','monthly')", name="ck_rental_booking_pricing_period"),
        db.CheckConstraint("status IN ('requested','confirmed','rejected','cancelled','completed')", name="ck_rental_booking_status"),
        db.CheckConstraint("mobilization_fee >= 0", name="ck_rental_booking_mobilization_fee_nonnegative"),
        db.CheckConstraint("demobilization_fee >= 0", name="ck_rental_booking_demobilization_fee_nonnegative"),
        db.CheckConstraint("daily_rate IS NULL OR daily_rate > 0", name="ck_rental_booking_rate_positive"),
        db.CheckConstraint("overtime_hourly_rate IS NULL OR overtime_hourly_rate >= 0", name="ck_rental_booking_overtime_nonnegative"),
        db.CheckConstraint("status != 'confirmed' OR (daily_rate IS NOT NULL AND daily_rate > 0)", name="ck_rental_booking_confirmed_rate_required"),
        db.CheckConstraint("status != 'completed' OR (handover_at IS NOT NULL AND returned_at IS NOT NULL AND length(trim(return_notes)) > 0)", name="ck_rental_booking_completed_requires_return"),
        db.CheckConstraint("status != 'cancelled' OR (handover_at IS NULL AND returned_at IS NULL)", name="ck_rental_booking_cancelled_before_handover"),
        db.Index("ix_rental_booking_listing_dates_status", "listing_id", "start_date", "end_date", "status"),
    )


class RentalEvidence(db.Model):
    """Private, malware-scanned handover, condition and return evidence for rentals."""
    __tablename__ = "rental_evidence"
    id = db.Column(db.Integer, primary_key=True)
    rental_booking_id = db.Column(db.Integer, db.ForeignKey("rental_booking.id"), nullable=False, index=True)
    uploaded_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    evidence_type = db.Column(db.String(24), nullable=False)
    storage_name = db.Column(db.String(80), unique=True, nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(32), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("evidence_type IN ('handover','condition','return')", name="ck_rental_evidence_type"),
        db.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="ck_rental_evidence_size"),
    )


class RFQ(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    buyer_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    buyer_company = db.relationship("Company")
    title = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    quantity = db.Column(db.Numeric(14, 2), nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    province = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    needed_date = db.Column(db.Date)
    status = db.Column(db.String(24), default="open", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class RFQItem(db.Model):
    """Buyer-defined line item; legacy RFQs are backfilled as one line."""
    id = db.Column(db.Integer, primary_key=True)
    rfq_id = db.Column(db.Integer, db.ForeignKey("rfq.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False)
    description = db.Column(db.String(240), nullable=False)
    quantity = db.Column(db.Numeric(14, 2), nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    rfq = db.relationship("RFQ", backref=db.backref("items", cascade="all, delete-orphan", order_by="RFQItem.position"))
    __table_args__ = (
        db.UniqueConstraint("rfq_id", "position", name="uq_rfq_item_position"),
        db.CheckConstraint("quantity > 0", name="ck_rfq_item_quantity_positive"),
    )


class RFQInvitation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rfq_id = db.Column(db.Integer, db.ForeignKey("rfq.id"), nullable=False, index=True)
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    invited_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="invited")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    status_changed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=True)
    __table_args__ = (
        db.UniqueConstraint("rfq_id", "supplier_company_id", name="uq_rfq_invitation_supplier"),
    )


class RFQSiteVisit(db.Model):
    """Tenant-scoped supplier/buyer site visit coordination for an RFQ."""
    id = db.Column(db.Integer, primary_key=True)
    rfq_id = db.Column(db.Integer, db.ForeignKey("rfq.id"), nullable=False, index=True)
    buyer_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    requested_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    visit_at = db.Column(db.DateTime(timezone=True), nullable=False)
    location = db.Column(db.String(250), nullable=False)
    agenda = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="requested")
    supplier_response = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    rfq = db.relationship("RFQ")
    buyer_company = db.relationship("Company", foreign_keys=[buyer_company_id])
    supplier_company = db.relationship("Company", foreign_keys=[supplier_company_id])
    __table_args__ = (
        db.CheckConstraint("status IN ('requested','accepted','declined','cancelled')",
                          name="ck_rfq_site_visit_status"),
        db.CheckConstraint("buyer_company_id != supplier_company_id",
                          name="ck_rfq_site_visit_distinct_companies"),
    )


class Quote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rfq_id = db.Column(db.Integer, db.ForeignKey("rfq.id"), nullable=False, index=True)
    rfq = db.relationship("RFQ", backref="quotes")
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    supplier_company = db.relationship("Company")
    unit_price = db.Column(db.Numeric(18, 2), nullable=False)
    currency = db.Column(db.String(3), default="IDR", nullable=False)
    tax_amount = db.Column(db.Numeric(18, 2), default=0, nullable=False)
    delivery_charge = db.Column(db.Numeric(18, 2), default=0, nullable=False)
    lead_time = db.Column(db.String(100), nullable=False)
    valid_until = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text, default="")
    warranty_terms = db.Column(db.String(500), nullable=False, default="Tidak dicantumkan")
    status = db.Column(db.String(24), default="submitted", nullable=False)
    revision = db.Column(db.Integer, default=1, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint("rfq_id", "supplier_company_id", name="uq_quote_supplier_rfq"),)


class QuoteItem(db.Model):
    """Supplier's price for one RFQ line, with a persisted line-total snapshot."""
    id = db.Column(db.Integer, primary_key=True)
    quote_id = db.Column(db.Integer, db.ForeignKey("quote.id"), nullable=False, index=True)
    rfq_item_id = db.Column(db.Integer, db.ForeignKey("rfq_item.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False)
    description = db.Column(db.String(240), nullable=False)
    quantity = db.Column(db.Numeric(14, 2), nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    unit_price = db.Column(db.Numeric(18, 2), nullable=False)
    line_total = db.Column(db.Numeric(18, 2), nullable=False)
    listing_id = db.Column(db.Integer, db.ForeignKey("listing.id"), index=True)
    listing = db.relationship("Listing")
    quote = db.relationship("Quote", backref=db.backref("items", cascade="all, delete-orphan", order_by="QuoteItem.position"))
    rfq_item = db.relationship("RFQItem")
    __table_args__ = (
        db.UniqueConstraint("quote_id", "rfq_item_id", name="uq_quote_item_rfq_item"),
        db.UniqueConstraint("quote_id", "position", name="uq_quote_item_position"),
        db.CheckConstraint("quantity > 0", name="ck_quote_item_quantity_positive"),
        db.CheckConstraint("unit_price > 0", name="ck_quote_item_price_positive"),
        db.CheckConstraint("line_total > 0", name="ck_quote_item_total_positive"),
    )


class OrderInvoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, unique=True, index=True)
    invoice_number = db.Column(db.String(40), unique=True, nullable=False)
    buyer_name = db.Column(db.String(220), nullable=False)
    supplier_name = db.Column(db.String(220), nullable=False)
    description = db.Column(db.String(500), nullable=False)
    quantity = db.Column(db.Numeric(14, 2), nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    unit_price = db.Column(db.Numeric(18, 2), nullable=False)
    tax_amount = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    delivery_charge = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    subtotal = db.Column(db.Numeric(18, 2), nullable=False)
    total_amount = db.Column(db.Numeric(18, 2), nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="IDR")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class PaymentRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    submitted_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    method = db.Column(db.String(40), nullable=False, default="bank_transfer_manual")
    transaction_reference = db.Column(db.String(120), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="submitted")
    proof_document_id = db.Column(db.Integer, db.ForeignKey("order_document.id"))
    admin_note = db.Column(db.String(500), default="")
    reviewed_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    reviewed_at = db.Column(db.DateTime(timezone=True))
    provider_order_id = db.Column(db.String(80), unique=True, index=True)
    provider_redirect_url = db.Column(db.String(1000))
    provider_mode = db.Column(db.String(16))
    paid_at = db.Column(db.DateTime(timezone=True))
    provider_checked_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_payment_record_amount_positive"),
        db.Index(
            "uq_payment_record_transaction_reference_normalized",
            func.lower(func.trim(transaction_reference)),
            unique=True,
        ),
        db.Index(
            "uq_payment_record_active_order",
            "order_id",
            unique=True,
            sqlite_where=text("status = 'submitted'"),
            postgresql_where=text("status = 'submitted'"),
        ),
        db.Index(
            "ix_payment_record_midtrans_reconcile_queue",
            "method", "status", "provider_checked_at", "created_at",
            sqlite_where=text("method = 'midtrans_snap' AND status IN ('submitted', 'rejected', 'verified')"),
            postgresql_where=text("method = 'midtrans_snap' AND status IN ('submitted', 'rejected', 'verified')"),
        ),
    )


class PaymentGatewayEvent(db.Model):
    """Idempotent record of verified provider notifications; no card data is stored."""
    __tablename__ = "payment_gateway_event"
    id = db.Column(db.Integer, primary_key=True)
    event_key = db.Column(db.String(64), nullable=False, unique=True, index=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payment_record.id"), index=True)
    provider_order_id = db.Column(db.String(80), nullable=False, index=True)
    provider_status = db.Column(db.String(40), nullable=False, default="unknown")
    processing_result = db.Column(db.String(40), nullable=False)
    received_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class PaymentProviderAdjustment(db.Model):
    """Latest cumulative Midtrans refund/chargeback snapshot, separate from bank refunds."""
    __tablename__ = "payment_provider_adjustment"
    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payment_record.id"), nullable=False, unique=True, index=True)
    provider_event_key = db.Column(db.String(64), nullable=False)
    provider_status = db.Column(db.String(40), nullable=False)
    amount = db.Column(db.Numeric(18, 2))
    currency = db.Column(db.String(3), nullable=False, default="IDR")
    status = db.Column(db.String(16), nullable=False, default="pending")
    provider_reference = db.Column(db.String(120), nullable=False, default="")
    reconciliation_note = db.Column(db.String(500), nullable=False, default="")
    reviewed_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    reviewed_at = db.Column(db.DateTime(timezone=True))
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("status IN ('pending','reconciled')", name="ck_payment_provider_adjustment_status"),
        db.CheckConstraint("amount IS NULL OR amount > 0", name="ck_payment_provider_adjustment_amount"),
    )


class PaymentRefund(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payment_record.id"), nullable=False, index=True)
    recorded_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    transaction_reference = db.Column(db.String(120), nullable=False, unique=True, index=True)
    admin_note = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_payment_refund_amount_positive"),
        db.Index("uq_payment_refund_transaction_reference_normalized",
            func.lower(func.trim(transaction_reference)), unique=True),
    )


class PlatformSetting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=False)
    value = db.Column(db.String(500), nullable=False)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class CommissionLedger(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, unique=True, index=True)
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    rate_bps = db.Column(db.Integer, nullable=False, default=0)
    basis_amount = db.Column(db.Numeric(18, 2), nullable=False)
    commission_amount = db.Column(db.Numeric(18, 2), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="pending_completion")
    admin_note = db.Column(db.String(500), default="")
    waived_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    waived_at = db.Column(db.DateTime(timezone=True))
    payment_reference = db.Column(db.String(120), default="")
    paid_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    paid_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.Index(
            "uq_commission_paid_reference_normalized",
            func.lower(func.trim(payment_reference)),
            unique=True,
            sqlite_where=text("status = 'paid' AND payment_reference IS NOT NULL AND trim(payment_reference) <> ''"),
            postgresql_where=text("status = 'paid' AND payment_reference IS NOT NULL AND trim(payment_reference) <> ''"),
        ),
    )


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rfq_id = db.Column(db.Integer, db.ForeignKey("rfq.id"), nullable=False, unique=True)
    quote_id = db.Column(db.Integer, db.ForeignKey("quote.id"), nullable=False, unique=True)
    buyer_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    status = db.Column(db.String(30), default="created", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class OrderItem(db.Model):
    """Immutable commercial line snapshot copied when a quote is awarded."""
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False)
    description = db.Column(db.String(240), nullable=False)
    quantity = db.Column(db.Numeric(14, 2), nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    unit_price = db.Column(db.Numeric(18, 2), nullable=False)
    line_total = db.Column(db.Numeric(18, 2), nullable=False)
    order = db.relationship("Order", backref=db.backref("items", cascade="all, delete-orphan", order_by="OrderItem.position"))
    __table_args__ = (
        db.UniqueConstraint("order_id", "position", name="uq_order_item_position"),
        db.CheckConstraint("quantity > 0", name="ck_order_item_quantity_positive"),
        db.CheckConstraint("unit_price > 0", name="ck_order_item_price_positive"),
        db.CheckConstraint("line_total > 0", name="ck_order_item_total_positive"),
    )


class OrderInventoryReservation(db.Model):
    """Spare-part stock removed from availability while an awarded order is active."""
    __tablename__ = "order_inventory_reservation"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    quote_item_id = db.Column(db.Integer, db.ForeignKey("quote_item.id"), nullable=False, unique=True, index=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listing.id"), nullable=False, index=True)
    listing = db.relationship("Listing")
    quantity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="reserved")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    released_at = db.Column(db.DateTime(timezone=True))
    expires_at = db.Column(db.DateTime(timezone=True), index=True)
    __table_args__ = (
        db.CheckConstraint("quantity > 0", name="ck_order_inventory_reservation_quantity"),
        db.CheckConstraint("status IN ('reserved','released','consumed')", name="ck_order_inventory_reservation_status"),
    )


class OrderDocument(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    uploaded_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    uploaded_by_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    storage_name = db.Column(db.String(80), unique=True, nullable=False)
    document_type = db.Column(db.String(40), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class OrderUpdate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    actor_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    milestone = db.Column(db.String(40), nullable=False)
    description = db.Column(db.String(2000), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class OrderDelivery(db.Model):
    __tablename__ = "order_delivery"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    carrier = db.Column(db.String(100), nullable=False)
    tracking_reference = db.Column(db.String(120), nullable=False, default="")
    estimated_arrival = db.Column(db.DateTime(timezone=True))
    status = db.Column(db.String(24), nullable=False, default="prepared")
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("status IN ('prepared','in_transit','delivered')",
            name="ck_order_delivery_status"),
    )


class OrderDeliveryEvent(db.Model):
    __tablename__ = "order_delivery_event"
    id = db.Column(db.Integer, primary_key=True)
    delivery_id = db.Column(db.Integer, db.ForeignKey("order_delivery.id"), nullable=False, index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    event_type = db.Column(db.String(40), nullable=False)
    from_status = db.Column(db.String(24))
    to_status = db.Column(db.String(24), nullable=False)
    note = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class DeliveryEvidence(db.Model):
    """Private, malware-scanned shipment evidence attached to a delivery."""
    __tablename__ = "delivery_evidence"
    id = db.Column(db.Integer, primary_key=True)
    delivery_id = db.Column(db.Integer, db.ForeignKey("order_delivery.id"), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    uploaded_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    evidence_type = db.Column(db.String(24), nullable=False)
    storage_name = db.Column(db.String(80), unique=True, nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(32), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("evidence_type IN ('dispatch','arrival','receipt')", name="ck_delivery_evidence_type"),
        db.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="ck_delivery_evidence_size"),
    )


class WarrantyClaim(db.Model):
    __tablename__ = "warranty_claim"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    buyer_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    opened_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    category = db.Column(db.String(24), nullable=False)
    description = db.Column(db.String(2000), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="open")
    resolution = db.Column(db.String(1000), nullable=False, default="")
    resolved_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("category IN ('defect','performance','missing_parts','other')", name="ck_warranty_claim_category"),
        db.CheckConstraint("status IN ('open','under_review','approved','rejected','resolved')", name="ck_warranty_claim_status"),
    )


class WarrantyClaimEvent(db.Model):
    __tablename__ = "warranty_claim_event"
    id = db.Column(db.Integer, primary_key=True)
    claim_id = db.Column(db.Integer, db.ForeignKey("warranty_claim.id"), nullable=False, index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    event_type = db.Column(db.String(40), nullable=False)
    from_status = db.Column(db.String(24))
    to_status = db.Column(db.String(24), nullable=False)
    note = db.Column(db.String(1000), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class GoodsReceipt(db.Model):
    __tablename__ = "goods_receipt"
    id = db.Column(db.Integer, primary_key=True)
    delivery_id = db.Column(db.Integer, db.ForeignKey("order_delivery.id"), nullable=False, unique=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    buyer_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    supplier_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    received_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    receipt_status = db.Column(db.String(20), nullable=False)
    notes = db.Column(db.String(1000), nullable=False)
    received_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        db.CheckConstraint("receipt_status IN ('accepted','partial','rejected')",
            name="ck_goods_receipt_status"),
    )


def current_commission_bps():
    setting = PlatformSetting.query.filter_by(key="commission_rate_bps").first()
    if setting:
        try:
            return max(0, min(2000, int(setting.value)))
        except (TypeError, ValueError):
            return 0
    try:
        return max(0, min(2000, int(os.getenv("ALATHUB_COMMISSION_BPS", "0"))))
    except ValueError:
        return 0


def quote_items_subtotal(quote):
    lines = list(quote.items)
    if lines:
        return sum((Decimal(str(line.line_total)) for line in lines), Decimal("0.00"))
    return Decimal(str(quote.unit_price)) * Decimal(str(quote.rfq.quantity))


def ensure_commission_snapshot(order, actor_user_id=None):
    quote = db.session.get(Quote, order.quote_id)
    if quote is None:
        return None
    rfq = quote.rfq
    # Validate all tenant relationships before exposing or creating a financial
    # snapshot; legacy ledger rows must not bypass current order ownership.
    if (quote.rfq_id != order.rfq_id
            or rfq.buyer_company_id != order.buyer_company_id
            or quote.supplier_company_id != order.supplier_company_id):
        return None
    existing = CommissionLedger.query.filter_by(order_id=order.id).first()
    if existing:
        if existing.supplier_company_id != order.supplier_company_id:
            return None
        return existing
    basis = quote_items_subtotal(quote)
    bps = current_commission_bps()
    amount = (basis * Decimal(bps) / Decimal(10000)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    ledger = CommissionLedger(order_id=order.id, supplier_company_id=order.supplier_company_id,
        rate_bps=bps, basis_amount=basis, commission_amount=amount,
        status="pending_completion" if amount > 0 else "not_configured")
    db.session.add(ledger)
    db.session.flush()
    db.session.add(AuditLog(actor_user_id=actor_user_id, event="COMMISSION_SNAPSHOT_CREATED",
        object_type="order", object_id=order.id,
        details=f"Tarif {bps} bps; dasar Rp {basis}; komisi Rp {amount}"))
    return ledger


def ensure_order_invoice(order, actor_user_id=None):
    quote = db.session.get(Quote, order.quote_id)
    if quote is None:
        return None
    rfq = quote.rfq
    # Validate live tenant links before returning even a legacy invoice snapshot.
    if (quote.rfq_id != order.rfq_id
            or rfq.buyer_company_id != order.buyer_company_id
            or quote.supplier_company_id != order.supplier_company_id):
        return None
    invoice = OrderInvoice.query.filter_by(order_id=order.id).first()
    if invoice:
        return invoice
    subtotal = quote_items_subtotal(quote)
    invoice = OrderInvoice(order_id=order.id,
        invoice_number=f"AH-PRO-{datetime.now(timezone.utc):%Y%m%d}-{order.id:06d}",
        buyer_name=rfq.buyer_company.name, supplier_name=quote.supplier_company.name,
        description=rfq.title, quantity=rfq.quantity, unit=rfq.unit,
        unit_price=quote.unit_price, tax_amount=quote.tax_amount,
        delivery_charge=quote.delivery_charge, subtotal=subtotal,
        total_amount=subtotal + quote.tax_amount + quote.delivery_charge, currency=quote.currency)
    db.session.add(invoice)
    db.session.flush()
    if quote.items:
        for line in quote.items:
            db.session.add(OrderItem(order_id=order.id, position=line.position,
                description=line.description, quantity=line.quantity, unit=line.unit,
                unit_price=line.unit_price, line_total=line.line_total))
    else:
        db.session.add(OrderItem(order_id=order.id, position=1, description=rfq.title,
            quantity=rfq.quantity, unit=rfq.unit, unit_price=quote.unit_price,
            line_total=subtotal))
    db.session.add(AuditLog(actor_user_id=actor_user_id, event="PROFORMA_INVOICE_CREATED",
        object_type="order", object_id=order.id, details=f"Proforma {invoice.invoice_number}"))
    return invoice


class OrderMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    sender_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    sender_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    recipient_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    body = db.Column(db.String(2000), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class RFQMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rfq_id = db.Column(db.Integer, db.ForeignKey("rfq.id"), nullable=False, index=True)
    sender_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    sender_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    recipient_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class Dispute(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    opened_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(24), default="open", nullable=False)
    resolution_note = db.Column(db.Text, default="")
    resolved_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    resolved_at = db.Column(db.DateTime(timezone=True))


class DisputeMessage(db.Model):
    __tablename__ = "dispute_message"
    id = db.Column(db.Integer, primary_key=True)
    dispute_id = db.Column(db.Integer, db.ForeignKey("dispute.id"), nullable=False, index=True)
    author_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    author_company_id = db.Column(db.Integer, db.ForeignKey("company.id"), index=True)
    body = db.Column(db.String(3000), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint("length(trim(body)) > 0", name="ck_dispute_message_body_nonempty"),)


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    event = db.Column(db.String(80), nullable=False)
    object_type = db.Column(db.String(60), nullable=False)
    object_id = db.Column(db.Integer)
    details = db.Column(db.String(500), default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


@login_manager.user_loader
def load_user(user_id):
    try:
        user = db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
    # A password reset increments auth_version and invalidates every older login session.
    if user is None or session.get("auth_version") != user.auth_version:
        return None
    return user


def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            require_active_company_membership()
            if current_user.role not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def company_role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            # Company-level permissions apply only to buyer/supplier tenants.
            # Platform administrators have a separate authorization boundary
            # and must not inherit the default "owner" company_role.
            if current_user.role not in ("buyer", "supplier"):
                abort(403)
            require_active_company_membership()
            if current_user.company_role not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def require_active_company_membership():
    """Refresh tenant membership from the database before authorizing each request."""
    if current_user.role in ("buyer", "supplier"):
        # A user may already have an authenticated browser session when an
        # administrator revokes membership. Refresh the ORM identity so a
        # previously loaded True value cannot authorize a stale request.
        db.session.refresh(current_user._get_current_object())
        if not current_user.company_member_active:
            abort(403, description="Keanggotaan perusahaan akun ini sedang dinonaktifkan.")


def require_company_role(*roles):
    """Enforce tenant identity, active membership and company-level permission."""
    if current_user.role not in ("buyer", "supplier"):
        abort(403, description="Aksi ini hanya tersedia bagi anggota perusahaan buyer/supplier.")
    require_active_company_membership()
    if current_user.company_role not in roles:
        abort(403, description="Jabatan akun tidak memiliki izin untuk tindakan ini.")


BASE = """
<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · AlatHub</title>
<meta name="description" content="AlatHub adalah marketplace B2B Indonesia untuk pengadaan alat berat, dump truck, rental, dan spare part dari perusahaan supplier terverifikasi.">
<meta name="robots" content="{{ robots_directive }}">
{% if canonical_url %}<link rel="canonical" href="{{ canonical_url }}"><meta property="og:url" content="{{ canonical_url }}">{% endif %}
<meta property="og:type" content="website"><meta property="og:site_name" content="AlatHub"><meta property="og:title" content="{{ title }} · AlatHub">
<meta property="og:description" content="Marketplace B2B alat berat, dump truck, rental, dan spare part dari supplier terverifikasi.">
<style>
:root{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#172536;background:#f4f7fb;font-synthesis:none;text-rendering:optimizeLegibility}
*{box-sizing:border-box}body{margin:0;background:#f4f7fb}a{color:#1264a3;text-decoration:none}a:hover{text-decoration:underline}
header{background:#102b46;color:#fff;padding:15px max(22px,calc((100% - 1220px)/2));display:flex;gap:20px;align-items:center;flex-wrap:wrap;box-shadow:0 5px 20px #0b20351c}
header a{color:#eaf3fb;font-size:14px;font-weight:600}.brand{font-weight:850;font-size:23px!important;letter-spacing:-.7px;margin-right:auto;color:#fff}
main{max-width:1220px;margin:30px auto 64px;padding:0 22px}.panel,.item{background:#fff;border:1px solid #e4eaf1;border-radius:16px;padding:20px;margin:14px 0;box-shadow:0 5px 18px #1c35500a}
input,textarea,select{box-sizing:border-box;width:100%;padding:12px 13px;border:1px solid #d6e0ea;border-radius:9px;margin:6px 0 14px;background:#fff;color:#172536;font:inherit}
input:focus,textarea:focus,select:focus{outline:3px solid #cfe5fa;border-color:#3b82b8}
button,.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:#1264a3;color:#fff;padding:11px 17px;border:0;border-radius:9px;text-decoration:none;cursor:pointer;font-weight:700;font:inherit}
button:hover,.btn:hover{background:#0c4e83;text-decoration:none}.btn.secondary{background:#eaf1f7;color:#24445f}
small,.muted{color:#66788b}.flash{background:#fff4d8;color:#76510b;padding:12px 15px;border:1px solid #f3dfaa;border-radius:10px;margin:10px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}
label{font-weight:650;font-size:13px;color:#34485d}.pill{display:inline-flex;align-items:center;font-size:11px;font-weight:750;letter-spacing:.3px;text-transform:uppercase;background:#eaf3fb;color:#155b91;padding:6px 10px;border-radius:999px}
h1,h2,h3{letter-spacing:-.5px;color:#172b40}h1{font-size:clamp(27px,4vw,38px);line-height:1.12}h2{font-size:24px}p{line-height:1.65}
.market-shell{max-width:1320px;margin:0 auto}
body:has(.market-shell){background:#f7f8fa}
body:has(.market-shell) header{position:sticky;top:0;z-index:40;background:#fff;color:#233447;padding:14px max(22px,calc((100% - 1320px)/2));gap:23px;border-bottom:1px solid #e8edf2;box-shadow:0 3px 15px #1d354709}
body:has(.market-shell) header a{color:#3e5061;font-size:13px;font-weight:650}
body:has(.market-shell) header .primary-nav{display:flex;align-items:center;gap:20px;flex-wrap:wrap}
body:has(.market-shell) header .primary-nav a{font-size:13px;color:#42586a;font-weight:700;padding:8px 0;border-bottom:2px solid transparent}
body:has(.market-shell) header .primary-nav a:hover{color:#173f5e;border-bottom-color:#f1a928;text-decoration:none}
@media(max-width:760px){body:has(.market-shell) header .primary-nav{order:3;width:100%;gap:16px;overflow-x:auto;flex-wrap:nowrap;padding:3px 0 5px}body:has(.market-shell) header .primary-nav a{white-space:nowrap}}
body:has(.market-shell) header .brand{color:#173f5e;font-size:25px!important;letter-spacing:-1px}
body:has(.market-shell) header button{background:#f1a928;color:#172b40;padding:9px 14px;font-size:13px;font-weight:800}
body:has(.market-shell) main{max-width:1364px;margin:0 auto 64px;padding:0 22px}
.market-hero{display:grid;grid-template-columns:minmax(0,1.08fr) minmax(300px,.92fr);align-items:center;gap:28px;min-height:330px;padding:42px 46px;margin:24px 0 22px;border-radius:17px;background:linear-gradient(112deg,#102b40 0%,#173d58 58%,#285b75 100%);color:#fff;position:relative;overflow:hidden}
.market-hero:before{content:"";position:absolute;width:450px;height:450px;border:1px solid #ffffff16;border-radius:50%;right:18%;top:-280px;box-shadow:0 0 0 45px #ffffff08,0 0 0 95px #ffffff05;pointer-events:none}
.market-hero-copy{position:relative;z-index:2}
.market-eyebrow{display:inline-flex;align-items:center;gap:9px;color:#ffce69;font-size:11px;font-weight:850;letter-spacing:1.8px;text-transform:uppercase}
.market-eyebrow:before{content:"";width:24px;height:2px;background:#ffbf47}
.market-hero h1{color:#fff;font-size:clamp(32px,4vw,49px);line-height:1.08;max-width:640px;margin:15px 0}
.market-hero p{color:#d5e1ea;font-size:15px;line-height:1.7;max-width:600px;margin:0 0 21px}
.market-hero-actions{display:flex;gap:10px;flex-wrap:wrap}
.market-hero-actions .btn{background:#f4b331;color:#172b40;padding:12px 18px;font-size:13px;font-weight:850;border-radius:7px}
.market-hero-actions .btn.secondary{background:#ffffff12;color:#fff;border:1px solid #ffffff45}
.market-trust{display:flex;gap:18px;flex-wrap:wrap;margin-top:25px;color:#e2edf4;font-size:11px;font-weight:650}
.market-trust span{display:flex;align-items:center;gap:7px}.market-trust b{color:#ffc653;font-size:14px}
.market-hero-visual{position:relative;z-index:1;min-height:240px;border:1px solid #ffffff2a;border-radius:13px;background:#ffffff0b;overflow:hidden;display:flex;align-items:center;justify-content:center}
.market-hero-visual img{width:100%;height:290px;object-fit:cover;display:block;opacity:.88}
.market-hero-visual:after{content:"";position:absolute;inset:35% 0 0;background:linear-gradient(transparent,#0c2437a8);pointer-events:none}
.market-hero-empty{padding:38px;text-align:center;color:#dce8f0;font-size:14px}
.market-feature-label{position:absolute;z-index:2;left:17px;top:17px;background:#f6b83f;color:#1b3041;border-radius:4px;padding:7px 10px;font-size:10px;font-weight:900;letter-spacing:.8px}
.market-feature-card{position:absolute;z-index:3;left:17px;right:17px;bottom:15px;padding:13px 15px;border-radius:9px;background:#fff;color:#1d3447;display:flex;justify-content:space-between;align-items:center;gap:10px;box-shadow:0 10px 30px #07182730}
.market-feature-card strong{display:block;font-size:13px;line-height:1.35}.market-feature-card small{font-size:10px;color:#718091}
.market-feature-card em{font-style:normal;font-size:12px;font-weight:850;color:#1c5578;white-space:nowrap}
.market-subnav{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:13px 0 15px;border-bottom:1px solid #e3e8ed;margin-bottom:20px}
.market-tabs{display:flex;align-items:center;gap:5px;flex-wrap:wrap}
.market-tabs a{padding:9px 12px;border-radius:6px;font-size:12px;font-weight:750;color:#536779;white-space:nowrap}
.market-tabs a.active,.market-tabs a:hover{background:#eaf1f6;color:#153f5e;text-decoration:none}
.market-inline-search{display:flex;align-items:center;gap:7px;min-width:min(380px,44%)}
.market-inline-search input,.market-inline-search select{margin:0;height:39px;border:1px solid #e0e6ec;background:#fff;font-size:12px;padding:8px 11px}
.market-inline-search input{min-width:0;flex:1}.market-inline-search select{width:125px}
.market-inline-search button{height:39px;padding:0 14px;border-radius:6px;background:#173f5e;font-size:12px}
.market-layout{display:grid;grid-template-columns:235px minmax(0,1fr);gap:22px;align-items:start}
.market-filters{position:sticky;top:88px}.market-filters .panel{margin:0;padding:19px;border-radius:10px;border:1px solid #e5e9ed;box-shadow:0 3px 14px #20374b08}
.market-filter-title{display:flex;justify-content:space-between;align-items:center;margin-bottom:13px}.market-filter-title h3{font-size:15px;margin:0}
.market-filter-group{padding:14px 0;border-top:1px solid #edf0f3}.market-filter-group:first-of-type{border-top:0}
.market-filter-group h4{font-size:12px;color:#263c50;margin:0 0 11px;font-weight:800}
.market-filter-group label{display:flex;align-items:center;gap:9px;margin:9px 0;font-size:12px;font-weight:550;color:#5d6d7c;cursor:pointer}
.market-filter-group input[type=radio]{width:14px;height:14px;margin:0;accent-color:#1a557b}
.market-filter-group select{margin:0;font-size:12px;padding:10px}
.market-filter-actions{display:grid;gap:8px;margin-top:14px}.market-filter-actions button,.market-filter-actions a{width:100%;font-size:12px;padding:10px;border-radius:6px}
.market-filter-actions button{background:#173f5e}.market-filter-actions a{border:1px solid #dce4eb}
.market-toolbar{display:flex;justify-content:space-between;align-items:end;gap:12px;margin:1px 0 14px}
.market-toolbar h2{font-size:20px;margin:0 0 4px;color:#1c3448}.market-toolbar small{font-size:11px;color:#7a8793}
.listing-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.listing-card{background:#fff;border:1px solid #e6eaee;border-radius:10px;overflow:hidden;transition:transform .18s,box-shadow .18s}
.listing-card:hover{transform:translateY(-3px);box-shadow:0 12px 25px #1c324311}
.listing-photo{height:176px;background:#f2f4f6;display:grid;place-items:center;overflow:hidden;color:#8293a3;font-size:12px}
.listing-photo img{width:100%;height:100%;object-fit:cover;transition:transform .25s}.listing-card:hover .listing-photo img{transform:scale(1.035)}
.listing-content{padding:14px}
.listing-kicker{font-size:10px;font-weight:800;letter-spacing:.5px;color:#81909c;text-transform:uppercase}
.listing-content h3{font-size:14px;line-height:1.4;margin:7px 0;color:#1b3348;min-height:40px}
.listing-content h3 a{color:inherit}.listing-description{font-size:11px;color:#72808c;line-height:1.5;min-height:34px;margin:0 0 9px}
.listing-price{font-size:14px;font-weight:850;color:#1a4f71;margin:10px 0}
.listing-price small{font-size:10px;font-weight:550;color:#7a8995}
.listing-meta{font-size:10px;color:#788793;display:flex;justify-content:space-between;gap:8px;border-top:1px solid #eef1f3;padding-top:10px}
.listing-supplier{font-size:10px;color:#6a7b89;margin:9px 0 0}
.listing-supplier a{font-weight:750;color:#315c78}
.listing-actions{display:flex;gap:7px;margin-top:12px}
.listing-actions a{flex:1;text-align:center;font-size:10px;padding:9px 7px;border-radius:6px}
.listing-actions .btn{background:#173f5e}.listing-actions .btn.secondary{background:#fff;color:#244b68;border:1px solid #dce4eb}
.market-empty{grid-column:1/-1;text-align:center;padding:40px 18px}.market-empty h3{font-size:17px}
@media(max-width:980px){.listing-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.market-layout{grid-template-columns:210px minmax(0,1fr)}.market-subnav{align-items:stretch;flex-direction:column}.market-inline-search{min-width:0;width:100%}}
@media(max-width:700px){body:has(.market-shell) header{gap:11px;padding:12px 15px}body:has(.market-shell) header .brand{width:auto;margin-right:auto;font-size:23px!important}body:has(.market-shell) header a{font-size:11px}body:has(.market-shell) main{padding:0 13px;margin-top:0}.market-hero{grid-template-columns:1fr;padding:27px 22px;gap:22px;margin:15px 0}.market-hero h1{font-size:34px}.market-hero-visual{min-height:180px}.market-hero-visual img{height:205px}.market-trust{gap:10px}.market-subnav{gap:11px}.market-tabs{gap:2px;flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;padding-bottom:4px;scrollbar-width:thin}.market-tabs a{flex:0 0 auto;padding:8px 9px;font-size:11px}.market-layout{grid-template-columns:1fr}.market-filters{position:static}.market-filters .panel{padding:14px}.market-toolbar{align-items:flex-start;flex-direction:column}.listing-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.listing-photo{height:135px}.listing-content{padding:10px}.listing-content h3{font-size:12px;min-height:34px}.listing-description{font-size:10px;min-height:30px}.listing-meta{display:block;line-height:1.7}.listing-actions{flex-direction:column}.market-inline-search{display:grid;grid-template-columns:minmax(0,1fr) 112px auto}.market-inline-search button{padding:0 10px} }
@media(max-width:390px){.listing-grid{grid-template-columns:1fr}.market-inline-search{grid-template-columns:1fr}.market-inline-search select{width:100%}}
</style></head><body><header><a class="brand" href="/">AlatHub</a>{% if request.endpoint in ('home', 'marketplace') %}<nav class="primary-nav" aria-label="Navigasi utama"><a href="{{ url_for('home') }}">Beranda</a><a href="{{ url_for('marketplace', type='equipment') }}">Alat Berat</a><a href="{{ url_for('marketplace', type='part') }}">Spare Part</a><a href="{{ url_for('marketplace', business_type='rental') }}">Rental</a></nav>{% else %}<a href="{{ url_for('marketplace') }}">Marketplace</a>{% endif %}
{% if current_user.is_authenticated %}<a href="/dashboard">Dashboard</a><a href="/company/team">Tim perusahaan</a>{% if current_user.role == "admin" %}<a href="/admin/verifications">Verifikasi perusahaan</a><a href="/admin/payments">Verifikasi pembayaran</a><a href="/admin/email-outbox">Antrean email</a><a href="/admin/commission">Komisi AlatHub</a>{% endif %}{% if current_user.role == 'supplier' %}<a href="/supplier/service-areas">Cakupan layanan</a><a href="/supplier/rentals">Kelola rental</a>{% elif current_user.role == 'buyer' %}<a href="/rental-bookings">Rental saya</a>{% endif %}<a href="/notifications">Notifikasi{% if unread_notifications %} ({{ unread_notifications }}){% endif %}</a><form method="post" action="/logout" style="display:inline"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Keluar</button></form>{% else %}<a href="/login">Masuk</a><a href="/register">Daftar</a>{% endif %}</header>
<main>{% for message in get_flashed_messages() %}<div class="flash">{{ message }}</div>{% endfor %}{{ body|safe }}</main></body></html>
"""


def page(title, body, **context):
    # Keep a Python date object for Jinja date comparisons (Quote.valid_until,
    # RFQ.needed_date and rental dates are SQLAlchemy Date values). HTML date
    # inputs still render this as the canonical ISO-8601 value.
    context.setdefault("today", date.today())
    context.setdefault("quote_items_subtotal", quote_items_subtotal)
    inner = render_template_string(body, **context)
    unread_notifications = 0
    if current_user.is_authenticated:
        unread_notifications = Notification.query.filter_by(
            recipient_user_id=current_user.id, is_read=False
        ).count()
    public_endpoints = {"home", "marketplace", "marketplace_listing_detail", "rental_availability", "supplier_company_profile"}
    robots_directive = "index,follow" if request.endpoint in public_endpoints else "noindex,nofollow"
    public_base = (current_app.config.get("PUBLIC_BASE_URL") or request.url_root).rstrip("/")
    canonical_url = public_base + request.path
    return render_template_string(BASE, title=title, body=inner,
        unread_notifications=unread_notifications, robots_directive=robots_directive,
        canonical_url=canonical_url)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        FLASK_ENV=os.getenv("FLASK_ENV", "development"),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///alathub.db").replace("postgres://", "postgresql+psycopg://", 1).replace("postgresql://", "postgresql+psycopg://", 1),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("FLASK_ENV") == "production",
        MAX_CONTENT_LENGTH=27 * 1024 * 1024,
        MAX_FORM_MEMORY_SIZE=512 * 1024,
        MAX_FORM_PARTS=100,
        PRIVATE_UPLOAD_DIR=os.getenv("PRIVATE_UPLOAD_DIR", os.path.join(app.instance_path, "private_uploads")),
        OBJECT_STORAGE_BUCKET=os.getenv("OBJECT_STORAGE_BUCKET"),
        OBJECT_STORAGE_ACCESS_KEY=os.getenv("OBJECT_STORAGE_ACCESS_KEY"),
        OBJECT_STORAGE_SECRET_KEY=os.getenv("OBJECT_STORAGE_SECRET_KEY"),
        OBJECT_STORAGE_ENDPOINT_URL=os.getenv("OBJECT_STORAGE_ENDPOINT_URL"),
        OBJECT_STORAGE_REGION=os.getenv("OBJECT_STORAGE_REGION", "us-east-1"),
        CLAMAV_HOST=os.getenv("CLAMAV_HOST"),
        CLAMAV_PORT=int(os.getenv("CLAMAV_PORT", "3310")),
        CLAMAV_TIMEOUT=float(os.getenv("CLAMAV_TIMEOUT", "8")),
        RATELIMIT_STORAGE_URI=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
        MIDTRANS_SERVER_KEY=os.getenv("MIDTRANS_SERVER_KEY", ""),
        MIDTRANS_MODE=os.getenv("MIDTRANS_MODE", "sandbox"),
        PUBLIC_BASE_URL=os.getenv("PUBLIC_BASE_URL", "").rstrip("/"),
    )
    if test_config:
        app.config.update(test_config)
    # Derive the secure-cookie default from the effective application config,
    # while still allowing an explicit test/deployment override.
    if not (test_config and "SESSION_COOKIE_SECURE" in test_config):
        app.config["SESSION_COOKIE_SECURE"] = app.config.get("FLASK_ENV") == "production"
    if not app.config.get("SECRET_KEY"):
        if app.config.get("TESTING"):
            app.config["SECRET_KEY"] = "test-only-secret"
        elif app.config.get("FLASK_ENV") == "production":
            raise RuntimeError("SECRET_KEY wajib diatur pada environment production.")
        else:
            app.config["SECRET_KEY"] = "local-development-only-change-me"

    if app.config.get("FLASK_ENV") == "production" and not app.config.get("TESTING"):
        database_uri = (app.config.get("SQLALCHEMY_DATABASE_URI") or "").lower()
        if not database_uri.startswith(("postgresql://", "postgresql+", "postgres://")):
            raise RuntimeError("Production wajib memakai PostgreSQL; SQLite tidak didukung untuk deployment multi-worker.")
        endpoint = (app.config.get("OBJECT_STORAGE_ENDPOINT_URL") or "").strip()
        if endpoint and not endpoint.lower().startswith("https://"):
            raise RuntimeError("Endpoint object storage production wajib menggunakan HTTPS.")
        limiter_uri = (app.config.get("RATELIMIT_STORAGE_URI") or "").strip().lower()
        if not limiter_uri.startswith(("redis://", "rediss://")):
            raise RuntimeError("Production wajib memakai Redis bersama melalui RATELIMIT_STORAGE_URI; memory:// tidak aman untuk multi-worker.")
        required_storage = ("OBJECT_STORAGE_BUCKET", "OBJECT_STORAGE_ACCESS_KEY", "OBJECT_STORAGE_SECRET_KEY")
        if not all(app.config.get(key) for key in required_storage):
            raise RuntimeError("Production wajib mengonfigurasi bucket object storage privat beserta access key dan secret key; penyimpanan lokal tidak tahan restart/ephemeral hosting.")
        if not app.config.get("CLAMAV_HOST"):
            raise RuntimeError("Production wajib mengonfigurasi CLAMAV_HOST untuk pemindaian malware dokumen.")
        if not (app.config.get("PUBLIC_BASE_URL") or "").startswith("https://"):
            raise RuntimeError("PUBLIC_BASE_URL wajib berupa URL HTTPS resmi AlatHub untuk tautan email transaksional.")

    # Trust only the single HTTPS reverse proxy in front of the production app.
    # This ensures url_for(..., _external=True) emits HTTPS invitation links and
    # rate limiting sees the original client IP rather than the proxy address.
    if app.config.get("FLASK_ENV") == "production" and not app.config.get("TESTING"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    db.init_app(app)
    migrate.init_app(app, db, compare_type=True)
    login_manager.init_app(app)
    login_manager.login_view = "login"
    # Strong protection binds sessions to request fingerprint. In Flask's
    # isolated test client, app-context database edits and client handoffs can
    # invalidate that fingerprint before route-level authorization is tested.
    # Production remains strict; test mode uses basic protection and still
    # exercises authentication plus explicit tenant/account authorization.
    login_manager.session_protection = "basic" if app.config.get("TESTING") else "strong"
    csrf.init_app(app)
    limiter.init_app(app)

    @app.before_request
    def enforce_active_account():
        if current_user.is_authenticated and not current_user.is_active:
            logout_user()
            flash("Akses akun dinonaktifkan. Hubungi administrator AlatHub atau pengelola perusahaan.")
            return redirect(url_for("login"))

    @app.get("/")
    def home():
        listings = Listing.query.join(Company).filter(
            Listing.status == "published", Company.verification_status == "verified"
        ).order_by(Listing.created_at.desc()).limit(8).all()
        body = """
        <section class="panel"><h1>Pengadaan alat berat lebih terstruktur.</h1>
        <p>Temukan alat berat, dump truck, rental, dan spare part melalui RFQ serta penawaran supplier terverifikasi.</p>
        <a class="btn" href="/marketplace">Jelajahi marketplace</a> <a class="btn" href="/register">Mulai sebagai perusahaan</a></section>
        <h2>Listing terverifikasi</h2><div class="grid">{% for x in listings %}
        <article class="item"><span class="pill">{{ x.listing_type }}</span><h3><a href="{{ url_for('marketplace_listing_detail', listing_id=x.id) }}">{{ x.title }}</a></h3>
        <p>{{ x.category }} · {{ x.city }}, {{ x.province }}</p><small>{{ x.company.name }}</small></article>
        {% else %}<p class="muted">Belum ada listing yang dipublikasikan.</p>{% endfor %}</div>"""
        return page("Beranda", body, listings=listings)

    @app.route("/register", methods=["GET", "POST"])
    @limiter.limit("5 per hour", methods=["POST"])
    def register():
        if request.method == "POST":
            email_input = request.form.get("email", "").strip()
            password = request.form.get("password", "")
            try:
                if len(email_input) > 254:
                    raise ValueError("Email maksimal 254 karakter.")
                # RFC-reserved .test addresses are deliberately used by the
                # isolated test suite and must never be sent to real mail.
                # Accept their syntax only when Flask TESTING is enabled;
                # production continues through the strict email-validator.
                if current_app.config.get("TESTING") and email_input.lower().endswith(".test"):
                    local, separator, domain = email_input.rpartition("@")
                    if (
                        not separator
                        or not local
                        or len(local) > 64
                        or not domain
                        or any(char.isspace() for char in email_input)
                        or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)
                        or not re.fullmatch(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+test", domain, re.IGNORECASE)
                    ):
                        raise EmailNotValidError("Invalid isolated test email")
                    email = email_input.lower()
                else:
                    email = validate_email(email_input, check_deliverability=False).normalized.lower()
            except EmailNotValidError:
                email = ""
            except ValueError as exc:
                flash(str(exc))
                return redirect(url_for("register"))
            try:
                company_name = bounded_platform_text(request.form.get("company_name"), "Nama perusahaan", 180, required=True)
                province_input = require_platform_safe_text(request.form.get("province", "").strip())
                province = normalize_province(province_input)
                if not province:
                    raise ValueError("Pilih salah satu dari 38 provinsi resmi Indonesia.")
                city = bounded_platform_text(request.form.get("city"), "Kota/Kabupaten", 100, required=True)
            except ValueError as exc:
                flash(str(exc))
                return redirect(url_for("register"))
            role = request.form.get("role", "")
            if not all((email, password, company_name, province, city)) or role not in ("buyer", "supplier"):
                flash("Lengkapi data pendaftaran dengan benar.")
            elif len(password) < 12:
                flash("Password minimal 12 karakter.")
            elif len(password) > MAX_PASSWORD_LENGTH:
                flash(f"Password maksimal {MAX_PASSWORD_LENGTH} karakter.")
            elif registration_email_exists(email):
                flash("Email sudah terdaftar.")
            else:
                # Every self-service company registration must enter compliance review.
                # Keep this explicit instead of relying only on the ORM column default:
                # admin bootstrap is a separate, intentional verified-company flow.
                company = Company(
                    name=company_name,
                    province=province,
                    city=city,
                    verification_status="pending",
                )
                user = User(email=email, role=role, company=company, company_role="owner")
                user.set_password(password)
                db.session.add_all([company, user])
                try:
                    # Flush assigns generated IDs. The account, company, and
                    # audit event still commit or roll back as one transaction.
                    db.session.flush()
                    db.session.add(AuditLog(
                        actor_user_id=user.id,
                        event="ACCOUNT_REGISTERED",
                        object_type="company",
                        object_id=company.id,
                    ))
                    db.session.commit()
                except IntegrityError:
                    # The pre-insert email check is advisory: another request
                    # can register the same normalized address concurrently.
                    db.session.rollback()
                    if registration_email_exists(email):
                        flash("Email sudah terdaftar. Silakan masuk atau gunakan email lain.")
                        return redirect(url_for("register"))
                    raise
                login_user(user)
                session["auth_version"] = user.auth_version
                flash("Akun dibuat. Perusahaan menunggu verifikasi sebelum listing tampil publik.")
                return redirect(url_for("dashboard"))
        body = """<div class="panel"><h1>Daftar perusahaan</h1><form method="post">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Nama perusahaan</label><input name="company_name" required>
        <label>Email kerja</label><input name="email" type="email" required>
        <label>Password (minimal 12 karakter)</label><input name="password" type="password" minlength="12" maxlength="256" required>
        <label>Peran</label><select name="role"><option value="buyer">Buyer</option><option value="supplier">Supplier</option></select>
        <label>Provinsi</label><input name="province" required><label>Kota/Kabupaten</label><input name="city" required>
        <button>Daftar</button></form></div>"""
        return page("Daftar", body)

    @app.route("/login", methods=["GET", "POST"])
    @limiter.limit("10 per 15 minutes", methods=["POST"])
    def login():
        if request.method == "POST":
            login_email = request.form.get("email", "").strip().lower()
            user = None
            password = request.form.get("password", "")
            if len(login_email) <= 254 and len(password) <= MAX_PASSWORD_LENGTH:
                user = User.query.filter_by(
                    email=login_email, is_active=True, company_member_active=True
                ).first()
            if user and user.check_password(password):
                login_user(user)
                session["auth_version"] = user.auth_version
                return redirect(url_for("dashboard"))
            flash("Email atau password tidak valid.")
        return page("Masuk", """<div class="panel"><h1>Masuk AlatHub</h1><form method="post">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Email</label><input name="email" type="email" maxlength="254" required><label>Password</label><input name="password" type="password" maxlength="256" required>
        <button>Masuk</button></form><p><a href="/password-reset">Lupa password?</a></p></div>""")

    @app.route("/password-reset", methods=["GET", "POST"])
    @limiter.limit("3 per hour", methods=["POST"])
    def request_password_reset():
        if request.method == "POST":
            email_input = request.form.get("email", "").strip().lower()
            # Always return the same response to avoid account enumeration.
            if len(email_input) <= 254:
                user = User.query.filter_by(
                    email=email_input, is_active=True, company_member_active=True
                ).with_for_update().populate_existing().first()
                if user:
                    now = utcnow()
                    PasswordResetToken.query.filter_by(
                        user_id=user.id, used_at=None
                    ).update({"used_at": now}, synchronize_session=False)
                    raw_token = secrets.token_urlsafe(32)
                    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
                    reset = PasswordResetToken(
                        user_id=user.id,
                        token_hash=token_hash,
                        expires_at=now + timedelta(minutes=30),
                    )
                    db.session.add(reset)
                    db.session.flush()
                    reset_url = url_for("reset_password", token=raw_token, _external=True)
                    if current_app.config.get("PUBLIC_BASE_URL"):
                        reset_url = current_app.config["PUBLIC_BASE_URL"].rstrip("/") + url_for(
                            "reset_password", token=raw_token
                        )
                    body = (
                        "Kami menerima permintaan untuk mengatur ulang password akun AlatHub.\n\n"
                        f"Gunakan tautan berikut dalam 30 menit: {reset_url}\n\n"
                        "Jika Anda tidak meminta perubahan password, abaikan email ini. "
                        "Tautan ini hanya dapat digunakan satu kali."
                    )
                    key = hashlib.sha256(
                        f"password-reset:{token_hash}".encode("utf-8")
                    ).hexdigest()
                    _enqueue_email_once(
                        key, user.email, "Atur ulang password AlatHub", body
                    )
                    db.session.commit()
            flash("Jika email terdaftar dan akun aktif, instruksi pemulihan akan dikirim.")
            return redirect(url_for("login"))
        return page("Pemulihan Password", """
        <section class="panel"><h1>Lupa password?</h1>
        <p>Masukkan email akun. Jika terdaftar dan aktif, kami akan mengirim tautan pemulihan.</p>
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Email akun</label><input name="email" type="email" maxlength="254" required>
        <button>Kirim tautan pemulihan</button></form></section>
        """)

    @app.route("/password-reset/<token>", methods=["GET", "POST"])
    @limiter.limit("10 per hour")
    def reset_password(token):
        if len(token) > 128:
            abort(404)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        reset_ref = PasswordResetToken.query.filter_by(token_hash=token_hash).first()
        if reset_ref is None:
            abort(404)
        # Keep the same User -> PasswordResetToken lock order as token issuance.
        user = User.query.filter_by(id=reset_ref.user_id).with_for_update().populate_existing().first()
        if user is None or not user.is_active or not user.company_member_active:
            abort(404)
        reset = PasswordResetToken.query.filter_by(
            id=reset_ref.id, token_hash=token_hash
        ).with_for_update().populate_existing().first()
        if (
            reset is None or reset.used_at is not None
            or not is_future_utc(reset.expires_at)
        ):
            abort(404)
        if request.method == "POST":
            password = request.form.get("password", "")
            if len(password) < 12:
                flash("Password minimal 12 karakter.")
            elif len(password) > MAX_PASSWORD_LENGTH:
                flash(f"Password maksimal {MAX_PASSWORD_LENGTH} karakter.")
            else:
                user.set_password(password)
                user.auth_version += 1
                reset.used_at = utcnow()
                PasswordResetToken.query.filter(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.id != reset.id,
                    PasswordResetToken.used_at.is_(None),
                ).update({"used_at": utcnow()}, synchronize_session=False)
                db.session.add(AuditLog(
                    actor_user_id=user.id,
                    event="PASSWORD_RESET_COMPLETED",
                    object_type="user",
                    object_id=user.id,
                    details="Password akun diatur ulang melalui token email sekali pakai.",
                ))
                db.session.commit()
                flash("Password berhasil diperbarui. Silakan masuk dengan password baru.")
                return redirect(url_for("login"))
        return page("Atur Ulang Password", """
        <section class="panel"><h1>Buat password baru</h1>
        <p>Tautan berlaku 30 menit dan hanya dapat digunakan satu kali.</p>
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Password baru (minimal 12 karakter)</label>
        <input type="password" name="password" minlength="12" maxlength="256" required>
        <button>Simpan password baru</button></form></section>
        """)

    @app.post("/logout")
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("home"))

    @app.get("/robots.txt")
    def robots_txt():
        base = (app.config.get("PUBLIC_BASE_URL") or request.url_root).rstrip("/")
        rules = [
            "User-agent: *",
            "Allow: /",
            "Disallow: /admin/",
            "Disallow: /dashboard",
            "Disallow: /buyer/",
            "Disallow: /orders/",
            "Disallow: /payments/",
            "Disallow: /rental-bookings",
            "Disallow: /supplier/rentals",
            "Disallow: /supplier/inventory",
            "Disallow: /supplier/service-areas",
            "Disallow: /company/team",
            "Disallow: /notifications",
            f"Sitemap: {base}/sitemap.xml",
        ]
        return Response("\n".join(rules) + "\n", mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap_xml():
        base = (app.config.get("PUBLIC_BASE_URL") or request.url_root).rstrip("/")
        locations = [
            base + url_for("home"),
            base + url_for("marketplace"),
            base + url_for("rental_availability"),
        ]
        public_listings = Listing.query.join(Company).filter(
            Listing.status == "published",
            Company.verification_status == "verified",
        ).order_by(Listing.created_at.desc()).limit(5000).all()
        locations.extend(base + url_for("marketplace_listing_detail", listing_id=item.id) for item in public_listings)
        entries = "".join(f"<url><loc>{xml_escape(location)}</loc></url>" for location in locations)
        xml = '<?xml version="1.0" encoding="UTF-8"?>' + '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + entries + "</urlset>"
        return Response(xml, mimetype="application/xml")

    @app.get("/marketplace/listing/<int:listing_id>")
    def marketplace_listing_detail(listing_id):
        listing = Listing.query.join(Company).filter(
            Listing.id == listing_id,
            Listing.status == "published",
            Company.verification_status == "verified",
        ).first_or_404()
        return page(listing.title, """
        <p><a href="{{ url_for('marketplace') }}">← Kembali ke marketplace</a></p>
        <section class="panel"><span class="pill">{{ listing.listing_type }}</span><h1>{{ listing.title }}</h1>
        {% if listing.photos %}<div class="grid">{% for photo in listing.photos %}<a href="{{ url_for('view_listing_photo', photo_id=photo.id) }}"><img src="{{ url_for('view_listing_photo', photo_id=photo.id) }}" alt="Foto {{ listing.title }} {{ loop.index }}" loading="lazy" style="width:100%;max-height:300px;object-fit:contain;border-radius:8px"></a>{% endfor %}</div>{% endif %}
        <p>{{ listing.description }}</p><p><b>Jenis unit:</b> {{ listing.category }} · <b>Jenis bisnis:</b> {{ 'Rental / sewa' if listing.business_type == 'rental' else 'Jual beli' }} · <b>Lokasi:</b> {{ listing.city }}, {{ listing.province }}</p>
        {% if listing.brand %}<p><b>Merek:</b> {{ listing.brand }}{% if listing.model %} · <b>Model:</b> {{ listing.model }}{% endif %}</p>{% endif %}
        {% if listing.unit_year %}<p><b>Tahun unit:</b> {{ listing.unit_year }}</p>{% endif %}
        {% if listing.condition %}<p><b>Kondisi:</b> {{ listing.condition }}</p>{% endif %}<p><b>Ketersediaan stok/unit:</b> {{ listing.stock_qty }}</p>
        {% if listing.price_amount is not none %}<p><b>Harga indikatif:</b> Rp {{ listing.price_amount }}{% if listing.price_unit %} / {{ listing.price_unit }}{% endif %}</p>{% else %}<p><b>Harga:</b> melalui permintaan penawaran supplier</p>{% endif %}
        <p><b>Supplier:</b> <a href="{{ url_for('supplier_company_profile', company_id=listing.company_id) }}">{{ listing.company.name }}</a></p>
        {% if current_user.is_authenticated and current_user.role == 'buyer' and current_user.company_id != listing.company_id %}
            {% if listing.business_type == 'rental' or listing.listing_type == 'rental' %}
            <form method="post" action="/marketplace/listing/{{ listing.id }}/rental-request"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><h3>Ajukan permintaan rental</h3>
            <label>Tanggal mulai</label><input type="date" name="start_date" min="{{ today }}" required><label>Tanggal akhir</label><input type="date" name="end_date" min="{{ today }}" required>
            <label>Jumlah unit</label><input type="number" name="quantity" min="1" max="{{ listing.stock_qty }}" value="1" required><label>Catatan kebutuhan proyek</label><textarea name="buyer_note" maxlength="1000"></textarea><button>Kirim permintaan rental</button></form>
            {% else %}<p><a class="btn" href="{{ url_for('new_rfq', listing_id=listing.id) }}">Minta penawaran untuk listing ini</a></p>{% endif %}
        {% elif not current_user.is_authenticated %}<p><a href="{{ url_for('login') }}">Masuk sebagai buyer</a> untuk mengajukan permintaan penawaran atau rental.</p>{% endif %}
        </section>""", listing=listing, today=date.today().isoformat())

    @app.get("/marketplace")
    def marketplace():
        query = Listing.query.join(Company).filter(Listing.status == "published", Company.verification_status == "verified")
        kind = request.args.get("type", "").strip()
        category = request.args.get("category", "").strip()[:100]
        province = request.args.get("province", "").strip()[:100]
        brand = request.args.get("brand", "").strip()[:100]
        search_text = request.args.get("q", "").strip()[:100]
        if kind in ("equipment", "rental", "truck", "part"):
            query = query.filter(Listing.listing_type == kind)
        if category:
            query = query.filter(func.lower(Listing.category) == category.lower())
        business_type = request.args.get("business_type", "").strip().lower()
        city = request.args.get("city", "").strip()[:100]
        unit_year_raw = request.args.get("unit_year", "").strip()
        unit_year = None
        if unit_year_raw:
            try:
                unit_year = int(unit_year_raw)
            except ValueError:
                abort(400, description="Tahun unit tidak valid.")
            if unit_year < 1900 or unit_year > date.today().year + 1:
                abort(400, description="Tahun unit harus antara 1900 dan tahun depan.")
        if business_type and business_type not in ("sale", "rental"):
            abort(400, description="Jenis bisnis tidak valid.")
        if business_type:
            query = query.filter(Listing.business_type == business_type)
        if province:
            query = query.filter(func.lower(Listing.province) == province.lower())
        if city:
            query = query.filter(func.lower(Listing.city) == city.lower())
        if unit_year is not None:
            query = query.filter(Listing.unit_year == unit_year)
        if brand:
            query = query.filter(func.lower(Listing.brand) == brand.lower())
        if search_text:
            pattern = "%" + search_text.replace("%", "\\%").replace("_", "\\_") + "%"
            query = query.filter(db.or_(Listing.title.ilike(pattern, escape="\\"),
                Listing.description.ilike(pattern, escape="\\"),
                Listing.brand.ilike(pattern, escape="\\"),
                Listing.model.ilike(pattern, escape="\\")))
        page_number = max(1, request.args.get("page", 1, type=int) or 1)
        page_size = 24
        total_listings = query.count()
        total_pages = max(1, (total_listings + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        listings = (query.order_by(Listing.created_at.desc(), Listing.id.desc())
            .offset((page_number - 1) * page_size).limit(page_size).all())
        category_options = [row[0] for row in db.session.query(Listing.category).join(Company).filter(
            Listing.status == "published", Company.verification_status == "verified",
            Listing.category.isnot(None), Listing.category != ""
        ).distinct().order_by(Listing.category.asc()).all()]
        province_options = [row[0] for row in db.session.query(Listing.province).join(Company).filter(
            Listing.status == "published", Company.verification_status == "verified",
            Listing.province.isnot(None), Listing.province != ""
        ).distinct().order_by(Listing.province.asc()).all()]
        brand_options = [row[0] for row in db.session.query(Listing.brand).join(Company).filter(
            Listing.status == "published", Company.verification_status == "verified",
            Listing.brand.isnot(None), Listing.brand != ""
        ).distinct().order_by(Listing.brand.asc()).all()]
        city_options = [row[0] for row in db.session.query(Listing.city).join(Company).filter(
            Listing.status == "published", Company.verification_status == "verified",
            Listing.city.isnot(None), Listing.city != ""
        ).distinct().order_by(Listing.city.asc()).all()]
        unit_year_options = [row[0] for row in db.session.query(Listing.unit_year).join(Company).filter(
            Listing.status == "published", Company.verification_status == "verified",
            Listing.unit_year.isnot(None)
        ).distinct().order_by(Listing.unit_year.desc()).all()]
        hero_listing = listings[0] if listings else None
        return page("Marketplace", """<div class="market-shell">
        <section class="market-hero">
          <div class="market-hero-copy">
            <span class="market-eyebrow">Indonesia's B2B Industrial Marketplace</span>
            <h1>Temukan peralatan proyek. Bangun kemitraan yang tepat.</h1>
            <p>Jelajahi alat berat, dump truck, rental, dan spare part dari perusahaan supplier terverifikasi. Bandingkan kebutuhan dan mulai proses pengadaan dalam satu platform.</p>
            <div class="market-hero-actions">
              <a class="btn" href="#catalog">Jelajahi katalog <span aria-hidden="true">→</span></a>
              <a class="btn secondary" href="{{ url_for('rental_availability') }}">Cari rental alat</a>
            </div>
            <div class="market-trust"><span><b>✓</b> Supplier terverifikasi</span><span><b>✓</b> Jangkauan seluruh Indonesia</span><span><b>✓</b> RFQ lebih terarah</span></div>
          </div>
          <div class="market-hero-visual">
            {% if hero_listing and hero_listing.photos %}
              <img src="{{ url_for('view_listing_photo', photo_id=hero_listing.photos[0].id) }}" alt="{{ hero_listing.title }}" loading="eager">
            {% else %}
              <div class="market-hero-empty"><strong>Alat berat · Rental · Dump truck · Spare part</strong><p>Semua kebutuhan proyek, dalam satu marketplace.</p></div>
            {% endif %}
            <span class="market-feature-label">SUPPLIER VERIFIED</span>
            {% if hero_listing %}<div class="market-feature-card"><div><strong>{{ hero_listing.title }}</strong><small>{{ hero_listing.city }}, {{ hero_listing.province }}</small></div><em>{% if hero_listing.price_amount is not none %}Rp {{ "{:,.0f}".format(hero_listing.price_amount).replace(",", ".") }}{% else %}Harga via RFQ{% endif %}</em></div>{% endif %}
          </div>
        </section>

        <div class="market-subnav">
          <nav class="market-tabs" aria-label="Kategori produk">
            <a class="{{ 'active' if not kind and business_type != 'rental' else '' }}" href="{{ url_for('marketplace') }}">Semua produk</a>
            <a class="{{ 'active' if kind == 'equipment' else '' }}" href="{{ url_for('marketplace', type='equipment') }}">Alat berat</a>
            <a class="{{ 'active' if business_type == 'rental' else '' }}" href="{{ url_for('marketplace', business_type='rental') }}">Rental</a>
            <a class="{{ 'active' if kind == 'truck' else '' }}" href="{{ url_for('marketplace', type='truck') }}">Dump truck</a>
            <a class="{{ 'active' if kind == 'part' else '' }}" href="{{ url_for('marketplace', type='part') }}">Spare part</a>
          </nav>
          <form method="get" class="market-inline-search" role="search">
            <input type="hidden" name="category" value="{{ category }}"><input type="hidden" name="brand" value="{{ brand }}">
            <input type="hidden" name="province" value="{{ province }}"><input type="hidden" name="city" value="{{ city }}">
            <input type="hidden" name="business_type" value="{{ business_type }}"><input type="hidden" name="unit_year" value="{{ unit_year if unit_year else '' }}">
            <input type="search" name="q" value="{{ search_text }}" aria-label="Cari produk atau supplier" placeholder="Cari produk, merek, atau model...">
            <select name="type" aria-label="Jenis unit"><option value="">Semua jenis unit</option><option value="equipment" {{ 'selected' if kind == 'equipment' else '' }}>Alat berat</option><option value="truck" {{ 'selected' if kind == 'truck' else '' }}>Dump truck</option><option value="part" {{ 'selected' if kind == 'part' else '' }}>Spare part</option></select>
            <button type="submit">Cari</button>
          </form>
        </div>

        <div class="market-layout" id="catalog">
          <aside class="market-filters">
            <form method="get" class="panel">
              <div class="market-filter-title"><h3>Filter produk</h3><a href="{{ url_for('marketplace') }}" class="muted" style="font-size:11px">Reset</a></div>
              <input type="hidden" name="q" value="{{ search_text }}"><input type="hidden" name="type" value="{{ kind }}">
              <div class="market-filter-group"><h4>Jenis bisnis</h4>
                <select name="business_type"><option value="">Semua jenis bisnis</option><option value="sale" {{ 'selected' if business_type == 'sale' else '' }}>Jual beli</option><option value="rental" {{ 'selected' if business_type == 'rental' else '' }}>Rental / sewa</option></select>
              </div>
              <div class="market-filter-group"><h4>Jenis unit</h4>
                <select name="category"><option value="">Semua jenis unit</option>{% for item in category_options %}<option value="{{ item }}" {{ 'selected' if category == item else '' }}>{{ item }}</option>{% endfor %}</select>
              </div>
              <div class="market-filter-group"><h4>Merek unit</h4>
                <select name="brand"><option value="">Semua merek</option>{% for item in brand_options %}<option value="{{ item }}" {{ 'selected' if brand == item else '' }}>{{ item }}</option>{% endfor %}</select>
              </div>
              <div class="market-filter-group"><h4>Tahun unit</h4>
                <select name="unit_year"><option value="">Semua tahun</option>{% for item in unit_year_options %}<option value="{{ item }}" {{ 'selected' if unit_year == item else '' }}>{{ item }}</option>{% endfor %}</select>
              </div>
              <div class="market-filter-group"><h4>Provinsi</h4>
                <select name="province"><option value="">Semua provinsi</option>{% for item in province_options %}<option value="{{ item }}" {{ 'selected' if province == item else '' }}>{{ item }}</option>{% endfor %}</select>
              </div>
              <div class="market-filter-group"><h4>Kota / Kabupaten</h4>
                <select name="city"><option value="">Semua kota</option>{% for item in city_options %}<option value="{{ item }}" {{ 'selected' if city == item else '' }}>{{ item }}</option>{% endfor %}</select>
              </div>
              <div class="market-filter-actions"><button type="submit">Terapkan filter</button><a href="{{ url_for('marketplace') }}">Hapus semua filter</a></div>
            </form>
          </aside>

          <section aria-label="Daftar produk marketplace">
            <div class="market-toolbar">
              <div><h2>Jelajahi produk &amp; layanan</h2><small>{{ total_listings }} listing dari supplier terverifikasi</small></div>
              <small>Menampilkan {{ listings|length }} dari {{ total_listings }}</small>
            </div>
            <div class="listing-grid">
              {% for x in listings %}
              <article class="listing-card">
                <a href="{{ url_for('marketplace_listing_detail', listing_id=x.id) }}" class="listing-photo" aria-label="Lihat {{ x.title }}">
                  {% if x.photos %}<img src="{{ url_for('view_listing_photo', photo_id=x.photos[0].id) }}" alt="{{ x.title }}" loading="lazy">{% else %}<span>Foto produk belum tersedia</span>{% endif %}
                </a>
                <div class="listing-content">
                  <div class="listing-kicker">{{ x.category }} · {{ 'RENTAL / SEWA' if x.business_type == 'rental' else 'JUAL BELI' }}{% if x.brand %} · {{ x.brand }}{% endif %}</div>
                  <h3><a href="{{ url_for('marketplace_listing_detail', listing_id=x.id) }}">{{ x.title }}</a></h3>
                  <p class="listing-description">{{ x.description[:92] }}{% if x.description|length > 92 %}…{% endif %}</p>
                  <div class="listing-price">{% if x.price_amount is not none %}Rp {{ "{:,.0f}".format(x.price_amount).replace(",", ".") }}{% if x.price_unit %} <small>/ {{ x.price_unit }}</small>{% endif %}{% else %}Harga melalui RFQ{% endif %}</div>
                  <div class="listing-meta"><span>{{ x.city }}, {{ x.province }}</span><span>{% if x.unit_year %}Tahun {{ x.unit_year }} · {% endif %}{{ x.stock_qty }} unit</span></div>
                  <p class="listing-supplier"><a href="{{ url_for('supplier_company_profile', company_id=x.company_id) }}">{{ x.company.name }}</a> · {% if x.condition %}{{ x.condition }}{% else %}Info supplier{% endif %}</p>
                  <div class="listing-actions">
                    <a class="btn secondary" href="{{ url_for('marketplace_listing_detail', listing_id=x.id) }}">Detail</a>
                    {% if current_user.is_authenticated and current_user.role == 'buyer' and current_user.company_id != x.company_id and x.business_type != 'rental' and x.listing_type != 'rental' %}<a class="btn" href="{{ url_for('new_rfq', listing_id=x.id) }}">Minta penawaran</a>
                    {% elif x.business_type == 'rental' or x.listing_type == 'rental' %}<a class="btn" href="{{ url_for('marketplace_listing_detail', listing_id=x.id) }}">Ajukan rental</a>
                    {% elif not current_user.is_authenticated %}<a class="btn" href="{{ url_for('login') }}">Masuk untuk RFQ</a>
                    {% else %}<a class="btn secondary" href="{{ url_for('marketplace_listing_detail', listing_id=x.id) }}">Lihat</a>{% endif %}
                  </div>
                </div>
              </article>
              {% else %}
              <div class="panel market-empty"><h3>Belum ada listing yang cocok</h3><p class="muted">Coba ubah kata kunci atau filter untuk melihat produk lainnya.</p><a class="btn" href="{{ url_for('marketplace') }}">Tampilkan semua produk</a></div>
              {% endfor %}
            </div>
            <p class="muted" style="font-size:11px;margin-top:17px">Halaman {{ page_number }} dari {{ total_pages }}.</p>
            {% if total_pages > 1 %}<nav aria-label="Navigasi halaman marketplace" style="display:flex;gap:8px">
              {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('marketplace', q=search_text, type=kind, category=category, brand=brand, province=province, city=city, business_type=business_type, unit_year=unit_year, page=page_number - 1) }}">← Sebelumnya</a>{% endif %}
              {% if page_number < total_pages %}<a class="btn" href="{{ url_for('marketplace', q=search_text, type=kind, category=category, brand=brand, province=province, city=city, business_type=business_type, unit_year=unit_year, page=page_number + 1) }}">Berikutnya →</a>{% endif %}
            </nav>{% endif %}
          </section>
        </div>
        </div>""",
        listings=listings, kind=kind, category=category, brand=brand, province=province, city=city,
        business_type=business_type, unit_year=unit_year, search_text=search_text,
        category_options=category_options, brand_options=brand_options, province_options=province_options,
        city_options=city_options, unit_year_options=unit_year_options,
        hero_listing=hero_listing, total_listings=total_listings, page_number=page_number, total_pages=total_pages)


    @app.get("/marketplace/rental-availability")
    def rental_availability():
        raw_start = request.args.get("start_date", "").strip()
        raw_end = request.args.get("end_date", "").strip()
        province = request.args.get("province", "").strip()[:100]
        search_text = request.args.get("q", "").strip()[:100]
        try:
            start_date = date.fromisoformat(raw_start) if raw_start else date.today()
            end_date = date.fromisoformat(raw_end) if raw_end else start_date + timedelta(days=6)
            quantity = int(request.args.get("quantity", "1").strip())
        except (ValueError, TypeError):
            abort(400, description="Tanggal dan jumlah unit tidak valid.")
        if start_date < date.today() or end_date < start_date or (end_date - start_date).days > 89:
            abort(400, description="Rentang pencarian harus mulai hari ini atau setelahnya dan maksimal 90 hari.")
        if quantity < 1 or quantity > 1000:
            abort(400, description="Jumlah unit harus antara 1 dan 1.000.")
        query = Listing.query.join(Company).filter(
            or_(Listing.business_type == "rental", Listing.listing_type == "rental"), Listing.status == "published",
            Company.verification_status == "verified",
        )
        if province:
            query = query.filter(func.lower(Listing.province) == province.lower())
        if search_text:
            pattern = "%" + search_text.replace("%", "\\%").replace("_", "\\_") + "%"
            query = query.filter(db.or_(
                Listing.title.ilike(pattern, escape="\\"),
                Listing.description.ilike(pattern, escape="\\"),
                Listing.brand.ilike(pattern, escape="\\"),
                Listing.model.ilike(pattern, escape="\\"),
            ))
        page_number = max(1, request.args.get("page", 1, type=int) or 1)
        page_size = 24
        total_listings = query.count()
        total_pages = max(1, (total_listings + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        listings = (query.order_by(Listing.created_at.desc(), Listing.id.desc())
            .offset((page_number - 1) * page_size).limit(page_size).all())
        listing_ids = [item.id for item in listings]
        confirmed = RentalBooking.query.filter(
            RentalBooking.listing_id.in_(listing_ids) if listing_ids else db.false(),
            RentalBooking.status == "confirmed",
            RentalBooking.start_date <= end_date,
            RentalBooking.end_date >= start_date,
        ).all()
        results = []
        for item in listings:
            max_occupied = 0
            for day_offset in range((end_date - start_date).days + 1):
                day = start_date + timedelta(days=day_offset)
                occupied = sum(row.quantity for row in confirmed
                    if row.listing_id == item.id and row.start_date <= day <= row.end_date)
                max_occupied = max(max_occupied, occupied)
            available = max(0, int(item.stock_qty or 0) - max_occupied)
            results.append({"listing": item, "available": available,
                "occupied": max_occupied, "can_request": available >= quantity})
        return page("Ketersediaan Rental", """
        <section class="panel"><h1>Cari ketersediaan rental alat berat</h1>
        <p>Kapasitas dihitung berdasarkan booking terkonfirmasi pada setiap hari dalam rentang pencarian. Permintaan yang belum dikonfirmasi tidak mengurangi unit tersedia; konfirmasi supplier tetap memeriksa ulang kapasitas.</p>
        <form method="get" class="panel">
        <label>Kata kunci alat / model</label><input name="q" value="{{ search_text }}" placeholder="Excavator 20 ton, bulldozer">
        <label>Provinsi</label><input name="province" value="{{ province }}" placeholder="Kalimantan Timur">
        <label>Tanggal mulai</label><input type="date" name="start_date" min="{{ today }}" value="{{ start_date }}" required>
        <label>Tanggal selesai</label><input type="date" name="end_date" min="{{ start_date }}" value="{{ end_date }}" required>
        <label>Jumlah unit</label><input type="number" name="quantity" min="1" max="1000" value="{{ quantity }}" required>
        <button>Cari ketersediaan</button></form>
        {% for row in results %}<article class="item">
        <b>{{ row.listing.title }}</b> · {{ row.listing.city }}, {{ row.listing.province }}
        <p>{{ row.listing.description }}</p><p>Supplier: {{ row.listing.company.name }}</p>
        <p>Kapasitas: {{ row.available }} unit tersedia sepanjang rentang · {{ row.occupied }} unit adalah puncak penggunaan · Total kapasitas {{ row.listing.stock_qty }} unit</p>
        {% if row.listing.price_amount is not none %}<p>Harga indikatif: Rp {{ row.listing.price_amount }}{% if row.listing.price_unit %} / {{ row.listing.price_unit }}{% endif %}</p>{% endif %}
        {% if row.can_request and current_user.is_authenticated and current_user.role == 'buyer' and current_user.company_id != row.listing.company_id %}
        <form method="post" action="{{ url_for('request_rental_booking', listing_id=row.listing.id) }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input type="hidden" name="start_date" value="{{ start_date }}"><input type="hidden" name="end_date" value="{{ end_date }}">
        <input type="hidden" name="quantity" value="{{ quantity }}">
        <label>Catatan kebutuhan</label><textarea name="buyer_note" maxlength="1000"></textarea>
        <button>Ajukan permintaan rental</button></form>
        {% elif not row.can_request %}<p><b>Unit tidak mencukupi untuk jumlah yang diminta pada seluruh rentang tanggal.</b></p>
        {% elif not current_user.is_authenticated or current_user.role != 'buyer' %}<p><a href="{{ url_for('login') }}">Login sebagai buyer</a> untuk mengajukan permintaan rental.</p>
        {% endif %}</article>
        {% else %}<p>Tidak ada listing rental yang cocok dengan kriteria pencarian.</p>{% endfor %}
        <p class="muted">Menampilkan {{ results|length }} dari {{ total_listings }} listing rental · Halaman {{ page_number }} dari {{ total_pages }}.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi halaman ketersediaan rental">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('rental_availability', q=search_text, province=province, start_date=start_date, end_date=end_date, quantity=quantity, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('rental_availability', q=search_text, province=province, start_date=start_date, end_date=end_date, quantity=quantity, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        </section>""", results=results, search_text=search_text, province=province,
        today=date.today().isoformat(), start_date=start_date.isoformat(),
        end_date=end_date.isoformat(), quantity=quantity, total_listings=total_listings,
        page_number=page_number, total_pages=total_pages)


    @app.post("/marketplace/listing/<int:listing_id>/rental-request")
    @role_required("buyer")
    @company_role_required("owner", "admin", "procurement")
    @limiter.limit("20 per hour")
    def request_rental_booking(listing_id):
        # Lock in the same Listing -> Company order used by supplier booking
        # decisions. Re-read listing publication/stock and both company
        # verification states only after their rows are locked.
        listing = Listing.query.filter_by(id=listing_id).with_for_update().populate_existing().first_or_404()
        if (listing.business_type != "rental" and listing.listing_type != "rental") or listing.status != "published":
            abort(404)
        buyer = Company.query.filter_by(
            id=current_user.company_id
        ).with_for_update().populate_existing().first()
        supplier = Company.query.filter_by(
            id=listing.company_id
        ).with_for_update().populate_existing().first()
        if (buyer is None or buyer.verification_status != "verified"
                or supplier is None or supplier.verification_status != "verified"
                or buyer.id == supplier.id):
            abort(403)
        try:
            start_date = date.fromisoformat(request.form.get("start_date", "").strip())
            end_date = date.fromisoformat(request.form.get("end_date", "").strip())
            quantity = int(request.form.get("quantity", "1"))
            note = bounded_platform_text(request.form.get("buyer_note"), "Catatan rental", 1000)
        except (ValueError, TypeError):
            abort(400, description="Tanggal, jumlah unit, atau catatan rental tidak valid.")
        if start_date < date.today() or end_date < start_date or (end_date - start_date).days > 365:
            abort(400, description="Tanggal mulai harus hari ini atau setelahnya; durasi maksimal 366 hari.")
        if quantity < 1 or quantity > min(listing.stock_qty, 1000):
            abort(400, description="Jumlah unit rental melebihi kapasitas listing.")
        booking = RentalBooking(listing_id=listing.id, buyer_company_id=buyer.id, requested_by_user_id=current_user.id,
            start_date=start_date, end_date=end_date, quantity=quantity, buyer_note=note, status="requested")
        db.session.add(booking)
        db.session.flush()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RENTAL_BOOKING_REQUESTED",
            object_type="rental_booking", object_id=booking.id, details=f"Permintaan rental listing #{listing.id}: {start_date} s.d. {end_date}, {quantity} unit."))
        notify_company(supplier.id, "Permintaan rental baru", f"Ada permintaan rental listing {listing.title} untuk {start_date} sampai {end_date}.", url_for("supplier_rentals"))
        db.session.commit()
        flash("Permintaan rental dikirim. Unit belum dipesan sampai supplier mengonfirmasi.")
        return redirect(url_for("rental_bookings"))

    @app.get("/rental-bookings")
    @role_required("buyer")
    def rental_bookings():
        # The rental workspace includes handover/return notes and private
        # evidence metadata. Keep it aligned with operational evidence access.
        require_company_role("owner", "admin", "procurement", "staff")
        query = RentalBooking.query.filter_by(buyer_company_id=current_user.company_id)
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        page_size = 25
        total_bookings = query.count()
        total_pages = max(1, (total_bookings + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        rows = (query.order_by(RentalBooking.created_at.desc(), RentalBooking.id.desc())
            .offset((page_number - 1) * page_size).limit(page_size).all())
        return page("Permintaan Rental", """
        <section class="panel"><h1>Permintaan rental perusahaan</h1>
        <p>Permintaan menunggu belum memblokir unit. Kapasitas baru dipesan setelah supplier mengonfirmasi.</p>
        {% for row in rows %}<article class="item"><b>{{ row.listing.title }}</b>
        <p>{{ row.start_date }} s.d. {{ row.end_date }} · {{ row.quantity }} unit · Status: <b>{{ row.status }}</b></p><p>{{ row.buyer_note }}</p>
        {% if row.daily_rate is not none %}{% set rental_days = (row.end_date - row.start_date).days + 1 %}{% set period_days = 1 if row.pricing_period == 'daily' else (7 if row.pricing_period == 'weekly' else 30) %}{% set period_count = (rental_days + period_days - 1) // period_days %}<p><b>Ringkasan kontrak</b>: Rp {{ row.daily_rate }} / {{ 'hari' if row.pricing_period == 'daily' else ('7 hari' if row.pricing_period == 'weekly' else '30 hari') }} / unit · Durasi {{ rental_days }} hari · Ditagihkan {{ period_count }} periode · Estimasi tarif dasar Rp {{ (row.daily_rate * row.quantity * period_count)|round(2) }} · Mobilisasi Rp {{ row.mobilization_fee }} · Demobilisasi Rp {{ row.demobilization_fee }}</p>
        <p>Operator: {{ 'Termasuk' if row.operator_included else 'Tidak termasuk' }} · BBM: {{ 'Termasuk' if row.fuel_included else 'Tidak termasuk' }}{% if row.overtime_hourly_rate %} · Lembur/jam Rp {{ row.overtime_hourly_rate }}{% endif %}</p><p>Ketentuan: {{ row.contract_terms }}</p>{% endif %}
        {% if row.handover_at %}<p>Serah-terima: {{ row.handover_at }} · {{ row.handover_notes }}</p>{% endif %}
        {% if row.returned_at %}<p>Pengembalian: {{ row.returned_at }} · {{ row.return_notes }}</p>{% endif %}
        {% if row.status in ['requested','confirmed'] and row.start_date > today %}
        <form method="post" action="/rental-bookings/{{ row.id }}/cancel"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Alasan pembatalan (wajib)</label><textarea name="cancellation_reason" maxlength="1000" required></textarea><button class="secondary">Batalkan permintaan / booking</button></form>{% endif %}
        <h4>Bukti serah-terima, kondisi, dan pengembalian</h4>
        {% for evidence in row.evidence %}<p><a href="{{ url_for('view_rental_evidence', evidence_id=evidence.id) }}">Unduh {{ evidence.evidence_type }} · {{ evidence.original_name }}</a> · {{ evidence.created_at }}</p>{% endfor %}
        {% if row.handover_at and not row.returned_at and row.status == 'confirmed' %}<form method="post" enctype="multipart/form-data" action="{{ url_for('upload_rental_evidence', booking_id=row.id) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input type="hidden" name="evidence_type" value="condition"><label>Unggah bukti kondisi unit selama masa sewa (JPG/PNG/PDF, maks. 10 MB)</label><input type="file" name="evidence" accept=".jpg,.jpeg,.png,.pdf" required><button>Unggah bukti kondisi</button></form>{% endif %}
        {% if row.cancellation_reason %}<p>Alasan pembatalan: {{ row.cancellation_reason }}</p>{% endif %}
        {% if row.supplier_note %}<p>Catatan supplier: {{ row.supplier_note }}</p>{% endif %}</article>
        {% else %}<p>Belum ada permintaan rental.</p>{% endfor %}
        <p>{{ total_bookings }} permintaan · Halaman {{ page_number }} dari {{ total_pages }}.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi permintaan rental">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('rental_bookings', page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('rental_bookings', page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}</section>""",
            rows=rows, today=date.today(), total_bookings=total_bookings,
            page_number=page_number, total_pages=total_pages)

    @app.post("/rental-bookings/<int:booking_id>/cancel")
    @role_required("buyer")
    @limiter.limit("20 per hour")
    @company_role_required("owner", "admin", "procurement")
    def cancel_rental_booking(booking_id):
        ref = db.session.get(RentalBooking, booking_id)
        if ref is None or ref.buyer_company_id != current_user.company_id:
            abort(404)
        listing = Listing.query.filter_by(id=ref.listing_id).with_for_update().populate_existing().first_or_404()
        booking = RentalBooking.query.filter_by(id=booking_id).with_for_update().populate_existing().first_or_404()
        if booking.buyer_company_id != current_user.company_id:
            abort(404)
        if (booking.status not in ("requested", "confirmed")
                or booking.start_date <= date.today()
                or booking.handover_at is not None
                or booking.returned_at is not None):
            abort(409, description="Booking hanya dapat dibatalkan sebelum tanggal mulai dan sebelum serah-terima unit.")
        try:
            reason = bounded_platform_text(request.form.get("cancellation_reason"), "Alasan pembatalan", 1000, required=True)
        except ValueError as exc:
            abort(400, description=str(exc))
        if not reason:
            abort(400, description="Alasan pembatalan wajib diisi.")
        booking.cancellation_reason = reason
        booking.status = "cancelled"
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RENTAL_BOOKING_CANCELLED", object_type="rental_booking", object_id=booking.id,
            details=f"Buyer membatalkan booking #{booking.id}: {reason}"))
        notify_company(listing.company_id, "Booking rental dibatalkan buyer", f"Permintaan rental listing {listing.title} dibatalkan buyer. Alasan: {reason}", url_for("supplier_rentals"))
        db.session.commit()
        flash("Permintaan / booking rental dibatalkan.")
        return redirect(url_for("rental_bookings"))

    @app.post("/rental-bookings/<int:booking_id>/evidence")
    @login_required
    def upload_rental_evidence(booking_id):
        # Authorize the tenant before taking row locks, then re-read under lock.
        booking_ref = db.session.get(RentalBooking, booking_id)
        if booking_ref is None:
            abort(404)
        listing_ref = db.session.get(Listing, booking_ref.listing_id)
        if listing_ref is None:
            abort(404)
        is_supplier = current_user.role == "supplier" and current_user.company_id == listing_ref.company_id
        is_buyer = current_user.role == "buyer" and current_user.company_id == booking_ref.buyer_company_id
        if not (is_supplier or is_buyer):
            abort(404)
        if not current_user.company_member_active:
            abort(403)
        if current_user.company_role not in ("owner", "admin", "procurement", "staff"):
            abort(403)
        listing = Listing.query.filter_by(id=listing_ref.id).with_for_update().populate_existing().first_or_404()
        booking = RentalBooking.query.filter_by(id=booking_id).with_for_update().populate_existing().first_or_404()
        # Listing ownership and booking participation are revalidated after
        # locks; do not rely on a pre-lock role/company snapshot.
        is_supplier = current_user.role == "supplier" and current_user.company_id == listing.company_id
        is_buyer = current_user.role == "buyer" and current_user.company_id == booking.buyer_company_id
        if not (is_supplier or is_buyer) or booking.listing_id != listing.id:
            abort(404)
        if is_supplier and Company.query.filter_by(
            id=listing.company_id, verification_status="verified"
        ).first() is None:
            abort(404)
        require_active_company_membership()
        require_company_role("owner", "admin", "procurement", "staff")
        evidence_type = request.form.get("evidence_type", "").strip()
        if is_supplier:
            allowed = ({"handover"} if booking.handover_at and not booking.returned_at
                       else ({"return"} if booking.returned_at else set()))
        else:
            allowed = {"condition"} if booking.handover_at and not booking.returned_at else set()
        if evidence_type not in allowed:
            abort(409, description="Bukti hanya dapat diunggah pada tahap serah-terima, masa sewa, atau pengembalian yang sesuai.")
        upload = request.files.get("evidence")
        if upload is None or not upload.filename:
            abort(400, description="Pilih file bukti terlebih dahulu.")
        try:
            filename = safe_upload_filename(upload.filename, "Nama file bukti")
        except ValueError as exc:
            abort(400, description=str(exc))
        extension = Path(filename).suffix.lower()
        raw = upload.stream.read(10 * 1024 * 1024 + 1)
        if not raw or len(raw) > 10 * 1024 * 1024:
            abort(400, description="Ukuran bukti wajib 1 byte hingga 10 MB.")
        signatures = {
            ".jpg": (raw.startswith(b"\xff\xd8\xff"), "image/jpeg"),
            ".jpeg": (raw.startswith(b"\xff\xd8\xff"), "image/jpeg"),
            ".png": (raw.startswith(b"\x89PNG\r\n\x1a\n"), "image/png"),
            ".pdf": (raw.startswith(b"%PDF-"), "application/pdf"),
        }
        valid = signatures.get(extension)
        if not valid or not valid[0]:
            abort(400, description="Format atau isi file tidak valid. Gunakan JPG, PNG, atau PDF.")
        try:
            scan_upload(raw, app.config)
        except ValueError as exc:
            abort(400, description=str(exc))
        except RuntimeError as exc:
            abort(503, description=str(exc))
        storage_name = secrets.token_hex(24) + extension
        storage_write_attempted = False
        try:
            storage_write_attempted = True
            save_private_file(storage_name, raw, app.config)
            evidence = RentalEvidence(rental_booking_id=booking.id,
                uploaded_by_user_id=current_user.id, evidence_type=evidence_type,
                storage_name=storage_name, original_name=filename[:255] or ("bukti" + extension),
                content_type=valid[1], size_bytes=len(raw))
            db.session.add(evidence)
            db.session.add(AuditLog(actor_user_id=current_user.id,
                event="RENTAL_EVIDENCE_UPLOADED", object_type="rental_booking",
                object_id=booking.id, details=f"Bukti {evidence_type} diunggah untuk booking #{booking.id}."))
            other_company = booking.buyer_company_id if is_supplier else listing.company_id
            notify_company(other_company, "Bukti rental diperbarui",
                f"Bukti {evidence_type} untuk booking rental #{booking.id} telah diunggah.",
                url_for("supplier_rentals") if is_supplier else url_for("rental_bookings"))
            db.session.commit()
        except Exception:
            db.session.rollback()
            if storage_write_attempted:
                try:
                    delete_private_file(storage_name, app.config)
                except Exception:
                    app.logger.exception("Gagal membersihkan bukti rental yang gagal disimpan.")
            raise
        flash("Bukti rental berhasil diunggah.")
        return redirect(url_for("supplier_rentals") if is_supplier else url_for("rental_bookings"))

    @app.get("/rental-evidence/<int:evidence_id>")
    @login_required
    def view_rental_evidence(evidence_id):
        evidence = db.get_or_404(RentalEvidence, evidence_id)
        booking = db.get_or_404(RentalBooking, evidence.rental_booking_id)
        listing = db.get_or_404(Listing, booking.listing_id)
        if current_user.role != "admin":
            is_buyer_member = current_user.role == "buyer" and current_user.company_id == booking.buyer_company_id
            is_supplier_member = current_user.role == "supplier" and current_user.company_id == listing.company_id
            if not (is_buyer_member or is_supplier_member) or not current_user.company_member_active:
                abort(404)
            if is_supplier_member and Company.query.filter_by(
                id=listing.company_id, verification_status="verified"
            ).first() is None:
                abort(404)
            # Rental evidence is operationally sensitive. Match the same
            # company-role allowlist used by the upload route; finance-only
            # and inactive/observer memberships must not download evidence.
            require_active_company_membership()
            require_company_role("owner", "admin", "procurement", "staff")
        try:
            raw = read_private_file(evidence.storage_name, app.config)
        except FileNotFoundError:
            abort(404)
        response = send_file(BytesIO(raw), mimetype=evidence.content_type,
            download_name=evidence.original_name, as_attachment=True, max_age=0)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response

    @app.get("/supplier/rentals")
    @role_required("supplier")
    def supplier_rentals():
        supplier_company = Company.query.filter_by(
            id=current_user.company_id, verification_status="verified"
        ).first()
        if supplier_company is None:
            abort(404)
        # Rental records expose buyer notes, contract terms, and fulfillment
        # evidence metadata; finance-only members must not see this workspace.
        require_company_role("owner", "admin", "procurement", "staff")
        query = RentalBooking.query.join(Listing).filter(Listing.company_id == current_user.company_id)
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        page_size = 25
        total_bookings = query.count()
        total_pages = max(1, (total_bookings + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        rows = (query.order_by(RentalBooking.created_at.desc(), RentalBooking.id.desc())
            .offset((page_number - 1) * page_size).limit(page_size).all())
        return page("Kelola Rental", """
        <section class="panel"><h1>Permintaan dan booking rental</h1>
        <p><a href="{{ url_for('supplier_rental_calendar') }}">Lihat kalender ketersediaan unit</a></p>
        <p>Konfirmasi memeriksa kapasitas pada rentang tanggal dan mengunci baris listing untuk mencegah konfirmasi bersamaan.</p>
        {% for row in rows %}<article class="item"><b>{{ row.listing.title }} · Booking #{{ row.id }}</b>
        <p>Buyer perusahaan #{{ row.buyer_company_id }} · {{ row.start_date }} s.d. {{ row.end_date }} · {{ row.quantity }} unit</p>
        <p>Status: <b>{{ row.status }}</b> · Catatan buyer: {{ row.buyer_note }}</p>
        {% if row.status == 'requested' %}<form method="post" action="/supplier/rentals/{{ row.id }}/decision"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <h4>Penawaran kontrak rental (IDR)</h4><label>Periode tarif</label><select name="pricing_period" required><option value="daily">Harian (1 hari)</option><option value="weekly">Mingguan (7 hari)</option><option value="monthly">Bulanan (30 hari)</option></select><label>Nominal tarif per unit per periode</label><input name="daily_rate" type="number" min="1" step="1" required><small>Periode parsial dibulatkan ke atas: mingguan 7 hari dan bulanan 30 hari.</small>
        <label>Biaya mobilisasi</label><input name="mobilization_fee" type="number" min="0" step="1" value="0">
        <label>Biaya demobilisasi</label><input name="demobilization_fee" type="number" min="0" step="1" value="0">
        <label>Tarif lembur per jam (opsional)</label><input name="overtime_hourly_rate" type="number" min="0" step="1">
        <label><input type="checkbox" name="operator_included" value="yes"> Operator termasuk</label><label><input type="checkbox" name="fuel_included" value="yes"> BBM termasuk</label>
        <label>Ketentuan kontrak, jam kerja, lokasi, deposit, dan tanggung jawab (maks. 2.000 karakter)</label><textarea name="contract_terms" maxlength="2000" required></textarea>
        <label>Catatan supplier</label><textarea name="supplier_note" maxlength="1000"></textarea>
        <button name="decision" value="confirm">Konfirmasi dan pesan unit</button><button class="secondary" name="decision" value="reject">Tolak permintaan</button></form>
        {% elif row.status == 'confirmed' %}<p>Tarif: Rp {{ row.daily_rate }} / {{ "hari" if row.pricing_period == "daily" else ("7 hari" if row.pricing_period == "weekly" else "30 hari") }} / unit · Mobilisasi: Rp {{ row.mobilization_fee }} · Demobilisasi: Rp {{ row.demobilization_fee }}</p>
        <p>Operator: {{ 'Termasuk' if row.operator_included else 'Tidak termasuk' }} · BBM: {{ 'Termasuk' if row.fuel_included else 'Tidak termasuk' }}{% if row.overtime_hourly_rate %} · Lembur/jam: Rp {{ row.overtime_hourly_rate }}{% endif %}</p><p>Ketentuan: {{ row.contract_terms }}</p>
        {% if not row.handover_at %}<form method="post" action="/supplier/rentals/{{ row.id }}/decision"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Catatan serah-terima unit</label><textarea name="handover_notes" maxlength="1500" required></textarea><button name="decision" value="handover">Catat serah-terima</button></form>
        {% else %}<p>Serah-terima: {{ row.handover_at }} · {{ row.handover_notes }}</p><form method="post" action="/supplier/rentals/{{ row.id }}/decision"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Catatan pengembalian dan kondisi unit</label><textarea name="return_notes" maxlength="1500" required></textarea><button name="decision" value="complete">Catat pengembalian & selesaikan</button></form>{% endif %}{% if row.status == 'confirmed' and row.start_date > today and not row.handover_at %}<form method="post" action="/supplier/rentals/{{ row.id }}/decision"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Alasan pembatalan oleh supplier</label><textarea name="supplier_note" maxlength="1000" required></textarea><button class="secondary" name="decision" value="cancel">Batalkan booking sebelum mulai</button></form>{% endif %}{% endif %}
        <h4>Bukti serah-terima dan pengembalian</h4>
        {% for evidence in row.evidence %}<p><a href="{{ url_for('view_rental_evidence', evidence_id=evidence.id) }}">Unduh {{ evidence.evidence_type }} · {{ evidence.original_name }}</a> · {{ evidence.created_at }}</p>{% endfor %}
        {% if row.status == 'confirmed' and row.handover_at and not row.returned_at %}<form method="post" enctype="multipart/form-data" action="{{ url_for('upload_rental_evidence', booking_id=row.id) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input type="hidden" name="evidence_type" value="handover"><label>Foto/dokumen serah-terima unit (JPG/PNG/PDF, maks. 10 MB)</label><input type="file" name="evidence" accept=".jpg,.jpeg,.png,.pdf" required><button>Unggah bukti serah-terima</button></form>{% elif row.returned_at %}<form method="post" enctype="multipart/form-data" action="{{ url_for('upload_rental_evidence', booking_id=row.id) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input type="hidden" name="evidence_type" value="return"><label>Foto/dokumen kondisi saat pengembalian (JPG/PNG/PDF, maks. 10 MB)</label><input type="file" name="evidence" accept=".jpg,.jpeg,.png,.pdf" required><button>Unggah bukti pengembalian</button></form>{% endif %}
        {% if row.cancellation_reason %}<p>Alasan pembatalan buyer: {{ row.cancellation_reason }}</p>{% endif %}{% if row.supplier_note %}<p>Catatan supplier: {{ row.supplier_note }}</p>{% endif %}{% if row.returned_at %}<p>Dikembalikan: {{ row.returned_at }} · {{ row.return_notes }}</p>{% endif %}</article>
        {% else %}<p>Belum ada permintaan rental.</p>{% endfor %}
        <p>{{ total_bookings }} booking · Halaman {{ page_number }} dari {{ total_pages }}.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi booking supplier">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('supplier_rentals', page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('supplier_rentals', page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}</section>""",
            rows=rows, total_bookings=total_bookings, page_number=page_number,
            total_pages=total_pages)


    @app.get("/supplier/rentals/calendar")
    @role_required("supplier")
    def supplier_rental_calendar():
        supplier_company = Company.query.filter_by(
            id=current_user.company_id, verification_status="verified"
        ).first()
        if supplier_company is None:
            abort(404)
        # The calendar is an operational view of committed rental capacity.
        # Keep it unavailable to finance-only and inactive company members,
        # consistent with the supplier rental workspace and evidence routes.
        require_active_company_membership()
        require_company_role("owner", "admin", "procurement", "staff")
        raw_month = request.args.get("month", "").strip()
        try:
            if raw_month:
                year, month = (int(part) for part in raw_month.split("-", 1))
                first_day = date(year, month, 1)
            else:
                today = date.today()
                first_day = date(today.year, today.month, 1)
        except (ValueError, TypeError):
            abort(400, description="Format bulan harus YYYY-MM.")
        today = date.today()
        if not (today.year - 2 <= first_day.year <= today.year + 2):
            abort(400, description="Kalender hanya dapat dibuka dalam rentang dua tahun dari saat ini.")
        last_day = date(first_day.year, first_day.month, calendar_module.monthrange(first_day.year, first_day.month)[1])
        # Keep the supplier calendar bounded: load one page of rental assets,
        # then fetch bookings only for those visible listing IDs.
        listing_query = Listing.query.filter_by(
            company_id=current_user.company_id, listing_type="rental"
        )
        page_size = 25
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        total_listings = listing_query.count()
        total_pages = max(1, (total_listings + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        listings = listing_query.order_by(
            Listing.title.asc(), Listing.id.asc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        listing_ids = [row.id for row in listings]
        # Aggregate confirmed capacity in SQL instead of materializing every
        # overlapping booking row. The result is bounded to one row per visible
        # listing even when a supplier has a long booking history.
        day_numbers = range(1, last_day.day + 1)
        occupancy_columns = [
            func.coalesce(func.sum(case((
                and_(
                    RentalBooking.start_date <= date(first_day.year, first_day.month, day_number),
                    RentalBooking.end_date >= date(first_day.year, first_day.month, day_number),
                ),
                RentalBooking.quantity,
            ), else_=0)), 0).label(f"day_{day_number}")
            for day_number in day_numbers
        ]
        occupancy_rows = db.session.query(
            RentalBooking.listing_id, *occupancy_columns
        ).filter(
            RentalBooking.listing_id.in_(listing_ids),
            RentalBooking.status == "confirmed",
            RentalBooking.start_date <= last_day,
            RentalBooking.end_date >= first_day,
        ).group_by(RentalBooking.listing_id).all() if listing_ids else []
        occupancy_by_listing = {
            row[0]: {day_number: int(row[day_number] or 0)
                for day_number in range(1, last_day.day + 1)}
            for row in occupancy_rows
        }
        days = []
        for day_number in range(1, last_day.day + 1):
            current_day = date(first_day.year, first_day.month, day_number)
            daily = []
            for listing in listings:
                occupied = occupancy_by_listing.get(listing.id, {}).get(day_number, 0)
                daily.append({"listing": listing, "occupied": occupied,
                    "available": max(0, listing.stock_qty - occupied)})
            days.append({"date": current_day, "units": daily})
        previous_month = (first_day.replace(day=1) - timedelta(days=1)).replace(day=1)
        next_month = (last_day + timedelta(days=1)).replace(day=1)
        return page("Kalender Rental", """
        <section class="panel"><h1>Kalender ketersediaan rental</h1>
        <p>{{ month_label }} · Kapasitas dihitung dari booking terkonfirmasi; permintaan menunggu belum mengurangi unit tersedia.</p>
        <p><a href="{{ url_for('supplier_rental_calendar', month=previous_month, page=page_number) }}">← Bulan sebelumnya</a> ·
        <a href="{{ url_for('supplier_rental_calendar', month=next_month, page=page_number) }}">Bulan berikutnya →</a> ·
        <a href="{{ url_for('supplier_rentals') }}">Daftar booking</a></p>
        <p>{{ total_listings }} aset rental · Halaman {{ page_number }} dari {{ total_pages }} · Maksimal {{ page_size }} aset per halaman.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi aset kalender rental">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('supplier_rental_calendar', month=month_value, page=page_number - 1) }}">Aset sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('supplier_rental_calendar', month=month_value, page=page_number + 1) }}">Aset berikutnya</a>{% endif %}
        </nav>{% endif %}
        {% for day in days %}<article class="item"><b>{{ day.date.strftime('%A, %d %B %Y') }}</b>
        {% for unit in day.units %}<p>{{ unit.listing.title }}: {{ unit.occupied }} terpesan · {{ unit.available }} tersedia dari {{ unit.listing.stock_qty }} unit</p>
        {% else %}<p>Belum ada listing rental aktif.</p>{% endfor %}</article>{% endfor %}
        </section>""", days=days, month_label=first_day.strftime("%B %Y"),
        previous_month=previous_month.strftime("%Y-%m"), next_month=next_month.strftime("%Y-%m"),
        month_value=first_day.strftime("%Y-%m"), total_listings=total_listings,
        page_number=page_number, total_pages=total_pages, page_size=page_size)

    @app.post("/supplier/rentals/<int:booking_id>/decision")
    @role_required("supplier")
    @limiter.limit("30 per hour")
    @company_role_required("owner", "admin", "procurement")
    def decide_rental_booking(booking_id):
        ref = db.session.get(RentalBooking, booking_id)
        if ref is None:
            abort(404)
        listing = Listing.query.filter_by(id=ref.listing_id, company_id=current_user.company_id).with_for_update().populate_existing().first()
        if listing is None:
            abort(404)
        # Re-read both tenant compliance records under locks before a new
        # commercial commitment. Keep the Listing -> Buyer Company -> Supplier
        # Company -> Booking lock order used by rental request creation.
        buyer_company = Company.query.filter_by(
            id=ref.buyer_company_id
        ).with_for_update().populate_existing().first()
        supplier_company = Company.query.filter_by(id=current_user.company_id).with_for_update().populate_existing().first()
        if supplier_company is None or buyer_company is None:
            abort(404)
        booking = RentalBooking.query.filter_by(id=booking_id, listing_id=listing.id).with_for_update().populate_existing().first_or_404()
        decision = request.form.get("decision", "")
        # Pending suppliers may still reject requests or cancel before handover.
        # These are risk-reducing exits, not new commercial commitments.
        if decision in ("confirm", "handover", "complete") and supplier_company.verification_status != "verified":
            abort(409, description="Perusahaan supplier harus berstatus terverifikasi untuk mengonfirmasi atau menjalankan booking.")
        try:
            note = bounded_platform_text(request.form.get("supplier_note"), "Catatan supplier", 1000)
        except ValueError as exc:
            abort(400, description=str(exc))
        if decision == "confirm":
            if buyer_company.verification_status != "verified":
                abort(409, description="Perusahaan buyer harus terverifikasi untuk mengonfirmasi booking rental.")
            if booking.status != "requested" or listing.status != "published" or booking.start_date < date.today():
                abort(409, description="Permintaan tidak lagi dapat dikonfirmasi.")
            try:
                daily_rate = Decimal(request.form.get("daily_rate", "").strip())
                pricing_period = request.form.get("pricing_period", "daily").strip().lower()
                if pricing_period not in ("daily", "weekly", "monthly"):
                    raise ValueError("Periode tarif harus harian, mingguan, atau bulanan.")
                mobilization = Decimal(request.form.get("mobilization_fee", "0").strip() or "0")
                demobilization = Decimal(request.form.get("demobilization_fee", "0").strip() or "0")
                overtime_raw = request.form.get("overtime_hourly_rate", "").strip()
                overtime = Decimal(overtime_raw) if overtime_raw else None
                if (not daily_rate.is_finite() or daily_rate <= 0 or daily_rate > Decimal("1000000000000")
                    or daily_rate != daily_rate.to_integral_value()
                    or not mobilization.is_finite() or mobilization < 0 or mobilization > Decimal("1000000000000")
                    or mobilization != mobilization.to_integral_value()
                    or not demobilization.is_finite() or demobilization < 0 or demobilization > Decimal("1000000000000")
                    or demobilization != demobilization.to_integral_value()
                    or (overtime is not None and (not overtime.is_finite() or overtime < 0
                        or overtime > Decimal("1000000000000")
                        or overtime != overtime.to_integral_value()))):
                    raise ValueError("Tarif rental dan biaya harus berupa rupiah bulat yang valid dan tidak negatif.")
                booking.contract_terms = bounded_platform_text(request.form.get("contract_terms"), "Ketentuan kontrak", 2000, required=True)
                if not booking.contract_terms:
                    raise ValueError("Ketentuan kontrak rental wajib diisi.")
            except (ValueError, TypeError, InvalidOperation) as exc:
                abort(400, description=str(exc))
            overlapping_bookings = RentalBooking.query.filter(
                RentalBooking.listing_id == listing.id,
                RentalBooking.status == "confirmed",
                RentalBooking.start_date <= booking.end_date,
                RentalBooking.end_date >= booking.start_date,
                RentalBooking.id != booking.id,
            ).with_entities(RentalBooking.start_date, RentalBooking.end_date, RentalBooking.quantity).all()
            # Rental date ranges are inclusive. Use a sweep line so bookings that
            # overlap the requested window on different days are not incorrectly
            # summed as if they occupied units simultaneously.
            occupancy_events = {}
            for existing_start, existing_end, existing_quantity in overlapping_bookings:
                clipped_start = max(existing_start, booking.start_date)
                clipped_end = min(existing_end, booking.end_date)
                occupancy_events[clipped_start] = occupancy_events.get(clipped_start, 0) + int(existing_quantity)
                release_day = clipped_end + timedelta(days=1)
                occupancy_events[release_day] = occupancy_events.get(release_day, 0) - int(existing_quantity)
            occupied = 0
            peak_occupied = 0
            for event_day in sorted(occupancy_events):
                occupied += occupancy_events[event_day]
                peak_occupied = max(peak_occupied, occupied)
            if peak_occupied + booking.quantity > int(listing.stock_qty or 0):
                abort(409, description="Kapasitas unit tidak cukup pada rentang tanggal tersebut.")
            booking.daily_rate, booking.pricing_period = daily_rate, pricing_period
            booking.mobilization_fee = mobilization
            booking.demobilization_fee, booking.overtime_hourly_rate = demobilization, overtime
            booking.operator_included = request.form.get("operator_included") == "yes"
            booking.fuel_included = request.form.get("fuel_included") == "yes"
            booking.status = "confirmed"
            event, title = "RENTAL_BOOKING_CONFIRMED", "Booking rental dikonfirmasi"
            period_label = {"daily": "hari", "weekly": "minggu (7 hari)", "monthly": "bulan (30 hari)"}[pricing_period]
            body = f"Supplier mengonfirmasi {booking.quantity} unit {listing.title}, {booking.start_date} sampai {booking.end_date}. Tarif Rp {daily_rate} per unit per {period_label}."
        elif decision == "handover":
            if booking.status != "confirmed" or booking.handover_at is not None or date.today() < booking.start_date:
                abort(409, description="Serah-terima hanya dapat dicatat pada atau setelah tanggal mulai untuk booking terkonfirmasi.")
            booking.handover_notes = bounded_platform_text(request.form.get("handover_notes"), "Catatan serah-terima", 1500, required=True)
            if not booking.handover_notes:
                abort(400, description="Catatan serah-terima wajib diisi.")
            booking.handover_at = utcnow()
            event, title = "RENTAL_UNIT_HANDED_OVER", "Serah-terima unit dicatat"
            body = f"Serah-terima unit rental {listing.title} telah dicatat supplier."
        elif decision == "reject":
            if booking.status != "requested":
                abort(409, description="Hanya permintaan menunggu yang dapat ditolak.")
            if not note:
                abort(400, description="Alasan penolakan wajib diisi.")
            booking.status = "rejected"
            event, title = "RENTAL_BOOKING_REJECTED", "Permintaan rental ditolak"
            body = f"Supplier menolak permintaan rental {listing.title}. Catatan: {note}"
        elif decision == "cancel":
            if booking.status != "confirmed" or booking.start_date <= date.today() or booking.handover_at is not None:
                abort(409, description="Supplier hanya dapat membatalkan booking terkonfirmasi sebelum tanggal mulai dan sebelum serah-terima.")
            if not note:
                abort(400, description="Alasan pembatalan wajib diisi.")
            booking.status = "cancelled"
            event, title = "RENTAL_BOOKING_CANCELLED_BY_SUPPLIER", "Booking rental dibatalkan supplier"
            body = f"Supplier membatalkan booking rental {listing.title} untuk {booking.start_date} sampai {booking.end_date}. Alasan: {note}"
        elif decision == "complete":
            if booking.status != "confirmed" or booking.handover_at is None or date.today() < booking.end_date:
                abort(409, description="Rental harus sudah diserahterimakan dan mencapai tanggal akhir sebelum diselesaikan.")
            booking.return_notes = bounded_platform_text(request.form.get("return_notes"), "Catatan pengembalian", 1500, required=True)
            if not booking.return_notes:
                abort(400, description="Catatan pengembalian wajib diisi.")
            booking.returned_at = utcnow()
            booking.status = "completed"
            event, title = "RENTAL_BOOKING_COMPLETED", "Rental selesai dan unit dikembalikan"
            body = f"Supplier mencatat pengembalian unit rental {listing.title}."
        else:
            abort(400, description="Keputusan booking tidak dikenal.")
        booking.supplier_note, booking.reviewed_by_user_id, booking.reviewed_at = note, current_user.id, utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id, event=event, object_type="rental_booking", object_id=booking.id,
            details=f"{event}: listing #{listing.id}; status {booking.status}."))
        notify_company(booking.buyer_company_id, title, body, url_for("rental_bookings"))
        db.session.commit()
        flash("Status booking rental diperbarui.")
        return redirect(url_for("supplier_rentals"))

    @app.get("/supplier/company/<int:company_id>")
    def supplier_company_profile(company_id):
        company = db.get_or_404(Company, company_id)
        if company.verification_status != "verified":
            abort(404)
        active_listings = Listing.query.filter_by(company_id=company.id, status="published").order_by(Listing.created_at.desc()).limit(60).all()
        completed_orders = Order.query.filter_by(supplier_company_id=company.id, status="completed").count()
        service_areas = [row.province for row in CompanyServiceArea.query.filter_by(company_id=company.id).order_by(CompanyServiceArea.province.asc()).all()]
        if not service_areas:
            service_areas = [company.province]
        body = """<h1>Profil Supplier</h1>
        <article class="panel"><h2>{{ company.name }}</h2>
        <p><span class="pill">Perusahaan terverifikasi</span></p>
        <p>Lokasi kantor: {{ company.city }}, {{ company.province }}</p>
        <p>Cakupan layanan: {{ service_areas|join(", ") }}</p>
        <p>Katalog aktif: <b>{{ active_listings|length }}</b> (maksimal 60 ditampilkan)</p>
        <p>Order selesai di AlatHub: <b>{{ completed_orders }}</b></p>
        <p class="muted">Angka order hanya mencakup transaksi yang tercatat dan selesai melalui platform. Bukan audit independen atau jaminan mutu.</p></article>
        <h2>Listing aktif</h2><div class="grid">
        {% for x in active_listings %}<article class="item"><h3>{{ x.title }}</h3><p>{{ x.listing_type }} · {{ x.category }}</p><p>{{ x.city }}, {{ x.province }} · {{ x.condition or "—" }}</p>
        {% if x.price_amount is not none %}<p>Harga indikatif Rp {{ x.price_amount }}{% if x.price_unit %} / {{ x.price_unit }}{% endif %}</p>{% else %}<p>Harga melalui RFQ</p>{% endif %}
        <p>{{ x.description }}</p></article>{% else %}<p>Belum ada listing aktif.</p>{% endfor %}
        </div><p><a href="/marketplace">Kembali ke marketplace</a></p>
        <p>Untuk menjaga transaksi dan perlindungan kedua pihak, permintaan penawaran serta komunikasi dilanjutkan melalui AlatHub.</p>"""
        return page("Profil Supplier", body, company=company, active_listings=active_listings,
            completed_orders=completed_orders, service_areas=service_areas)

    @app.get("/notifications")
    @login_required
    def notifications():
        require_active_company_membership()
        query = Notification.query.filter_by(recipient_user_id=current_user.id)
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        page_size = 25
        total_notifications = query.count()
        total_pages = max(1, (total_notifications + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        records = (query.order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset((page_number - 1) * page_size).limit(page_size).all())
        # Re-validate persisted rows at the display boundary as well as when
        # creating them. This protects users from legacy or manually inserted
        # unsafe target URLs that predate the current payload validator.
        items = []
        for record in records:
            safe_title, safe_body, safe_target = _safe_notification_payload(
                record.title, record.body, record.target_url
            )
            items.append({
                "id": record.id,
                "title": safe_title,
                "body": safe_body,
                "target_url": safe_target,
                "is_read": record.is_read,
                "created_at": record.created_at,
            })
        return page("Notifikasi", """
        <div class="panel"><h1>Notifikasi AlatHub</h1>
        <form method="post" action="/notifications/read-all"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Tandai semua dibaca</button></form>
        {% for n in items %}<article class="item"><b>{{ n.title }}</b>{% if not n.is_read %}<span class="pill">Baru</span>{% endif %}
        <p>{{ n.body }}</p><small>{{ n.created_at }}</small>
        <a href="{{ n.target_url }}">Buka detail</a>
        {% if not n.is_read %}<form method="post" action="/notifications/{{ n.id }}/read"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Tandai dibaca</button></form>{% endif %}
        </article>{% else %}<p>Belum ada notifikasi.</p>{% endfor %}
        <p>{{ total_notifications }} notifikasi · Halaman {{ page_number }} dari {{ total_pages }}.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi notifikasi">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('notifications', page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('notifications', page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}</div>
        """, items=items, total_notifications=total_notifications,
            page_number=page_number, total_pages=total_pages)

    @app.post("/notifications/read-all")
    @login_required
    def mark_all_notifications_read():
        require_active_company_membership()
        # Restrict the bulk update to the authenticated recipient; never trust
        # notification IDs supplied by the browser for this operation.
        Notification.query.filter_by(
            recipient_user_id=current_user.id, is_read=False
        ).update({Notification.is_read: True}, synchronize_session=False)
        db.session.commit()
        flash("Semua notifikasi Anda ditandai telah dibaca.")
        return redirect(url_for("notifications"))

    @app.post("/notifications/<int:notification_id>/read")
    @login_required
    def mark_notification_read(notification_id):
        require_active_company_membership()
        item = db.get_or_404(Notification, notification_id)
        if item.recipient_user_id != current_user.id:
            abort(404)
        item.is_read = True
        db.session.commit()
        return redirect(url_for("notifications"))

    @app.route("/supplier/service-areas", methods=["GET", "POST"])
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    def supplier_service_areas():
        company = current_user.company
        if request.method == "POST":
            # Serialize coverage changes with RFQ quote submission/award, which
            # acquire this same company row before evaluating service eligibility.
            company = Company.query.filter_by(
                id=current_user.company_id
            ).with_for_update().populate_existing().first_or_404()
            raw = request.form.get("provinces", "")
            if len(raw) > 4000:
                flash("Daftar provinsi terlalu panjang.")
                return redirect(url_for("supplier_service_areas"))
            submitted = [item.strip() for item in raw.splitlines() if item.strip()]
            if len(submitted) > 38 or any(len(item) > 100 for item in submitted):
                flash("Maksimal 38 provinsi, masing-masing maksimal 100 karakter.")
                return redirect(url_for("supplier_service_areas"))
            try:
                cleaned = []
                for item in submitted:
                    safe_item = require_platform_safe_text(item)
                    canonical = normalize_province(safe_item)
                    if not canonical:
                        raise ValueError(f"Nama provinsi tidak dikenali: {safe_item}. Gunakan nama provinsi resmi Indonesia.")
                    if canonical.casefold() not in {name.casefold() for name in cleaned}:
                        cleaned.append(canonical)
            except ValueError as exc:
                flash(str(exc))
                return redirect(url_for("supplier_service_areas"))
            CompanyServiceArea.query.filter_by(company_id=company.id).delete()
            for province in cleaned:
                if province.casefold() != company.province.casefold():
                    db.session.add(CompanyServiceArea(company_id=company.id, province=province))
            db.session.add(AuditLog(actor_user_id=current_user.id, event="SUPPLIER_SERVICE_AREAS_UPDATED",
                object_type="company", object_id=company.id))
            db.session.commit()
            flash("Cakupan layanan supplier diperbarui.")
            return redirect(url_for("supplier_service_areas"))
        areas = CompanyServiceArea.query.filter_by(company_id=company.id).order_by(
            CompanyServiceArea.province.asc()
        ).all()
        return page("Cakupan Layanan", """
        <div class="panel"><h1>Cakupan layanan nasional</h1>
        <p>Provinsi domisili perusahaan otomatis termasuk. Tambahkan provinsi lain yang benar-benar dapat dilayani, satu provinsi per baris.</p>
        <p><b>Provinsi utama:</b> {{ company.province }}</p>
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Provinsi tambahan</label><textarea name="provinces" rows="10" placeholder="DKI Jakarta&#10;Jawa Barat&#10;Kalimantan Selatan">{% for area in areas %}{{ area.province }}{% if not loop.last %}{{ '\n' }}{% endif %}{% endfor %}</textarea>
        <button>Simpan cakupan layanan</button></form></div>
        """, company=company, areas=areas)

    @app.get("/company/team")
    @login_required
    def company_team():
        # Company team data is tenant-private; platform administrators use
        # dedicated admin screens and must not inherit tenant read access.
        if current_user.role not in ("buyer", "supplier"):
            abort(403)
        require_active_company_membership()
        member_query = User.query.filter_by(company_id=current_user.company_id)
        invitation_query = CompanyInvitation.query.filter_by(
            company_id=current_user.company_id, status="pending"
        )
        page_size = 25
        member_page = max(1, request.args.get("member_page", 1, type=int) or 1)
        invitation_page = max(1, request.args.get("invitation_page", 1, type=int) or 1)
        total_members = member_query.count()
        total_invitations = invitation_query.count()
        total_member_pages = max(1, math.ceil(total_members / page_size))
        total_invitation_pages = max(1, math.ceil(total_invitations / page_size))
        member_page = min(member_page, total_member_pages)
        invitation_page = min(invitation_page, total_invitation_pages)
        members = member_query.order_by(
            User.created_at.asc(), User.id.asc()
        ).offset((member_page - 1) * page_size).limit(page_size).all()
        # Invitation history is oldest-first, matching the team-member list;
        # this keeps older pending invitations reachable on later pages.
        invitations = invitation_query.order_by(
            CompanyInvitation.created_at.asc(), CompanyInvitation.id.asc()
        ).offset((invitation_page - 1) * page_size).limit(page_size).all()
        can_manage = current_user.company_role in ("owner", "admin")
        return page("Tim Perusahaan", """
        <section class="panel"><h1>Tim perusahaan</h1>
        <p>Peran bisnis akun (buyer/supplier/admin) tetap terpisah dari jabatan internal perusahaan.</p>
        <p>Jabatan internal: <b>{{ current_user.company_role }}</b></p>
        {% if can_manage %}
        <h2>Undang anggota</h2><form method="post" action="/company/team/invite">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Email kerja anggota</label><input type="email" name="email" maxlength="254" required>
        <label>Jabatan</label><select name="company_role">
        {% if current_user.company_role == 'owner' %}<option value="admin">Admin perusahaan</option>{% endif %}<option value="procurement">Procurement</option>
        <option value="finance">Finance</option><option value="staff">Staff</option></select>
        <button>Kirim undangan</button></form>
        {% endif %}
        <h2>Anggota perusahaan</h2>
        <p class="muted">{{ total_members }} anggota · Halaman {{ member_page }} dari {{ total_member_pages }}</p>
        {% for member in members %}
        <article class="item"><b>{{ member.email }}</b> · {{ member.company_role }} ·
        {% if member.id == current_user.id %}Anda
        {% elif member.company.verification_status in ['suspended', 'rejected'] %}Perusahaan ditangguhkan/ditolak
        {% elif not member.is_active %}Ditangguhkan administrator AlatHub
        {% elif not member.company_member_active %}Dinonaktifkan oleh perusahaan
        {% else %}Aktif{% endif %}
        {% if can_manage and member.id != current_user.id and member.company_role != 'owner' and (current_user.company_role == 'owner' or member.company_role != 'admin') and member.is_active %}
        <form method="post" action="/company/team/member/{{ member.id }}/status">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        {% if member.company_member_active %}<input type="hidden" name="action" value="deactivate"><button class="secondary">Nonaktifkan akses perusahaan</button>
        {% else %}<input type="hidden" name="action" value="reactivate"><button>Aktifkan akses perusahaan</button>{% endif %}
        </form>{% endif %}
        </article>{% endfor %}
        {% if member_page > 1 %}<a class="button secondary" href="{{ url_for('company_team', member_page=member_page-1, invitation_page=invitation_page) }}">Anggota sebelumnya</a>{% endif %}
        {% if member_page < total_member_pages %}<a class="button secondary" href="{{ url_for('company_team', member_page=member_page+1, invitation_page=invitation_page) }}">Anggota berikutnya</a>{% endif %}
        <h2>Undangan menunggu</h2>
        <p class="muted">{{ total_invitations }} undangan · Halaman {{ invitation_page }} dari {{ total_invitation_pages }}</p>
        {% for invitation in invitations %}
        <article class="item">{{ invitation.email }} · {{ invitation.company_role }} · berlaku sampai {{ invitation.expires_at }}
        {% if can_manage %}<form method="post" action="/company/team/invitation/{{ invitation.id }}/revoke">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Batalkan undangan</button></form>{% endif %}
        </article>{% else %}<p class="muted">Tidak ada undangan aktif.</p>{% endfor %}
        {% if invitation_page > 1 %}<a class="button secondary" href="{{ url_for('company_team', member_page=member_page, invitation_page=invitation_page-1) }}">Undangan lebih baru</a>{% endif %}
        {% if invitation_page < total_invitation_pages %}<a class="button secondary" href="{{ url_for('company_team', member_page=member_page, invitation_page=invitation_page+1) }}">Undangan lebih lama</a>{% endif %}
        </section>
        """, members=members, invitations=invitations, can_manage=can_manage,
        member_page=member_page, invitation_page=invitation_page,
        total_members=total_members, total_invitations=total_invitations,
        total_member_pages=total_member_pages, total_invitation_pages=total_invitation_pages)

    @app.post("/company/team/invite")
    @company_role_required("owner", "admin")
    @limiter.limit("20 per hour")
    def invite_company_member():
        email_input = request.form.get("email", "").strip()
        try:
            # Serialize invitation creation against company suspension and
            # concurrent invitations for the same tenant.
            company = Company.query.filter_by(
                id=current_user.company_id
            ).with_for_update().populate_existing().first_or_404()
            if company.verification_status in ("suspended", "rejected"):
                abort(409, description="Perusahaan yang ditangguhkan/ditolak tidak dapat mengundang anggota.")
            if len(email_input) > 254:
                raise ValueError("Email maksimal 254 karakter.")
            # RFC-reserved .test addresses are accepted only by the isolated
            # workflow suite. Production invitations always use strict parsing.
            if current_app.config.get("TESTING") and email_input.lower().endswith(".test"):
                local, separator, domain = email_input.rpartition("@")
                if (
                    not separator or not local or len(local) > 64 or not domain
                    or any(char.isspace() for char in email_input)
                    or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)
                    or not re.fullmatch(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+test", domain, re.IGNORECASE)
                ):
                    raise EmailNotValidError("Invalid isolated test email")
                email = email_input.lower()
            else:
                email = validate_email(email_input, check_deliverability=False).normalized.lower()
            invited_role = request.form.get("company_role", "")
            if invited_role not in ("admin", "procurement", "finance", "staff"):
                raise ValueError("Jabatan undangan tidak valid.")
            # Company administrators can onboard operational members, but only
            # the owner may grant peer administrator privileges.
            if invited_role == "admin" and current_user.company_role != "owner":
                abort(403, description="Hanya pemilik perusahaan yang dapat mengundang Admin perusahaan.")
            if User.query.filter(func.lower(User.email) == email).first():
                raise ValueError("Email sudah terdaftar sebagai pengguna AlatHub.")
            pending = CompanyInvitation.query.filter_by(
                company_id=current_user.company_id, email=email, status="pending"
            ).first()
            if pending and is_future_utc(pending.expires_at):
                raise ValueError("Undangan untuk email tersebut masih aktif.")
            if pending:
                pending.status = "expired"
            token = secrets.token_urlsafe(32)
            invitation = CompanyInvitation(
                company_id=current_user.company_id,
                invited_by_user_id=current_user.id,
                email=email,
                company_role=invited_role,
                token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                expires_at=utcnow() + timedelta(days=3),
            )
            db.session.add(invitation)
            db.session.flush()
            db.session.add(AuditLog(actor_user_id=current_user.id, event="COMPANY_MEMBER_INVITED",
                object_type="company_invitation", object_id=invitation.id,
                details=f"Undangan {invited_role} dikirim untuk {email}."))
            db.session.commit()
            invitation_path = url_for("accept_company_invitation", token=token)
            public_base_url = (current_app.config.get("PUBLIC_BASE_URL") or "").rstrip("/")
            # Never build a credential-bearing invitation URL from the inbound
            # Host header when the canonical public origin is configured.
            invite_url = (
                public_base_url + invitation_path
                if public_base_url
                else url_for("accept_company_invitation", token=token, _external=True)
            )
            try:
                email_sent = send_company_invitation_email(
                    email, invite_url, company.name, invited_role
                )
            except (MailDeliveryError, ValueError):
                # Invitation is committed; retain a usable fallback without
                # exposing SMTP credentials or provider error details.
                email_sent = False
            if email_sent:
                flash("Undangan berhasil dikirim ke email anggota yang dituju.")
            else:
                flash(
                    "Undangan dibuat. Pengiriman email belum tersedia; bagikan tautan privat ini "
                    "kepada anggota yang dituju: " + invite_url
                )
        except (ValueError, EmailNotValidError) as exc:
            db.session.rollback()
            flash(str(exc))
        except IntegrityError:
            db.session.rollback()
            flash("Undangan aktif untuk email tersebut sudah dibuat. Muat ulang daftar anggota.")
        return redirect(url_for("company_team"))

    @app.post("/company/team/invitation/<int:invitation_id>/revoke")
    @company_role_required("owner", "admin")
    def revoke_company_invitation(invitation_id):
        invitation = CompanyInvitation.query.filter_by(id=invitation_id).with_for_update().first_or_404()
        if invitation.company_id != current_user.company_id or invitation.status != "pending":
            abort(404)
        invitation.status = "revoked"
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMPANY_INVITATION_REVOKED",
            object_type="company_invitation", object_id=invitation.id,
            details=f"Undangan untuk {invitation.email} dibatalkan."))
        db.session.commit()
        flash("Undangan dibatalkan.")
        return redirect(url_for("company_team"))

    @app.post("/company/team/member/<int:user_id>/status")
    @company_role_required("owner", "admin")
    def update_company_member_status(user_id):
        member = User.query.filter_by(id=user_id).with_for_update().populate_existing().first_or_404()
        if member.company_id != current_user.company_id:
            abort(404)
        if member.id == current_user.id or member.company_role == "owner":
            abort(409, description="Pemilik perusahaan dan akun yang sedang digunakan tidak dapat dinonaktifkan dari menu ini.")
        if current_user.company_role == "admin" and member.company_role == "admin":
            abort(403, description="Admin perusahaan tidak dapat menonaktifkan akun Admin lain.")
        if not member.is_active:
            abort(409, description="Akun sedang ditangguhkan administrator AlatHub; hubungi administrator.")
        action = request.form.get("action", "")
        if action == "deactivate":
            if not member.company_member_active:
                abort(409, description="Akses perusahaan anggota sudah nonaktif.")
            member.company_member_active = False
            # Revoke every existing browser session, including sessions that
            # remain idle until after a later reactivation.
            member.auth_version += 1
            event = "COMPANY_MEMBER_ACCESS_DISABLED"
            details = f"Akses perusahaan untuk {member.email} dinonaktifkan."
        elif action == "reactivate":
            if member.company_member_active:
                abort(409, description="Akses perusahaan anggota sudah aktif.")
            member.company_member_active = True
            member.auth_version += 1
            event = "COMPANY_MEMBER_ACCESS_RESTORED"
            details = f"Akses perusahaan untuk {member.email} diaktifkan kembali."
        else:
            abort(400, description="Aksi status anggota tidak valid.")
        db.session.add(AuditLog(actor_user_id=current_user.id, event=event,
            object_type="user", object_id=member.id, details=details))
        db.session.commit()
        flash("Akses anggota perusahaan diperbarui.")
        return redirect(url_for("company_team"))

    @app.route("/company/invitation/<token>", methods=["GET", "POST"])
    @limiter.limit("10 per hour")
    def accept_company_invitation(token):
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        # Read the immutable tenant key first, then lock Company before the
        # invitation row. Invitation creation uses the same Company -> Invitation
        # order, avoiding a deadlock when an expired invitation is replaced.
        invitation_ref = CompanyInvitation.query.filter_by(token_hash=token_hash).first()
        if invitation_ref is None:
            abort(404)
        company = Company.query.filter_by(
            id=invitation_ref.company_id
        ).with_for_update().populate_existing().first()
        invitation = CompanyInvitation.query.filter_by(
            id=invitation_ref.id, token_hash=token_hash
        ).with_for_update().populate_existing().first()
        if not invitation or invitation.status != "pending" or not is_future_utc(invitation.expires_at):
            if invitation and invitation.status == "pending":
                invitation.status = "expired"
                db.session.commit()
            abort(404)
        # Lock the inviter after Company -> Invitation. Member-access changes
        # must serialize with invitation redemption so a concurrently revoked
        # inviter cannot authorize a new account from a stale eligibility read.
        inviter = User.query.filter_by(
            id=invitation.invited_by_user_id
        ).with_for_update().populate_existing().first()
        if (
            company is None
            or company.verification_status in ("suspended", "rejected")
            or inviter is None
            or not inviter.is_active
            or not inviter.company_member_active
            or inviter.company_id != company.id
            or inviter.role not in ("buyer", "supplier")
        ):
            abort(404)
        # Pending invitations created under older authorization rules must
        # not preserve a privilege grant that the current rules prohibit.
        if invitation.company_role == "admin" and inviter.company_role != "owner":
            invitation.status = "revoked"
            db.session.add(AuditLog(
                actor_user_id=inviter.id,
                event="COMPANY_INVITATION_REVOKED",
                object_type="company_invitation",
                object_id=invitation.id,
                details="Undangan Admin lama dicabut karena pembuat bukan Owner.",
            ))
            db.session.commit()
            abort(404)
        if request.method == "POST":
            password = request.form.get("password", "")
            if len(password) < 12:
                flash("Password minimal 12 karakter.")
            elif len(password) > MAX_PASSWORD_LENGTH:
                flash(f"Password maksimal {MAX_PASSWORD_LENGTH} karakter.")
            elif User.query.filter(func.lower(User.email) == invitation.email.lower()).first():
                flash("Email sudah memiliki akun. Hubungi pemilik perusahaan untuk proses penggabungan akun.")
            else:
                user = User(email=invitation.email, role=inviter.role,
                    company_id=invitation.company_id, company_role=invitation.company_role)
                user.set_password(password)
                try:
                    db.session.add(user)
                    db.session.flush()
                    invitation.status = "accepted"
                    invitation.accepted_by_user_id = user.id
                    db.session.add(AuditLog(actor_user_id=user.id, event="COMPANY_INVITATION_ACCEPTED",
                        object_type="company_invitation", object_id=invitation.id,
                        details=f"Anggota bergabung dengan jabatan {invitation.company_role}."))
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    abort(409, description="Undangan telah digunakan atau email sudah terdaftar. Minta undangan baru jika diperlukan.")
                login_user(user)
                session["auth_version"] = user.auth_version
                flash("Undangan diterima. Selamat bergabung dengan tim perusahaan.")
                return redirect(url_for("company_team"))
        return page("Terima Undangan", """
        <section class="panel"><h1>Gabung ke {{ company.name }}</h1>
        <p>Undangan untuk {{ invitation.email }} · Jabatan {{ invitation.company_role }}</p>
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Buat password (minimal 12 karakter)</label><input type="password" name="password" minlength="12" maxlength="256" required>
        <button>Terima undangan</button></form></section>
        """, company=company, invitation=invitation)

    @app.get("/dashboard")
    @login_required
    def dashboard():
        require_active_company_membership()
        if current_user.role == "buyer":
            company = current_user.company
            rejection = AuditLog.query.filter_by(
                object_type="company", object_id=company.id, event="COMPANY_REJECTED"
            ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).first()
            buyer_rfq_query = RFQ.query.filter_by(buyer_company_id=current_user.company_id)
            # Keep 26 recent RFQs on page one so the oldest record is isolated
            # on page two when a tenant has 27 records.
            page_size = 26
            rfq_page = max(1, request.args.get("rfq_page", 1, type=int) or 1)
            total_rfqs = buyer_rfq_query.count()
            total_rfq_pages = max(1, math.ceil(total_rfqs / page_size))
            rfq_page = min(rfq_page, total_rfq_pages)
            rfqs = buyer_rfq_query.order_by(RFQ.created_at.desc(), RFQ.id.desc()).offset(
                (rfq_page - 1) * page_size
            ).limit(page_size).all()
            return page("Dashboard Buyer", """<h1>Dashboard Buyer</h1>
            {% if company.verification_status == 'verified' %}<a class="btn" href="/buyer/rfq/new">Buat RFQ</a>
            {% elif company.verification_status == 'rejected' %}<section class="panel"><h2>Verifikasi perusahaan ditolak</h2>
            <p>Akses akun tetap tersedia agar perusahaan dapat membaca alasan penolakan dan menindaklanjuti proses verifikasi dengan AlatHub. Aktivitas komersial baru tetap dibatasi.</p>
            {% if rejection %}<p><b>Alasan:</b> {{ rejection.details }}</p>{% endif %}</section>
            {% else %}<section class="panel"><h2>Verifikasi perusahaan sedang diproses</h2>
            <p>Status perusahaan: <b>{{ company.verification_status }}</b>. Anda dapat meninjau dashboard, tetapi RFQ baru baru dapat dipublikasikan setelah administrator AlatHub menyelesaikan verifikasi perusahaan.</p>
            </section>{% endif %}
            <p class="muted">{{ total_rfqs }} RFQ · Halaman {{ rfq_page }} dari {{ total_rfq_pages }}</p>
            {% for r in rfqs %}<article class="item"><h3>{{ r.title }}</h3><p>{{ r.category }} · {{ r.quantity }} {{ r.unit }} · {{ r.city }}</p>
            <p>Status: {{ r.status }} · {{ r.quotes|length }} penawaran</p><a href="/buyer/rfq/{{ r.id }}">Lihat penawaran</a> · <a href="/rfq/{{ r.id }}/messages">Pesan di AlatHub</a>
            {% if r.status == 'open' %}<form method="post" action="/buyer/rfq/{{ r.id }}/close"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button name="confirm" value="yes">Tutup RFQ</button></form>{% endif %}</article>{% else %}<p>Belum ada RFQ.</p>{% endfor %}
            {% if rfq_page > 1 %}<a class="button secondary" href="{{ url_for('dashboard', rfq_page=rfq_page-1) }}">RFQ lebih baru</a>{% endif %}
            {% if rfq_page < total_rfq_pages %}<a class="button secondary" href="{{ url_for('dashboard', rfq_page=rfq_page+1) }}">RFQ lebih lama</a>{% endif %}""",
            rfqs=rfqs, company=company, rejection=rejection, rfq_page=rfq_page,
            total_rfqs=total_rfqs, total_rfq_pages=total_rfq_pages)
        if current_user.role == "supplier":
            company = current_user.company
            rejection = AuditLog.query.filter_by(
                object_type="company", object_id=company.id, event="COMPANY_REJECTED"
            ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).first()
            matching_rfq_query = RFQ.query.join(Company, RFQ.buyer_company_id == Company.id).filter(
                Company.verification_status == "verified", RFQ.status == "open", RFQ.category.in_(
                db.session.query(Listing.category).filter_by(company_id=company.id, status="published")
            ), db.or_(func.lower(RFQ.province) == company.province.strip().lower(), func.lower(RFQ.province).in_(
                db.session.query(func.lower(CompanyServiceArea.province)).filter_by(company_id=company.id)
            )), company.verification_status == "verified")
            # Keep 26 recent RFQs on page one so the oldest record is isolated
            # on page two when a tenant has 27 records.
            page_size = 26
            rfq_page = max(1, request.args.get("rfq_page", 1, type=int) or 1)
            listing_page = max(1, request.args.get("listing_page", 1, type=int) or 1)
            total_rfqs = matching_rfq_query.count()
            listing_query = Listing.query.filter_by(company_id=company.id)
            total_listings = listing_query.count()
            total_rfq_pages = max(1, math.ceil(total_rfqs / page_size))
            total_listing_pages = max(1, math.ceil(total_listings / page_size))
            rfq_page = min(rfq_page, total_rfq_pages)
            listing_page = min(listing_page, total_listing_pages)
            rfqs = matching_rfq_query.order_by(RFQ.created_at.desc(), RFQ.id.desc()).offset(
                (rfq_page - 1) * page_size
            ).limit(page_size).all()
            listings = listing_query.order_by(Listing.created_at.desc(), Listing.id.desc()).offset(
                (listing_page - 1) * page_size
            ).limit(page_size).all()
            return page("Dashboard Supplier", """<h1>Dashboard Supplier</h1><p>Status perusahaan: {{ company.verification_status }}</p>
            {% if company.verification_status == 'verified' %}<a class="btn" href="/supplier/listing/new">Tambah listing</a>
            {% elif company.verification_status == 'rejected' %}<section class="panel"><h2>Verifikasi perusahaan ditolak</h2>
            <p>Akses akun tetap tersedia agar perusahaan dapat membaca alasan penolakan dan menindaklanjuti proses verifikasi dengan AlatHub. Listing publik dan aktivitas komersial baru tetap dibatasi.</p>
            {% if rejection %}<p><b>Alasan:</b> {{ rejection.details }}</p>{% endif %}</section>
            {% else %}<section class="panel"><h2>Verifikasi perusahaan sedang diproses</h2>
            <p>Listing publik dan aktivitas penawaran baru akan tersedia setelah administrator AlatHub menyelesaikan verifikasi perusahaan.</p>
            </section>{% endif %}
            <p><a class="btn" href="/supplier/performance">Kinerja &amp; rekam jejak supplier</a></p><p><a class="btn" href="/supplier/inventory">Kelola stok spare part</a></p><h2>RFQ yang cocok</h2>
            <p class="muted">{{ total_rfqs }} RFQ cocok · Halaman {{ rfq_page }} dari {{ total_rfq_pages }}</p>
            {% for r in rfqs %}<article class="item"><h3>{{ r.title }}</h3><p>{{ r.category }} · {{ r.quantity }} {{ r.unit }} · {{ r.city }}</p><a href="/supplier/rfq/{{ r.id }}">Buat penawaran</a> · <a href="/rfq/{{ r.id }}/messages">Kanal komunikasi</a></article>{% else %}<p>Belum ada RFQ yang cocok dengan kategori dan provinsi perusahaan.</p>{% endfor %}
            {% if rfq_page > 1 %}<a class="button secondary" href="{{ url_for('dashboard', rfq_page=rfq_page-1, listing_page=listing_page) }}">RFQ sebelumnya</a>{% endif %}
            {% if rfq_page < total_rfq_pages %}<a class="button secondary" href="{{ url_for('dashboard', rfq_page=rfq_page+1, listing_page=listing_page) }}">RFQ berikutnya</a>{% endif %}
            <h2>Listing saya</h2><p class="muted">{{ total_listings }} listing · Halaman {{ listing_page }} dari {{ total_listing_pages }}</p>
            {% for x in listings %}<article class="item"><b>{{ x.title }}</b> — {{ x.status }}
            <p>Foto: {{ x.photos|length }}/5</p><a href="/supplier/listing/{{ x.id }}/photos">Kelola foto listing</a>
            {% if x.status == 'published' %}<form method="post" action="/supplier/listing/{{ x.id }}/status"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button name="action" value="pause">Jeda listing</button></form>{% elif x.status == 'paused' %}<form method="post" action="/supplier/listing/{{ x.id }}/status"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button name="action" value="resubmit">Ajukan publikasi ulang</button></form>{% endif %}</article>{% endfor %}
            {% if listing_page > 1 %}<a class="button secondary" href="{{ url_for('dashboard', rfq_page=rfq_page, listing_page=listing_page-1) }}">Listing lebih baru</a>{% endif %}
            {% if listing_page < total_listing_pages %}<a class="button secondary" href="{{ url_for('dashboard', rfq_page=rfq_page, listing_page=listing_page+1) }}">Listing lebih lama</a>{% endif %}""",
            rfqs=rfqs, listings=listings, company=company, rejection=rejection,
            rfq_page=rfq_page, listing_page=listing_page, total_rfqs=total_rfqs,
            total_listings=total_listings, total_rfq_pages=total_rfq_pages,
            total_listing_pages=total_listing_pages)
        return page("Dashboard", "<h1>Dashboard</h1><p>Peran tidak dikenal.</p>")

    @app.get("/supplier/performance")
    @role_required("supplier")
    def supplier_performance():
        company_id = current_user.company_id
        company = current_user.company
        quote_total = Quote.query.filter_by(supplier_company_id=company_id).count()
        quote_accepted = Quote.query.filter_by(supplier_company_id=company_id, status="accepted").count()
        quote_declined = Quote.query.filter(Quote.supplier_company_id == company_id, Quote.status.in_(("declined", "rejected"))).count()
        order_total = Order.query.filter_by(supplier_company_id=company_id).count()
        completed_orders = Order.query.filter_by(supplier_company_id=company_id, status="completed").count()
        active_orders = Order.query.filter(Order.supplier_company_id == company_id, Order.status.in_(("created", "supplier_confirmed", "in_progress"))).count()
        dispute_total = Dispute.query.join(Order, Dispute.order_id == Order.id).filter(Order.supplier_company_id == company_id).count()
        dispute_open = Dispute.query.join(Order, Dispute.order_id == Order.id).filter(
            Order.supplier_company_id == company_id, Dispute.status.in_(("open", "under_review"))
        ).count()
        acceptance_pct = quote_accepted / quote_total * 100 if quote_total else None
        completion_pct = completed_orders / order_total * 100 if order_total else None
        body = """<h1>Kinerja &amp; Rekam Jejak Supplier</h1>
        <p>Perusahaan: <b>{{ company.name }}</b> · status verifikasi: {{ company.verification_status }}</p>
        <p class="muted">Angka berasal dari aktivitas yang tercatat di AlatHub. Ini bukan rating pihak ketiga atau jaminan kualitas; jumlah transaksi kecil belum cukup untuk menyimpulkan performa.</p>
        <div class="grid">
        <article class="panel"><h2>Penawaran</h2><p>Total penawaran: <b>{{ quote_total }}</b></p><p>Diterima buyer: <b>{{ quote_accepted }}</b></p><p>Ditolak buyer: <b>{{ quote_declined }}</b></p><p>Rasio penerimaan: <b>{% if acceptance_pct is not none %}{{ "%.1f"|format(acceptance_pct) }}%{% else %}Belum ada data{% endif %}</b></p></article>
        <article class="panel"><h2>Order</h2><p>Total order: <b>{{ order_total }}</b></p><p>Order selesai: <b>{{ completed_orders }}</b></p><p>Order aktif: <b>{{ active_orders }}</b></p><p>Rasio selesai: <b>{% if completion_pct is not none %}{{ "%.1f"|format(completion_pct) }}%{% else %}Belum ada data{% endif %}</b></p></article>
        <article class="panel"><h2>Sengketa</h2><p>Total sengketa order: <b>{{ dispute_total }}</b></p><p>Sengketa terbuka: <b>{{ dispute_open }}</b></p><p class="muted">Sengketa bukan penilaian otomatis bahwa supplier bersalah.</p></article>
        </div><p><a href="/dashboard">Kembali ke dashboard supplier</a></p>"""
        return page("Kinerja Supplier", body, company=company, quote_total=quote_total,
            quote_accepted=quote_accepted, quote_declined=quote_declined,
            acceptance_pct=acceptance_pct, order_total=order_total,
            completed_orders=completed_orders, active_orders=active_orders,
            completion_pct=completion_pct, dispute_total=dispute_total, dispute_open=dispute_open)

    @app.get("/supplier/inventory")
    @role_required("supplier")
    def supplier_inventory():
        # Inventory quantities and stock-adjustment history are operational
        # records. Keep this workspace limited to roles that manage procurement
        # and stock; finance-only members use the payment and invoice surfaces.
        require_company_role("owner", "admin", "procurement")
        listing_query = Listing.query.filter_by(
            company_id=current_user.company_id, listing_type="part"
        )
        listing_page_size = 25
        try:
            listing_page = max(1, int(request.args.get("listing_page", "1")))
        except (TypeError, ValueError):
            listing_page = 1
        total_listings = listing_query.count()
        listing_total_pages = max(1, (total_listings + listing_page_size - 1) // listing_page_size)
        listing_page = min(listing_page, listing_total_pages)
        listings = listing_query.order_by(
            Listing.stock_qty.asc(), Listing.title.asc(), Listing.id.asc()
        ).offset((listing_page - 1) * listing_page_size).limit(listing_page_size).all()
        adjustment_query = InventoryAdjustment.query.filter(
            InventoryAdjustment.company_id == current_user.company_id,
            # Legacy or malformed rows must not expose another tenant's listing
            # through the InventoryAdjustment.listing relationship.
            InventoryAdjustment.listing.has(and_(
                Listing.company_id == current_user.company_id,
                Listing.listing_type == "part",
            )),
        )
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        page_size = 25
        total_adjustments = adjustment_query.count()
        total_pages = max(1, (total_adjustments + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        adjustments = adjustment_query.order_by(
            InventoryAdjustment.created_at.desc(), InventoryAdjustment.id.desc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        return page("Persediaan Spare Part", """
        <h1>Persediaan Spare Part</h1>
        <p>Stok yang tampil adalah stok tersedia setelah dikurangi reservasi order aktif. Setiap koreksi dicatat dan tidak dapat mengubah stok menjadi negatif.</p>
        <p>{{ total_listings }} listing spare part · Halaman {{ listing_page }} dari {{ listing_total_pages }} · Maksimal {{ listing_page_size }} per halaman.</p>
        {% if listing_total_pages > 1 %}<nav aria-label="Navigasi listing persediaan">
        {% if listing_page > 1 %}<a class="btn secondary" href="{{ url_for('supplier_inventory', listing_page=listing_page - 1, page=page_number) }}">Listing sebelumnya</a>{% endif %}
        {% if listing_page < listing_total_pages %}<a class="btn" href="{{ url_for('supplier_inventory', listing_page=listing_page + 1, page=page_number) }}">Listing berikutnya</a>{% endif %}
        </nav>{% endif %}
        {% for item in listings %}<article class="item">
        <b>{{ item.title }}</b> · {{ item.status }} · <b>{{ item.stock_qty }} unit tersedia</b>
        {% if item.stock_qty <= 5 %}<span class="pill">Stok rendah</span>{% endif %}
        <form method="post" action="{{ url_for('adjust_part_stock', listing_id=item.id) }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Perubahan stok (+ masuk / - koreksi keluar)</label>
        <input name="quantity_delta" type="number" min="-1000000" max="1000000" step="1" required>
        <label>Alasan / referensi dokumen</label><input name="reason" maxlength="300" required>
        <button>Simpan perubahan stok</button></form></article>
        {% else %}<p>Belum ada listing spare part.</p>{% endfor %}
        <h2>Riwayat perubahan stok</h2>
        <p>{{ total_adjustments }} perubahan stok · Halaman {{ page_number }} dari {{ total_pages }} · Maksimal {{ page_size }} per halaman.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi riwayat perubahan stok">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('supplier_inventory', listing_page=listing_page, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('supplier_inventory', listing_page=listing_page, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        {% for row in adjustments %}<article class="item">
        {{ row.created_at.strftime('%d-%m-%Y %H:%M UTC') }} · {{ row.listing.title }} ·
        {{ '%+d'|format(row.quantity_delta) }} unit · {{ row.quantity_before }} → {{ row.quantity_after }}
        <p>{{ row.reason }}</p></article>{% else %}<p>Belum ada penyesuaian stok.</p>{% endfor %}
        """, listings=listings, adjustments=adjustments,
            total_listings=total_listings, listing_page=listing_page,
            listing_total_pages=listing_total_pages, listing_page_size=listing_page_size,
            total_adjustments=total_adjustments, page_number=page_number,
            total_pages=total_pages, page_size=page_size)

    @app.post("/supplier/listing/<int:listing_id>/stock-adjustment")
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    @limiter.limit("30 per hour")
    def adjust_part_stock(listing_id):
        # Keep the company -> listing lock order consistent with quote
        # acceptance, which locks supplier compliance before stock rows.
        # Reversing this order can deadlock an acceptance against a stock edit.
        company = Company.query.filter_by(
            id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        listing = Listing.query.filter_by(
            id=listing_id, company_id=company.id, listing_type="part"
        ).with_for_update().populate_existing().first_or_404()
        if company.verification_status != "verified" or listing.status not in ("published", "paused"):
            abort(409, description="Hanya supplier terverifikasi yang dapat mengubah stok listing spare part aktif atau jeda.")
        try:
            raw_delta = request.form.get("quantity_delta", "").strip()
            if not re.fullmatch(r"[+-]?\d{1,7}", raw_delta):
                raise ValueError("Perubahan stok harus bilangan bulat.")
            delta = int(raw_delta)
            reason = bounded_platform_text(request.form.get("reason"), "Alasan penyesuaian stok", 300, required=True)
            if delta == 0 or abs(delta) > 1_000_000:
                raise ValueError("Perubahan stok harus antara -1.000.000 dan 1.000.000, tidak boleh nol.")
            before = int(listing.stock_qty or 0)
            after = before + delta
            if after < 0 or after > 10_000_000:
                raise ValueError("Stok akhir tidak boleh negatif dan maksimal 10.000.000 unit.")
        except ValueError as exc:
            abort(400, description=str(exc))
        listing.stock_qty = after
        db.session.add(InventoryAdjustment(
            listing_id=listing.id, company_id=company.id, actor_user_id=current_user.id,
            quantity_before=before, quantity_delta=delta, quantity_after=after, reason=reason,
        ))
        db.session.add(AuditLog(actor_user_id=current_user.id, event="SPARE_PART_STOCK_ADJUSTED",
            object_type="listing", object_id=listing.id,
            details=f"Stok {before} -> {after}; delta {delta}; alasan: {reason}"[:500]))
        db.session.commit()
        flash(f"Stok {listing.title} diperbarui: {before} menjadi {after} unit.")
        return redirect(url_for("supplier_inventory"))


    @app.route("/supplier/listing/new", methods=["GET", "POST"])
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    def new_listing():
        if current_user.company.verification_status != "verified":
            abort(403, description="Perusahaan harus diverifikasi sebelum membuat listing publik.")
        if request.method == "POST":
            # Lock and refresh compliance inside the write transaction. The
            # page-level check above is only a UX guard and may be stale.
            supplier_company = Company.query.filter_by(
                id=current_user.company_id
            ).with_for_update().populate_existing().first_or_404()
            if supplier_company.verification_status != "verified":
                abort(409, description="Status verifikasi perusahaan berubah; listing tidak dapat diajukan.")
            try:
                title = bounded_platform_text(request.form.get("title"), "Nama listing", 180, required=True)
                description = bounded_platform_text(request.form.get("description"), "Deskripsi", 5000)
                category = bounded_platform_text(request.form.get("category"), "Kategori listing", 100, required=True)
                brand = bounded_platform_text(request.form.get("brand"), "Brand", 100)
                model = bounded_platform_text(request.form.get("model"), "Model", 100)
                capacity = bounded_platform_text(request.form.get("capacity"), "Kapasitas", 100)
                condition = bounded_platform_text(request.form.get("condition"), "Kondisi", 40)
                submitted_listing_kind = request.form.get("listing_type")
                business_type_raw = request.form.get("business_type", "").strip().lower()
                # Accept the pre-upgrade form payload during rollout: older
                # clients posted listing_type="rental" without business_type.
                if submitted_listing_kind == "rental" and not business_type_raw:
                    unit_listing_kind = "equipment"
                    business_type = "rental"
                else:
                    unit_listing_kind = submitted_listing_kind
                    business_type = business_type_raw or "sale"
                if unit_listing_kind not in ("equipment", "truck", "part"):
                    raise ValueError("Jenis unit listing tidak valid.")
                if business_type not in ("sale", "rental"):
                    raise ValueError("Jenis bisnis harus jual beli atau rental.")
                kind = "rental" if business_type == "rental" else unit_listing_kind
                year_raw = request.form.get("unit_year", "").strip()
                try:
                    unit_year = int(year_raw) if year_raw else None
                except ValueError as exc:
                    raise ValueError("Tahun unit harus berupa angka.") from exc
                if unit_year is not None and (unit_year < 1900 or unit_year > date.today().year + 1):
                    raise ValueError("Tahun unit harus antara 1900 dan tahun depan.")
                price_raw = request.form.get("price_amount", "").strip()
                try:
                    price_amount = None if not price_raw else Decimal(price_raw)
                except InvalidOperation as exc:
                    raise ValueError("Harga indikatif harus berupa nominal rupiah bulat.") from exc
                stock_qty = int(request.form.get("stock_qty", "1"))
                price_unit = bounded_platform_text(request.form.get("price_unit"), "Satuan harga", 40)
                if price_amount is not None and (
                    not price_amount.is_finite() or price_amount < 0
                    or price_amount > Decimal("1000000000000")
                    or price_amount != price_amount.to_integral_value()
                ):
                    raise ValueError("Harga indikatif harus berupa nominal rupiah bulat yang valid dan tidak negatif.")
                if stock_qty < 1 or stock_qty > 10_000_000:
                    raise ValueError("Jumlah unit/stok harus antara 1 dan 10.000.000.")
                item = Listing(company_id=supplier_company.id, title=title, description=description,
                    listing_type=kind, business_type=business_type, category=category,
                    province=supplier_company.province, city=supplier_company.city,
                    brand=brand, model=model, capacity=capacity, unit_year=unit_year, condition=condition,
                    price_amount=price_amount, price_unit=price_unit or None, stock_qty=stock_qty)
                if not item.category:
                    raise ValueError("Kategori wajib diisi.")
                db.session.add(item)
                db.session.flush()
                db.session.add(AuditLog(actor_user_id=current_user.id, event="LISTING_SUBMITTED", object_type="listing", object_id=item.id))
                db.session.commit()
                flash("Listing dikirim untuk pemeriksaan admin.")
                return redirect(url_for("dashboard"))
            except (ValueError, InvalidOperation) as exc:
                db.session.rollback()
                flash(str(exc))
        body = """<div class="panel"><h1>Tambah listing</h1><form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Nama listing</label><input name="title" required>
        <label>Jenis bisnis</label><select name="business_type" required><option value="sale">Jual beli</option><option value="rental">Rental / sewa</option></select>
        <label>Jenis unit</label><select name="listing_type" required><option value="equipment">Alat berat</option><option value="truck">Dump truck / truk</option><option value="part">Spare part</option></select>
        <label>Jenis unit / kategori spesifik (contoh: Excavator, Bulldozer, Wheel Loader)</label><input name="category" required>
        <label>Merek unit</label><input name="brand" placeholder="Contoh: Caterpillar, Komatsu, Hitachi">
        <label>Model</label><input name="model"><label>Tahun unit</label><input name="unit_year" type="number" min="1900" max="{{ today.year + 1 }}" placeholder="Contoh: 2022">
        <label>Kapasitas</label><input name="capacity"><label>Kondisi</label><input name="condition"><label>Harga indikatif (IDR, opsional)</label><input name="price_amount" type="number" min="0" step="1"><label>Satuan harga (contoh: per hari, per unit, per pcs)</label><input name="price_unit"><label>Jumlah unit / stok tersedia</label><input name="stock_qty" type="number" min="1" max="10000000" value="1" required><label>Deskripsi</label><textarea name="description" required></textarea><button>Kirim untuk review</button></form></div>"""
        return page("Tambah listing", body)

    @app.route("/supplier/listing/<int:listing_id>/photos", methods=["GET", "POST"])
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    def manage_listing_photos(listing_id):
        # Serialize photo-count validation and writes for this listing. Without a
        # row lock, concurrent uploads can both observe four photos and add a
        # fifth, exceeding the published per-listing cap.
        listing = Listing.query.filter_by(
            id=listing_id, company_id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        if request.method == "POST":
            supplier_company = Company.query.filter_by(
                id=current_user.company_id
            ).with_for_update().populate_existing().first_or_404()
            if supplier_company.verification_status != "verified":
                abort(409, description="Perusahaan harus tetap terverifikasi untuk mengunggah foto listing.")
            # Photos added to a live listing would otherwise become public
            # immediately, bypassing the admin moderation applied at publish.
            # Require suppliers to pause the listing first; after uploading,
            # they must resubmit it for review before it can become public again.
            if listing.status == "published":
                abort(409, description=(
                    "Jeda listing sebelum mengubah foto. Foto baru harus melalui "
                    "review admin sebelum listing dipublikasikan kembali."
                ))
            uploads = [item for item in request.files.getlist("photos") if item and item.filename]
            if not uploads:
                flash("Pilih minimal satu foto JPG, JPEG, atau PNG.")
                return redirect(url_for("manage_listing_photos", listing_id=listing.id))
            if len(uploads) > 5 or len(listing.photos) + len(uploads) > 5:
                abort(400, description="Maksimal lima foto untuk setiap listing.")
            stored = []
            try:
                for upload in uploads:
                    try:
                        filename = safe_upload_filename(upload.filename, "Nama foto listing")
                    except ValueError as exc:
                        raise ValueError(str(exc)) from exc
                    extension = Path(filename).suffix.lower()
                    if extension not in (".jpg", ".jpeg", ".png"):
                        raise ValueError("Format foto harus JPG, JPEG, atau PNG.")
                    raw = upload.stream.read(5 * 1024 * 1024 + 1)
                    if not raw or len(raw) > 5 * 1024 * 1024:
                        raise ValueError("Ukuran setiap foto maksimal 5 MB.")
                    if extension == ".png":
                        valid, content_type = raw.startswith(b"\x89PNG\r\n\x1a\n"), "image/png"
                    else:
                        valid, content_type = raw.startswith(b"\xff\xd8\xff"), "image/jpeg"
                    if not valid:
                        raise ValueError("Isi file tidak sesuai dengan format gambar.")
                    scan_upload(raw, app.config)
                    # Listing photos are public after approval. Re-encode decoded pixels
                    # so EXIF GPS/device data, XMP, and PNG text chunks cannot leak.
                    raw = sanitize_listing_image(raw, content_type)
                    storage_name = secrets.token_hex(24) + extension
                    stored.append(storage_name)
                    save_private_file(storage_name, raw, app.config)
                    db.session.add(ListingPhoto(
                        listing_id=listing.id, storage_name=storage_name,
                        original_name=filename[:255] or ("foto" + extension),
                        content_type=content_type, size_bytes=len(raw),
                    ))
                db.session.add(AuditLog(actor_user_id=current_user.id,
                    event="LISTING_PHOTOS_UPLOADED", object_type="listing",
                    object_id=listing.id, details=f"{len(stored)} foto listing ditambahkan."))
                db.session.commit()
                flash("Foto listing berhasil diunggah.")
            except ValueError as exc:
                db.session.rollback()
                for name in stored:
                    try: delete_private_file(name, app.config)
                    except Exception: app.logger.exception("Gagal membersihkan foto listing.")
                abort(400, description=str(exc))
            except RuntimeError as exc:
                db.session.rollback()
                for name in stored:
                    try: delete_private_file(name, app.config)
                    except Exception: app.logger.exception("Gagal membersihkan foto listing.")
                abort(503, description=str(exc))
            except Exception:
                db.session.rollback()
                for name in stored:
                    try: delete_private_file(name, app.config)
                    except Exception: app.logger.exception("Gagal membersihkan foto listing.")
                raise
            return redirect(url_for("manage_listing_photos", listing_id=listing.id))
        return page("Foto Listing", """
        <section class="panel"><h1>Foto listing: {{ listing.title }}</h1>
        <p>Unggah maksimal lima foto JPG/JPEG/PNG, masing-masing maksimal 5 MB.</p>
        <form method="post" enctype="multipart/form-data">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Pilih foto (bisa lebih dari satu)</label>
        <input type="file" name="photos" accept=".jpg,.jpeg,.png,image/jpeg,image/png" multiple required>
        <button>Unggah foto</button></form>
        <h2>Foto tersimpan ({{ listing.photos|length }}/5)</h2>
        <div class="grid">{% for photo in listing.photos %}
        <article class="item"><img src="{{ url_for('view_listing_photo', photo_id=photo.id) }}" alt="Foto listing" style="width:100%;height:180px;object-fit:cover;border-radius:8px">
        <small>{{ photo.original_name }} · {{ photo.size_bytes }} byte</small></article>
        {% else %}<p>Belum ada foto.</p>{% endfor %}</div>
        <p><a href="/dashboard">Kembali ke dashboard</a></p></section>
        """, listing=listing)

    @app.get("/listing-photos/<int:photo_id>")
    def view_listing_photo(photo_id):
        photo = db.get_or_404(ListingPhoto, photo_id)
        listing = db.get_or_404(Listing, photo.listing_id)
        public = listing.status == "published" and listing.company.verification_status == "verified"
        # Unpublished/paused listing photos are private company assets. A
        # previously authenticated member must lose this access immediately
        # when their supplier membership is deactivated.
        owner = (
            current_user.is_authenticated
            and current_user.role == "supplier"
            and current_user.company_id == listing.company_id
            and current_user.company_member_active
            and listing.company.verification_status == "verified"
        )
        admin = current_user.is_authenticated and current_user.role == "admin"
        if not (public or owner or admin):
            abort(404)
        if owner and not admin and not public:
            # Draft/paused listing photos are private company assets. Match
            # the same role allowlist used by the photo-management route.
            require_company_role("owner", "admin", "procurement")
        try:
            raw = read_private_file(photo.storage_name, app.config)
        except FileNotFoundError:
            abort(404)
        response = send_file(BytesIO(raw), mimetype=photo.content_type,
            download_name=photo.original_name, as_attachment=False, max_age=300)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "public, max-age=300" if public else "private, no-store"
        return response

    @app.post("/supplier/listing/<int:listing_id>/status")
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    def update_supplier_listing_status(listing_id):
        listing = Listing.query.filter_by(id=listing_id).with_for_update().populate_existing().first_or_404()
        if listing.company_id != current_user.company_id:
            abort(404)
        action = request.form.get("action", "")
        if action == "pause" and listing.status == "published":
            listing.status = "paused"
            event = "LISTING_PAUSED"
        elif action == "resubmit" and listing.status == "paused":
            supplier_company = Company.query.filter_by(
                id=listing.company_id
            ).with_for_update().populate_existing().first_or_404()
            if supplier_company.verification_status != "verified":
                abort(403, description="Perusahaan harus terverifikasi untuk mengajukan publikasi.")
            listing.status = "pending_review"
            event = "LISTING_RESUBMITTED"
        else:
            abort(409, description="Perubahan status listing tidak diizinkan.")
        db.session.add(AuditLog(actor_user_id=current_user.id, event=event,
            object_type="listing", object_id=listing.id))
        db.session.commit()
        flash("Status listing diperbarui.")
        return redirect(url_for("dashboard"))

    @app.route("/buyer/rfq/new", methods=["GET", "POST"])
    @role_required("buyer")
    @company_role_required("owner", "admin", "procurement")
    def new_rfq():
        if current_user.company.verification_status != "verified":
            abort(403, description="Perusahaan buyer harus diverifikasi sebelum mempublikasikan RFQ.")
        prefill_listing = None
        prefill_listing_id = request.args.get("listing_id", type=int)
        if prefill_listing_id:
            prefill_listing = Listing.query.join(Company).filter(
                Listing.id == prefill_listing_id,
                Listing.status == "published",
                Company.verification_status == "verified",
            ).first()
            if prefill_listing is None or prefill_listing.company_id == current_user.company_id or (prefill_listing.business_type == "rental" or prefill_listing.listing_type == "rental"):
                abort(404)
        if request.method == "POST":
            try:
                # Refresh and lock the buyer company before creating the RFQ so
                # a concurrent compliance suspension cannot pass on stale ORM state.
                buyer_company = Company.query.filter_by(
                    id=current_user.company_id
                ).with_for_update().populate_existing().first_or_404()
                if buyer_company.verification_status != "verified":
                    abort(409, description="Status verifikasi perusahaan berubah; RFQ tidak dapat dipublikasikan.")
                title = bounded_platform_text(request.form.get("title"), "Judul RFQ", 180, required=True)
                description = bounded_platform_text(request.form.get("description"), "Deskripsi", 5000)
                item_descriptions = request.form.getlist("item_description")
                item_quantities = request.form.getlist("item_quantity")
                item_units = request.form.getlist("item_unit")
                parsed_items = []
                if item_descriptions:
                    if not (len(item_descriptions) == len(item_quantities) == len(item_units)):
                        raise ValueError("Rincian item RFQ tidak lengkap.")
                    for index, (raw_desc, raw_qty, raw_unit) in enumerate(zip(item_descriptions, item_quantities, item_units), 1):
                        if not raw_desc.strip() and not raw_qty.strip() and not raw_unit.strip():
                            continue
                        item_desc = bounded_platform_text(raw_desc, f"Nama item {index}", 240, required=True)
                        item_qty = Decimal(raw_qty)
                        item_unit = bounded_platform_text(raw_unit, f"Satuan item {index}", 40, required=True)
                        if not item_qty.is_finite() or item_qty <= 0 or item_qty > Decimal("1000000000"):
                            raise ValueError(f"Kuantitas item {index} harus positif dan valid.")
                        parsed_items.append((item_desc, item_qty, item_unit))
                if not parsed_items:
                    quantity = Decimal(request.form.get("quantity", "0"))
                    if not quantity.is_finite() or quantity <= 0 or quantity > Decimal("1000000000"):
                        raise ValueError("Kuantitas harus berupa angka positif yang valid dan tidak melebihi batas transaksi.")
                    parsed_items = [(title, quantity, bounded_platform_text(request.form.get("unit", "unit"), "Satuan RFQ", 40, required=True))]
                if len(parsed_items) > 10:
                    raise ValueError("Maksimal 10 item dalam satu RFQ.")
                quantity = sum((row[1] for row in parsed_items), Decimal("0"))
                needed_date_raw = request.form.get("needed_date", "").strip()
                needed_date = None
                if needed_date_raw:
                    needed_date = date.fromisoformat(needed_date_raw)
                    if needed_date < date.today():
                        raise ValueError("Tanggal kebutuhan tidak boleh berada di masa lalu.")
                rfq = RFQ(buyer_company_id=buyer_company.id, title=title, description=description,
                    category=bounded_platform_text(request.form.get("category"), "Kategori RFQ", 100, required=True), quantity=quantity,
                    unit=bounded_platform_text(request.form.get("unit", "unit"), "Satuan RFQ", 40, required=True), province=buyer_company.province,
                    city=buyer_company.city, needed_date=needed_date)
                if not rfq.category or not rfq.unit:
                    raise ValueError("Kategori dan satuan wajib diisi.")
                db.session.add(rfq)
                db.session.flush()
                for position, (item_desc, item_qty, item_unit) in enumerate(parsed_items, 1):
                    db.session.add(RFQItem(rfq_id=rfq.id, position=position,
                        description=item_desc, quantity=item_qty, unit=item_unit))
                db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_CREATED", object_type="rfq", object_id=rfq.id))
                # Notify only verified supplier companies with a published listing
                # in the requested category and coverage for the buyer's province.
                candidate_ids = db.session.query(Listing.company_id).join(
                    Company, Company.id == Listing.company_id
                ).filter(
                    Listing.category == rfq.category,
                    Listing.status == "published",
                    Company.verification_status == "verified",
                ).distinct().all()
                notified_companies = 0
                for (supplier_company_id,) in candidate_ids:
                    supplier_company = db.session.get(Company, supplier_company_id)
                    if supplier_company and supplier_covers_province(
                        supplier_company.id, supplier_company.province, rfq.province
                    ):
                        rfq_notice_path = url_for("dashboard")
                        rfq_notice_message = (
                            f"Ada RFQ baru yang sesuai: {rfq.title} "
                            f"(kategori {rfq.category}) di {rfq.city}, {rfq.province}. "
                            "Masuk ke AlatHub untuk meninjau spesifikasi dan mengirim "
                            "penawaran melalui platform."
                        )
                        notify_company(
                            supplier_company.id,
                            "RFQ baru yang sesuai",
                            rfq_notice_message,
                            rfq_notice_path,
                        )
                        enqueue_company_email(
                            supplier_company.id, f"rfq-matched:{rfq.id}",
                            "RFQ baru sesuai layanan Anda · AlatHub",
                            rfq_notice_message, rfq_notice_path,
                        )
                        notified_companies += 1
                db.session.commit()
                flash(f"RFQ dibuat. {notified_companies} perusahaan supplier yang cocok telah diberi notifikasi melalui AlatHub.")
                return redirect(url_for("dashboard"))
            except (ValueError, TypeError, InvalidOperation) as exc:
                db.session.rollback()
                flash(str(exc))
        return page("Buat RFQ", """<div class="panel"><h1>Buat RFQ</h1>
        {% if prefill_listing %}<p class="notice">RFQ dimulai dari listing <b>{{ prefill_listing.title }}</b>. Periksa dan sesuaikan spesifikasi serta jumlah sebelum dipublikasikan.</p>{% endif %}
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Judul kebutuhan</label><input name="title" value="{{ ('Permintaan penawaran: ' ~ prefill_listing.title) if prefill_listing else '' }}" required><label>Kategori utama (samakan dengan kategori supplier)</label><input name="category" value="{{ prefill_listing.category if prefill_listing else '' }}" required>
        <h3>Daftar kebutuhan (maksimal 10 item)</h3><p>Isi minimal satu baris; baris kosong diabaikan.</p>
        {% for i in range(10) %}<fieldset class="item"><legend>Item {{ i + 1 }}</legend>
        <label>Nama / spesifikasi item</label><input name="item_description" maxlength="240" value="{{ prefill_listing.title if i == 0 and prefill_listing else '' }}" {% if i == 0 %}required{% endif %}>
        <label>Kuantitas</label><input name="item_quantity" type="number" min="0.01" step="0.01" value="{% if i == 0 and prefill_listing %}1{% endif %}" {% if i == 0 %}required{% endif %}>
        <label>Satuan</label><input name="item_unit" maxlength="40" value="{% if i == 0 %}unit{% endif %}" {% if i == 0 %}required{% endif %}></fieldset>{% endfor %}
        <label>Tanggal kebutuhan (opsional)</label><input name="needed_date" type="date" min="{{ today }}">
        <label>Spesifikasi / ruang lingkup umum</label><textarea name="description" required>{{ prefill_listing.description if prefill_listing else '' }}</textarea><button>Publikasikan RFQ</button></form></div>""", today=__import__("datetime").date.today().isoformat(), prefill_listing=prefill_listing)

    @app.post("/buyer/rfq/<int:rfq_id>/close")
    @role_required("buyer")
    @limiter.limit("20 per hour")
    @company_role_required("owner", "admin", "procurement")
    def close_rfq(rfq_id):
        # Serialize closure with quote acceptance on the same RFQ row.
        rfq = RFQ.query.filter_by(id=rfq_id).with_for_update().populate_existing().first_or_404()
        if rfq.buyer_company_id != current_user.company_id:
            abort(404)
        buyer_company = Company.query.filter_by(
            id=rfq.buyer_company_id
        ).with_for_update().populate_existing().first()
        if buyer_company is None or buyer_company.verification_status == "suspended":
            abort(409, description="Perusahaan buyer yang ditangguhkan tidak dapat menutup RFQ.")
        if rfq.status != "open":
            abort(409, description="Hanya RFQ yang masih terbuka dapat ditutup.")
        if Order.query.filter_by(rfq_id=rfq.id).first():
            abort(409, description="RFQ yang sudah menjadi order tidak dapat ditutup.")
        rfq.status = "closed"
        pending_invitation_ids = [
            row.supplier_company_id for row in RFQInvitation.query.filter_by(
                rfq_id=rfq.id, status="invited"
            ).all()
        ]
        RFQInvitation.query.filter_by(rfq_id=rfq.id, status="invited").update(
            {"status": "expired", "status_changed_at": utcnow()}, synchronize_session=False
        )
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_CLOSED",
            object_type="rfq", object_id=rfq.id, details="Buyer menutup RFQ; penawaran baru dihentikan dan undangan yang belum dijawab dikedaluwarsakan."))
        supplier_ids = {quote.supplier_company_id for quote in rfq.quotes}
        dashboard_path = url_for("dashboard")
        for supplier_id in supplier_ids:
            close_message = (
                f"Buyer telah menutup RFQ: {rfq.title}. Penawaran baru tidak lagi "
                "diterima. Anda dapat memeriksa riwayat RFQ melalui dashboard AlatHub."
            )
            notify_company(supplier_id, "RFQ ditutup", close_message, dashboard_path)
            enqueue_company_email(
                supplier_id, f"rfq-closed:{rfq.id}",
                "RFQ ditutup oleh buyer · AlatHub", close_message, dashboard_path,
            )
        for supplier_id in set(pending_invitation_ids) - supplier_ids:
            expired_message = (
                f"RFQ {rfq.title} telah ditutup oleh buyer. Undangan yang belum "
                "dijawab otomatis kedaluwarsa dan tidak perlu ditindaklanjuti."
            )
            notify_company(supplier_id, "Undangan RFQ kedaluwarsa",
                expired_message, dashboard_path)
            enqueue_company_email(
                supplier_id, f"rfq-invitation-expired:{rfq.id}",
                "Undangan RFQ kedaluwarsa · AlatHub", expired_message, dashboard_path,
            )
        db.session.commit()
        flash("RFQ berhasil ditutup. Supplier tidak dapat mengirim penawaran baru.")
        return redirect(url_for("buyer_rfq", rfq_id=rfq.id))

    @app.get("/buyer/rfq/<int:rfq_id>")
    @role_required("buyer")
    def buyer_rfq(rfq_id):
        rfq = db.get_or_404(RFQ, rfq_id)
        if rfq.buyer_company_id != current_user.company_id:
            abort(404)
        quotes = sorted(rfq.quotes, key=lambda q: (
            quote_items_subtotal(q) + (q.tax_amount or 0) + (q.delivery_charge or 0),
            q.valid_until,
        ))
        today = __import__("datetime").date.today()
        eligible_supplier_ids = db.session.query(Listing.company_id).join(
            Company, Company.id == Listing.company_id
        ).filter(
            Listing.category == rfq.category,
            Listing.status == "published",
            Company.verification_status == "verified",
            Company.id != rfq.buyer_company_id,
        ).distinct().all()
        eligible_suppliers = []
        if rfq.status == "open":
            for (supplier_id,) in eligible_supplier_ids:
                supplier_company = db.session.get(Company, supplier_id)
                if supplier_company and supplier_covers_province(
                    supplier_company.id, supplier_company.province, rfq.province
                ):
                    invitation = RFQInvitation.query.filter_by(
                        rfq_id=rfq.id, supplier_company_id=supplier_company.id
                    ).first()
                    eligible_suppliers.append((supplier_company, invitation))
        return page("Penawaran RFQ", """<h1>{{ rfq.title }}</h1><p>{{ rfq.category }} · Tanggal kebutuhan: {{ rfq.needed_date or "Belum ditentukan" }}</p>
        <p><a href="/rfq/{{ rfq.id }}/site-visits">Koordinasi kunjungan lapangan untuk RFQ ini</a></p>
        <h2>Daftar item yang diminta</h2><ul>{% for line in rfq.items %}<li>{{ line.description }} — {{ line.quantity }} {{ line.unit }}</li>{% endfor %}</ul>
        {% if rfq.status == 'open' %}{% if current_user.company_role in ['owner', 'admin', 'procurement'] %}<form method="post" action="/buyer/rfq/{{ rfq.id }}/close"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button name="confirm" value="yes">Tutup RFQ dan hentikan penawaran</button></form>{% else %}<p class="muted">Jabatan akun Anda hanya dapat melihat RFQ; pengelolaan RFQ dilakukan Owner, Admin, atau Procurement.</p>{% endif %}{% else %}<p class="pill">RFQ tidak lagi menerima penawaran baru</p>{% endif %}
        <p>Penawaran diurutkan berdasarkan estimasi total biaya (harga × jumlah + pajak + pengiriman/mobilisasi). Perbandingan ini membantu evaluasi; pastikan spesifikasi dan ruang lingkup setara sebelum memilih.</p>
        {% if eligible_suppliers %}<section class="panel"><h2>Undang supplier yang sesuai</h2>
        <p>Undangan dikirim melalui notifikasi internal. Kontak langsung buyer tidak dibagikan.</p>
        {% for supplier, invitation in eligible_suppliers %}<article class="item"><b>{{ supplier.name }}</b>
        <p>{{ supplier.city }}, {{ supplier.province }} · Profil perusahaan terverifikasi</p>
        {% if invitation %}<span class="pill">{% if invitation.status == 'quoted' %}Penawaran diterima{% elif invitation.status == 'declined' %}Supplier menolak{% elif invitation.status == 'withdrawn' %}Undangan dibatalkan{% elif invitation.status == 'expired' %}Undangan kedaluwarsa{% else %}Undangan terkirim{% endif %}</span>
        {% if invitation.status == 'invited' and current_user.company_role in ['owner', 'admin', 'procurement'] %}<form method="post" action="/buyer/rfq/{{ rfq.id }}/invite/{{ supplier.id }}/withdraw"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button class="secondary">Batalkan undangan</button></form>{% endif %}
        {% elif current_user.company_role in ['owner', 'admin', 'procurement'] %}<form method="post" action="/buyer/rfq/{{ rfq.id }}/invite/{{ supplier.id }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Kirim undangan RFQ</button></form>{% endif %}
        </article>{% endfor %}</section>{% endif %}
        {% if quotes %}<div class="panel"><h2>Perbandingan penawaran</h2><div style="overflow-x:auto"><table><thead><tr><th>Supplier</th><th>Verifikasi</th><th>Subtotal item</th><th>Pajak</th><th>Pengiriman/mobilisasi</th><th>Estimasi total</th><th>Lead time</th><th>Berlaku sampai</th><th>Status</th></tr></thead><tbody>
        {% for q in quotes %}<tr><td><a href="/supplier/company/{{ q.supplier_company_id }}">{{ q.supplier_company.name }}</a></td><td>{% if q.supplier_company.verification_status == 'verified' %}Terverifikasi{% else %}Belum terverifikasi{% endif %}</td><td>Rp {{ quote_items_subtotal(q) }}</td><td>Rp {{ q.tax_amount or 0 }}</td><td>Rp {{ q.delivery_charge or 0 }}</td><td><strong>Rp {{ quote_items_subtotal(q) + (q.tax_amount or 0) + (q.delivery_charge or 0) }}</strong></td><td>{{ q.lead_time }}</td><td>{{ q.valid_until }}</td><td>{% if q.valid_until < today and q.status in ['submitted','revised'] %}Kedaluwarsa{% else %}{{ q.status }}{% endif %}</td></tr>{% endfor %}
        </tbody></table></div><p class="muted">Profil supplier hanya menampilkan informasi perusahaan dan rekam jejak transaksi AlatHub; nomor telepon dan email langsung tidak ditampilkan. Lanjutkan klarifikasi melalui kanal pesan AlatHub.</p></div>{% endif %}
        {% for q in quotes %}<article class="item"><h3>{{ loop.index }}. {{ q.supplier_company.name }}</h3>
        <p><a href="/supplier/company/{{ q.supplier_company_id }}">Lihat profil dan rekam jejak supplier</a> · {% if q.supplier_company.verification_status == 'verified' %}Perusahaan terverifikasi{% else %}Status verifikasi belum selesai{% endif %}</p>
        <p>Subtotal item Rp {{ quote_items_subtotal(q) }} · pajak Rp {{ q.tax_amount or 0 }} · pengiriman Rp {{ q.delivery_charge or 0 }}</p>
        <p><strong>Estimasi total: Rp {{ quote_items_subtotal(q) + (q.tax_amount or 0) + (q.delivery_charge or 0) }}</strong></p>
        <h4>Rincian harga item</h4><ul>{% for line in q.items %}<li>{{ line.description }} — {{ line.quantity }} {{ line.unit }} × Rp {{ line.unit_price }} = <b>Rp {{ line.line_total }}</b></li>{% endfor %}</ul>
        <p>Garansi / purna jual: {{ q.warranty_terms }}</p><p>Lead time: {{ q.lead_time }} · Berlaku sampai: {{ q.valid_until }} · Status: {% if q.valid_until < today and q.status in ['submitted','revised'] %}<strong>Kedaluwarsa</strong>{% else %}{{ q.status }}{% endif %}</p><p>{{ q.notes }}</p>
        {% if q.status in ['submitted','revised'] and rfq.status == 'open' and q.valid_until >= today %}
        {% if current_user.company_role in ['owner', 'admin', 'procurement'] %}<div class="grid">
        <form method="post" action="/buyer/quote/{{ q.id }}/accept"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Terima penawaran</button></form>
        <form method="post" action="/buyer/quote/{{ q.id }}/decision"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button name="decision" value="revision_requested">Minta revisi</button></form>
        <form method="post" action="/buyer/quote/{{ q.id }}/decision"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button name="decision" value="declined">Tolak penawaran</button></form>
        </div>{% else %}<p class="muted">Jabatan akun Anda hanya dapat melihat rincian penawaran; keputusan komersial tersedia bagi Owner, Admin, atau Procurement.</p>{% endif %}
        {% endif %}</article>
        {% else %}<p>Belum ada penawaran.</p>{% endfor %}""", rfq=rfq, quotes=quotes,
            eligible_suppliers=eligible_suppliers)

    @app.post("/buyer/rfq/<int:rfq_id>/invite/<int:supplier_company_id>")
    @role_required("buyer")
    @limiter.limit("30 per hour")
    @company_role_required("owner", "admin", "procurement")
    def invite_supplier_to_rfq(rfq_id, supplier_company_id):
        rfq = RFQ.query.filter_by(id=rfq_id).with_for_update().populate_existing().first_or_404()
        if rfq.buyer_company_id != current_user.company_id:
            abort(404)
        buyer_company = Company.query.filter_by(
            id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        if buyer_company.verification_status != "verified":
            abort(409, description="Status verifikasi buyer berubah; undangan supplier tidak dapat dikirim.")
        if rfq.status != "open" or Order.query.filter_by(rfq_id=rfq.id).first():
            abort(409, description="Undangan hanya dapat dikirim selama RFQ masih terbuka.")
        # Refresh supplier compliance after acquiring the parent RFQ lock;
        # this follows the same RFQ -> Company lock order used by quote award.
        supplier = Company.query.filter_by(
            id=supplier_company_id
        ).with_for_update().populate_existing().first_or_404()
        eligible_listing = Listing.query.filter_by(
            company_id=supplier.id, category=rfq.category, status="published"
        ).populate_existing().first()
        if (supplier.id == rfq.buyer_company_id or supplier.verification_status != "verified"
            or not eligible_listing or not supplier_covers_province(
                supplier.id, supplier.province, rfq.province
            )):
            abort(404)
        if Quote.query.filter_by(rfq_id=rfq.id, supplier_company_id=supplier.id).first():
            abort(409, description="Supplier ini sudah mengirim penawaran untuk RFQ.")
        if RFQInvitation.query.filter_by(rfq_id=rfq.id, supplier_company_id=supplier.id).first():
            abort(409, description="Undangan untuk supplier ini sudah pernah dikirim.")
        invitation = RFQInvitation(
            rfq_id=rfq.id, supplier_company_id=supplier.id,
            invited_by_user_id=current_user.id, status="invited",
        )
        db.session.add(invitation)
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_SUPPLIER_INVITED",
            object_type="rfq", object_id=rfq.id,
            details=f"Undangan RFQ dikirim kepada perusahaan supplier #{supplier.id}."))
        notify_company(supplier.id, "Undangan RFQ khusus",
            f"Buyer mengundang perusahaan Anda untuk meninjau RFQ kategori {rfq.category}. Buka detail RFQ melalui AlatHub.",
            url_for("supplier_rfq", rfq_id=rfq.id))
        enqueue_company_email(supplier.id, f"rfq-invitation:{rfq.id}:{supplier.id}",
            f"Undangan RFQ baru · {rfq.title[:140]}",
            f"Perusahaan Anda menerima undangan untuk meninjau RFQ {rfq.title} (kategori {rfq.category}). "
            "Masuk ke AlatHub untuk memeriksa spesifikasi dan merespons undangan.",
            url_for("supplier_rfq", rfq_id=rfq.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, description="Undangan supplier sudah tercatat.")
        flash("Undangan RFQ dikirim melalui AlatHub.")
        return redirect(url_for("buyer_rfq", rfq_id=rfq.id))

    @app.post("/buyer/rfq/<int:rfq_id>/invite/<int:supplier_company_id>/withdraw")
    @role_required("buyer")
    @limiter.limit("30 per hour")
    @company_role_required("owner", "admin", "procurement")
    def withdraw_rfq_invitation(rfq_id, supplier_company_id):
        rfq = RFQ.query.filter_by(id=rfq_id).with_for_update().populate_existing().first_or_404()
        if rfq.buyer_company_id != current_user.company_id:
            abort(404)
        buyer_company = Company.query.filter_by(
            id=rfq.buyer_company_id
        ).with_for_update().populate_existing().first()
        if buyer_company is None or buyer_company.verification_status == "suspended":
            abort(409, description="Perusahaan buyer yang ditangguhkan tidak dapat mengelola undangan.")
        if rfq.status != "open" or Order.query.filter_by(rfq_id=rfq.id).first():
            abort(409, description="Undangan hanya dapat dibatalkan saat RFQ masih terbuka.")
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq.id, supplier_company_id=supplier_company_id
        ).with_for_update().first_or_404()
        if invitation.status != "invited":
            abort(409, description="Undangan yang sudah dijawab atau diproses tidak dapat dibatalkan.")
        invitation.status = "withdrawn"
        invitation.status_changed_at = utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_INVITATION_WITHDRAWN",
            object_type="rfq", object_id=rfq.id,
            details=f"Buyer membatalkan undangan supplier #{supplier_company_id}."))
        notify_company(supplier_company_id, "Undangan RFQ dibatalkan",
            "Buyer membatalkan undangan RFQ. Periksa dashboard AlatHub untuk detail.",
            url_for("dashboard"))
        enqueue_company_email(supplier_company_id, f"rfq-invitation-withdrawn:{rfq.id}:{supplier_company_id}",
            f"Undangan RFQ dibatalkan · {rfq.title[:140]}",
            f"Buyer membatalkan undangan perusahaan Anda untuk RFQ {rfq.title}. "
            "Periksa dashboard AlatHub untuk detail.",
            url_for("dashboard"))
        db.session.commit()
        flash("Undangan RFQ berhasil dibatalkan.")
        return redirect(url_for("buyer_rfq", rfq_id=rfq.id))

    @app.post("/supplier/rfq/<int:rfq_id>/invitation/decline")
    @role_required("supplier")
    @limiter.limit("20 per hour")
    @company_role_required("owner", "admin", "procurement")
    def decline_rfq_invitation(rfq_id):
        # Keep the RFQ-first lock order consistent with close, quote submission,
        # and award so a decline cannot race past RFQ closure on PostgreSQL.
        rfq = RFQ.query.filter_by(id=rfq_id).with_for_update().populate_existing().first_or_404()
        supplier_company = Company.query.filter_by(
            id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        if supplier_company.verification_status == "suspended":
            abort(409, description="Perusahaan supplier yang ditangguhkan tidak dapat merespons undangan.")
        if rfq.status != "open":
            abort(409, description="RFQ sudah ditutup; undangan tidak lagi dapat ditolak.")
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq.id, supplier_company_id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        if invitation.status != "invited":
            abort(409, description="Undangan tidak lagi dapat ditolak.")
        invitation.status = "declined"
        invitation.status_changed_at = utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_INVITATION_DECLINED",
            object_type="rfq", object_id=rfq.id,
            details=f"Supplier #{current_user.company_id} menolak undangan RFQ."))
        notify_company(rfq.buyer_company_id, "Respons undangan RFQ",
            "Supplier memilih tidak mengirim penawaran untuk RFQ ini.",
            url_for("buyer_rfq", rfq_id=rfq.id))
        enqueue_company_email(rfq.buyer_company_id, f"rfq-invitation-declined:{rfq.id}:{supplier_company.id}",
            f"Respons undangan RFQ · {rfq.title[:140]}",
            f"Supplier menolak undangan untuk RFQ {rfq.title}. "
            "Masuk ke AlatHub untuk melihat status undangan dan mengelola proses pengadaan.",
            url_for("buyer_rfq", rfq_id=rfq.id))
        db.session.commit()
        flash("Undangan ditolak. Buyer menerima pembaruan melalui AlatHub.")
        return redirect(url_for("dashboard"))

    @app.route("/supplier/rfq/<int:rfq_id>", methods=["GET", "POST"])
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    def supplier_rfq(rfq_id):
        rfq = db.get_or_404(RFQ, rfq_id)
        company = current_user.company
        eligible = Listing.query.filter_by(company_id=company.id, category=rfq.category, status="published").first()
        available_part_listings = Listing.query.filter_by(company_id=company.id,
            category=rfq.category, listing_type="part", status="published").filter(
                Listing.stock_qty > 0).order_by(Listing.title.asc()).all()
        if not eligible or not supplier_covers_province(company.id, company.province, rfq.province) or rfq.status != "open" or company.verification_status != "verified":
            abort(404)
        invitation = RFQInvitation.query.filter_by(
            rfq_id=rfq.id, supplier_company_id=company.id
        ).first()
        if invitation and invitation.status in ("withdrawn", "declined", "expired"):
            abort(404)
        if request.method == "POST":
            try:
                # Use the same RFQ-first row lock as close/award operations. This
                # serializes quote submission and revision against RFQ closure and
                # award on PostgreSQL, then refreshes state after the lock is held.
                rfq = RFQ.query.filter_by(id=rfq.id).with_for_update().populate_existing().first_or_404()
                company = Company.query.filter_by(id=current_user.company_id).with_for_update().populate_existing().first_or_404()
                if (rfq.status != "open" or company.verification_status != "verified"
                    or not supplier_covers_province(company.id, company.province, rfq.province)
                    or not Listing.query.filter_by(company_id=company.id, category=rfq.category,
                        status="published").populate_existing().first()):
                    abort(409, description="RFQ sudah ditutup atau perusahaan tidak lagi memenuhi syarat untuk mengirim penawaran.")
                fresh_invitation = RFQInvitation.query.filter_by(
                    rfq_id=rfq.id, supplier_company_id=company.id
                ).populate_existing().first()
                invitation = fresh_invitation
                if fresh_invitation and fresh_invitation.status in ("withdrawn", "declined", "expired"):
                    abort(409, description="Undangan RFQ tidak lagi aktif.")
                existing_quote = Quote.query.filter_by(rfq_id=rfq.id, supplier_company_id=company.id).first()
                expired_existing_quote = bool(
                    existing_quote
                    and existing_quote.status in ("submitted", "revised")
                    and existing_quote.valid_until < date.today()
                )
                if existing_quote and existing_quote.status != "revision_requested" and not expired_existing_quote:
                    raise ValueError("Penawaran sudah ada dan masih berlaku; tunggu keputusan atau permintaan revisi buyer.")
                rfq_items = list(rfq.items)
                if not rfq_items:
                    rfq_items = [RFQItem(rfq_id=rfq.id, position=1, description=rfq.title,
                        quantity=rfq.quantity, unit=rfq.unit)]
                    db.session.add(rfq_items[0])
                    db.session.flush()
                quote_lines = []
                for line in rfq_items:
                    raw_price = request.form.get(f"item_price_{line.id}", "").strip()
                    # Backward compatibility for legacy single-price clients.
                    if not raw_price and len(rfq_items) == 1:
                        raw_price = request.form.get("unit_price", "").strip()
                    line_price = Decimal(raw_price or "0")
                    if not line_price.is_finite() or line_price <= 0 or line_price > Decimal("1000000000000"):
                        raise ValueError(f"Harga item '{line.description}' harus lebih dari nol dan valid.")
                    line_total = (line_price * Decimal(str(line.quantity))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    if line_total > Decimal("9999999999999999.99"):
                        raise ValueError(f"Nilai item '{line.description}' melampaui batas transaksi.")
                    raw_listing_id = request.form.get(f"item_listing_id_{line.id}", "").strip()
                    linked_listing = None
                    if raw_listing_id:
                        if not raw_listing_id.isdigit():
                            raise ValueError(f"Listing stok untuk item '{line.description}' tidak valid.")
                        linked_listing = Listing.query.filter_by(
                            id=int(raw_listing_id), company_id=company.id, category=rfq.category,
                            listing_type="part", status="published"
                        ).with_for_update().populate_existing().first()
                        if linked_listing is None:
                            raise ValueError(f"Listing spare part untuk item '{line.description}' tidak lagi tersedia.")
                        requested_stock = Decimal(str(line.quantity))
                        if requested_stock != requested_stock.to_integral_value():
                            raise ValueError("Reservasi stok spare part hanya mendukung jumlah unit bulat.")
                        if linked_listing.stock_qty <= 0:
                            raise ValueError(f"Stok {linked_listing.title} sudah habis.")
                        if linked_listing.stock_qty < int(requested_stock):
                            raise ValueError(f"Stok {linked_listing.title} belum mencukupi jumlah yang diminta buyer.")
                    quote_lines.append((line, line_price, line_total, linked_listing))
                subtotal = sum((row[2] for row in quote_lines), Decimal("0.00"))
                # Keep the legacy unit_price field meaningful for one-line RFQs;
                # multi-line RFQs store the aggregate subtotal in that legacy field.
                price = subtotal if len(quote_lines) > 1 else (
                    subtotal / Decimal(str(rfq.quantity))
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                tax_amount = Decimal(request.form.get("tax_amount", "0") or "0")
                delivery_charge = Decimal(request.form.get("delivery_charge", "0") or "0")
                invoice_total = subtotal + tax_amount + delivery_charge
                if (not tax_amount.is_finite() or not delivery_charge.is_finite()
                    or tax_amount < 0 or delivery_charge < 0
                    or max(tax_amount, delivery_charge) > Decimal("1000000000000")
                    or invoice_total > Decimal("9999999999999999.99")):
                    raise ValueError("Pajak, pengiriman, atau total transaksi melampaui batas nilai yang diizinkan.")
                # Both manual transfer review and Midtrans settlement operate
                # on whole IDR. Reject fractional rupiah before an invoice exists,
                # so no payment path can create an amount the other path cannot settle.
                if (any(row[1] != row[1].to_integral_value() for row in quote_lines)
                    or tax_amount != tax_amount.to_integral_value()
                    or delivery_charge != delivery_charge.to_integral_value()
                    or invoice_total != invoice_total.to_integral_value()):
                    raise ValueError("Total penawaran IDR harus berupa rupiah bulat tanpa pecahan agar pembayaran manual dan Midtrans konsisten.")
                notes = bounded_platform_text(request.form.get("notes"), "Catatan penawaran", 2000)
                warranty_terms = bounded_platform_text(request.form.get("warranty_terms"), "Ketentuan garansi", 500, required=True)
                if not warranty_terms or len(warranty_terms) > 500:
                    raise ValueError("Ketentuan garansi/purna jual wajib diisi (maksimal 500 karakter). Tulis 'Tidak ada garansi' bila tidak berlaku.")
                valid_until = date.fromisoformat(request.form.get("valid_until", ""))
                if valid_until < date.today():
                    raise ValueError("Masa berlaku penawaran harus hari ini atau setelahnya.")
                lead_time = bounded_platform_text(request.form.get("lead_time"), "Lead time", 100, required=True)
                if not lead_time:
                    raise ValueError("Lead time wajib diisi.")
                if existing_quote:
                    QuoteItem.query.filter_by(quote_id=existing_quote.id).delete(synchronize_session=False)
                    existing_quote.unit_price = price
                    existing_quote.tax_amount = tax_amount
                    existing_quote.delivery_charge = delivery_charge
                    existing_quote.lead_time = lead_time
                    existing_quote.valid_until = valid_until
                    existing_quote.notes = notes
                    existing_quote.warranty_terms = warranty_terms
                    existing_quote.revision += 1
                    existing_quote.status = "revised"
                    quote = existing_quote
                    db.session.flush()
                    event_name = "QUOTE_RENEWED" if expired_existing_quote else "QUOTE_REVISED"
                else:
                    quote = Quote(rfq_id=rfq.id, supplier_company_id=company.id, unit_price=price,
                        tax_amount=tax_amount, delivery_charge=delivery_charge,
                        lead_time=lead_time, valid_until=valid_until, notes=notes,
                        warranty_terms=warranty_terms)
                    db.session.add(quote)
                    db.session.flush()
                    event_name = "QUOTE_SUBMITTED"
                for position, (line, line_price, line_total, linked_listing) in enumerate(quote_lines, 1):
                    db.session.add(QuoteItem(quote_id=quote.id, rfq_item_id=line.id,
                        position=position, description=line.description, quantity=line.quantity,
                        unit=line.unit, unit_price=line_price, line_total=line_total,
                        listing_id=linked_listing.id if linked_listing else None))
                invitation = RFQInvitation.query.filter_by(
                    rfq_id=rfq.id, supplier_company_id=company.id
                ).first()
                if invitation:
                    invitation.status = "quoted"
                    invitation.status_changed_at = utcnow()
                db.session.add(AuditLog(actor_user_id=current_user.id, event=event_name, object_type="quote", object_id=quote.id))
                quote_notice_title = "Penawaran baru" if not existing_quote else "Revisi penawaran"
                quote_notice_body = f"Supplier mengirim penawaran untuk RFQ: {rfq.title}"
                notify_company(rfq.buyer_company_id, quote_notice_title,
                    quote_notice_body, url_for("buyer_rfq", rfq_id=rfq.id))
                enqueue_company_email(
                    rfq.buyer_company_id,
                    f"quote-submitted:{quote.id}:{quote.revision}",
                    f"{quote_notice_title} · AlatHub",
                    quote_notice_body,
                    url_for("buyer_rfq", rfq_id=rfq.id),
                )
                db.session.commit()
                flash(("Penawaran kedaluwarsa berhasil diperbarui di AlatHub." if expired_existing_quote else "Revisi penawaran tersimpan di AlatHub.") if existing_quote else "Penawaran terkirim melalui AlatHub.")
                return redirect(url_for("dashboard"))
            except (ValueError, TypeError, InvalidOperation) as exc:
                db.session.rollback()
                flash(str(exc))
        existing_quote = Quote.query.filter_by(rfq_id=rfq.id, supplier_company_id=company.id).first()
        expired_existing_quote = bool(existing_quote and existing_quote.status in ("submitted", "revised") and existing_quote.valid_until < date.today())
        return page("Kirim penawaran", """<div class="panel"><h1>{{ rfq.title }}</h1><p>{{ rfq.description }}</p><p>Tanggal kebutuhan buyer: {{ rfq.needed_date or "Belum ditentukan" }}</p>
        <h3>Harga per item</h3>
        {% if invitation and invitation.status == 'invited' %}<form method="post" action="{{ url_for('decline_rfq_invitation', rfq_id=rfq.id) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button class="secondary">Tolak undangan</button></form>{% endif %}
        {% if expired_existing_quote %}<p class="notice">Penawaran sebelumnya telah kedaluwarsa. Perbarui harga, biaya, lead time, dan masa berlaku untuk mengirim penawaran baru kepada buyer.</p>{% elif existing_quote %}<p>Revisi ke-{{ existing_quote.revision + 1 }} diminta buyer.</p>{% endif %}<form method="post">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        {% for line in rfq.items %}<fieldset class="item"><legend>{{ loop.index }}. {{ line.description }}</legend><p>Kebutuhan: {{ line.quantity }} {{ line.unit }}</p>
        {% set prior = (existing_quote.items | selectattr('rfq_item_id', 'equalto', line.id) | list | first) if existing_quote else none %}
        <label>Harga satuan item (IDR)</label><input name="item_price_{{ line.id }}" type="number" min="1" step="1" value="{{ prior.unit_price if prior else '' }}" required>
        {% if available_part_listings %}<label>Hubungkan ke stok spare part (opsional)</label><select name="item_listing_id_{{ line.id }}"><option value="">Penawaran di luar stok listing</option>{% for listing in available_part_listings %}<option value="{{ listing.id }}" {% if prior and prior.listing_id == listing.id %}selected{% endif %}>{{ listing.title }} · stok {{ listing.stock_qty }}</option>{% endfor %}</select>{% endif %}</fieldset>{% endfor %}
        <label>Pajak total (IDR)</label><input name="tax_amount" type="number" min="0" step="1" value="0"><label>Biaya pengiriman / mobilisasi (IDR)</label><input name="delivery_charge" type="number" min="0" step="1" value="0"><label>Lead time / ketersediaan</label><input name="lead_time" required><label>Berlaku sampai</label><input name="valid_until" type="date" required>
        <label>Ketentuan garansi / dukungan purna jual (wajib; tulis “Tidak ada garansi” bila tidak berlaku)</label><input name="warranty_terms" maxlength="500" value="{{ existing_quote.warranty_terms if existing_quote else '' }}" required>
         <label>Catatan penawaran</label><textarea name="notes">{{ existing_quote.notes if existing_quote else '' }}</textarea><button>{{ 'Perbarui penawaran kedaluwarsa' if expired_existing_quote else ('Kirim revisi' if existing_quote else 'Kirim penawaran') }}</button></form></div>""", rfq=rfq, existing_quote=existing_quote, expired_existing_quote=expired_existing_quote, invitation=invitation, available_part_listings=available_part_listings)

    @app.route("/rfq/<int:rfq_id>/site-visits", methods=["GET", "POST"])
    @role_required("buyer", "supplier")
    @limiter.limit("20 per hour", methods=["POST"])
    def rfq_site_visits(rfq_id):
        require_active_company_membership()
        # Site-visit schedules expose operational locations, agendas and
        # supplier responses. Finance-only members may review commercial RFQ
        # data, but this operational workspace is limited to delivery roles.
        require_company_role("owner", "admin", "procurement", "staff")
        rfq = db.get_or_404(RFQ, rfq_id)
        is_buyer = current_user.role == "buyer" and current_user.company_id == rfq.buyer_company_id
        supplier_link = RFQInvitation.query.filter(
            RFQInvitation.rfq_id == rfq.id,
            RFQInvitation.supplier_company_id == current_user.company_id,
            RFQInvitation.status.in_(("invited", "quoted")),
        ).first() or Quote.query.filter_by(
            rfq_id=rfq.id, supplier_company_id=current_user.company_id
        ).first()
        supplier_company_verified = Company.query.filter_by(
            id=current_user.company_id, verification_status="verified"
        ).first() is not None
        is_supplier = (
            current_user.role == "supplier"
            and supplier_link is not None
            and supplier_company_verified
        )
        if not (is_buyer or is_supplier):
            abort(404)
        if request.method == "POST":
            if not is_buyer:
                abort(403)
            require_company_role("owner", "admin", "procurement")
            rfq = RFQ.query.filter_by(id=rfq_id).with_for_update().populate_existing().first_or_404()
            buyer_company = Company.query.filter_by(
                id=current_user.company_id
            ).with_for_update().populate_existing().first_or_404()
            if rfq.buyer_company_id != buyer_company.id:
                abort(404)
            if rfq.status != "open" or buyer_company.verification_status != "verified":
                abort(409, description="RFQ harus terbuka dan perusahaan buyer terverifikasi.")
            supplier_id = request.form.get("supplier_company_id", type=int)
            # Lock the supplier compliance row as well as the RFQ and buyer.
            # This serializes visit creation with a concurrent verification
            # suspension/revocation and prevents a stale eligibility read.
            supplier = Company.query.filter_by(
                id=supplier_id
            ).with_for_update().populate_existing().first()
            linked = RFQInvitation.query.filter(
                RFQInvitation.rfq_id == rfq.id,
                RFQInvitation.supplier_company_id == supplier_id,
                RFQInvitation.status.in_(("invited", "quoted")),
            ).first() or Quote.query.filter_by(rfq_id=rfq.id, supplier_company_id=supplier_id).first()
            if (supplier is None or supplier.verification_status != "verified"
                    or supplier.id == buyer_company.id or linked is None):
                abort(404)
            try:
                visit_raw = request.form.get("visit_at", "").strip()
                visit_at = datetime.fromisoformat(visit_raw)
                if visit_at.tzinfo is None:
                    visit_at = visit_at.replace(tzinfo=timezone.utc)
                visit_at = visit_at.astimezone(timezone.utc)
                if visit_at <= utcnow() or visit_at > utcnow() + timedelta(days=365):
                    raise ValueError("Jadwal kunjungan harus dalam 1 tahun ke depan.")
                location = bounded_platform_text(request.form.get("location"), "Lokasi kunjungan", 250, required=True)
                agenda = bounded_platform_text(request.form.get("agenda"), "Agenda kunjungan", 1500)
                if not location:
                    raise ValueError("Lokasi kunjungan wajib diisi.")
            except (ValueError, TypeError) as exc:
                abort(400, description=str(exc))
            # The RFQ row is already locked above, so concurrent requests for
            # this RFQ serialize before checking for an outstanding visit.
            outstanding_visit = RFQSiteVisit.query.filter(
                RFQSiteVisit.rfq_id == rfq.id,
                RFQSiteVisit.supplier_company_id == supplier.id,
                RFQSiteVisit.status.in_(("requested", "accepted")),
            ).first()
            if outstanding_visit is not None:
                abort(409, description="Masih ada permintaan kunjungan aktif untuk supplier ini. Batalkan atau selesaikan jadwal sebelumnya terlebih dahulu.")
            visit = RFQSiteVisit(rfq_id=rfq.id, buyer_company_id=buyer_company.id,
                supplier_company_id=supplier.id, requested_by_user_id=current_user.id,
                visit_at=visit_at, location=location, agenda=agenda, status="requested")
            db.session.add(visit)
            db.session.flush()
            db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_SITE_VISIT_REQUESTED",
                object_type="rfq_site_visit", object_id=visit.id,
                details=f"Jadwal kunjungan RFQ #{rfq.id} diajukan kepada supplier #{supplier.id}."))
            visit_path = url_for("rfq_site_visits", rfq_id=rfq.id)
            visit_message = f"Buyer mengajukan jadwal kunjungan untuk RFQ {rfq.title} pada {visit.visit_at:%d %B %Y pukul %H:%M} UTC di {visit.location}."
            notify_company(supplier.id, "Permintaan kunjungan RFQ", visit_message, visit_path)
            enqueue_company_email(
                supplier.id, f"rfq-site-visit-requested:{visit.id}",
                f"Permintaan kunjungan RFQ - AlatHub #{rfq.id}",
                visit_message, visit_path,
            )
            db.session.commit()
            flash("Permintaan kunjungan dikirim kepada supplier.")
            return redirect(url_for("rfq_site_visits", rfq_id=rfq.id))
        visits = RFQSiteVisit.query.filter_by(
            rfq_id=rfq.id,
            buyer_company_id=rfq.buyer_company_id if is_buyer else None,
        ) if is_buyer else RFQSiteVisit.query.filter_by(
            rfq_id=rfq.id, supplier_company_id=current_user.company_id
        )
        # Keep long-running RFQ visit histories fully reachable without loading
        # every row or exposing another tenant's visits.
        page_size = 25
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        total_visits = visits.count()
        total_pages = max(1, (total_visits + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        rows = visits.order_by(
            RFQSiteVisit.visit_at.asc(), RFQSiteVisit.id.asc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        suppliers = []
        if is_buyer and rfq.status == "open":
            supplier_ids = {row.supplier_company_id for row in RFQInvitation.query.filter(
                RFQInvitation.rfq_id == rfq.id,
                RFQInvitation.status.in_(("invited", "quoted")),
            ).all()}
            supplier_ids.update(row.supplier_company_id for row in Quote.query.filter_by(rfq_id=rfq.id).all())
            suppliers = Company.query.filter(
                Company.id.in_(supplier_ids), Company.verification_status == "verified"
            ).order_by(Company.name.asc()).all() if supplier_ids else []
        return page("Kunjungan RFQ", """
        <section class="panel"><h1>Jadwal kunjungan RFQ: {{ rfq.title }}</h1>
        <p>Permintaan kunjungan hanya terlihat oleh buyer dan supplier yang terhubung ke RFQ ini.</p>
        {% if is_buyer and rfq.status == 'open' %}<form method="post">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Supplier yang diundang / telah mengirim penawaran</label><select name="supplier_company_id" required>
        {% for supplier in suppliers %}<option value="{{ supplier.id }}">{{ supplier.name }}</option>{% endfor %}</select>
        <label>Tanggal dan waktu (UTC)</label><input type="datetime-local" name="visit_at" required>
        <label>Lokasi</label><input name="location" maxlength="250" required>
        <label>Agenda / ruang lingkup</label><textarea name="agenda" maxlength="1500"></textarea>
        <button {% if not suppliers %}disabled{% endif %}>Ajukan jadwal kunjungan</button></form>{% endif %}
        <p>{{ total_visits }} jadwal kunjungan · Halaman {{ page_number }} dari {{ total_pages }} · Maksimal {{ page_size }} per halaman.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi jadwal kunjungan RFQ">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('rfq_site_visits', rfq_id=rfq.id, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('rfq_site_visits', rfq_id=rfq.id, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        {% for visit in rows %}<article class="item"><b>{{ visit.supplier_company.name }}</b>
        <p>{{ visit.visit_at }} UTC · {{ visit.location }} · Status: {{ visit.status }}</p>
        <p>{{ visit.agenda }}</p><p>Respons supplier: {{ visit.supplier_response or 'Belum ada' }}</p>
        {% if is_buyer and visit.status in ('requested','accepted') and is_future_utc(visit.visit_at) %}<form method="post" action="{{ url_for('cancel_rfq_site_visit', visit_id=visit.id) }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button class="secondary">Batalkan jadwal</button></form>{% endif %}
        {% if is_supplier and visit.status == 'requested' %}<form method="post" action="{{ url_for('decide_rfq_site_visit', visit_id=visit.id) }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Catatan respons</label>
        <textarea name="response" maxlength="1000"></textarea><button name="decision" value="accepted">Konfirmasi</button>
        <button class="secondary" name="decision" value="declined">Tolak</button></form>{% endif %}
        </article>{% else %}<p>Belum ada jadwal kunjungan.</p>{% endfor %}</section>""",
            rfq=rfq, rows=rows, suppliers=suppliers, is_buyer=is_buyer, is_supplier=is_supplier,
            total_visits=total_visits, page_number=page_number, total_pages=total_pages,
            page_size=page_size, utcnow=utcnow, is_future_utc=is_future_utc)

    @app.post("/buyer/site-visits/<int:visit_id>/cancel")
    @role_required("buyer")
    @company_role_required("owner", "admin", "procurement")
    @limiter.limit("20 per hour")
    def cancel_rfq_site_visit(visit_id):
        visit_ref = db.session.get(RFQSiteVisit, visit_id)
        if visit_ref is None or visit_ref.buyer_company_id != current_user.company_id:
            abort(404)
        visit = RFQSiteVisit.query.filter_by(
            id=visit_id, buyer_company_id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        buyer = Company.query.filter_by(
            id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        if buyer.verification_status != "verified":
            abort(409, description="Buyer harus terverifikasi untuk membatalkan kunjungan.")
        if visit.status not in ("requested", "accepted") or not is_future_utc(visit.visit_at):
            abort(409, description="Jadwal tidak lagi dapat dibatalkan melalui platform.")
        visit.status = "cancelled"
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_SITE_VISIT_CANCELLED",
            object_type="rfq_site_visit", object_id=visit.id,
            details=f"Buyer #{buyer.id} membatalkan kunjungan RFQ #{visit.rfq_id}."))
        visit_path = url_for("rfq_site_visits", rfq_id=visit.rfq_id)
        cancellation_message = f"Buyer {buyer.name} membatalkan jadwal kunjungan RFQ #{visit.rfq_id}."
        notify_company(visit.supplier_company_id, "Jadwal kunjungan dibatalkan",
            cancellation_message, visit_path)
        enqueue_company_email(
            visit.supplier_company_id, f"rfq-site-visit-cancelled:{visit.id}",
            f"Jadwal kunjungan dibatalkan · AlatHub #{visit.rfq_id}",
            cancellation_message, visit_path,
        )
        db.session.commit()
        flash("Jadwal kunjungan dibatalkan.")
        return redirect(url_for("rfq_site_visits", rfq_id=visit.rfq_id))

    @app.post("/supplier/site-visits/<int:visit_id>/decision")
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement")
    @limiter.limit("20 per hour")
    def decide_rfq_site_visit(visit_id):
        visit_ref = db.session.get(RFQSiteVisit, visit_id)
        if visit_ref is None or visit_ref.supplier_company_id != current_user.company_id:
            abort(404)
        visit = RFQSiteVisit.query.filter_by(
            id=visit_id, supplier_company_id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        company = Company.query.filter_by(
            id=current_user.company_id
        ).with_for_update().populate_existing().first_or_404()
        if company.verification_status != "verified":
            abort(409, description="Supplier harus terverifikasi untuk merespons kunjungan.")
        if visit.status != "requested" or not is_future_utc(visit.visit_at):
            abort(409, description="Permintaan kunjungan sudah diproses atau jadwalnya telah lewat.")
        decision = request.form.get("decision", "")
        if decision not in ("accepted", "declined"):
            abort(400, description="Respons kunjungan tidak valid.")
        try:
            response_note = bounded_platform_text(request.form.get("response"), "Catatan respons", 1000)
        except ValueError as exc:
            abort(400, description=str(exc))
        visit.status = decision
        visit.supplier_response = response_note
        db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_SITE_VISIT_" + decision.upper(),
            object_type="rfq_site_visit", object_id=visit.id,
            details=f"Supplier #{company.id} merespons kunjungan RFQ #{visit.rfq_id}: {decision}."))
        visit_path = url_for("rfq_site_visits", rfq_id=visit.rfq_id)
        decision_message = f"Supplier {company.name} {decision} permintaan kunjungan untuk RFQ #{visit.rfq_id}."
        notify_company(visit.buyer_company_id, "Respons kunjungan RFQ",
            decision_message, url_for("buyer_rfq", rfq_id=visit.rfq_id))
        enqueue_company_email(
            visit.buyer_company_id, f"rfq-site-visit-decision:{visit.id}:{decision}",
            f"Respons kunjungan RFQ · AlatHub #{visit.rfq_id}",
            decision_message, visit_path,
        )
        db.session.commit()
        flash("Respons jadwal kunjungan berhasil disimpan.")
        return redirect(url_for("rfq_site_visits", rfq_id=visit.rfq_id))

    @app.route("/rfq/<int:rfq_id>/messages", methods=["GET", "POST"])
    @login_required
    @limiter.limit("30 per hour", methods=["POST"])
    def rfq_messages(rfq_id):
        # RFQ conversations contain private commercial negotiations. A platform
        # administrator must use the dedicated support workflows, not tenant identity.
        if current_user.role not in ("buyer", "supplier"):
            abort(403)
        require_active_company_membership()
        rfq = db.get_or_404(RFQ, rfq_id)
        is_buyer = current_user.role == "buyer" and current_user.company_id == rfq.buyer_company_id
        is_awarded_supplier = (
            current_user.role == "supplier"
            and current_user.company.verification_status == "verified"
            and Order.query.filter_by(
                rfq_id=rfq.id, supplier_company_id=current_user.company_id
            ).first() is not None
        )
        eligible_listing = Listing.query.filter_by(
            company_id=current_user.company_id, category=rfq.category, status="published"
        ).first()
        is_eligible_supplier = (
            current_user.role == "supplier"
            and current_user.company.verification_status == "verified"
            and supplier_covers_province(current_user.company_id, current_user.company.province, rfq.province)
            and eligible_listing is not None
            and rfq.status == "open"
        )
        if request.method == "GET" and not (is_buyer or is_awarded_supplier or is_eligible_supplier):
            abort(404)
        if request.method == "POST":
            # Serialize RFQ communication against closure/award and company
            # compliance changes. Re-read eligibility only after the RFQ and
            # sender-company locks have been acquired.
            rfq = RFQ.query.filter_by(id=rfq_id).with_for_update().populate_existing().first_or_404()
            sender_company = Company.query.filter_by(
                id=current_user.company_id
            ).with_for_update().populate_existing().first()
            if sender_company is None or sender_company.verification_status != "verified":
                abort(409, description="Perusahaan harus berstatus verified untuk mengirim pesan RFQ.")
            is_buyer = current_user.role == "buyer" and current_user.company_id == rfq.buyer_company_id
            is_awarded_supplier = current_user.role == "supplier" and Order.query.filter_by(
                rfq_id=rfq.id, supplier_company_id=current_user.company_id
            ).first() is not None
            eligible_listing = Listing.query.filter_by(
                company_id=current_user.company_id, category=rfq.category, status="published"
            ).populate_existing().first()
            is_eligible_supplier = (
                current_user.role == "supplier"
                and supplier_covers_province(current_user.company_id, sender_company.province, rfq.province)
                and eligible_listing is not None
                and rfq.status == "open"
            )
            if not (is_buyer or is_awarded_supplier or is_eligible_supplier):
                abort(404)
            require_company_role("owner", "admin", "procurement")
            try:
                body = bounded_platform_text(request.form.get("body"), "Pesan", 2000, required=True)
                if not body:
                    raise ValueError("Pesan tidak boleh kosong.")
                recipient_company_id = (
                    rfq.buyer_company_id if not is_buyer else
                    request.form.get("recipient_company_id", type=int)
                )
                if is_buyer:
                    if rfq.status == "awarded":
                        awarded_order = Order.query.filter_by(rfq_id=rfq.id).first()
                        allowed_suppliers = (
                            {awarded_order.supplier_company_id} if awarded_order else set()
                        )
                    else:
                        allowed_suppliers = {
                            q.supplier_company_id for q in Quote.query.filter_by(rfq_id=rfq.id).all()
                        }
                        allowed_suppliers.update(
                            m.sender_company_id for m in RFQMessage.query.filter_by(
                                rfq_id=rfq.id, recipient_company_id=rfq.buyer_company_id
                            ).all()
                        )
                    if recipient_company_id not in allowed_suppliers:
                        raise ValueError(
                            "Setelah RFQ dimenangkan, komunikasi hanya tersedia untuk supplier pemenang."
                            if rfq.status == "awarded"
                            else "Penerima pesan bukan supplier yang terdaftar pada RFQ ini."
                        )
                else:
                    recipient_company_id = rfq.buyer_company_id
                message = RFQMessage(
                    rfq_id=rfq.id, sender_user_id=current_user.id,
                    sender_company_id=current_user.company_id,
                    recipient_company_id=recipient_company_id, body=body,
                )
                db.session.add(message)
                db.session.flush()
                db.session.add(AuditLog(actor_user_id=current_user.id, event="RFQ_MESSAGE_SENT",
                    object_type="rfq_message", object_id=message.id))
                notify_company(recipient_company_id, "Pesan RFQ baru",
                    f"Anda menerima pesan baru untuk RFQ: {rfq.title}.",
                    url_for("rfq_messages", rfq_id=rfq.id), exclude_user_id=current_user.id)
                db.session.commit()
                flash("Pesan tersimpan di kanal komunikasi AlatHub.")
                return redirect(url_for("rfq_messages", rfq_id=rfq.id))
            except ValueError as exc:
                db.session.rollback()
                flash(str(exc))
        # Keep the conversation tenant-scoped before counting and paginating;
        # long-running RFQs must not load their entire message history at once.
        message_query = RFQMessage.query.filter(
            RFQMessage.rfq_id == rfq.id,
            db.or_(
                RFQMessage.sender_company_id == current_user.company_id,
                RFQMessage.recipient_company_id == current_user.company_id,
            ),
        )
        message_page_size = 25
        message_page = max(1, request.args.get("page", 1, type=int) or 1)
        total_messages = message_query.count()
        total_message_pages = max(1, math.ceil(total_messages / message_page_size))
        message_page = min(message_page, total_message_pages)
        messages = message_query.order_by(
            RFQMessage.created_at.asc(), RFQMessage.id.asc()
        ).offset((message_page - 1) * message_page_size).limit(message_page_size).all()
        if rfq.status == "awarded":
            awarded_order = Order.query.filter_by(rfq_id=rfq.id).first()
            supplier_ids = {awarded_order.supplier_company_id} if awarded_order else set()
        else:
            supplier_ids = {q.supplier_company_id for q in Quote.query.filter_by(rfq_id=rfq.id).all()}
            supplier_ids.update(m.sender_company_id for m in RFQMessage.query.filter_by(
                rfq_id=rfq.id, recipient_company_id=rfq.buyer_company_id
            ).all())
        supplier_companies = (
            Company.query.filter(Company.id.in_(supplier_ids)).order_by(Company.name.asc()).all()
            if supplier_ids else []
        )
        return page("Pesan RFQ", """
        <div class="panel"><h1>Kanal komunikasi RFQ #{{ rfq.id }}</h1>
        <p>{{ rfq.title }} · Pesan hanya dapat dikirim kepada pihak yang berhak.</p>
        <p class="muted">{{ total_messages }} pesan · Halaman {{ message_page }} dari {{ total_message_pages }}</p>
        {% for m in messages %}<article class="item"><small>{{ m.created_at }} · Perusahaan #{{ m.sender_company_id }}</small><p>{{ m.body }}</p></article>{% else %}<p>Belum ada pesan.</p>{% endfor %}
        {% if message_page > 1 %}<a class="button secondary" href="{{ url_for('rfq_messages', rfq_id=rfq.id, page=message_page-1) }}">Pesan lebih lama</a>{% endif %}
        {% if message_page < total_message_pages %}<a class="button secondary" href="{{ url_for('rfq_messages', rfq_id=rfq.id, page=message_page+1) }}">Pesan lebih baru</a>{% endif %}
        {% if current_user.company_role in ['owner', 'admin', 'procurement'] %}
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        {% if is_buyer %}<label>Supplier penerima</label><select name="recipient_company_id" required>{% for supplier in supplier_companies %}<option value="{{ supplier.id }}">{{ supplier.name }}</option>{% endfor %}</select>{% endif %}
        <label>Pesan (kontak pribadi dan tautan eksternal tidak diperbolehkan)</label><textarea name="body" required maxlength="5000"></textarea>
        <button>Kirim pesan melalui AlatHub</button></form>
        {% else %}<p class="muted">Jabatan akun Anda hanya dapat melihat percakapan RFQ.</p>{% endif %}</div>
        """, rfq=rfq, messages=messages, is_buyer=is_buyer, supplier_companies=supplier_companies,
        total_messages=total_messages, message_page=message_page,
        total_message_pages=total_message_pages)

    @app.route("/orders/<int:order_id>/warranty", methods=["GET", "POST"])
    @login_required
    def order_warranty(order_id):
        order = db.get_or_404(Order, order_id)
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not (is_buyer or is_supplier):
            abort(404)
        # Enforce active tenant membership before rendering private dispute
        # history as well as before accepting mutations.
        require_active_company_membership()
        if is_supplier:
            supplier_company = Company.query.filter_by(id=order.supplier_company_id).first()
            if supplier_company is None or supplier_company.verification_status == "suspended":
                abort(404)
        quote = db.session.get(Quote, order.quote_id)
        accepted_receipt = GoodsReceipt.query.join(
            OrderDelivery, GoodsReceipt.delivery_id == OrderDelivery.id
        ).filter(
            GoodsReceipt.order_id == order.id,
            OrderDelivery.order_id == order.id,
            GoodsReceipt.receipt_status == "accepted",
        ).first()
        can_open_claim = order.status == "completed" or accepted_receipt is not None
        has_warranty = (quote.warranty_terms or "").strip().casefold() not in (
            "tidak ada", "tidak ada garansi", "none", "n/a", "tidak dicantumkan"
        )
        # Twenty-seven claims paginate as 24 + 3, preserving all older rows.
        page_size = 24
        page_number = max(1, request.args.get("page", 1, type=int) or 1)
        claims_query = WarrantyClaim.query.filter_by(order_id=order.id)
        claims_total = claims_query.count()
        claims_pages = max(1, (claims_total + page_size - 1) // page_size)
        page_number = min(page_number, claims_pages)
        claims = claims_query.order_by(
            WarrantyClaim.created_at.desc(), WarrantyClaim.id.desc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        if request.method == "POST":
            # Warranty claims and responses share the order-first lock order
            # with lifecycle, payment, and fulfillment mutations.
            order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
            # Revalidate the complete tenant identity after acquiring the parent
            # order lock. A company_id match alone must never authorize the
            # opposite participant role on this order.
            is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
            is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
            if not (is_buyer or is_supplier):
                abort(404)
            require_active_company_membership()
            if is_supplier:
                supplier_company = Company.query.filter_by(
                    id=order.supplier_company_id
                ).with_for_update().populate_existing().first()
                if supplier_company is None or supplier_company.verification_status == "suspended":
                    abort(404)
            quote = db.session.get(Quote, order.quote_id)
            accepted_receipt = GoodsReceipt.query.join(
                OrderDelivery, GoodsReceipt.delivery_id == OrderDelivery.id
            ).filter(
                GoodsReceipt.order_id == order.id,
                OrderDelivery.order_id == order.id,
                GoodsReceipt.receipt_status == "accepted",
            ).first()
            can_open_claim = order.status == "completed" or accepted_receipt is not None
            action = request.form.get("action", "")
            if action == "open_claim":
                require_company_role("owner", "admin", "procurement")
                if not is_buyer:
                    abort(403)
                terms = (quote.warranty_terms or "").strip().casefold()
                if terms in ("tidak ada", "tidak ada garansi", "none", "n/a", "tidak dicantumkan"):
                    abort(409, description="Penawaran tidak mencantumkan garansi yang dapat diklaim.")
                if not can_open_claim:
                    abort(409, description="Klaim garansi dapat dibuka setelah barang diterima atau order diselesaikan.")
                category = request.form.get("category", "")
                if category not in ("defect", "performance", "missing_parts", "other"):
                    abort(400, description="Kategori klaim tidak valid.")
                try:
                    description = bounded_platform_text(request.form.get("description"), "Deskripsi", 5000)
                except ValueError as exc:
                    abort(400, description=str(exc))
                if not description or len(description) > 2000:
                    abort(400, description="Uraian klaim wajib diisi (maksimal 2.000 karakter).")
                claim = WarrantyClaim(order_id=order.id, buyer_company_id=order.buyer_company_id,
                    supplier_company_id=order.supplier_company_id, opened_by_user_id=current_user.id,
                    category=category, description=description, status="open")
                db.session.add(claim)
                db.session.flush()
                db.session.add(WarrantyClaimEvent(claim_id=claim.id, actor_user_id=current_user.id,
                    event_type="claim_opened", from_status=None, to_status="open",
                    note="Buyer mengajukan klaim melalui AlatHub."))
                db.session.add(AuditLog(actor_user_id=current_user.id, event="WARRANTY_CLAIM_OPENED",
                    object_type="warranty_claim", object_id=claim.id))
                notify_company(order.supplier_company_id, "Klaim garansi baru",
                    f"Buyer membuka klaim garansi pada order #{order.id}.",
                    url_for("order_warranty", order_id=order.id))
                enqueue_company_email(
                    order.supplier_company_id, f"warranty-opened:{claim.id}",
                    f"Klaim garansi baru pada order #{order.id}",
                    f"Buyer mengajukan klaim kategori {category} pada order #{order.id}.",
                    url_for("order_warranty", order_id=order.id),
                )
                db.session.commit()
                flash("Klaim garansi tercatat di AlatHub.")
                return redirect(url_for("order_warranty", order_id=order.id))
            claim_id = request.form.get("claim_id", type=int)
            claim = WarrantyClaim.query.filter_by(id=claim_id, order_id=order.id).with_for_update().first()
            if claim is None:
                abort(404)
            if action == "supplier_response":
                require_company_role("owner", "admin", "procurement", "staff")
                if not is_supplier or claim.status not in ("open", "under_review"):
                    abort(403)
                target = request.form.get("status", "")
                allowed = {"open": ("under_review",), "under_review": ("approved", "rejected")}
                if target not in allowed.get(claim.status, ()):
                    abort(409, description="Transisi status klaim tidak valid.")
            elif action == "buyer_confirm_resolution":
                require_company_role("owner", "admin", "procurement")
                if not is_buyer or claim.status != "approved":
                    abort(403)
                target = "resolved"
            else:
                abort(400, description="Aksi klaim tidak dikenal.")
            try:
                resolution = require_platform_safe_text(request.form.get("resolution", "").strip())
            except ValueError as exc:
                abort(400, description=str(exc))
            if not resolution or len(resolution) > 1000:
                abort(400, description="Tanggapan wajib diisi (maksimal 1.000 karakter).")
            previous = claim.status
            claim.status = target
            claim.resolution = resolution
            claim.updated_at = utcnow()
            if target == "resolved":
                claim.resolved_by_user_id = current_user.id
            db.session.add(WarrantyClaimEvent(claim_id=claim.id, actor_user_id=current_user.id,
                event_type="claim_status_changed", from_status=previous, to_status=target, note=resolution))
            db.session.add(AuditLog(actor_user_id=current_user.id, event="WARRANTY_CLAIM_STATUS_CHANGED",
                object_type="warranty_claim", object_id=claim.id, details=f"Klaim berubah dari {previous} menjadi {target}."))
            recipient = order.buyer_company_id if is_supplier else order.supplier_company_id
            notify_company(recipient, "Pembaruan klaim garansi",
                f"Klaim garansi order #{order.id} kini berstatus {target}.",
                url_for("order_warranty", order_id=order.id))
            enqueue_company_email(
                recipient, f"warranty-status:{claim.id}:{previous}:{target}",
                f"Pembaruan klaim garansi order #{order.id}",
                f"Klaim garansi #{claim.id} berubah dari {previous} menjadi {target}. Catatan: {resolution}",
                url_for("order_warranty", order_id=order.id),
            )
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                abort(409, description="Status klaim telah berubah. Muat ulang halaman.")
            flash("Pembaruan klaim garansi tersimpan.")
            return redirect(url_for("order_warranty", order_id=order.id))
        claim_ids = [claim.id for claim in claims]
        event_counts = dict(db.session.query(
            WarrantyClaimEvent.claim_id, func.count(WarrantyClaimEvent.id)
        ).filter(WarrantyClaimEvent.claim_id.in_(claim_ids))
         .group_by(WarrantyClaimEvent.claim_id).all()) if claim_ids else {}
        ranked_events = db.session.query(
            WarrantyClaimEvent.id.label("event_id"),
            func.row_number().over(
                partition_by=WarrantyClaimEvent.claim_id,
                order_by=(WarrantyClaimEvent.created_at.desc(), WarrantyClaimEvent.id.desc())
            ).label("event_rank")
        ).filter(WarrantyClaimEvent.claim_id.in_(claim_ids)).subquery() if claim_ids else None
        recent_events = (WarrantyClaimEvent.query.join(
            ranked_events, WarrantyClaimEvent.id == ranked_events.c.event_id
        ).filter(ranked_events.c.event_rank <= 10).order_by(
            WarrantyClaimEvent.claim_id.asc(), WarrantyClaimEvent.created_at.asc(),
            WarrantyClaimEvent.id.asc()
        ).all() if claim_ids else [])
        event_map = {claim.id: [] for claim in claims}
        for event in recent_events:
            event_map[event.claim_id].append(event)
        body = """
        <div class="panel"><h1>Klaim garansi / purna jual · Order #{{ order.id }}</h1>
        <p>Ketentuan pada penawaran: {{ quote.warranty_terms }}</p>
        {% for claim in claims %}<article class="item"><b>Klaim #{{ claim.id }} · {{ claim.category }} · {{ claim.status }}</b>
        <p>{{ claim.description }}</p><p>Tanggapan terakhir: {{ claim.resolution or 'Belum ada' }}</p>
        <small>Dibuat {{ claim.created_at }} · Diperbarui {{ claim.updated_at }}</small>
        {% if is_supplier and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and claim.status == 'open' %}
          <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input type="hidden" name="action" value="supplier_response"><input type="hidden" name="claim_id" value="{{ claim.id }}">
          <input type="hidden" name="status" value="under_review"><label>Catatan pemeriksaan</label>
          <textarea name="resolution" maxlength="1000" required></textarea><button>Mulai pemeriksaan</button></form>
        {% elif is_supplier and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and claim.status == 'under_review' %}
          <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input type="hidden" name="action" value="supplier_response"><input type="hidden" name="claim_id" value="{{ claim.id }}">
          <label>Keputusan supplier</label><select name="status"><option value="approved">Setujui klaim</option><option value="rejected">Tolak klaim</option></select>
          <label>Alasan / rencana tindak lanjut</label><textarea name="resolution" maxlength="1000" required></textarea><button>Kirim keputusan</button></form>
        {% elif is_buyer and current_user.company_role in ['owner', 'admin', 'procurement'] and claim.status == 'approved' %}
          <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input type="hidden" name="action" value="buyer_confirm_resolution"><input type="hidden" name="claim_id" value="{{ claim.id }}">
          <label>Konfirmasi hasil penyelesaian</label><textarea name="resolution" maxlength="1000" required></textarea>
          <button>Konfirmasi klaim selesai</button></form>
        {% elif is_supplier %}<p class="muted">Jabatan akun Anda hanya dapat melihat klaim garansi; tanggapan supplier dikelola Owner, Admin, Procurement, atau Staff.</p>
        {% endif %}
        <h3>Riwayat klaim</h3>
        {% if event_counts.get(claim.id, 0) > 10 %}<p class="muted">Menampilkan 10 riwayat terbaru dari {{ event_counts[claim.id] }}; seluruh riwayat tetap tersimpan.</p>
        {% elif event_counts.get(claim.id, 0) > 0 %}<p class="muted">Menampilkan {{ event_counts[claim.id] }} riwayat.</p>{% endif %}
        {% for event in event_map[claim.id] %}
          <p>{{ event.event_type }} · {{ event.from_status or '—' }} → {{ event.to_status }} · {{ event.created_at }}</p>
          <p>{{ event.note }}</p>
        {% endfor %}</article>
        {% else %}<p>Belum ada klaim garansi.</p>{% endfor %}
        {% if claims_total > 0 %}<p class="muted">Total {{ claims_total }} klaim · Halaman {{ page_number }} dari {{ claims_pages }}</p>
          <nav aria-label="Navigasi riwayat klaim">
          {% if page_number > 1 %}<a href="{{ url_for('order_warranty', order_id=order.id, page=page_number-1) }}">Klaim lebih baru</a>{% endif %}
          {% if page_number < claims_pages %}<a href="{{ url_for('order_warranty', order_id=order.id, page=page_number+1) }}">Klaim lebih lama</a>{% endif %}
          </nav>{% endif %}
        {% if is_buyer and current_user.company_role in ['owner', 'admin', 'procurement'] and can_open_claim and has_warranty %}
          <h2>Ajukan klaim baru</h2><form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input type="hidden" name="action" value="open_claim"><label>Kategori</label><select name="category">
          <option value="defect">Kerusakan / cacat</option><option value="performance">Kinerja tidak sesuai</option>
          <option value="missing_parts">Komponen kurang</option><option value="other">Lainnya</option></select>
          <label>Uraian masalah</label><textarea name="description" maxlength="2000" required></textarea>
          <button>Ajukan klaim melalui AlatHub</button></form>
        {% endif %}
        <p><a href="/orders/{{ order.id }}">Kembali ke order</a></p></div>
        """
        return page("Klaim Garansi", body, order=order, quote=quote, claims=claims,
            claims_total=claims_total, page_number=page_number, claims_pages=claims_pages,
            event_map=event_map, event_counts=event_counts, can_open_claim=can_open_claim,
            has_warranty=has_warranty, is_buyer=is_buyer, is_supplier=is_supplier)

    @app.get("/orders/<int:order_id>/deliveries")
    @login_required
    def order_deliveries(order_id):
        order = db.get_or_404(Order, order_id)
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not (is_buyer or is_supplier or current_user.role == "admin"):
            abort(404)
        is_finance = current_user.role != "admin" and current_user.company_role == "finance"
        if current_user.role != "admin":
            require_active_company_membership()
            # Finance may read delivery progress for payment reconciliation,
            # but private evidence metadata, receipt notes, and all mutations
            # remain restricted to operational company roles.
            require_company_role("owner", "admin", "procurement", "staff", "finance")
        # Keep a stable 24-row page so the last three records in a 27-row
        # history remain together on page two, matching the documented UI contract.
        page_size = 24
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        deliveries_query = OrderDelivery.query.filter_by(order_id=order.id)
        deliveries_total = deliveries_query.count()
        deliveries_pages = max(1, (deliveries_total + page_size - 1) // page_size)
        page_number = min(page_number, deliveries_pages)
        deliveries = deliveries_query.order_by(
            OrderDelivery.created_at.desc(), OrderDelivery.id.desc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        delivery_ids = [row.id for row in deliveries]
        events = (OrderDeliveryEvent.query.filter(
            OrderDeliveryEvent.delivery_id.in_(delivery_ids)
        ).order_by(OrderDeliveryEvent.created_at.asc(), OrderDeliveryEvent.id.asc()).all()
            if delivery_ids else [])
        receipts = {row.delivery_id: row for row in GoodsReceipt.query.filter(
            GoodsReceipt.order_id == order.id, GoodsReceipt.delivery_id.in_(delivery_ids)
        ).all()} if delivery_ids else {}
        evidence_rows = (DeliveryEvidence.query.filter(
            DeliveryEvidence.order_id == order.id,
            DeliveryEvidence.delivery_id.in_(delivery_ids)
        ).order_by(DeliveryEvidence.created_at.asc(), DeliveryEvidence.id.asc()).all()
            if delivery_ids else [])
        evidence_by_delivery = {}
        for evidence in evidence_rows:
            evidence_by_delivery.setdefault(evidence.delivery_id, []).append(evidence)
        body = """
        <div class="panel"><h1>Pengiriman & penerimaan · Order #{{ order.id }}</h1>
        <p>RFQ: {{ quote.rfq.title }} · Status order: {{ order.status }}</p>
        {% for delivery in deliveries %}
          <article class="item"><b>Pengiriman #{{ delivery.id }} · {{ delivery.status }}</b>
          <p>Ekspedisi/armada: {{ delivery.carrier }} · Referensi: {{ delivery.tracking_reference or '—' }}</p>
          <p>Estimasi tiba: {{ delivery.estimated_arrival or 'Belum ditentukan' }}</p>
          {% if is_supplier and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and delivery.status in ['prepared', 'in_transit'] and not receipts.get(delivery.id) %}
            <details><summary>Perbarui data pengiriman</summary>
            <form method="post" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/details">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <label>Ekspedisi / armada</label><input name="carrier" maxlength="100" value="{{ delivery.carrier }}" required>
            <label>Nomor surat jalan / referensi internal</label><input name="tracking_reference" maxlength="120" value="{{ delivery.tracking_reference }}">
            <label>Revisi estimasi tiba</label><input type="datetime-local" name="estimated_arrival" value="{{ delivery.estimated_arrival.strftime('%Y-%m-%dT%H:%M') if delivery.estimated_arrival else '' }}">
            <label>Alasan perubahan</label><input name="note" maxlength="500" required>
            <button>Simpan perubahan pengiriman</button></form></details>
          {% endif %}
          {% if not is_finance %}
            {% for evidence in evidence_by_delivery.get(delivery.id, []) %}
              <p><a href="{{ url_for('view_delivery_evidence', evidence_id=evidence.id) }}">Bukti {{ evidence.evidence_type }}: {{ evidence.original_name }}</a> · {{ evidence.size_bytes }} byte · {{ evidence.created_at }}</p>
            {% endfor %}
          {% endif %}
          {% if is_supplier and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and delivery.status in ['prepared', 'in_transit', 'delivered'] %}
            <form method="post" enctype="multipart/form-data" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/evidence" class="item">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <label>Jenis bukti</label><select name="evidence_type"><option value="dispatch">Surat jalan / dispatch</option><option value="arrival">Bukti barang tiba</option></select>
            <label>File JPG, PNG, atau PDF (maksimal 10 MB)</label><input type="file" name="evidence" accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf" required>
            <button>Unggah bukti pengiriman</button></form>
          {% endif %}
          {% if is_buyer and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and receipts.get(delivery.id) %}
            <form method="post" enctype="multipart/form-data" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/evidence" class="item">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <input type="hidden" name="evidence_type" value="receipt">
            <label>Bukti penerimaan / kondisi barang (JPG, PNG, PDF; maksimal 10 MB)</label><input type="file" name="evidence" accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf" required>
            <button>Unggah bukti penerimaan</button></form>
          {% endif %}
          {% if receipts.get(delivery.id) %}
            <p><b>Penerimaan: {{ receipts[delivery.id].receipt_status }}</b> · {{ receipts[delivery.id].received_at }}</p>
            {% if not is_finance %}<p>{{ receipts[delivery.id].notes }}</p>{% endif %}
          {% endif %}
          {% if is_supplier and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and not receipts.get(delivery.id) %}
            {% if delivery.status == 'prepared' %}
              <form method="post" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/status">
              <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
              <input type="hidden" name="status" value="in_transit"><label>Catatan dispatch (opsional)</label>
              <input name="note" maxlength="500"><button>Tandai dalam perjalanan</button></form>
            {% elif delivery.status == 'in_transit' %}
              <form method="post" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/status">
              <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
              <input type="hidden" name="status" value="delivered"><label>Catatan tiba (opsional)</label>
              <input name="note" maxlength="500"><button>Tandai telah tiba</button></form>
            {% endif %}
          {% endif %}
          {% if is_buyer and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and delivery.status == 'delivered' and not receipts.get(delivery.id) %}
            <form method="post" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/receipt">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <label>Hasil pemeriksaan</label><select name="receipt_status" required>
              <option value="accepted">Diterima sesuai</option><option value="partial">Diterima sebagian / ada kekurangan</option>
              <option value="rejected">Ditolak / tidak sesuai</option></select>
            <label>Catatan penerimaan</label><textarea name="notes" maxlength="1000" required></textarea>
            <button>Catat hasil penerimaan</button></form>
          {% elif is_buyer and current_user.company_role in ['owner', 'admin', 'procurement'] and delivery.status == 'delivered' and receipts.get(delivery.id) and receipts[delivery.id].receipt_status in ['partial', 'rejected'] %}
            <form method="post" action="/orders/{{ order.id }}/deliveries/{{ delivery.id }}/receipt" class="item">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <input type="hidden" name="receipt_status" value="accepted">
            <label>Catatan pemeriksaan ulang / tindak lanjut supplier</label>
            <textarea name="notes" maxlength="500" required></textarea>
            <button>Konfirmasi tindak lanjut dan terima barang</button></form>
          {% endif %}</article>
        {% else %}<p>Belum ada pengiriman yang dicatat.</p>{% endfor %}
        {% if is_supplier and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] and order.status in ['supplier_confirmed','in_progress'] %}
          <h2>Catat pengiriman baru</h2><form method="post" class="item">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <label>Ekspedisi / armada</label><input name="carrier" maxlength="100" required>
          <label>Nomor surat jalan / referensi internal (opsional)</label><input name="tracking_reference" maxlength="120">
          <label>Estimasi tiba</label><input type="datetime-local" name="estimated_arrival">
          <button>Buat catatan pengiriman</button></form>
        {% endif %}
        <p class="muted">Total {{ deliveries_total }} pengiriman · Halaman {{ page_number }} dari {{ deliveries_pages }}</p>
        {% if deliveries_pages > 1 %}<nav aria-label="Navigasi riwayat pengiriman">
          {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('order_deliveries', order_id=order.id, page=page_number-1) }}">Sebelumnya</a>{% endif %}
          {% if page_number < deliveries_pages %}<a class="btn" href="{{ url_for('order_deliveries', order_id=order.id, page=page_number+1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        <h2>Riwayat status pengiriman pada halaman ini</h2>
        {% for event in events %}<article class="item"><b>{{ event.event_type }}</b>
          <p>{{ event.from_status or '—' }} → {{ event.to_status }}{% if not is_finance %} · {{ event.note }}{% endif %}</p>
          <small>{{ event.created_at }}</small></article>
        {% else %}<p>Belum ada riwayat.</p>{% endfor %}
        <p><a href="/orders/{{ order.id }}">Kembali ke detail order</a></p></div>
        """
        return page("Pengiriman & Penerimaan", body, order=order,
            quote=db.session.get(Quote, order.quote_id), deliveries=deliveries,
            events=events, receipts=receipts, evidence_by_delivery=evidence_by_delivery,
            deliveries_total=deliveries_total, page_number=page_number,
            deliveries_pages=deliveries_pages, is_buyer=is_buyer, is_supplier=is_supplier,
            is_finance=is_finance)

    @app.post("/orders/<int:order_id>/deliveries")
    @role_required("supplier")
    @limiter.limit("30 per hour")
    @company_role_required("owner", "admin", "procurement", "staff")
    def create_order_delivery(order_id):
        # Serialize fulfillment writes with order cancellation/completion and
        # payment/refund transitions using the shared parent-order lock.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        if current_user.company_id != order.supplier_company_id:
            abort(404)
        supplier_company = Company.query.filter_by(
            id=order.supplier_company_id
        ).with_for_update().populate_existing().first_or_404()
        if supplier_company.verification_status != "verified":
            abort(404)
        if order.status not in ("supplier_confirmed", "in_progress"):
            abort(409, description="Supplier harus mengonfirmasi order sebelum membuat pengiriman.")
        carrier = request.form.get("carrier", "").strip()
        tracking = request.form.get("tracking_reference", "").strip()
        eta_raw = request.form.get("estimated_arrival", "").strip()
        try:
            carrier = bounded_platform_text(carrier, "Nama pengangkut", 120, required=True)
            tracking = bounded_platform_text(tracking, "Referensi pelacakan", 120) if tracking else ""
            eta = datetime.fromisoformat(eta_raw) if eta_raw else None
            if eta and eta.tzinfo is None:
                eta = eta.replace(tzinfo=timezone(timedelta(hours=7)))
            if eta:
                eta = eta.astimezone(timezone.utc)
        except (ValueError, TypeError):
            flash("Data pengiriman tidak valid atau mengandung kontak eksternal.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        if not 2 <= len(carrier) <= 100 or len(tracking) > 120 or (eta and eta <= utcnow()):
            flash("Nama ekspedisi, referensi, atau estimasi tiba tidak valid.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        delivery = OrderDelivery(order_id=order.id, carrier=carrier,
            tracking_reference=tracking, estimated_arrival=eta, status="prepared",
            created_by_user_id=current_user.id)
        db.session.add(delivery)
        db.session.flush()
        db.session.add(OrderDeliveryEvent(delivery_id=delivery.id,
            actor_user_id=current_user.id, event_type="delivery_created",
            from_status=None, to_status="prepared", note="Pengiriman disiapkan di AlatHub."))
        db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_DELIVERY_CREATED",
            object_type="order", object_id=order.id, details=f"Pengiriman #{delivery.id} disiapkan."))
        notify_company(order.buyer_company_id, "Pengiriman order disiapkan",
            f"Supplier menyiapkan pengiriman untuk order #{order.id}.",
            url_for("order_deliveries", order_id=order.id))
        db.session.commit()
        flash("Pengiriman berhasil dicatat.")
        return redirect(url_for("order_deliveries", order_id=order.id))

    @app.post("/orders/<int:order_id>/deliveries/<int:delivery_id>/evidence")
    @login_required
    def upload_delivery_evidence(order_id, delivery_id):
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        delivery = OrderDelivery.query.filter_by(id=delivery_id, order_id=order.id).with_for_update().populate_existing().first()
        if delivery is None:
            abort(404)
        is_supplier = current_user.company_id == order.supplier_company_id and current_user.role == "supplier"
        is_buyer = current_user.company_id == order.buyer_company_id and current_user.role == "buyer"
        if not (is_supplier or is_buyer):
            abort(404)
        require_active_company_membership()
        if is_supplier and Company.query.filter_by(
            id=order.supplier_company_id, verification_status="verified"
        ).first() is None:
            abort(404)
        if order.status in {"completed", "cancelled"}:
            abort(409, description="Bukti pengiriman/penerimaan tidak dapat ditambahkan setelah order selesai atau dibatalkan.")
        if current_user.company_role not in ("owner", "admin", "procurement", "staff"):
            abort(403)
        evidence_type = request.form.get("evidence_type", "").strip()
        allowed = ({"dispatch", "arrival"} if is_supplier else {"receipt"})
        if evidence_type not in allowed:
            abort(400, description="Jenis bukti tidak sesuai dengan peran perusahaan.")
        if is_supplier and delivery.status not in ("prepared", "in_transit", "delivered"):
            abort(409)
        if is_buyer and not GoodsReceipt.query.filter_by(
            order_id=order.id, delivery_id=delivery.id
        ).first():
            abort(409, description="Bukti penerimaan hanya dapat diunggah setelah hasil penerimaan dicatat.")
        upload = request.files.get("evidence")
        if upload is None or not upload.filename:
            abort(400, description="Pilih file bukti terlebih dahulu.")
        try:
            filename = safe_upload_filename(upload.filename, "Nama file bukti")
        except ValueError as exc:
            abort(400, description=str(exc))
        extension = Path(filename).suffix.lower()
        raw = upload.stream.read(10 * 1024 * 1024 + 1)
        if not raw or len(raw) > 10 * 1024 * 1024:
            abort(400, description="Ukuran bukti wajib 1 byte hingga 10 MB.")
        signatures = {
            ".jpg": (raw.startswith(b"\xff\xd8\xff"), "image/jpeg"),
            ".jpeg": (raw.startswith(b"\xff\xd8\xff"), "image/jpeg"),
            ".png": (raw.startswith(b"\x89PNG\r\n\x1a\n"), "image/png"),
            ".pdf": (raw.startswith(b"%PDF-"), "application/pdf"),
        }
        valid = signatures.get(extension)
        if not valid or not valid[0]:
            abort(400, description="Format atau isi file tidak valid. Gunakan JPG, PNG, atau PDF.")
        try:
            scan_upload(raw, app.config)
        except ValueError as exc:
            abort(400, description=str(exc))
        except RuntimeError as exc:
            abort(503, description=str(exc))
        storage_name = secrets.token_hex(24) + extension
        storage_write_attempted = False
        try:
            storage_write_attempted = True
            save_private_file(storage_name, raw, app.config)
            evidence = DeliveryEvidence(delivery_id=delivery.id, order_id=order.id,
                uploaded_by_user_id=current_user.id, evidence_type=evidence_type,
                storage_name=storage_name, original_name=filename[:255] or ("bukti" + extension),
                content_type=valid[1], size_bytes=len(raw))
            db.session.add(evidence)
            db.session.add(OrderDeliveryEvent(delivery_id=delivery.id,
                actor_user_id=current_user.id, event_type="evidence_uploaded",
                from_status=delivery.status, to_status=delivery.status,
                note=f"Bukti {evidence_type} diunggah."))
            db.session.add(AuditLog(actor_user_id=current_user.id,
                event="ORDER_DELIVERY_EVIDENCE_UPLOADED", object_type="order",
                object_id=order.id, details=f"Bukti {evidence_type} untuk pengiriman #{delivery.id}."))
            other_company = order.buyer_company_id if is_supplier else order.supplier_company_id
            notify_company(other_company, "Bukti pengiriman diperbarui",
                f"Bukti {evidence_type} untuk order #{order.id} telah diunggah.",
                url_for("order_deliveries", order_id=order.id))
            db.session.commit()
        except Exception:
            db.session.rollback()
            if storage_write_attempted:
                try:
                    delete_private_file(storage_name, app.config)
                except Exception:
                    app.logger.exception("Gagal membersihkan bukti pengiriman yang gagal disimpan.")
            raise
        flash("Bukti pengiriman berhasil diunggah.")
        return redirect(url_for("order_deliveries", order_id=order.id))

    @app.get("/delivery-evidence/<int:evidence_id>")
    @login_required
    def view_delivery_evidence(evidence_id):
        evidence = db.get_or_404(DeliveryEvidence, evidence_id)
        order = db.get_or_404(Order, evidence.order_id)
        # The evidence row carries both delivery_id and order_id. Validate the
        # relationship before authorizing against order_id; otherwise a malformed
        # cross-order association could expose another order's private evidence.
        if OrderDelivery.query.filter_by(
            id=evidence.delivery_id, order_id=order.id
        ).first() is None:
            abort(404)
        if current_user.role != "admin":
            is_buyer_member = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
            is_supplier_member = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
            if not (is_buyer_member or is_supplier_member):
                abort(404)
            require_active_company_membership()
            if is_supplier_member and Company.query.filter_by(
                id=order.supplier_company_id, verification_status="verified"
            ).first() is None:
                abort(404)
            # Delivery evidence follows the upload policy: operational files
            # are limited to owner/admin/procurement/staff, not finance-only.
            require_company_role("owner", "admin", "procurement", "staff")
        try:
            raw = read_private_file(evidence.storage_name, app.config)
        except FileNotFoundError:
            abort(404)
        response = send_file(BytesIO(raw), mimetype=evidence.content_type,
            download_name=evidence.original_name, as_attachment=True, max_age=0)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response

    @app.post("/orders/<int:order_id>/deliveries/<int:delivery_id>/details")
    @role_required("supplier")
    @company_role_required("owner", "admin", "procurement", "staff")
    def update_order_delivery_details(order_id, delivery_id):
        # Lock order then delivery, matching every other fulfillment mutation.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        delivery = OrderDelivery.query.filter_by(id=delivery_id, order_id=order.id).with_for_update().populate_existing().first()
        if current_user.company_id != order.supplier_company_id:
            abort(404)
        if delivery is None:
            abort(404)
        supplier_company = Company.query.filter_by(
            id=order.supplier_company_id
        ).with_for_update().populate_existing().first_or_404()
        if supplier_company.verification_status != "verified":
            abort(404)
        if delivery.status not in ("prepared", "in_transit") or GoodsReceipt.query.filter_by(delivery_id=delivery.id).first():
            abort(409, description="Data pengiriman tidak dapat diubah setelah barang tiba atau penerimaan dicatat.")
        carrier = request.form.get("carrier", "").strip()
        tracking = request.form.get("tracking_reference", "").strip()
        eta_raw = request.form.get("estimated_arrival", "").strip()
        note = request.form.get("note", "").strip()
        try:
            carrier = bounded_platform_text(carrier, "Nama pengangkut", 120, required=True)
            tracking = bounded_platform_text(tracking, "Referensi pelacakan", 120) if tracking else ""
            note = bounded_platform_text(note, "Alasan perubahan", 500, required=True)
            eta = datetime.fromisoformat(eta_raw) if eta_raw else None
            if eta and eta.tzinfo is None:
                eta = eta.replace(tzinfo=timezone(timedelta(hours=7)))
            if eta:
                eta = eta.astimezone(timezone.utc)
        except (ValueError, TypeError):
            flash("Data pengiriman tidak valid atau mengandung kontak eksternal.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        if not 2 <= len(carrier) <= 100 or len(tracking) > 120 or not note or (eta and eta <= utcnow()):
            flash("Ekspedisi, referensi, alasan, atau estimasi tiba tidak valid.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        previous = (delivery.carrier, delivery.tracking_reference, delivery.estimated_arrival)
        updated = (carrier, tracking, eta)
        if previous == updated:
            flash("Tidak ada perubahan data pengiriman.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        delivery.carrier = carrier
        delivery.tracking_reference = tracking
        delivery.estimated_arrival = eta
        delivery.updated_at = utcnow()
        db.session.add(OrderDeliveryEvent(delivery_id=delivery.id,
            actor_user_id=current_user.id, event_type="delivery_details_updated",
            from_status=delivery.status, to_status=delivery.status, note=note))
        db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_DELIVERY_DETAILS_UPDATED",
            object_type="order", object_id=order.id, details=f"Data pengiriman #{delivery.id} diperbarui."))
        notify_company(order.buyer_company_id, "Data pengiriman diperbarui",
            f"Supplier memperbarui ekspedisi, referensi, atau estimasi tiba untuk order #{order.id}.",
            url_for("order_deliveries", order_id=order.id))
        db.session.commit()
        flash("Data pengiriman berhasil diperbarui dan buyer telah diberi notifikasi.")
        return redirect(url_for("order_deliveries", order_id=order.id))

    @app.post("/orders/<int:order_id>/deliveries/<int:delivery_id>/status")
    @role_required("supplier")
    @limiter.limit("30 per hour")
    @company_role_required("owner", "admin", "procurement", "staff")
    def update_order_delivery_status(order_id, delivery_id):
        # Always lock parent order before delivery rows; receipt and lifecycle
        # routes use this same order to prevent conflicting fulfillment writes.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        delivery = OrderDelivery.query.filter_by(id=delivery_id, order_id=order.id).with_for_update().populate_existing().first()
        if current_user.company_id != order.supplier_company_id:
            abort(404)
        if delivery is None:
            abort(404)
        supplier_company = Company.query.filter_by(
            id=order.supplier_company_id
        ).with_for_update().populate_existing().first_or_404()
        if supplier_company.verification_status != "verified":
            abort(404)
        if GoodsReceipt.query.filter_by(delivery_id=delivery.id).first():
            abort(409, description="Status pengiriman terkunci setelah penerimaan dicatat.")
        requested = request.form.get("status", "")
        transitions = {"prepared": "in_transit", "in_transit": "delivered"}
        if transitions.get(delivery.status) != requested:
            abort(409, description="Perubahan status pengiriman tidak valid.")
        if requested in ("in_transit", "delivered"):
            verified_payments = PaymentRecord.query.filter_by(
                order_id=order.id, status="verified"
            ).order_by(PaymentRecord.id.asc()).all()
            verified_payment_ids = [row.id for row in verified_payments]
            refund_totals = dict(
                db.session.query(
                    PaymentRefund.payment_id,
                    func.coalesce(func.sum(PaymentRefund.amount), 0),
                ).filter(PaymentRefund.payment_id.in_(verified_payment_ids))
                .group_by(PaymentRefund.payment_id).all()
            ) if verified_payment_ids else {}
            provider_adjustments = PaymentProviderAdjustment.query.filter(
                PaymentProviderAdjustment.payment_id.in_(verified_payment_ids)
            ).all() if verified_payment_ids else []
            pending_adjustments = [row for row in provider_adjustments if row.status != "reconciled"]
            if pending_adjustments:
                abort(409, description="Pemenuhan diblokir: ada penyesuaian refund/chargeback Midtrans yang belum direkonsiliasi admin.")
            for provider_adjustment in provider_adjustments:
                if provider_adjustment.amount is None or provider_adjustment.currency != "IDR":
                    abort(409, description="Ledger penyesuaian Midtrans tidak lengkap; pemenuhan diblokir sampai nominal diverifikasi.")
                refund_totals[provider_adjustment.payment_id] = (
                    Decimal(str(refund_totals.get(provider_adjustment.payment_id, 0)))
                    + Decimal(str(provider_adjustment.amount))
                )
            active_verified_payments = []
            partial_refund_on_active_receipt = False
            for verified_payment in verified_payments:
                refunded_total = Decimal(str(refund_totals.get(verified_payment.id, 0)))
                payment_total = Decimal(str(verified_payment.amount))
                if refunded_total < payment_total:
                    active_verified_payments.append(verified_payment)
                    if refunded_total > 0:
                        partial_refund_on_active_receipt = True
            if not active_verified_payments:
                abort(409, description="Pengiriman memerlukan satu pembayaran terverifikasi dengan saldo dana yang belum direfund.")
            if len(active_verified_payments) > 1:
                abort(409, description="Pengiriman diblokir karena masih ada lebih dari satu penerimaan terverifikasi dengan saldo dana. Admin harus menyelesaikan rekonsiliasi pembayaran ganda.")
            if partial_refund_on_active_receipt:
                abort(409, description="Pengiriman tidak dapat dilanjutkan setelah refund sebagian dicatat pada pembayaran yang masih memiliki saldo. Admin harus menyelesaikan penanganan sengketa dan status pembayaran terlebih dahulu.")
        note = request.form.get("note", "").strip()
        try:
            note = bounded_platform_text(note, "Catatan pengiriman", 1000) if note else ""
        except ValueError:
            flash("Catatan tidak boleh berisi kontak pribadi atau tautan eksternal.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        previous = delivery.status
        delivery.status = requested
        delivery.updated_at = utcnow()
        db.session.add(OrderDeliveryEvent(delivery_id=delivery.id,
            actor_user_id=current_user.id, event_type="delivery_status_changed",
            from_status=previous, to_status=requested, note=note))
        db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_DELIVERY_STATUS_CHANGED",
            object_type="order", object_id=order.id,
            details=f"Pengiriman #{delivery.id}: {previous} menjadi {requested}."))
        notify_company(order.buyer_company_id, "Status pengiriman diperbarui",
            f"Pengiriman order #{order.id} kini berstatus {requested}.",
            url_for("order_deliveries", order_id=order.id))
        db.session.commit()
        flash("Status pengiriman diperbarui.")
        return redirect(url_for("order_deliveries", order_id=order.id))

    @app.post("/orders/<int:order_id>/deliveries/<int:delivery_id>/receipt")
    @role_required("buyer")
    @limiter.limit("20 per hour")
    @company_role_required("owner", "admin", "procurement", "staff")
    def record_goods_receipt(order_id, delivery_id):
        # Parent order first, then delivery: duplicate receipts and order
        # cancellation/completion must serialize on the same order row.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        delivery = OrderDelivery.query.filter_by(id=delivery_id, order_id=order.id).with_for_update().populate_existing().first()
        if current_user.company_id != order.buyer_company_id:
            abort(404)
        if delivery is None:
            abort(404)
        buyer_company = Company.query.filter_by(
            id=order.buyer_company_id
        ).with_for_update().populate_existing().first_or_404()
        if buyer_company.verification_status != "verified":
            abort(409, description="Perusahaan buyer harus terverifikasi untuk mencatat penerimaan barang.")
        if order.status in {"completed", "cancelled"}:
            abort(409, description="Penerimaan barang tidak dapat dicatat setelah order selesai atau dibatalkan.")
        if delivery.status != "delivered":
            abort(409, description="Buyer hanya dapat mencatat penerimaan setelah supplier menandai barang tiba.")
        receipt = GoodsReceipt.query.filter_by(
            delivery_id=delivery.id
        ).with_for_update().populate_existing().first()
        if receipt is not None and receipt.order_id != order.id:
            abort(409, description="Catatan penerimaan tidak cocok dengan order pengiriman.")
        receipt_status = request.form.get("receipt_status", "")
        if receipt_status not in ("accepted", "partial", "rejected"):
            abort(400, description="Status penerimaan tidak valid.")
        notes = request.form.get("notes", "").strip()
        try:
            notes = bounded_platform_text(
                notes, "Catatan tindak lanjut" if receipt else "Catatan penerimaan",
                500 if receipt else 1000, required=True
            )
        except ValueError as exc:
            flash(str(exc))
            return redirect(url_for("order_deliveries", order_id=order.id))
        if not notes:
            flash("Catatan penerimaan wajib diisi.")
            return redirect(url_for("order_deliveries", order_id=order.id))
        if receipt is not None:
            # Partial/rejected receipts must not permanently dead-end an order.
            # Only buyer management/procurement may confirm a documented
            # follow-up; the original receipt remains visible and the amendment
            # is retained in the delivery timeline and audit log.
            require_company_role("owner", "admin", "procurement")
            if receipt.receipt_status not in ("partial", "rejected") or receipt_status != "accepted":
                abort(409, description="Catatan penerimaan hanya dapat ditindaklanjuti satu kali setelah hasil sebagian/ditolak.")
            previous_receipt_status = receipt.receipt_status
            receipt.receipt_status = "accepted"
            db.session.add(OrderDeliveryEvent(
                delivery_id=delivery.id, actor_user_id=current_user.id,
                event_type="goods_receipt_reassessed",
                from_status=previous_receipt_status, to_status="accepted",
                note=f"Buyer mengonfirmasi tindak lanjut supplier: {notes}"[:500],
            ))
            db.session.add(AuditLog(
                actor_user_id=current_user.id, event="GOODS_RECEIPT_REASSESSED",
                object_type="order", object_id=order.id,
                details=f"Pengiriman #{delivery.id}: {previous_receipt_status} menjadi accepted setelah pemeriksaan ulang.",
            ))
            notify_company(
                order.supplier_company_id, "Tindak lanjut penerimaan dikonfirmasi",
                f"Buyer mengonfirmasi tindak lanjut untuk pengiriman #{delivery.id} pada order #{order.id}.",
                url_for("order_deliveries", order_id=order.id),
            )
        else:
            receipt = GoodsReceipt(delivery_id=delivery.id, order_id=order.id,
                buyer_company_id=order.buyer_company_id, supplier_company_id=order.supplier_company_id,
                received_by_user_id=current_user.id, receipt_status=receipt_status, notes=notes)
            db.session.add(receipt)
            db.session.add(OrderDeliveryEvent(delivery_id=delivery.id,
                actor_user_id=current_user.id, event_type="goods_receipt_recorded",
                from_status="delivered", to_status="received",
                note=f"Hasil pemeriksaan: {receipt_status}."))
            db.session.add(AuditLog(actor_user_id=current_user.id, event="GOODS_RECEIPT_RECORDED",
                object_type="order", object_id=order.id,
                details=f"Pengiriman #{delivery.id}; hasil penerimaan: {receipt_status}."))
            notify_company(order.supplier_company_id, "Buyer mencatat penerimaan barang",
                f"Buyer mencatat hasil penerimaan untuk order #{order.id}: {receipt_status}.",
                url_for("order_deliveries", order_id=order.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, description="Hasil penerimaan untuk pengiriman ini sudah dicatat oleh pengguna lain.")
        flash("Hasil penerimaan barang berhasil dicatat.")
        return redirect(url_for("order_deliveries", order_id=order.id))

    @app.get("/orders/<int:order_id>")
    @login_required
    def order_detail(order_id):
        order = db.get_or_404(Order, order_id)
        if current_user.role != "admin":
            is_buyer_member = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
            is_supplier_member = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
            if not (is_buyer_member or is_supplier_member):
                abort(404)
            require_active_company_membership()
        quote = db.session.get(Quote, order.quote_id)
        timeline_query = AuditLog.query.filter_by(object_type="order", object_id=order.id)
        timeline_page_size = 25
        timeline_page = max(1, request.args.get("timeline_page", 1, type=int) or 1)
        total_timeline = timeline_query.count()
        total_timeline_pages = max(1, (total_timeline + timeline_page_size - 1) // timeline_page_size)
        timeline_page = min(timeline_page, total_timeline_pages)
        timeline = timeline_query.order_by(
            AuditLog.created_at.asc(), AuditLog.id.asc()
        ).offset((timeline_page - 1) * timeline_page_size).limit(timeline_page_size).all()

        update_query = OrderUpdate.query.filter_by(order_id=order.id)
        update_page_size = 25
        update_page = max(1, request.args.get("update_page", 1, type=int) or 1)
        total_updates = update_query.count()
        total_update_pages = max(1, (total_updates + update_page_size - 1) // update_page_size)
        update_page = min(update_page, total_update_pages)
        updates = update_query.order_by(
            OrderUpdate.created_at.desc(), OrderUpdate.id.desc()
        ).offset((update_page - 1) * update_page_size).limit(update_page_size).all()

        document_query = OrderDocument.query.filter_by(order_id=order.id)
        if current_user.role != "admin" and current_user.company_role == "finance":
            document_query = document_query.filter(
                func.lower(OrderDocument.document_type).in_(FINANCE_ORDER_DOCUMENT_TYPES)
            )
        document_page_size = 25
        document_page = max(1, request.args.get("document_page", 1, type=int) or 1)
        total_documents = document_query.count()
        total_document_pages = max(1, (total_documents + document_page_size - 1) // document_page_size)
        document_page = min(document_page, total_document_pages)
        documents = document_query.order_by(
            OrderDocument.created_at.desc(), OrderDocument.id.desc()
        ).offset((document_page - 1) * document_page_size).limit(document_page_size).all()
        message_query = OrderMessage.query.filter_by(order_id=order.id)
        # Finance members can review payment records and financial documents,
        # but order conversations may contain operational details and are not
        # part of the finance workspace (consistent with RFQ message access).
        if current_user.role != "admin" and current_user.company_role == "finance":
            message_query = message_query.filter(db.false())
        message_page_size = 25
        message_page = max(1, request.args.get("message_page", 1, type=int) or 1)
        total_messages = message_query.count()
        total_message_pages = max(1, (total_messages + message_page_size - 1) // message_page_size)
        message_page = min(message_page, total_message_pages)
        messages = message_query.order_by(
            OrderMessage.created_at.asc(), OrderMessage.id.asc()
        ).offset((message_page - 1) * message_page_size).limit(message_page_size).all()
        payment_query = PaymentRecord.query.filter_by(order_id=order.id)
        payment_page_size = 25
        payment_page = max(1, request.args.get("payment_page", 1, type=int) or 1)
        total_payments = payment_query.count()
        total_payment_pages = max(1, (total_payments + payment_page_size - 1) // payment_page_size)
        payment_page = min(payment_page, total_payment_pages)
        payments = payment_query.order_by(
            PaymentRecord.created_at.desc(), PaymentRecord.id.desc()
        ).offset((payment_page - 1) * payment_page_size).limit(payment_page_size).all()

        refund_query = PaymentRefund.query.join(PaymentRecord).filter(PaymentRecord.order_id == order.id)
        refund_page_size = 25
        refund_page = max(1, request.args.get("refund_page", 1, type=int) or 1)
        total_refunds = refund_query.count()
        total_refund_pages = max(1, (total_refunds + refund_page_size - 1) // refund_page_size)
        refund_page = min(refund_page, total_refund_pages)
        refunds = refund_query.order_by(
            PaymentRefund.created_at.desc(), PaymentRefund.id.desc()
        ).offset((refund_page - 1) * refund_page_size).limit(refund_page_size).all()

        payment_summaries = {}
        refunded_payment_summaries = []
        # Keep a compact cross-page index of receipts with recorded refunds.
        # This ensures a partial refund remains visible even when its original
        # payment has moved to an older page of the payment ledger.
        refunded_payment_rows = db.session.query(
            PaymentRecord, func.sum(PaymentRefund.amount)
        ).join(PaymentRefund, PaymentRefund.payment_id == PaymentRecord.id).filter(
            PaymentRecord.order_id == order.id
        ).group_by(PaymentRecord.id).order_by(
            PaymentRecord.created_at.desc(), PaymentRecord.id.desc()
        ).all()
        for refunded_payment, refunded_amount in refunded_payment_rows:
            refunded_summary = summarize_payment_state(
                refunded_payment.amount, refunded_amount or Decimal("0.00"),
                refunded_payment.status
            )
            refunded_payment_summaries.append({
                "payment": refunded_payment, "summary": refunded_summary
            })
        visible_payment_ids = [payment_row.id for payment_row in payments]
        # Payment summaries must use the complete order ledger, not only the
        # current payment-history page. Otherwise a refund on an older receipt
        # disappears when the user browses the newest page.
        refunded_totals = {}
        if visible_payment_ids:
            refunded_totals = dict(
                db.session.query(PaymentRefund.payment_id, func.sum(PaymentRefund.amount))
                .join(PaymentRecord, PaymentRecord.id == PaymentRefund.payment_id)
                .filter(PaymentRecord.order_id == order.id)
                .group_by(PaymentRefund.payment_id)
                .all()
            )
        for payment_row in payments:
            payment_summaries[payment_row.id] = summarize_payment_state(
                payment_row.amount,
                refunded_totals.get(payment_row.id) or Decimal("0.00"),
                payment_row.status
            )
        body = """
        <div class="panel"><h1>Order #{{ order.id }}</h1>
        <p>Status: {{ order.status }}</p><p>RFQ: {{ quote.rfq.title }}</p>
        {% if current_user.role == 'admin' or (current_user.role == 'supplier' and current_user.company_id == order.supplier_company_id) %}
        {% if commission %}<p>Komisi AlatHub: Rp {{ commission.commission_amount }} · {{ commission.status }} (tarif snapshot {{ '%.2f'|format(commission.rate_bps / 100) }}%) · <a href="{{ url_for('supplier_commission_invoice', ledger_id=commission.id) }}">Lihat tagihan</a></p>{% endif %}
        {% endif %}
        <p><a class="btn" href="/orders/{{ order.id }}/invoice">Buka proforma invoice</a></p>
        {% if current_user.role != 'admin' %}
        <p><a class="btn" href="/orders/{{ order.id }}/deliveries">Kelola pengiriman & penerimaan barang</a></p>
        <p><a class="btn" href="/orders/{{ order.id }}/warranty">Kelola klaim garansi / purna jual</a></p>
        {% endif %}
        {% if payments %}<h2>Riwayat pembayaran</h2>
        {% for payment_row in payments %}{% set summary = payment_summaries[payment_row.id] %}
        <article class="item"><b>Pembayaran #{{ payment_row.id }} · {{ summary.effective_status }}</b>
        <p>Catatan bruto: {{ payment_row.status }} · Metode: {{ payment_row.method }} · Referensi: {{ payment_row.transaction_reference }}</p>
        <p>Nominal bruto: Rp {{ '%.2f'|format(summary.gross) }} · Refund tercatat: Rp {{ '%.2f'|format(summary.refunded) }} · Dana bersih: Rp {{ '%.2f'|format(summary.net) }} (Rp {{ '%.2f'|format(summary.net / 1000) }} ribu) · Sisa refund: Rp {{ '%.2f'|format(summary.remaining_refundable) }}</p>
        {% if summary.refund_overrun %}<p class="warning">PERINGATAN: total refund melebihi nominal pembayaran. Perlu audit admin.</p>{% endif %}
        </article>{% endfor %}
        <p>{{ total_payments }} pembayaran · Halaman {{ payment_page }} dari {{ total_payment_pages }}.</p>
        {% if total_payment_pages > 1 %}<nav aria-label="Navigasi pembayaran">
        {% if payment_page > 1 %}<a class="btn secondary" href="{{ url_for('order_detail', order_id=order.id, payment_page=payment_page - 1) }}">Pembayaran lebih lama</a>{% endif %}
        {% if payment_page < total_payment_pages %}<a class="btn" href="{{ url_for('order_detail', order_id=order.id, payment_page=payment_page + 1) }}">Pembayaran lebih baru</a>{% endif %}
        </nav>{% endif %}{% endif %}
        {% if refunded_payment_summaries %}<h3>Ringkasan pembayaran yang telah direfund</h3>
        {% for row in refunded_payment_summaries %}<p>Pembayaran #{{ row.payment.id }} · Refund tercatat: {{ '%.2f'|format(row.summary.refunded) }} · Dana bersih: {{ '%.2f'|format(row.summary.net) }}</p>{% endfor %}
        {% endif %}
        {% if current_user.company_role != 'finance' and inventory_reservations %}<h2>Reservasi stok spare part</h2>
        {% for reservation in inventory_reservations %}<article class="item"><b>{{ reservation.listing.title if reservation.listing else 'Listing #' ~ reservation.listing_id }}</b> · {{ reservation.quantity }} unit · {{ reservation.status }}{% if reservation.status == 'reserved' and reservation.expires_at %} · Batas pembayaran {{ reservation.expires_at }}{% endif %}</article>{% endfor %}
        <p class="muted">Stok dikurangi saat penawaran diterima menjadi order, dikembalikan jika order dibatalkan atau belum dibayar dalam 24 jam, dan difinalisasi saat order selesai. Reservasi tidak kedaluwarsa selama pembayaran sudah diajukan dan menunggu verifikasi.</p>{% endif %}
        {% if refunds %}<h2>Riwayat refund tercatat</h2>
        {% for refund in refunds %}<article class="item"><b>Refund pembayaran #{{ refund.payment_id }} · Rp {{ refund.amount }}</b> · Referensi transfer {{ refund.transaction_reference }} · {{ refund.created_at }}<p>{{ refund.admin_note }}</p></article>{% endfor %}
        <p>{{ total_refunds }} refund · Halaman {{ refund_page }} dari {{ total_refund_pages }}.</p>
        {% if total_refund_pages > 1 %}<nav aria-label="Navigasi refund">
        {% if refund_page > 1 %}<a class="btn secondary" href="{{ url_for('order_detail', order_id=order.id, refund_page=refund_page - 1) }}">Refund lebih lama</a>{% endif %}
        {% if refund_page < total_refund_pages %}<a class="btn" href="{{ url_for('order_detail', order_id=order.id, refund_page=refund_page + 1) }}">Refund lebih baru</a>{% endif %}
        </nav>{% endif %}
        {% endif %}
        {% if current_user.role == 'buyer' and current_user.company_role in ['owner', 'admin', 'finance'] and not payment_locked and order.status != 'cancelled' %}
        {% if midtrans_enabled %}<form method="post" action="/orders/{{ order.id }}/payments/midtrans" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <p>Checkout online melalui Midtrans.</p>
        <button>Bayar online via Midtrans</button></form>{% endif %}
        <form method="post" action="/orders/{{ order.id }}/payments" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Referensi transfer bank (unggah dokumen bertipe persis “Bukti transfer” pada bagian dokumen order terlebih dahulu)</label>
        <input name="transaction_reference" maxlength="120" required>
        <button>Kirim konfirmasi pembayaran untuk diverifikasi</button></form>{% endif %}
        <p>Ketentuan garansi / purna jual: {{ quote.warranty_terms }}</p>
        <h2>Rincian item order</h2><div style="overflow-x:auto"><table><thead><tr><th>Item</th><th>Kuantitas</th><th>Harga satuan</th><th>Jumlah</th></tr></thead><tbody>
        {% for line in order.items %}<tr><td>{{ line.description }}</td><td>{{ line.quantity }} {{ line.unit }}</td><td>Rp {{ line.unit_price }}</td><td>Rp {{ line.line_total }}</td></tr>{% endfor %}
        </tbody></table></div>
        <p>Subtotal item: Rp {{ quote_items_subtotal(quote) }}</p>
        <p>Estimasi total penawaran termasuk pajak dan mobilisasi: Rp {{ quote_items_subtotal(quote) + quote.tax_amount + quote.delivery_charge }}</p>
        <p>Pajak: Rp {{ quote.tax_amount }} · Mobilisasi/pengiriman: Rp {{ quote.delivery_charge }}</p>
        <p>Supplier: {{ quote.supplier_company.name }}</p><p>Buyer: {{ quote.rfq.buyer_company.name }}</p>
        {% if current_user.role == 'admin' or current_user.company_role != 'finance' %}
        <h2>Percakapan order di AlatHub</h2>
        {% for message in messages %}<article class="item"><b>{{ current_user.role != 'admin' and message.sender_company_id == current_user.company_id and 'Anda' or 'Mitra transaksi' }}</b>
        <p>{{ message.body }}</p><small>{{ message.created_at }}</small></article>{% else %}<p>Belum ada percakapan order.</p>{% endfor %}
        <p>{{ total_messages }} pesan · Halaman {{ message_page }} dari {{ total_message_pages }}.</p>
        {% if total_message_pages > 1 %}<nav aria-label="Navigasi percakapan order">
        {% if message_page > 1 %}<a class="btn secondary" href="{{ url_for('order_detail', order_id=order.id, message_page=message_page - 1) }}">Pesan lebih lama</a>{% endif %}
        {% if message_page < total_message_pages %}<a class="btn" href="{{ url_for('order_detail', order_id=order.id, message_page=message_page + 1) }}">Pesan lebih baru</a>{% endif %}
        </nav>{% endif %}
        {% if current_user.role != 'admin' and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] %}<form method="post" action="/orders/{{ order.id }}/messages" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Kirim pesan kepada mitra transaksi (kontak eksternal dan tautan dibatasi)</label>
        <textarea name="body" maxlength="2000" required></textarea><button>Kirim pesan melalui AlatHub</button></form>{% endif %}
        {% endif %}
        {% if current_user.company_role != 'finance' %}<h2>Riwayat aktivitas order</h2>{% for event in timeline %}<article class="item"><b>{{ event.event }}</b><p>{{ event.details or 'Aktivitas tercatat di AlatHub.' }}</p><small>{{ event.created_at }}</small></article>{% else %}<p>Belum ada aktivitas.</p>{% endfor %}
        <p>{{ total_timeline }} aktivitas · Halaman {{ timeline_page }} dari {{ total_timeline_pages }}.</p>
        {% if total_timeline_pages > 1 %}<nav aria-label="Navigasi aktivitas order">
        {% if timeline_page > 1 %}<a class="btn secondary" href="{{ url_for('order_detail', order_id=order.id, timeline_page=timeline_page - 1) }}">Aktivitas lebih lama</a>{% endif %}
        {% if timeline_page < total_timeline_pages %}<a class="btn" href="{{ url_for('order_detail', order_id=order.id, timeline_page=timeline_page + 1) }}">Aktivitas lebih baru</a>{% endif %}
        </nav>{% endif %}
        {% endif %}
        <h2>Dokumen order (akses terbatas)</h2>
        {% for doc in documents %}<article class="item"><b>{{ doc.original_name }}</b> · {{ doc.document_type }} · {{ doc.size_bytes }} byte
        <a href="/orders/{{ order.id }}/documents/{{ doc.id }}">Lihat / unduh</a> · {{ doc.created_at }}</article>{% else %}<p>Belum ada dokumen order.</p>{% endfor %}
        <p>{{ total_documents }} dokumen · Halaman {{ document_page }} dari {{ total_document_pages }}.</p>
        {% if total_document_pages > 1 %}<nav aria-label="Navigasi dokumen order">
        {% if document_page > 1 %}<a class="btn secondary" href="{{ url_for('order_detail', order_id=order.id, document_page=document_page - 1) }}">Dokumen berikutnya yang lebih lama</a>{% endif %}
        {% if document_page < total_document_pages %}<a class="btn" href="{{ url_for('order_detail', order_id=order.id, document_page=document_page + 1) }}">Dokumen lebih baru</a>{% endif %}
        </nav>{% endif %}
        {% if current_user.role != 'admin' and order.status != 'cancelled' %}<form method="post" enctype="multipart/form-data" action="/orders/{{ order.id }}/documents" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Unggah bukti PDF/JPG/PNG (maksimal 8 MB)</label>
        <input type="file" name="document" accept=".pdf,.jpg,.jpeg,.png" required><label>Keterangan</label><input name="document_type" maxlength="40" placeholder="Invoice, surat jalan, foto serah terima" required>
        <button>Unggah dokumen privat</button></form>{% endif %}
        {% if current_user.company_role != 'finance' %}<h2>Update pelaksanaan / serah terima</h2>
        {% for update in updates %}<article class="item"><b>{{ update.milestone }}</b><p>{{ update.description }}</p><small>{{ update.created_at }}</small></article>{% else %}<p>Belum ada update pelaksanaan.</p>{% endfor %}
        <p>{{ total_updates }} update · Halaman {{ update_page }} dari {{ total_update_pages }}.</p>
        {% if total_update_pages > 1 %}<nav aria-label="Navigasi update order">
        {% if update_page > 1 %}<a class="btn secondary" href="{{ url_for('order_detail', order_id=order.id, update_page=update_page - 1) }}">Update lebih lama</a>{% endif %}
        {% if update_page < total_update_pages %}<a class="btn" href="{{ url_for('order_detail', order_id=order.id, update_page=update_page + 1) }}">Update lebih baru</a>{% endif %}
        </nav>{% endif %}
        {% if order.status not in ['cancelled'] and not refunds and current_user.role in ['buyer', 'supplier'] and current_user.company_role in ['owner', 'admin', 'procurement', 'staff'] %}<form method="post" action="/orders/{{ order.id }}/updates" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Tahapan</label><select name="milestone" required>
        {% if current_user.role == 'supplier' and current_user.company_id == order.supplier_company_id %}
        <option value="mobilization">Mobilisasi alat / armada</option><option value="dispatched">Barang / alat dikirim</option><option value="arrived">Tiba di lokasi proyek</option><option value="work_started">Pekerjaan dimulai</option><option value="handover">Pengajuan serah terima</option>
        {% else %}<option value="received">Buyer mengonfirmasi penerimaan</option><option value="acceptance">Buyer mengonfirmasi hasil / serah terima</option>{% endif %}
        </select><label>Catatan pelaksanaan (tanpa nomor kontak atau tautan)</label><textarea name="description" maxlength="2000" required></textarea><button>Catat update di AlatHub</button></form>{% endif %}
        {% endif %}
        {% if current_user.role != 'admin' %}<a class="btn" href="/orders/{{ order.id }}/dispute">Ajukan kendala / sengketa</a>{% endif %}
        {% if order.status in ['created','supplier_confirmed','in_progress'] %}
        <form method="post" action="/orders/{{ order.id }}/status"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Catatan (opsional)</label><input name="reason">
        {% if current_user.role == 'supplier' and current_user.company_id == order.supplier_company_id and order.status == 'created' %}<button name="status" value="supplier_confirmed">Konfirmasi order</button>{% endif %}
        {% if current_user.role == 'supplier' and current_user.company_id == order.supplier_company_id and order.status == 'supplier_confirmed' %}<button name="status" value="in_progress">Mulai pekerjaan</button>{% endif %}
        {% if current_user.role == 'buyer' and current_user.company_id == order.buyer_company_id and current_user.company_role in ['owner', 'admin', 'procurement'] and order.status == 'in_progress' %}<button name="status" value="completed">Konfirmasi selesai</button>{% endif %}
        {% if current_user.company_role in ['owner', 'admin', 'procurement'] and order.status in ['created','supplier_confirmed'] %}<button name="status" value="cancelled">Batalkan order</button>{% endif %}
        </form>{% endif %}</div>
        """
        return page("Detail Order", body, order=order, quote=quote, timeline=timeline, total_timeline=total_timeline, timeline_page=timeline_page, total_timeline_pages=total_timeline_pages, updates=updates, total_updates=total_updates, update_page=update_page, total_update_pages=total_update_pages, documents=documents, total_documents=total_documents, document_page=document_page, total_document_pages=total_document_pages, messages=messages, total_messages=total_messages, message_page=message_page, total_message_pages=total_message_pages, commission=CommissionLedger.query.filter_by(order_id=order.id).first(), payments=payments, total_payments=total_payments, payment_page=payment_page, total_payment_pages=total_payment_pages, payment_summaries=payment_summaries, refunded_payment_summaries=refunded_payment_summaries, total_refunds=total_refunds, refund_page=refund_page, total_refund_pages=total_refund_pages, payment_locked=PaymentRecord.query.filter(PaymentRecord.order_id == order.id, PaymentRecord.status.in_(("submitted", "verified"))).first(), midtrans_enabled=bool(app.config.get("MIDTRANS_SERVER_KEY")), refunds=refunds, inventory_reservations=OrderInventoryReservation.query.filter_by(order_id=order.id).order_by(OrderInventoryReservation.id.asc()).all())

    @app.post("/buyer/quote/<int:quote_id>/decision")
    @role_required("buyer")
    @limiter.limit("30 per hour")
    @company_role_required("owner", "admin", "procurement")
    def decide_quote(quote_id):
        quote_ref = db.get_or_404(Quote, quote_id)
        # Match the RFQ-first lock order used by quote acceptance and closure.
        rfq = RFQ.query.filter_by(id=quote_ref.rfq_id).with_for_update().populate_existing().first_or_404()
        quote = Quote.query.filter_by(id=quote_id, rfq_id=rfq.id).with_for_update().populate_existing().first_or_404()
        decision = request.form.get("decision", "")
        if rfq.buyer_company_id != current_user.company_id or rfq.status != "open":
            abort(403)
        buyer_company = Company.query.filter_by(
            id=rfq.buyer_company_id
        ).with_for_update().populate_existing().first()
        if buyer_company is None or buyer_company.verification_status == "suspended":
            abort(409, description="Perusahaan buyer yang ditangguhkan tidak dapat memproses penawaran.")
        if quote.status not in ("submitted", "revised") or decision not in ("declined", "revision_requested"):
            abort(409)
        # Declining a quote is a risk-reducing exit. Asking for a revision
        # continues commercial negotiations and still requires verification.
        if decision == "revision_requested" and buyer_company.verification_status != "verified":
            abort(409, description="Verifikasi buyer diperlukan untuk meminta revisi penawaran.")
        if quote.valid_until < date.today():
            abort(409, description="Masa berlaku penawaran telah berakhir; minta supplier mengirim penawaran baru.")
        quote.status = decision
        db.session.add(AuditLog(actor_user_id=current_user.id, event="QUOTE_" + decision.upper(),
            object_type="quote", object_id=quote.id))
        notify_company(quote.supplier_company_id, "Keputusan buyer atas penawaran",
            "Buyer meminta revisi." if decision == "revision_requested" else "Buyer menolak penawaran.",
            url_for("supplier_rfq", rfq_id=rfq.id))
        db.session.commit()
        flash("Permintaan revisi dikirim." if decision == "revision_requested" else "Penawaran ditolak dan tercatat.")
        return redirect(url_for("buyer_rfq", rfq_id=rfq.id))

    @app.post("/buyer/quote/<int:quote_id>/accept")
    @role_required("buyer")
    @limiter.limit("10 per hour")
    @company_role_required("owner", "admin", "procurement")
    def accept_quote(quote_id):
        # Serialize quote acceptance per RFQ. On PostgreSQL this row lock ensures
        # two concurrent buyer requests cannot both award different quotes.
        quote = db.get_or_404(Quote, quote_id)
        rfq = RFQ.query.filter_by(id=quote.rfq_id).with_for_update().populate_existing().first_or_404()
        quote = Quote.query.filter_by(id=quote_id).with_for_update().populate_existing().first_or_404()
        if rfq.buyer_company_id != current_user.company_id or rfq.status != "open" or quote.status not in ("submitted", "revised"):
            abort(403)
        # Re-read buyer compliance while holding the RFQ lock. A previously
        # authenticated session must not award a quote after the buyer company
        # has been suspended or rejected by platform administration.
        buyer_company = Company.query.filter_by(
            id=rfq.buyer_company_id
        ).with_for_update().populate_existing().first()
        if buyer_company is None or buyer_company.verification_status != "verified":
            abort(409, description="Perusahaan buyer harus berstatus terverifikasi saat menerima penawaran.")
        # A quote may remain in the database after supplier verification is revoked.
        # Re-check the supplier's current eligibility at award time, not only at submission.
        # Refresh and lock supplier compliance state after the RFQ lock. This
        # prevents an ORM identity-map value loaded earlier in the request from
        # being used to award a quote after an administrator suspends the company.
        supplier_company = Company.query.filter_by(
            id=quote.supplier_company_id
        ).with_for_update().populate_existing().first()
        if (supplier_company is None or supplier_company.id == rfq.buyer_company_id
            or supplier_company.verification_status != "verified"):
            abort(409, description="Supplier tidak lagi memenuhi status verifikasi AlatHub; penawaran tidak dapat dimenangkan.")
        # Eligibility can change after quote submission: a supplier may lose
        # province coverage or have its category listing unpublished while the
        # buyer is reviewing the offer. Revalidate the same marketplace gates
        # used by supplier_rfq before creating an order.
        supplier_listing = Listing.query.filter_by(
            company_id=supplier_company.id,
            category=rfq.category,
            status="published",
        ).populate_existing().first()
        if (supplier_listing is None or not supplier_covers_province(
            supplier_company.id, supplier_company.province, rfq.province
        )):
            abort(409, description="Supplier tidak lagi memiliki listing aktif atau cakupan layanan untuk lokasi RFQ ini.")
        if Order.query.filter_by(rfq_id=rfq.id).first():
            abort(409)
        quote_items = QuoteItem.query.filter_by(quote_id=quote.id).order_by(QuoteItem.id.asc()).all()
        # Treat the RFQ line set and its commercial arithmetic as award-time
        # invariants. A stale or malformed quote must not produce an invoice
        # whose item rows differ from the buyer's original requirements.
        rfq_items = list(rfq.items)
        if rfq_items and quote_items:
            expected_items = {item.id: item for item in rfq_items}
            quoted_ids = {item.rfq_item_id for item in quote_items}
            if quoted_ids != set(expected_items):
                abort(409, description="Rincian penawaran tidak lagi cocok dengan seluruh item RFQ.")
            for quote_item in quote_items:
                rfq_item = expected_items[quote_item.rfq_item_id]
                expected_total = (
                    Decimal(str(quote_item.quantity)) * Decimal(str(quote_item.unit_price))
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if (Decimal(str(quote_item.quantity)) != Decimal(str(rfq_item.quantity))
                    or quote_item.unit != rfq_item.unit
                    or quote_item.description != rfq_item.description
                    or Decimal(str(quote_item.line_total)) != expected_total):
                    abort(409, description="Jumlah, uraian, satuan, atau total item penawaran tidak konsisten dengan RFQ.")
        elif rfq_items and not quote_items:
            abort(409, description="Penawaran belum memiliki rincian untuk seluruh item RFQ.")
        stock_requirements = {}
        for quote_item in quote_items:
            if quote_item.listing_id is None:
                continue
            quantity = Decimal(str(quote_item.quantity))
            if quantity != quantity.to_integral_value():
                abort(409, description="Jumlah spare part yang ditautkan ke stok harus berupa unit bulat.")
            stock_requirements[quote_item.listing_id] = stock_requirements.get(
                quote_item.listing_id, 0) + int(quantity)
        locked_listings = {}
        for listing_id in sorted(stock_requirements):
            listing = Listing.query.filter_by(id=listing_id).with_for_update().populate_existing().first()
            if (listing is None or listing.company_id != quote.supplier_company_id
                or listing.listing_type != "part" or listing.category != rfq.category
                or listing.status != "published"):
                abort(409, description="Listing spare part pada penawaran tidak lagi memenuhi syarat.")
            if listing.stock_qty < stock_requirements[listing_id]:
                abort(409, description=f"Stok {listing.title} tidak mencukupi untuk order ini.")
            locked_listings[listing_id] = listing
        from datetime import date
        if quote.valid_until < date.today():
            abort(409, description="Masa berlaku penawaran telah berakhir.")
        quote.status = "accepted"
        rfq.status = "awarded"
        order = Order(rfq_id=rfq.id, quote_id=quote.id, buyer_company_id=rfq.buyer_company_id,
                      supplier_company_id=quote.supplier_company_id)
        db.session.add(order)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            abort(409, description="RFQ ini sudah dimenangkan oleh penawaran lain. Muat ulang halaman untuk melihat status terbaru.")
        for quote_item in quote_items:
            if quote_item.listing_id is None:
                continue
            listing = locked_listings[quote_item.listing_id]
            quantity = int(Decimal(str(quote_item.quantity)))
            listing.stock_qty -= quantity
            db.session.add(OrderInventoryReservation(order_id=order.id,
                quote_item_id=quote_item.id, listing_id=listing.id,
                quantity=quantity, status="reserved",
                expires_at=utcnow() + timedelta(hours=24)))
        ensure_order_invoice(order, current_user.id)
        ensure_commission_snapshot(order, current_user.id)
        db.session.add(AuditLog(actor_user_id=current_user.id, event="QUOTE_ACCEPTED_ORDER_CREATED", object_type="order", object_id=order.id))
        notify_company(order.supplier_company_id, "Penawaran diterima",
            f"Buyer menerima penawaran untuk RFQ: {rfq.title}. Order #{order.id} telah dibuat.",
            url_for("order_detail", order_id=order.id))
        enqueue_company_email(order.supplier_company_id, f"order-created:{order.id}",
            f"Order baru AlatHub #{order.id}",
            f"Penawaran Anda diterima buyer. Order #{order.id} telah dibuat untuk RFQ {rfq.title}.",
            url_for("order_detail", order_id=order.id))
        enqueue_company_email(order.buyer_company_id, f"order-created-buyer:{order.id}",
            f"Order Anda dibuat · AlatHub #{order.id}",
            f"Order #{order.id} berhasil dibuat setelah penawaran diterima. Periksa proforma invoice dan tahapan berikutnya.",
            url_for("order_detail", order_id=order.id))
        db.session.commit()
        flash("Order dan proforma invoice tercatat. Lanjutkan melalui checkout Midtrans jika tersedia, atau ajukan konfirmasi transfer bank untuk diverifikasi admin. AlatHub bukan escrow dan tidak melakukan payout supplier otomatis.")
        return redirect(url_for("dashboard"))

    @app.post("/orders/<int:order_id>/messages")
    @login_required
    @limiter.limit("30 per hour")
    def send_order_message(order_id):
        # Serialize order conversation writes with order lifecycle changes and
        # re-evaluate participant identity from the locked parent record.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not (is_buyer or is_supplier):
            abort(404)
        require_company_role("owner", "admin", "procurement", "staff")
        try:
            body = bounded_platform_text(request.form.get("body"), "Pesan", 2000, required=True)
        except ValueError as exc:
            abort(400, description=str(exc))
        if not body or len(body) > 2000:
            abort(400, description="Pesan wajib diisi (maksimal 2.000 karakter).")
        recipient_company_id = order.supplier_company_id if is_buyer else order.buyer_company_id
        message = OrderMessage(order_id=order.id, sender_user_id=current_user.id,
            sender_company_id=current_user.company_id, recipient_company_id=recipient_company_id,
            body=body)
        db.session.add(message)
        db.session.flush()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_MESSAGE_SENT",
            object_type="order_message", object_id=message.id, details=f"Pesan untuk order #{order.id}"))
        notify_company(recipient_company_id, "Pesan order baru",
            f"Anda menerima pesan baru pada order #{order.id}.",
            url_for("order_detail", order_id=order.id), exclude_user_id=current_user.id)
        enqueue_company_email(recipient_company_id, f"order-message:{message.id}",
            f"Pesan baru · Order AlatHub #{order.id}",
            f"Perusahaan Anda menerima pesan baru pada percakapan order #{order.id}. Masuk ke AlatHub untuk membaca pesan secara aman.",
            url_for("order_detail", order_id=order.id))
        db.session.commit()
        flash("Pesan tersimpan pada percakapan order AlatHub.")
        return redirect(url_for("order_detail", order_id=order.id))

    @app.get("/orders/<int:order_id>/invoice")
    @login_required
    def order_invoice(order_id):
        # Invoice creation snapshots commercial terms and order lines. Serialize
        # the first read/creation with quote acceptance and all order mutations.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        if current_user.role != "admin":
            is_buyer_member = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
            is_supplier_member = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
            if not (is_buyer_member or is_supplier_member):
                abort(404)
            require_active_company_membership()
        invoice = ensure_order_invoice(order, current_user.id)
        if invoice is None:
            abort(404, description="Proforma invoice belum tersedia.")
        db.session.commit()
        body = """
        <section class="panel"><h1>PROFORMA INVOICE</h1><p><b>{{ invoice.invoice_number }}</b></p>
        <p>Tanggal: {{ invoice.created_at }}</p>
        <div class="grid"><article class="item"><b>Buyer</b><p>{{ invoice.buyer_name }}</p></article>
        <article class="item"><b>Supplier</b><p>{{ invoice.supplier_name }}</p></article></div>
        <p>Deskripsi: {{ invoice.description }}</p>
        <h2>Rincian item</h2><div style="overflow-x:auto"><table><thead><tr><th>Item</th><th>Kuantitas</th><th>Harga satuan</th><th>Jumlah</th></tr></thead><tbody>
        {% for line in order.items %}<tr><td>{{ line.description }}</td><td>{{ line.quantity }} {{ line.unit }}</td><td>Rp {{ line.unit_price }}</td><td>Rp {{ line.line_total }}</td></tr>{% endfor %}
        </tbody></table></div>
        <p>Subtotal: Rp {{ invoice.subtotal }}</p>
        <p>Pajak: Rp {{ invoice.tax_amount }}</p><p>Mobilisasi/pengiriman: Rp {{ invoice.delivery_charge }}</p>
        <h2>Total: Rp {{ invoice.total_amount }}</h2>
        <p class="muted">Proforma invoice ini adalah ringkasan komersial, bukan faktur pajak dan bukan bukti pembayaran.</p>
        <p>Untuk mencetak atau menyimpan sebagai PDF, gunakan fitur Cetak pada browser (Ctrl+P).</p> <a href="/orders/{{ order.id }}">Kembali ke order</a></section>"""
        return page("Proforma Invoice", body, invoice=invoice, order=order)


    @app.post("/orders/<int:order_id>/payments/midtrans")
    @login_required
    @limiter.limit("5 per hour")
    @company_role_required("owner", "admin", "finance")
    def start_midtrans_payment(order_id):
        if not app.config.get("MIDTRANS_SERVER_KEY"):
            abort(503, description="Pembayaran online belum diaktifkan. Silakan gunakan transfer manual.")
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        if current_user.role != "buyer" or current_user.company_id != order.buyer_company_id:
            abort(404)
        buyer_company = Company.query.filter_by(
            id=order.buyer_company_id
        ).with_for_update().populate_existing().first_or_404()
        if buyer_company.verification_status != "verified":
            abort(404)
        if order.status not in ("created", "supplier_confirmed"):
            abort(409, description="Checkout hanya tersedia untuk order yang belum berjalan atau selesai.")
        if PaymentRefund.query.join(PaymentRecord).filter(PaymentRecord.order_id == order.id).first():
            abort(409, description="Checkout baru tidak tersedia setelah proses refund dimulai.")
        invoice = ensure_order_invoice(order, current_user.id)
        if invoice is None:
            abort(409, description="Proforma invoice belum tersedia.")
        # A late settlement can coexist with a newer submitted retry. Any verified
        # receipt must block another checkout, regardless of which row the database
        # would otherwise return first from the active-attempt query.
        verified_payment = PaymentRecord.query.filter_by(
            order_id=order.id, status="verified"
        ).with_for_update().first()
        if verified_payment is not None:
            abort(409, description="Order sudah memiliki pembayaran terverifikasi. Checkout baru diblokir; admin harus merekonsiliasi kemungkinan pembayaran ganda terlebih dahulu.")
        payment = PaymentRecord.query.filter(
            PaymentRecord.order_id == order.id,
            PaymentRecord.status == "submitted"
        ).with_for_update().order_by(PaymentRecord.created_at.desc(), PaymentRecord.id.desc()).first()
        if payment is not None:
            if payment.method != "midtrans_snap" or payment.status != "submitted":
                abort(409, description="Order sudah memiliki pembayaran aktif. Selesaikan atau minta admin meninjau pembayaran tersebut.")
            if payment.provider_redirect_url:
                return redirect(payment.provider_redirect_url)
            # A previous provider request may have timed out after Midtrans created
            # the transaction. Retry with the same persisted payment ID/idempotency key.
            if not payment.provider_order_id or payment.provider_order_id == "pending":
                payment.provider_order_id = f"AH-{order.id}-P{payment.id}"
                db.session.commit()
        else:
            payment = PaymentRecord(order_id=order.id, submitted_by_user_id=current_user.id,
                amount=invoice.total_amount, method="midtrans_snap",
                transaction_reference=f"MIDTRANS-{order.id}-{secrets.token_hex(12)}",
                provider_order_id=None, status="submitted")
            db.session.add(payment)
            db.session.flush()
            payment.provider_order_id = f"AH-{order.id}-P{payment.id}"
            db.session.add(AuditLog(actor_user_id=current_user.id, event="MIDTRANS_CHECKOUT_ATTEMPT_CREATED",
                object_type="order", object_id=order.id,
                details=f"Payment attempt #{payment.id} persisted before contacting Midtrans."))
            # Commit the attempt and deterministic provider order ID before network I/O.
            # A timeout can then be retried with the same provider idempotency key.
            db.session.commit()

        # Snapshot scalar values before commit: ORM expiration can otherwise
        # trigger an implicit SELECT and reopen a transaction on attribute access.
        checkout_payment_id = payment.id
        checkout_order_id = order.id
        checkout_provider_order_id = payment.provider_order_id
        checkout_amount = invoice.total_amount
        checkout_description = invoice.description
        checkout_customer_email = current_user.email
        checkout_actor_id = current_user.id
        # Never hold order/payment row locks while waiting for the provider API.
        db.session.commit()

        try:
            checkout = payment_gateway.create_snap_checkout(
                order_id=str(checkout_order_id), payment_id=checkout_payment_id,
                amount=checkout_amount, item_name=checkout_description,
                customer_email=checkout_customer_email, config=app.config)
            if checkout.get("provider_order_id") != checkout_provider_order_id:
                raise payment_gateway.PaymentGatewayError("ID transaksi checkout tidak cocok dengan payment attempt AlatHub.")
            # Re-read under lock after network I/O. A webhook/reconciliation may
            # have changed the attempt while the checkout request was in flight.
            payment = PaymentRecord.query.filter_by(
                id=checkout_payment_id, order_id=checkout_order_id
            ).with_for_update().populate_existing().first()
            if payment is None or payment.provider_order_id != checkout_provider_order_id:
                abort(409, description="Payment attempt berubah saat checkout diproses; periksa status order sebelum mencoba kembali.")
            if payment.status != "submitted":
                db.session.rollback()
                return redirect(url_for("order_detail", order_id=checkout_order_id))
            payment.provider_redirect_url = checkout["redirect_url"]
            payment.provider_mode = checkout["mode"]
            db.session.add(AuditLog(actor_user_id=checkout_actor_id, event="MIDTRANS_CHECKOUT_CREATED",
                object_type="order", object_id=checkout_order_id,
                details=f"Checkout Midtrans tersedia untuk pembayaran #{checkout_payment_id} ({checkout['mode']})."))
            db.session.commit()
        except payment_gateway.PaymentGatewayError as exc:
            db.session.rollback()
            abort(503, description=str(exc))
        except ValueError:
            # Re-read under lock: a signed webhook may have settled this attempt
            # while checkout validation was running after the initial commit.
            payment = PaymentRecord.query.filter_by(
                id=checkout_payment_id, order_id=checkout_order_id
            ).with_for_update().populate_existing().first()
            if payment is not None and payment.status == "submitted":
                payment.status = "rejected"
                payment.reviewed_at = utcnow()
                payment.admin_note = "Checkout tidak dibuat karena data nominal atau pelanggan tidak valid."
                db.session.commit()
            else:
                db.session.rollback()
            abort(400, description="Nominal atau data checkout tidak valid. Periksa proforma invoice.")
        except IntegrityError:
            db.session.rollback()
            abort(409, description="Payment attempt berubah bersamaan. Muat ulang order sebelum mencoba kembali.")
        return redirect(checkout["redirect_url"], code=303)


    def _internal_path(endpoint, **values):
        """Build a relative app URL in both HTTP requests and background CLI jobs."""
        if has_request_context():
            return url_for(endpoint, **values)
        return current_app.url_map.bind("localhost").build(endpoint, values, force_external=False)


    def apply_midtrans_provider_status(payment_id, order_id, provider_order_id, canonical, *, source):
        """Apply one canonical provider snapshot under the same order/payment locks."""
        semantic_status = {key: canonical.get(key) for key in (
            "order_id", "gross_amount", "currency", "status_code",
            "transaction_status", "fraud_status", "refund_amount", "refunds",
            "chargeback_amount", "chargeback_id",
        )}
        event_key = hashlib.sha256(json.dumps({
            "payment_id": payment_id, "canonical_status": semantic_status,
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        # Backward compatibility: earlier deployments generated snapshot keys
        # before refund/chargeback fields were added to the canonical payload.
        legacy_semantic_status = {key: canonical.get(key) for key in (
            "order_id", "gross_amount", "currency", "status_code",
            "transaction_status", "fraud_status",
        )}
        legacy_event_key = hashlib.sha256(json.dumps({
            "payment_id": payment_id, "canonical_status": legacy_semantic_status,
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        try:
            canonical_amount = Decimal(str(canonical.get("gross_amount")))
        except (InvalidOperation, ValueError, TypeError):
            abort(409, description="Nominal transaksi provider tidak valid.")
        if (not canonical_amount.is_finite() or canonical_amount <= 0
                or canonical_amount != canonical_amount.to_integral_value()
                or canonical.get("currency") != "IDR"):
            abort(409, description="Mata uang atau nominal transaksi provider tidak valid.")
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        payment = PaymentRecord.query.filter_by(id=payment_id, order_id=order_id).with_for_update().populate_existing().first()
        if payment is None or payment.method != "midtrans_snap" or payment.provider_order_id != provider_order_id:
            abort(404)
        # Stamp every canonical inquiry, including duplicate snapshots, so
        # still-pending attempts rotate behind rows not checked in this cycle.
        payment.provider_checked_at = utcnow()
        if canonical_amount != Decimal(str(payment.amount)):
            abort(409, description="Nominal provider tidak sama dengan proforma invoice AlatHub.")
        provider_transaction_status = str(canonical.get("transaction_status") or "unknown").lower()
        paid = payment_gateway.provider_status_is_paid(canonical)
        terminal_failure = provider_transaction_status in {"expire", "cancel", "deny", "failure"}
        # Midtrans documents a settlement -> deny reversal and capture -> cancel
        # transition. A canonical deny/cancel after a previously verified receipt
        # is therefore not a stale notification: the funds are no longer received.
        provider_reversal_after_paid = (
            provider_transaction_status in {"deny", "cancel"}
            and payment.status == "verified"
        )
        # Midtrans can also move a settled receipt into refund/partial_refund
        # or chargeback/partial_chargeback. Keep the gross receipt lifecycle
        # verified; these provider-side adjustments need their own reconciliation
        # and must not be misrepresented as a bank refund recorded by an admin.
        provider_adjustment_after_paid = (
            provider_transaction_status in {
                "refund", "partial_refund", "chargeback", "partial_chargeback"
            }
            and payment.status == "verified"
        )
        # A rejected attempt can settle after a newer attempt has already been
        # verified. Preserve both provider-confirmed receipts, but route the
        # second receipt to admin reconciliation instead of silently presenting
        # it as an ordinary single-payment success.
        other_verified_payment = PaymentRecord.query.filter(
            PaymentRecord.order_id == order.id,
            PaymentRecord.id != payment.id,
            PaymentRecord.status == "verified",
        ).with_for_update().first()
        duplicate_paid_receipt = paid and other_verified_payment is not None
        ignored_terminal_failure = (
            terminal_failure and payment.status == "verified"
            and not provider_reversal_after_paid
        )
        result = ("duplicate_paid_receipt" if duplicate_paid_receipt
            else ("paid_after_cancelled_order" if paid and order.status == "cancelled"
            else ("paid" if paid else ("provider_reversal_after_paid" if provider_reversal_after_paid
            else ("provider_adjustment_after_paid" if provider_adjustment_after_paid
            else ("ignored_terminal" if ignored_terminal_failure
            else ("terminal_failure" if terminal_failure else "not_paid")))))))
        # Keep one durable event per canonical provider snapshot. If the same
        # snapshot is replayed after an intervening state transition, update its
        # processing result rather than creating a second row; the unique key
        # remains stable and repeated stale notifications stay idempotent.
        # Consult the legacy key only for snapshots that carry no provider
        # refund/chargeback details. Otherwise a partial-refund snapshot would
        # collide with the earlier settlement snapshot, because the legacy key
        # intentionally omits those newer semantic fields.
        has_adjustment_details = any(
            canonical.get(key) not in (None, "", [], {})
            for key in ("refund_amount", "refunds", "chargeback_amount", "chargeback_id")
        )
        lookup_event_keys = (event_key,) if has_adjustment_details else (event_key, legacy_event_key)
        existing_event = PaymentGatewayEvent.query.filter(
            PaymentGatewayEvent.event_key.in_(lookup_event_keys)
        ).first()
        needs_state_transition = (
            (paid and payment.status != "verified")
            or provider_reversal_after_paid
            or (provider_adjustment_after_paid and existing_event is None)
            or (terminal_failure and payment.status == "submitted")
        )
        if existing_event is not None and not needs_state_transition:
            # A stale terminal snapshot after settlement is not a new provider
            # event. Reclassify its existing audit row as ignored_terminal while
            # preserving the canonical idempotency key and one-row-per-snapshot.
            if ignored_terminal_failure:
                existing_event.processing_result = "ignored_terminal"
                existing_event.processed_at = utcnow()
                db.session.commit()
                return {"ok": True, "duplicate": False, "paid": True}
            # Repeated identical snapshots are idempotent unless the same provider
            # state must be re-applied after an intervening state transition
            # (e.g. settlement -> deny -> settlement -> deny).
            db.session.commit()
            return {"ok": True, "duplicate": True, "paid": payment.status == "verified"}
        if existing_event is None:
            event = PaymentGatewayEvent(event_key=event_key, payment_id=payment.id,
                provider_order_id=provider_order_id,
                provider_status=provider_transaction_status[:40],
                processing_result=result)
            db.session.add(event)
        else:
            # Keep the provider snapshot key unique while recording that its
            # canonical state became actionable again after a later transition.
            event = existing_event
            event.processing_result = result
        # This timestamp identifies each actionable transition of a reused
        # canonical snapshot. It also gives the admin outbox a fresh key when
        # the provider returns to the same reversal state after re-settlement.
        event.processed_at = utcnow()
        if provider_adjustment_after_paid:
            raw_adjustment = (canonical.get("refund_amount")
                if provider_transaction_status in {"refund", "partial_refund"}
                else canonical.get("chargeback_amount"))
            adjustment_amount = None
            try:
                parsed_adjustment = Decimal(str(raw_adjustment))
                if (parsed_adjustment.is_finite() and parsed_adjustment > 0
                        and parsed_adjustment == parsed_adjustment.to_integral_value()):
                    adjustment_amount = parsed_adjustment
            except (InvalidOperation, ValueError, TypeError):
                pass
            adjustment = PaymentProviderAdjustment.query.filter_by(
                payment_id=payment.id
            ).with_for_update().first()
            changed_snapshot = (
                adjustment is None
                or adjustment.provider_event_key != event_key
                or adjustment.provider_status != provider_transaction_status
                or adjustment.amount != adjustment_amount
            )
            if adjustment is None:
                adjustment = PaymentProviderAdjustment(
                    payment_id=payment.id, provider_event_key=event_key,
                    provider_status=provider_transaction_status,
                    amount=adjustment_amount, currency=str(canonical.get("currency") or "IDR")[:3],
                    status="pending",
                )
                db.session.add(adjustment)
            elif changed_snapshot:
                adjustment.provider_event_key = event_key
                adjustment.provider_status = provider_transaction_status
                adjustment.amount = adjustment_amount
                adjustment.currency = str(canonical.get("currency") or "IDR")[:3]
                adjustment.status = "pending"
                adjustment.provider_reference = ""
                adjustment.reconciliation_note = ""
                adjustment.reviewed_by_user_id = None
                adjustment.reviewed_at = None
        if paid and payment.status != "verified":
            payment.status = "verified"
            payment.paid_at = utcnow()
            payment.reviewed_at = payment.paid_at
            payment.admin_note = (
                ("Dana Midtrans terkonfirmasi sebagai penerimaan kedua setelah order dibatalkan. Order tetap dibatalkan; admin wajib meninjau kedua penerimaan dan memproses rekonsiliasi/refund."
                 if duplicate_paid_receipt else
                 "Dana Midtrans terkonfirmasi setelah order dibatalkan. Order tetap dibatalkan; admin wajib meninjau dan memproses rekonsiliasi/refund.")
                if order.status == "cancelled"
                else ("Dana Midtrans terkonfirmasi sebagai penerimaan kedua untuk order ini. Admin wajib meninjau kemungkinan pembayaran ganda dan memproses refund bila diperlukan."
                if duplicate_paid_receipt
                else "Dikonfirmasi otomatis melalui notifikasi Midtrans dan rekonsiliasi status provider.")
            )
            if order.status == "cancelled":
                db.session.add(AuditLog(actor_user_id=None,
                    event="MIDTRANS_PAYMENT_RECEIVED_AFTER_ORDER_CANCELLATION",
                    object_type="order", object_id=order.id,
                    details=f"Dana pembayaran Midtrans #{payment.id} terkonfirmasi setelah order dibatalkan; perlu rekonsiliasi/refund admin."))
                notify_admins("Dana diterima setelah order dibatalkan",
                    f"Midtrans mengonfirmasi dana untuk order #{order.id} setelah order dibatalkan. Tinjau pembayaran #{payment.id} dan proses rekonsiliasi/refund.",
                    _internal_path("admin_payments", status="all"))
                enqueue_admin_email(f"midtrans-late-paid-cancelled:{payment.id}:{event.processed_at.isoformat()}",
                    f"Perlu rekonsiliasi pembayaran · AlatHub #{order.id}",
                    f"Midtrans mengonfirmasi dana pembayaran #{payment.id} untuk order #{order.id} setelah order dibatalkan. Order tetap dibatalkan; admin perlu meninjau dan memproses rekonsiliasi/refund.",
                    _internal_path("admin_payments", status="all"))
                if duplicate_paid_receipt:
                    db.session.add(AuditLog(actor_user_id=None,
                        event="MIDTRANS_DUPLICATE_SETTLEMENT_REQUIRES_REFUND",
                        object_type="order", object_id=order.id,
                        details=f"Pembayaran Midtrans #{payment.id} terkonfirmasi setelah pembayaran #{other_verified_payment.id} pada order yang dibatalkan; admin wajib merekonsiliasi kedua penerimaan dan refund."))
                    notify_admins("Kemungkinan pembayaran ganda Midtrans",
                        f"Midtrans mengonfirmasi pembayaran #{payment.id} untuk order #{order.id} yang sudah dibatalkan, sementara pembayaran #{other_verified_payment.id} juga terverifikasi. Tinjau kedua penerimaan dan proses refund bila diperlukan.",
                        _internal_path("admin_payments", status="all"))
                    enqueue_admin_email(f"midtrans-duplicate-paid:{payment.id}:{event.processed_at.isoformat()}",
                        f"Perlu pemeriksaan pembayaran ganda · AlatHub #{order.id}",
                        f"Pembayaran Midtrans #{payment.id} untuk order #{order.id} yang sudah dibatalkan terkonfirmasi setelah pembayaran #{other_verified_payment.id}. Admin wajib memeriksa kedua penerimaan dan memproses refund bila diperlukan.",
                        _internal_path("admin_payments", status="all"))
            elif duplicate_paid_receipt:
                db.session.add(AuditLog(actor_user_id=None,
                    event="MIDTRANS_DUPLICATE_SETTLEMENT_REQUIRES_REFUND",
                    object_type="order", object_id=order.id,
                    details=f"Pembayaran Midtrans #{payment.id} terkonfirmasi setelah pembayaran #{other_verified_payment.id} pada order yang sama; admin wajib merekonsiliasi kemungkinan pembayaran ganda/refund."))
                notify_admins("Kemungkinan pembayaran ganda Midtrans",
                    f"Midtrans mengonfirmasi pembayaran #{payment.id} untuk order #{order.id}, tetapi pembayaran #{other_verified_payment.id} sudah terverifikasi. Tinjau kedua penerimaan dan proses refund bila diperlukan.",
                    _internal_path("admin_payments", status="all"))
                enqueue_admin_email(f"midtrans-duplicate-paid:{payment.id}:{event.processed_at.isoformat()}",
                    f"Perlu pemeriksaan pembayaran ganda · AlatHub #{order.id}",
                    f"Pembayaran Midtrans #{payment.id} untuk order #{order.id} terkonfirmasi setelah pembayaran #{other_verified_payment.id} sudah terverifikasi. Admin wajib memeriksa kedua penerimaan dan memproses refund bila diperlukan.",
                    _internal_path("admin_payments", status="all"))
            else:
                db.session.add(AuditLog(actor_user_id=None, event="MIDTRANS_PAYMENT_VERIFIED",
                    object_type="order", object_id=order.id,
                    details=f"Pembayaran Midtrans #{payment.id} terkonfirmasi; status provider settlement/capture accepted."))
                notify_company(order.buyer_company_id, "Pembayaran berhasil",
                    f"Pembayaran order #{order.id} telah dikonfirmasi oleh Midtrans.",
                    _internal_path("order_detail", order_id=order.id))
                notify_company(order.supplier_company_id, "Pembayaran order terkonfirmasi",
                    f"Pembayaran order #{order.id} telah dikonfirmasi oleh Midtrans.",
                    _internal_path("order_detail", order_id=order.id))
                enqueue_company_email(order.buyer_company_id, f"midtrans-paid:{payment.id}:buyer:{event.processed_at.isoformat()}",
                    f"Pembayaran berhasil · AlatHub #{order.id}",
                    f"Midtrans telah mengonfirmasi pembayaran order #{order.id}.",
                    _internal_path("order_detail", order_id=order.id))
                enqueue_company_email(order.supplier_company_id, f"midtrans-paid:{payment.id}:supplier:{event.processed_at.isoformat()}",
                    f"Pembayaran diterima · AlatHub #{order.id}",
                    f"Pembayaran order #{order.id} telah dikonfirmasi oleh Midtrans.",
                    _internal_path("order_detail", order_id=order.id))
        elif provider_reversal_after_paid:
            payment.status = "rejected"
            payment.reviewed_at = utcnow()
            payment.admin_note = (
                f"PERINGATAN REVERSAL: Midtrans mengubah status transaksi yang sebelumnya terverifikasi menjadi "
                f"{provider_transaction_status}. paid_at historis dipertahankan untuk audit. Order tidak diubah "
                f"otomatis; admin wajib segera memeriksa dana, refund, dan status pemenuhan order."
            )
            event.processing_result = "provider_reversal_after_paid"
            db.session.add(AuditLog(actor_user_id=None,
                event="MIDTRANS_PAYMENT_REVERSED_AFTER_PAID", object_type="order",
                object_id=order.id,
                details=f"Midtrans mengonfirmasi reversal pembayaran #{payment.id} (status {provider_transaction_status}) setelah sebelumnya terverifikasi; order status={order.status}. Admin wajib meninjau dana dan pemenuhan."))
            notify_admins("Reversal pembayaran Midtrans setelah terkonfirmasi",
                f"Midtrans mengubah pembayaran #{payment.id} pada order #{order.id} dari terverifikasi menjadi {provider_transaction_status}. Periksa segera status dana, refund, dan pemenuhan order (status saat ini: {order.status}).",
                _internal_path("admin_payments", status="all"))
            enqueue_admin_email(f"midtrans-reversal-after-paid:{payment.id}:{provider_transaction_status}:{event_key}:{event.processed_at.isoformat()}",
                f"URGENT: reversal pembayaran · AlatHub #{order.id}",
                f"Midtrans mengonfirmasi status {provider_transaction_status} untuk pembayaran #{payment.id} pada order #{order.id}, setelah pembayaran sebelumnya terverifikasi. Status order tidak diubah otomatis (saat ini: {order.status}); admin wajib segera memeriksa dana, refund, dan pemenuhan.",
                _internal_path("admin_payments", status="all"))
        elif provider_adjustment_after_paid:
            adjustment_amount = canonical.get("refund_amount")
            if adjustment_amount is None:
                adjustment_amount = canonical.get("chargeback_amount")
            adjustment_note = (
                f"PERINGATAN PENYESUAIAN PROVIDER: Midtrans melaporkan status "
                f"{provider_transaction_status}; nominal penyesuaian provider "
                f"{adjustment_amount if adjustment_amount is not None else 'belum tersedia'}. "
                "Status bruto pembayaran tetap verified. Cocokkan detail refund/chargeback "
                "dan konfirmasi bank/provider sebelum memperbarui catatan dana bersih."
            )
            payment.admin_note = (adjustment_note + "\n" + (payment.admin_note or ""))[:500]
            event.processing_result = "provider_adjustment_after_paid"
            db.session.add(AuditLog(actor_user_id=None,
                event="MIDTRANS_PROVIDER_ADJUSTMENT_AFTER_PAID", object_type="order",
                object_id=order.id,
                details=f"Midtrans melaporkan {provider_transaction_status} untuk pembayaran #{payment.id}; refund_amount={canonical.get('refund_amount')}; chargeback_amount={canonical.get('chargeback_amount')}; detail refund={json.dumps(canonical.get('refunds') or [], ensure_ascii=True)[:1200]}. Status bruto verified dipertahankan; rekonsiliasi dana bersih diperlukan."))
            notify_admins("Penyesuaian pembayaran Midtrans perlu rekonsiliasi",
                f"Midtrans melaporkan {provider_transaction_status} untuk pembayaran #{payment.id} pada order #{order.id}. Status bruto pembayaran tetap verified. Periksa nominal refund/chargeback dan konfirmasi bank/provider sebelum mengubah catatan dana bersih.",
                _internal_path("admin_payments", status="all"))
            enqueue_admin_email(
                f"midtrans-provider-adjustment:{payment.id}:{event_key}",
                f"Perlu rekonsiliasi penyesuaian pembayaran provider · AlatHub #{order.id}",
                f"Midtrans melaporkan status {provider_transaction_status} untuk pembayaran #{payment.id} pada order #{order.id}. Nominal refund={canonical.get('refund_amount')}; chargeback={canonical.get('chargeback_amount')}. Status bruto tetap verified; periksa detail provider dan konfirmasi bank sebelum mencatat dana bersih.",
                _internal_path("admin_payments", status="all"))
        elif terminal_failure and payment.status == "submitted":
            payment.status = "rejected"
            payment.reviewed_at = utcnow()
            payment.admin_note = f"Transaksi Midtrans berakhir dengan status {provider_transaction_status}."
            db.session.add(AuditLog(actor_user_id=None, event="MIDTRANS_PAYMENT_NOT_COMPLETED",
                object_type="order", object_id=order.id,
                details=f"Pembayaran Midtrans #{payment.id} tidak selesai: {provider_transaction_status}."))
            notify_company(order.buyer_company_id, "Pembayaran tidak selesai",
                f"Checkout Midtrans order #{order.id} berakhir ({provider_transaction_status}). Anda dapat memulai checkout baru atau memakai transfer manual.",
                _internal_path("order_detail", order_id=order.id))
            enqueue_company_email(order.buyer_company_id, f"midtrans-failed:{payment.id}",
                f"Checkout tidak selesai · AlatHub #{order.id}",
                f"Checkout Midtrans order #{order.id} berakhir dengan status {provider_transaction_status}. Anda dapat mencoba checkout kembali atau menggunakan transfer manual.",
                _internal_path("order_detail", order_id=order.id))
        elif payment.status != "submitted":
            event.processing_result = "ignored_terminal"
        db.session.commit()
        # Report the effective local payment state, not merely whether this
        # particular snapshot was a successful provider status. A stale failure
        # event must not contradict an already verified payment.
        return {"ok": True, "duplicate": False, "paid": payment.status == "verified"}

    @app.post("/payments/midtrans/notification")
    @csrf.exempt
    @limiter.limit("120 per minute")
    def midtrans_notification():
        notification = request.get_json(silent=True)
        if not isinstance(notification, dict) or not payment_gateway.verify_midtrans_notification(
            notification, config=app.config
        ):
            abort(401, description="Notifikasi pembayaran tidak valid.")
        provider_order_id = notification.get("order_id", "")
        match = re.fullmatch(r"AH-([1-9][0-9]{0,11})-P([1-9][0-9]{0,11})", provider_order_id)
        if not match:
            abort(400, description="ID transaksi provider tidak valid.")
        order_id, payment_id = int(match.group(1)), int(match.group(2))
        try:
            canonical = payment_gateway.fetch_midtrans_status(provider_order_id, config=app.config)
        except payment_gateway.PaymentGatewayError:
            abort(503, description="Status transaksi belum dapat direkonsiliasi; provider dapat mengirim notifikasi ulang.")
        if not payment_gateway.notification_matches_provider(notification, canonical):
            abort(409, description="Data notifikasi tidak cocok dengan status kanonis provider.")
        result = apply_midtrans_provider_status(
            payment_id, order_id, provider_order_id, canonical, source="webhook"
        )
        return result, 200


    @app.post("/orders/<int:order_id>/payments")
    @login_required
    @limiter.limit("5 per hour")
    @company_role_required("owner", "admin", "finance")
    def submit_payment(order_id):
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        if current_user.role != "buyer" or current_user.company_id != order.buyer_company_id:
            abort(404)
        buyer_company = Company.query.filter_by(
            id=order.buyer_company_id
        ).with_for_update().populate_existing().first_or_404()
        if buyer_company.verification_status != "verified":
            abort(404)
        if order.status not in ("created", "supplier_confirmed"):
            abort(409, description="Konfirmasi pembayaran hanya dapat diajukan sebelum order mulai berjalan atau selesai.")
        if PaymentRefund.query.join(PaymentRecord).filter(
            PaymentRecord.order_id == order.id
        ).first():
            abort(409, description="Pengajuan pembayaran baru tidak dapat dibuat setelah refund mulai dicatat.")
        invoice = ensure_order_invoice(order, current_user.id)
        if invoice is None:
            abort(409, description="Proforma invoice belum tersedia.")
        try:
            invoice_total = Decimal(str(invoice.total_amount))
        except (InvalidOperation, ValueError, TypeError):
            abort(409, description="Nominal proforma invoice tidak valid.")
        if (not invoice_total.is_finite() or invoice_total <= 0
                or invoice_total != invoice_total.to_integral_value()):
            abort(409, description="Pengajuan pembayaran manual harus menggunakan total invoice berupa rupiah bulat positif.")
        reference = request.form.get("transaction_reference", "").strip()
        try:
            reference = bounded_platform_text(reference, "Referensi transaksi", 120, required=True)
        except ValueError as exc:
            abort(400, description=str(exc))
        if not reference or len(reference) > 120:
            abort(400, description="Nomor referensi transfer wajib diisi (maksimal 120 karakter).")
        reference = " ".join(reference.split())
        duplicate_reference = PaymentRecord.query.filter(
            func.lower(func.trim(PaymentRecord.transaction_reference)) == reference.casefold()
        ).first()
        if duplicate_reference:
            abort(409, description="Referensi transfer sudah digunakan atau order sudah memiliki pengajuan pembayaran aktif.")
        proof = OrderDocument.query.filter_by(
            order_id=order.id, uploaded_by_company_id=current_user.company_id
        ).filter(func.lower(OrderDocument.document_type) == "bukti transfer").order_by(
            OrderDocument.created_at.desc(), OrderDocument.id.desc()
        ).first()
        if proof is None:
            abort(400, description="Unggah dokumen dengan keterangan persis 'Bukti transfer' sebelum mengirim konfirmasi.")
        if PaymentRecord.query.filter(PaymentRecord.order_id == order.id,
                PaymentRecord.status.in_(("submitted", "verified"))).first():
            abort(409, description="Pembayaran order sudah menunggu pemeriksaan atau telah diverifikasi.")
        payment = PaymentRecord(order_id=order.id, submitted_by_user_id=current_user.id,
            amount=invoice.total_amount, transaction_reference=reference,
            proof_document_id=proof.id)
        try:
            db.session.add(payment)
            db.session.flush()
            db.session.add(AuditLog(actor_user_id=current_user.id, event="PAYMENT_SUBMITTED_FOR_REVIEW",
                object_type="order", object_id=order.id, details=f"Pembayaran #{payment.id} diajukan untuk verifikasi manual."))
            notify_admins("Konfirmasi pembayaran baru",
                f"Buyer mengirim konfirmasi pembayaran order #{order.id}.", url_for("admin_payments"))
            notify_company(order.supplier_company_id, "Konfirmasi pembayaran dikirim",
                f"Pembayaran order #{order.id} menunggu verifikasi admin.", url_for("order_detail", order_id=order.id))
            enqueue_admin_email(f"manual-payment:{payment.id}", f"Konfirmasi pembayaran baru · Order #{order.id}",
                f"Buyer mengirim konfirmasi transfer manual untuk order #{order.id}. Silakan periksa bukti dan verifikasi melalui control center.",
                url_for("admin_payments"))
            enqueue_company_email(order.supplier_company_id, f"manual-payment:{payment.id}:supplier",
                f"Pembayaran diajukan · Order #{order.id}",
                f"Buyer mengirim konfirmasi pembayaran untuk order #{order.id}. Pembayaran menunggu pemeriksaan admin.",
                url_for("order_detail", order_id=order.id))
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, description="Referensi transfer ini sudah pernah digunakan pada pengajuan pembayaran AlatHub.")
        flash("Konfirmasi pembayaran dikirim. Belum berstatus lunas sampai diverifikasi admin.")
        return redirect(url_for("order_detail", order_id=order.id))

    @app.get("/admin/commission")
    @role_required("admin")
    def admin_commission():
        per_page = 50
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        total_rows = CommissionLedger.query.count()
        page_count = max(1, (total_rows + per_page - 1) // per_page)
        page_number = min(page_number, page_count)
        ledger = CommissionLedger.query.order_by(
            CommissionLedger.created_at.desc(), CommissionLedger.id.desc()
        ).offset((page_number - 1) * per_page).limit(per_page).all()
        total_due = db.session.query(func.coalesce(func.sum(CommissionLedger.commission_amount), 0)).filter(
            CommissionLedger.status == "due").scalar()
        rate = current_commission_bps()
        body = """
        <section class="panel"><h1>Komisi dan pendapatan AlatHub</h1>
        <p>Tarif saat ini: <b>{{ '%.2f'|format(rate / 100) }}%</b> ({{ rate }} basis points)</p>
        <form method="post" action="/admin/commission/rate" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Tarif komisi supplier (%) · 0 sampai 20</label>
        <input name="rate_percent" type="number" min="0" max="20" step="0.01" value="{{ '%.2f'|format(rate / 100) }}" required>
        <button>Simpan tarif untuk order baru</button></form>
        <p>Total komisi jatuh tempo: <b>Rp {{ total_due }}</b></p>
        <p>Komisi dibekukan sebagai snapshot saat order dibuat; perubahan tarif hanya berlaku untuk order baru. Komisi belum otomatis dipotong atau ditagih.</p>
        {% for row in ledger %}<article class="item"><b><a href="/orders/{{ row.order_id }}">Order #{{ row.order_id }}</a></b>
        <p>Supplier ID {{ row.supplier_company_id }} · Tarif {{ '%.2f'|format(row.rate_bps / 100) }}% · Dasar Rp {{ row.basis_amount }} · Komisi Rp {{ row.commission_amount }}</p>
        <p>Status: {{ row.status }} · {{ row.created_at }}</p>{% if row.payment_reference %}<p>Referensi pembayaran: {{ row.payment_reference }} · Diterima {{ row.paid_at }}</p>{% endif %}
        {% if row.status == 'due' %}<form method="post" action="/admin/commission/{{ row.id }}/mark-paid" class="item">
<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
<input name="payment_reference" maxlength="120" placeholder="Referensi transfer komisi supplier" required>
<button>Catat komisi diterima</button></form>{% endif %}
{% if row.status in ['due','pending_completion'] %}<form method="post" action="/admin/commission/{{ row.id }}/waive">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input name="reason" maxlength="500" placeholder="Alasan pembebasan komisi" required>
        <button>Waive komisi (catat alasan)</button></form>{% endif %}
        {% if row.admin_note %}<p>Catatan: {{ row.admin_note }}</p>{% endif %}</article>{% else %}<p>Belum ada catatan komisi.</p>{% endfor %}
        <nav aria-label="Navigasi halaman ledger komisi" class="item">
        <p>Menampilkan {{ ledger|length }} dari {{ total_rows }} ledger · Halaman {{ page_number }} dari {{ page_count }}</p>
        {% if page_number > 1 %}<a href="{{ url_for('admin_commission', page=page_number-1) }}">← Sebelumnya</a>{% endif %}
        {% if page_number < page_count %}<a href="{{ url_for('admin_commission', page=page_number+1) }}">Berikutnya →</a>{% endif %}
        </nav></section>"""
        return page("Komisi AlatHub", body, ledger=ledger, total_due=total_due, rate=rate,
                    total_rows=total_rows, page_number=page_number, page_count=page_count)

    @app.get("/commission/<int:ledger_id>/invoice")
    @login_required
    def supplier_commission_invoice(ledger_id):
        ledger = db.get_or_404(CommissionLedger, ledger_id)
        if current_user.role != "admin" and not (
            current_user.role == "supplier" and current_user.company_id == ledger.supplier_company_id
        ):
            abort(404)
        if current_user.role != "admin":
            require_active_company_membership()
        order = db.get_or_404(Order, ledger.order_id)
        # Treat the ledger's supplier as a tenant boundary, not merely a label.
        # Refuse to render commercial details if a legacy/corrupt row links it
        # to a different order supplier or quote supplier.
        if order.supplier_company_id != ledger.supplier_company_id:
            abort(404)
        supplier = db.get_or_404(Company, ledger.supplier_company_id)
        buyer = db.get_or_404(Company, order.buyer_company_id)
        quote = db.get_or_404(Quote, order.quote_id)
        if quote.supplier_company_id != ledger.supplier_company_id:
            abort(404)
        invoice_number = "AH-KOM-{}-{:06d}".format(ledger.created_at.strftime("%Y%m%d"), ledger.id)
        body = """
        <section class="panel">
          <p><a href="{{ url_for('order_detail', order_id=order.id) }}">← Kembali ke order #{{ order.id }}</a></p>
          <h1>Tagihan Komisi AlatHub</h1>
          <h2>{{ invoice_number }}</h2>
          <p><b>Tanggal:</b> {{ ledger.created_at }}</p>
          <p><b>Ditagihkan kepada:</b> {{ supplier.name }}</p>
          <p><b>Referensi transaksi:</b> Order #{{ order.id }} · {{ quote.rfq.title }}</p>
          <p><b>Pihak pembeli:</b> {{ buyer.name }}</p>
          <table style="width:100%;border-collapse:collapse">
            <tr><th style="text-align:left;padding:8px;border-bottom:1px solid #ddd">Uraian</th><th style="text-align:right;padding:8px;border-bottom:1px solid #ddd">Nilai</th></tr>
            <tr><td style="padding:8px">Nilai dasar komisi (subtotal seluruh item)</td><td style="text-align:right;padding:8px">Rp {{ ledger.basis_amount }}</td></tr>
            <tr><td style="padding:8px">Tarif komisi snapshot</td><td style="text-align:right;padding:8px">{{ '%.2f'|format(ledger.rate_bps / 100) }}%</td></tr>
            <tr><th style="text-align:left;padding:8px;border-top:2px solid #333">Jumlah komisi</th><th style="text-align:right;padding:8px;border-top:2px solid #333">Rp {{ ledger.commission_amount }}</th></tr>
          </table>
          <p><b>Status:</b> {{ ledger.status }}</p>
          {% if ledger.status == 'paid' %}<p><b>Referensi penerimaan:</b> {{ ledger.payment_reference }} · {{ ledger.paid_at }}</p>{% endif %}
          {% if ledger.admin_note %}<p><b>Catatan admin:</b> {{ ledger.admin_note }}</p>{% endif %}
          <p class="muted">Dokumen tagihan internal AlatHub, bukan faktur pajak. Pembayaran dilakukan melalui instruksi resmi AlatHub; status lunas hanya dicatat setelah admin memeriksa penerimaan dana. Nilai dasar dan tarif mengikuti snapshot saat order dibuat.</p>
          <button onclick="window.print()">Cetak / Simpan PDF</button>
        </section>"""
        return page("Tagihan Komisi", body, ledger=ledger, order=order, supplier=supplier,
                    buyer=buyer, quote=quote, invoice_number=invoice_number)

    @app.post("/admin/commission/rate")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def update_commission_rate():
        raw = request.form.get("rate_percent", "").strip()
        try:
            percent = Decimal(raw)
        except Exception:
            abort(400, description="Tarif komisi tidak valid.")
        if not percent.is_finite() or percent < 0 or percent > 20:
            abort(400, description="Tarif komisi harus antara 0 dan 20 persen.")
        bps_decimal = percent * 100
        if bps_decimal != bps_decimal.to_integral_value():
            abort(400, description="Tarif komisi maksimal dua angka desimal.")
        bps = int(bps_decimal)
        setting = PlatformSetting.query.filter_by(key="commission_rate_bps").first()
        if setting is None:
            setting = PlatformSetting(key="commission_rate_bps", value=str(bps))
            db.session.add(setting)
        else:
            setting.value = str(bps)
        setting.updated_by_user_id = current_user.id
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMMISSION_RATE_CHANGED",
            object_type="platform_setting", object_id=setting.id,
            details=f"Tarif komisi diubah menjadi {bps} bps untuk order baru."))
        db.session.commit()
        flash("Tarif komisi tersimpan dan hanya berlaku untuk order baru.")
        return redirect(url_for("admin_commission"))

    @app.post("/admin/commission/<int:ledger_id>/mark-paid")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def mark_commission_paid(ledger_id):
        ledger_ref = db.session.get(CommissionLedger, ledger_id)
        if ledger_ref is None:
            abort(404)
        order = Order.query.filter_by(id=ledger_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        ledger = CommissionLedger.query.filter_by(
            id=ledger_id, order_id=order.id
        ).with_for_update().populate_existing().first_or_404()
        if ledger.supplier_company_id != order.supplier_company_id:
            abort(409, description="Data perusahaan pada ledger komisi tidak konsisten dengan order.")
        if ledger.status != "due":
            abort(409, description="Hanya komisi jatuh tempo yang dapat dicatat lunas.")
        try:
            reference = require_platform_safe_text(request.form.get("payment_reference", "").strip())
        except ValueError as exc:
            abort(400, description=str(exc))
        reference = " ".join(reference.split())
        if not reference or len(reference) > 120:
            abort(400, description="Referensi pembayaran komisi wajib diisi.")
        if CommissionLedger.query.filter(
            CommissionLedger.status == "paid",
            func.lower(func.trim(CommissionLedger.payment_reference)) == reference.casefold(),
        ).first():
            abort(409, description="Referensi penerimaan komisi sudah digunakan pada ledger lain.")
        ledger.status = "paid"
        ledger.payment_reference = reference
        ledger.paid_by_user_id = current_user.id
        ledger.paid_at = utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMMISSION_MARKED_PAID",
            object_type="order", object_id=ledger.order_id,
            details=f"Komisi Rp {ledger.commission_amount} diterima; referensi {reference}"))
        enqueue_company_email(
            ledger.supplier_company_id,
            f"commission-paid:{ledger.id}",
            f"Komisi AlatHub untuk order #{order.id} telah diterima",
            f"Pembayaran komisi AlatHub sebesar Rp {ledger.commission_amount} telah dicatat diterima. Referensi: {reference}.",
            url_for("supplier_commission_invoice", ledger_id=ledger.id),
        )
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            abort(409, description="Referensi penerimaan komisi sudah digunakan pada ledger lain.")
        db.session.commit()
        flash("Penerimaan komisi dicatat. Pastikan transfer benar-benar sudah masuk.")
        return redirect(url_for("admin_commission"))
    @app.post("/admin/commission/<int:ledger_id>/waive")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def waive_commission(ledger_id):
        ledger_ref = db.session.get(CommissionLedger, ledger_id)
        if ledger_ref is None:
            abort(404)
        order = Order.query.filter_by(id=ledger_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        ledger = CommissionLedger.query.filter_by(
            id=ledger_id, order_id=order.id
        ).with_for_update().populate_existing().first_or_404()
        if ledger.supplier_company_id != order.supplier_company_id:
            abort(409, description="Data perusahaan pada ledger komisi tidak konsisten dengan order.")
        if ledger.status not in ("due", "pending_completion"):
            abort(409, description="Komisi tidak dapat dibebaskan pada status ini.")
        try:
            reason = bounded_platform_text(request.form.get("reason"), "Alasan perubahan", 1000)
        except ValueError as exc:
            abort(400, description=str(exc))
        if not reason or len(reason) > 500:
            abort(400, description="Alasan pembebasan wajib diisi (maksimal 500 karakter).")
        ledger.status = "waived"
        ledger.admin_note = reason
        ledger.waived_by_user_id = current_user.id
        ledger.waived_at = utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMMISSION_WAIVED",
            object_type="order", object_id=ledger.order_id, details=reason))
        enqueue_company_email(
            ledger.supplier_company_id,
            f"commission-waived:{ledger.id}",
            f"Komisi AlatHub untuk order #{order.id} dibebaskan",
            f"Komisi AlatHub sebesar Rp {ledger.commission_amount} untuk order #{order.id} telah dibebaskan. Alasan: {reason}",
            url_for("supplier_commission_invoice", ledger_id=ledger.id),
        )
        db.session.commit()
        flash("Pembebasan komisi tercatat.")
        return redirect(url_for("admin_commission"))


    @app.get("/admin/email-outbox")
    @role_required("admin")
    def admin_email_outbox():
        status_filter = request.args.get("status", "all").strip()
        if status_filter not in ("all", "pending", "retry", "sent", "dead"):
            abort(400, description="Filter antrean email tidak valid.")
        query = EmailOutbox.query
        if status_filter != "all":
            query = query.filter(EmailOutbox.status == status_filter)
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        page_size = 50
        total_messages = query.count()
        total_pages = max(1, (total_messages + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        messages = query.order_by(EmailOutbox.created_at.desc(), EmailOutbox.id.desc()).offset(
            (page_number - 1) * page_size
        ).limit(page_size).all()
        counts = {status: EmailOutbox.query.filter_by(status=status).count()
            for status in ("pending", "retry", "sent", "dead")}
        body = """
        <section class="panel"><h1>Antrean email transaksional</h1>
        <p>Email transaksi dikirim oleh worker terpisah. Isi pesan tidak ditampilkan di control center untuk membatasi paparan data.</p>
        <div class="grid">
        {% for status, count in counts.items() %}<article class="item"><b>{{ status|capitalize }}</b><p>{{ count }}</p></article>{% endfor %}
        </div>
        <form method="get" class="item"><label>Filter status</label><select name="status">
        {% for status in ['all','pending','retry','sent','dead'] %}<option value="{{ status }}" {% if status_filter == status %}selected{% endif %}>{{ status }}</option>{% endfor %}
        </select><button>Filter</button> <a href="/admin/email-outbox">Reset</a></form>
        <p><b>{{ total_messages }}</b> pesan pada filter ini · Halaman {{ page_number }} dari {{ total_pages }}.</p>
        {% for row in messages %}<article class="item"><b>{{ row.subject }}</b>
        <p>{{ row.recipient_email }} · {{ row.status }} · Percobaan: {{ row.attempt_count }}</p>
        <small>Dibuat: {{ row.created_at }}{% if row.sent_at %} · Terkirim: {{ row.sent_at }}{% endif %}</small>
        {% if row.last_error %}<p class="muted">Catatan: {{ row.last_error }}</p>{% endif %}
        {% if row.status == 'dead' %}<form method="post" action="/admin/email-outbox/{{ row.id }}/retry">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Coba kirim ulang</button></form>{% endif %}
        </article>{% else %}<p>Tidak ada email untuk filter ini.</p>{% endfor %}
        {% if total_pages > 1 %}<nav aria-label="Navigasi antrean email">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('admin_email_outbox', status=status_filter, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('admin_email_outbox', status=status_filter, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        <p class="muted">Email yang gagal delapan kali masuk status dead dan dapat dicoba ulang setelah konfigurasi SMTP diperbaiki.</p>
        </section>"""
        return page("Antrean Email", body, messages=messages, counts=counts, status_filter=status_filter, total_messages=total_messages, page_number=page_number, total_pages=total_pages)


    @app.post("/admin/email-outbox/<int:email_id>/retry")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def retry_email_outbox(email_id):
        row = EmailOutbox.query.filter_by(id=email_id).with_for_update().populate_existing().first_or_404()
        if row.status != "dead":
            abort(409, description="Hanya email berstatus dead yang dapat dimasukkan ulang secara manual.")
        previous_attempt_count = row.attempt_count
        previous_error = row.last_error or "tidak ada"
        row.status = "pending"
        row.attempt_count = 0
        row.next_attempt_at = utcnow()
        row.last_error = ""
        db.session.add(AuditLog(actor_user_id=current_user.id, event="EMAIL_OUTBOX_MANUAL_RETRY",
            object_type="email_outbox", object_id=row.id,
            details=(f"Email antrean untuk {row.recipient_email} dimasukkan ulang oleh admin. "
                f"Percobaan sebelumnya: {previous_attempt_count}; catatan terakhir: {previous_error}.")))
        db.session.commit()
        flash("Email dimasukkan kembali ke antrean. Worker akan memprosesnya pada siklus berikutnya.")
        return redirect(url_for("admin_email_outbox", status="pending"))


    @app.post("/admin/payments/<int:payment_id>/midtrans/reconcile")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def reconcile_midtrans_payment(payment_id):
        payment = PaymentRecord.query.filter_by(id=payment_id).first_or_404()
        payment_method = payment.method
        payment_status = payment.status
        provider_order_id = payment.provider_order_id
        order_id = payment.order_id
        # Release the read transaction/connection before the provider network call.
        db.session.rollback()
        if payment_method != "midtrans_snap" or payment_status not in ("submitted", "rejected", "verified") or not provider_order_id:
            abort(409, description="Hanya payment attempt Midtrans berstatus submitted, rejected, atau verified yang dapat direkonsiliasi.")
        try:
            canonical = payment_gateway.fetch_midtrans_status(provider_order_id, config=app.config)
        except payment_gateway.PaymentGatewayError as exc:
            abort(503, description=f"Status Midtrans belum dapat diperiksa: {exc}")
        result = apply_midtrans_provider_status(
            payment_id, order_id, provider_order_id, canonical,
            source="admin_reconciliation",
        )
        if not result["duplicate"]:
            db.session.add(AuditLog(actor_user_id=current_user.id,
                event="MIDTRANS_PAYMENT_RECONCILED", object_type="order", object_id=order_id,
                details=f"Admin melakukan status inquiry kanonis Midtrans untuk payment #{payment_id}; status provider {canonical.get('transaction_status', 'unknown')}."))
            db.session.commit()
        flash("Status Midtrans diperiksa dari API provider. Status lokal diperbarui bila diperlukan.")
        return redirect(url_for("admin_payments", status="all"))


    @app.cli.command("reconcile-midtrans")
    @click.option("--older-than-minutes", type=click.IntRange(min=1, max=10080), default=10, show_default=True)
    @click.option("--limit", type=click.IntRange(min=1, max=1000), default=100, show_default=True)
    def reconcile_midtrans_command(older_than_minutes, limit):
        """Reconcile stale Midtrans attempts and monitor recent verified receipts for reversals."""
        cutoff = utcnow() - timedelta(minutes=older_than_minutes)
        rows = db.session.query(
            PaymentRecord.id, PaymentRecord.order_id, PaymentRecord.provider_order_id
        ).filter(
            PaymentRecord.method == "midtrans_snap",
            PaymentRecord.status.in_(("submitted", "rejected", "verified")),
            PaymentRecord.provider_order_id.isnot(None),
            PaymentRecord.created_at <= cutoff,
            or_(PaymentRecord.provider_checked_at.is_(None),
                PaymentRecord.provider_checked_at <= cutoff),
            # Continue monitoring recent verified receipts for provider-side reversals
            # even when the original webhook was lost. Bound the polling window to
            # avoid re-querying the entire historical payment ledger forever.
            or_(
                PaymentRecord.status.in_(("submitted", "rejected")),
                and_(
                    PaymentRecord.status == "verified",
                    PaymentRecord.paid_at >= utcnow() - timedelta(days=30),
                ),
            ),
        ).order_by(
            # Process unresolved submitted attempts first, then rejected attempts,
            # then monitor verified receipts for provider-side reversals. Within
            # each state, unchecked/oldest rows go first; every inquiry stamps the
            # row so a still-pending attempt rotates behind the rest of its state.
            case(
                (PaymentRecord.status == "submitted", 0),
                (PaymentRecord.status == "rejected", 1),
                else_=2,
            ),
            PaymentRecord.provider_checked_at.asc().nullsfirst(),
            PaymentRecord.created_at.asc(),
            PaymentRecord.id.asc(),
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
                    db.session.add(AuditLog(actor_user_id=None,
                        event="MIDTRANS_PAYMENT_RECONCILED", object_type="order", object_id=order_id,
                        details=f"Worker rekonsiliasi status kanonis Midtrans untuk payment #{payment_id}; status provider {canonical.get('transaction_status', 'unknown')}."))
                    db.session.commit()
                click.echo(f"payment={payment_id} status={canonical.get('transaction_status', 'unknown')} duplicate={result['duplicate']}")
            except Exception as exc:
                failures += 1
                db.session.rollback()
                # Failed inquiries also advance the queue cursor, then become
                # eligible again on a later worker cycle.
                db.session.query(PaymentRecord).filter(
                    PaymentRecord.id == payment_id,
                    PaymentRecord.order_id == order_id,
                    PaymentRecord.provider_order_id == provider_order_id,
                    # Failed inquiries must advance the polling cursor for verified
                    # receipts too; otherwise one unavailable provider transaction
                    # can monopolize every bounded reconciliation batch.
                    PaymentRecord.status.in_(("submitted", "rejected", "verified")),
                ).update(
                    {PaymentRecord.provider_checked_at: utcnow()},
                    synchronize_session=False,
                )
                db.session.commit()
                click.echo(f"payment={payment_id} error={type(exc).__name__}: {exc}", err=True)
        if failures:
            raise click.ClickException(f"{failures} Midtrans payment attempt(s) could not be reconciled; rerun after provider/database recovery.")


    @app.get("/admin/payments")
    @role_required("admin")
    def admin_payments():
        status_filter = request.args.get("status", "submitted").strip().lower()
        if status_filter not in ("all", "submitted", "verified", "rejected"):
            abort(400, description="Filter status pembayaran tidak valid.")
        page_size = 25
        page_number = max(1, request.args.get("page", 1, type=int) or 1)
        payment_query = PaymentRecord.query
        if status_filter != "all":
            payment_query = payment_query.filter(PaymentRecord.status == status_filter)
        total_payments = payment_query.count()
        total_pages = max(1, (total_payments + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        payments = payment_query.order_by(
            PaymentRecord.created_at.desc(), PaymentRecord.id.desc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        order_ids = [payment.order_id for payment in payments]
        cancelled_order_ids = {row[0] for row in db.session.query(Order.id).filter(
            Order.id.in_(order_ids), Order.status == "cancelled"
        ).all()} if order_ids else set()
        # New manual-payment attempts retain the exact proof uploaded at
        # submission. Only legacy rows without a document link use the latest
        # proof on the order as a backward-compatible review fallback.
        proof_documents = {}
        linked_document_ids = [payment.proof_document_id for payment in payments
            if payment.method == "bank_transfer_manual" and payment.proof_document_id]
        if linked_document_ids:
            linked_proofs = OrderDocument.query.filter(
                OrderDocument.id.in_(linked_document_ids)
            ).all()
            linked_by_id = {proof.id: proof for proof in linked_proofs}
            proof_documents.update({
                payment.id: linked_by_id[payment.proof_document_id]
                for payment in payments
                if payment.proof_document_id in linked_by_id
            })
        legacy_order_ids = {payment.order_id for payment in payments
            if payment.method == "bank_transfer_manual" and not payment.proof_document_id}
        if legacy_order_ids:
            ranked_proofs = db.session.query(
                OrderDocument.id.label("document_id"),
                func.row_number().over(
                    partition_by=OrderDocument.order_id,
                    order_by=(OrderDocument.created_at.desc(), OrderDocument.id.desc()),
                ).label("proof_rank"),
            ).filter(
                OrderDocument.order_id.in_(legacy_order_ids),
                func.lower(OrderDocument.document_type) == "bukti transfer",
            ).subquery()
            proof_rows = OrderDocument.query.join(
                ranked_proofs, OrderDocument.id == ranked_proofs.c.document_id
            ).filter(ranked_proofs.c.proof_rank == 1).all()
            legacy_by_order = {proof.order_id: proof for proof in proof_rows}
            for payment in payments:
                if payment.method == "bank_transfer_manual" and not payment.proof_document_id:
                    proof_documents[payment.id] = legacy_by_order.get(payment.order_id)
        refunds = {}
        refund_totals = {}
        if order_ids:
            refund_totals = dict(
                db.session.query(PaymentRefund.payment_id, func.sum(PaymentRefund.amount))
                .join(PaymentRecord, PaymentRecord.id == PaymentRefund.payment_id)
                .filter(PaymentRecord.order_id.in_(order_ids))
                .group_by(PaymentRefund.payment_id)
                .all()
            )
            ranked_refunds = db.session.query(
                PaymentRefund.id.label("refund_id"),
                func.row_number().over(
                    partition_by=PaymentRefund.payment_id,
                    order_by=(PaymentRefund.created_at.desc(), PaymentRefund.id.desc()),
                ).label("refund_rank"),
            ).join(PaymentRecord, PaymentRecord.id == PaymentRefund.payment_id).filter(
                PaymentRecord.order_id.in_(order_ids)
            ).subquery()
            refund_rows = PaymentRefund.query.join(
                ranked_refunds, PaymentRefund.id == ranked_refunds.c.refund_id
            ).filter(ranked_refunds.c.refund_rank <= 5).order_by(
                PaymentRefund.created_at.desc(), PaymentRefund.id.desc()
            ).all()
            for refund in refund_rows:
                refunds.setdefault(refund.payment_id, []).append(refund)
        provider_adjustments = {}
        if payments:
            adjustment_rows = PaymentProviderAdjustment.query.filter(
                PaymentProviderAdjustment.payment_id.in_([row.id for row in payments])
            ).all()
            provider_adjustments = {row.payment_id: row for row in adjustment_rows}
            for row in adjustment_rows:
                if row.status == "reconciled" and row.amount is not None:
                    refund_totals[row.payment_id] = (
                        Decimal(str(refund_totals.get(row.payment_id, 0)))
                        + Decimal(str(row.amount))
                    )
        payment_alerts = {}
        duplicate_siblings = {}
        duplicate_sibling_counts = {}
        if payments:
            page_payment_ids = [payment.id for payment in payments]
            gateway_alert_rows = db.session.query(
                PaymentGatewayEvent.payment_id,
                func.max(case(
                    (PaymentGatewayEvent.processing_result == "provider_reversal_after_paid", 4),
                    (PaymentGatewayEvent.processing_result == "provider_adjustment_after_paid", 3),
                    (PaymentGatewayEvent.processing_result == "duplicate_paid_receipt", 2),
                    (PaymentGatewayEvent.processing_result == "paid_after_cancelled_order", 1),
                    else_=0,
                )).label("alert_priority"),
            ).filter(
                PaymentGatewayEvent.payment_id.in_(page_payment_ids),
                PaymentGatewayEvent.processing_result.in_(
                    ("provider_reversal_after_paid", "provider_adjustment_after_paid",
                     "duplicate_paid_receipt", "paid_after_cancelled_order")
                ),
            ).group_by(PaymentGatewayEvent.payment_id).all()
            for payment_id, alert_priority in gateway_alert_rows:
                payment_alerts[payment_id] = (
                    "provider_reversal_after_paid" if alert_priority == 4
                    else ("provider_adjustment_after_paid" if alert_priority == 3
                    else ("duplicate_paid_receipt" if alert_priority == 2
                    else "paid_after_cancelled_order"))
                )
            # The adjustment ledger is the durable source of truth for a pending
            # provider refund/chargeback. Keep the admin warning visible even if
            # an older or repaired gateway-event row is missing its alert marker.
            for payment_id, adjustment in provider_adjustments.items():
                # A pending adjustment is the latest unresolved provider state.
                # Historical reversal events remain in the audit trail, but must
                # not mask a later settlement followed by a refund/chargeback.
                if adjustment.status == "pending":
                    payment_alerts[payment_id] = "provider_adjustment_after_paid"
            for payment in payments:
                if payment.status == "verified" and "DUPLIKAT PEMBAYARAN" in (payment.admin_note or ""):
                    payment_alerts[payment.id] = "duplicate_paid_receipt"
            duplicate_order_ids = {
                payment.order_id for payment in payments
                if payment_alerts.get(payment.id) == "duplicate_paid_receipt"
            }
            if duplicate_order_ids:
                duplicate_sibling_counts = dict(
                    db.session.query(PaymentRecord.order_id, func.count(PaymentRecord.id))
                    .filter(
                        PaymentRecord.order_id.in_(duplicate_order_ids),
                        PaymentRecord.status == "verified",
                    ).group_by(PaymentRecord.order_id).all()
                )
                ranked_siblings = db.session.query(
                    PaymentRecord.id.label("payment_id"),
                    func.row_number().over(
                        partition_by=PaymentRecord.order_id,
                        order_by=(PaymentRecord.created_at.desc(), PaymentRecord.id.desc()),
                    ).label("sibling_rank"),
                ).filter(
                    PaymentRecord.order_id.in_(duplicate_order_ids),
                    PaymentRecord.status == "verified",
                ).subquery()
                sibling_rows = PaymentRecord.query.join(
                    ranked_siblings, PaymentRecord.id == ranked_siblings.c.payment_id
                ).filter(ranked_siblings.c.sibling_rank <= 5).order_by(
                    PaymentRecord.created_at.desc(), PaymentRecord.id.desc()
                ).all()
                for sibling in sibling_rows:
                    duplicate_siblings.setdefault(sibling.order_id, []).append(sibling)
        refund_balances = {}
        for payment in payments:
            refunded = refund_totals.get(payment.id) or Decimal("0.00")
            paid_amount = Decimal(str(payment.amount))
            summary = summarize_payment_state(paid_amount, refunded, payment.status)
            refund_balances[payment.id] = {
                "refunded": refunded,
                "remaining": summary["remaining_refundable"],
                "summary": summary,
            }
        body = """
        <section class="panel"><h1>Rekonsiliasi pembayaran dan refund</h1>
        <p>Admin wajib mencocokkan mutasi bank, nominal proforma, dan bukti transfer. Aplikasi belum memproses transfer atau escrow otomatis. Catatan refund hanya dibuat setelah transfer pengembalian dana benar-benar dilakukan di bank.</p>
        <form method="get"><label>Filter status pembayaran</label><select name="status">
        {% for value, label in [('submitted','Menunggu pemeriksaan'),('verified','Terverifikasi'),('rejected','Ditolak'),('all','Semua status')] %}
        <option value="{{ value }}" {% if status_filter == value %}selected{% endif %}>{{ label }}</option>{% endfor %}
        </select><button>Filter</button> <a href="/admin/payments">Reset ke antrean pemeriksaan</a></form>
        <p>{{ total_payments }} pembayaran sesuai filter · Halaman {{ page_number }} dari {{ total_pages }} · Maksimal {{ page_size }} per halaman.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi antrean pembayaran">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('admin_payments', status=status_filter, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('admin_payments', status=status_filter, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        {% for p in payments %}<article class="item"><b><a href="/orders/{{ p.order_id }}">Order #{{ p.order_id }}</a> · Rp {{ p.amount }}</b>
        <p>Metode: {{ p.method }} · Status catatan bruto: {{ p.status }} · Status efektif: {{ refund_balances[p.id].summary.effective_status }}</p>
        <p>Referensi: {{ p.transaction_reference }}</p>
        {% if p.method == 'midtrans_snap' %}<p>Midtrans: mode {{ p.provider_mode or 'belum tercatat' }} · ID transaksi {{ p.provider_order_id or 'belum tersedia' }}</p>{% endif %}
        {% if payment_alerts.get(p.id) == 'duplicate_paid_receipt' or (p.admin_note and 'penerimaan kedua' in p.admin_note|lower and p.order_id in cancelled_order_ids) %}
        <p class="alert"><strong>PERLU TINDAK LANJ:</strong> Kemungkinan pembayaran ganda. Periksa penerimaan lain pada order ini dan proses refund bila diperlukan.
        {% if p.order_id in cancelled_order_ids %} Order juga sudah dibatalkan; jangan aktifkan kembali pemenuhan order.{% endif %}</p>
        <p>Pembayaran terverifikasi lain pada order ini:
        {% for sibling in duplicate_siblings.get(p.order_id, []) %}{% if sibling.id != p.id %}
        <a href="/orders/{{ p.order_id }}">Pembayaran #{{ sibling.id }} (Rp {{ sibling.amount }})</a>{% endif %}{% endfor %}
        {% if duplicate_sibling_counts.get(p.order_id, 0) > 5 %}<span class="muted">Menampilkan 5 pembayaran terverifikasi terbaru dari {{ duplicate_sibling_counts[p.order_id] }}; buka riwayat order untuk seluruhnya.</span>{% endif %}</p>
        {% elif p.status == 'verified' and p.admin_note and p.admin_note.startswith('DANA DITERIMA SETELAH ORDER DIBATALKAN') %}
         <p class="alert"><strong>PERLU TINDAK LANJ:</strong> Transfer manual diverifikasi setelah order dibatalkan. Order tetap dibatalkan; admin harus memastikan dana dikembalikan dan mencatat bukti refund.</p>
        {% elif payment_alerts.get(p.id) == 'paid_after_cancelled_order' or (p.status == 'verified' and p.admin_note and 'dana midtrans terkonfirmasi setelah order dibatalkan' in p.admin_note|lower) %}
        <p class="alert"><strong>PERLU TINDAK LANJ:</strong> Dana Midtrans diterima setelah order dibatalkan. Order juga sudah dibatalkan; jangan aktifkan kembali pemenuhan order. Admin harus merekonsiliasi penerimaan dan refund.</p>
        {% elif payment_alerts.get(p.id) == 'provider_reversal_after_paid' %}
        <p class="alert"><strong>PERLU TINDAK LANJ — REVERSAL PROVIDER MIDTRANS:</strong> Transaksi yang sebelumnya terkonfirmasi berubah menjadi deny/cancel. Segera cocokkan mutasi dana, status order, dan pemenuhan; jangan menganggap pembayaran masih diterima.</p>
        {% elif payment_alerts.get(p.id) == 'provider_adjustment_after_paid' %}
        <p class="alert"><strong>PERLU TINDAK LANJ — PENYESUAIAN PROVIDER MIDTRANS:</strong> Midtrans melaporkan refund/partial refund/chargeback setelah pembayaran terverifikasi. Status bruto tetap verified; angka refund manual di bawah belum otomatis memasukkan penyesuaian provider. Cocokkan refund_amount, detail refund/chargeback, dan konfirmasi bank/provider sebelum menetapkan dana bersih atau melakukan refund tambahan.</p>
        {% endif %}
        {% if provider_adjustments.get(p.id) %}
        <p>Penyesuaian Midtrans: {{ provider_adjustments[p.id].provider_status }} · Nominal: {% if provider_adjustments[p.id].amount is not none %}Rp {{ provider_adjustments[p.id].amount }}{% else %}belum tersedia{% endif %} · Rekonsiliasi: {{ provider_adjustments[p.id].status }}</p>
        {% if provider_adjustments[p.id].status == 'pending' %}
        <form method="post" action="/admin/payments/{{ p.id }}/provider-adjustment/reconcile" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        {% if provider_adjustments[p.id].amount is none %}<label>Nominal penyesuaian terkonfirmasi (Rp)</label><input name="provider_amount" type="number" min="0" step="1" required>{% endif %}
        <label>Referensi bukti provider/bank yang dicocokkan</label><input name="provider_reference" maxlength="120" required>
        <label>Catatan rekonsiliasi</label><input name="admin_note" maxlength="500" required>
        <button>Tandai penyesuaian telah direkonsiliasi</button></form>
        {% else %}<p class="muted">Referensi: {{ provider_adjustments[p.id].provider_reference }} · {{ provider_adjustments[p.id].reconciliation_note }}</p>{% endif %}
        {% endif %}
        <p>Refund tercatat: Rp {{ '%.2f'|format(refund_balances[p.id].refunded) }} · Refund bank + penyesuaian provider terverifikasi · Sisa yang dapat direfund: Rp {{ '%.2f'|format(refund_balances[p.id].remaining) }}</p>
        {% if p.method == 'bank_transfer_manual' %}
        {% if proof_documents.get(p.id) %}<p><a href="/orders/{{ p.order_id }}/documents/{{ proof_documents[p.id].id }}">Buka bukti transfer privat</a></p>{% else %}<p class="alert">Bukti transfer manual tidak ditemukan; jangan verifikasi pembayaran ini.</p>{% endif %}
        {% elif p.method == 'midtrans_snap' %}
        <p class="muted">Bukti transfer manual tidak berlaku untuk Midtrans. Cocokkan status transaksi melalui API provider dan rekonsiliasi Midtrans.</p>
        {% endif %}
        <small>{{ p.created_at }}</small>
        {% if p.status in ('submitted', 'rejected', 'verified') and p.method == 'midtrans_snap' %}<form method="post" action="/admin/payments/{{ p.id }}/midtrans/reconcile" class="item"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Periksa ulang status dari Midtrans</button></form>{% endif %}
        {% if p.status == 'submitted' %}<form method="post" action="/admin/payments/{{ p.id }}/review">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input name="admin_note" maxlength="500" placeholder="Catatan verifikasi wajib diisi" required>
        <button name="decision" value="verified">Verifikasi diterima</button>
        <button name="decision" value="rejected">Tolak / tidak cocok</button></form>
        {% else %}<p>{{ p.admin_note }}</p>{% endif %}
        {% for refund in refunds.get(p.id, []) %}<p>Refund tercatat: Rp {{ refund.amount }} · Ref {{ refund.transaction_reference }} · {{ refund.created_at }} · {{ refund.admin_note }}</p>{% endfor %}
        {% if p.status == 'verified' and refund_balances[p.id].remaining > 0 and (not provider_adjustments.get(p.id) or provider_adjustments[p.id].status == 'reconciled') %}<form method="post" action="/admin/payments/{{ p.id }}/refund" class="item">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Nominal refund yang sudah benar-benar ditransfer (Rp)</label><input name="amount" type="number" min="1" max="{{ refund_balances[p.id].remaining }}" step="1" required>
        <label>Referensi transfer refund bank</label><input name="transaction_reference" maxlength="120" required>
        <label>Catatan / alasan refund</label><input name="admin_note" maxlength="500" required>
        <button>Catat refund yang telah ditransfer</button></form>
        {% elif p.status == 'verified' and provider_adjustments.get(p.id) and provider_adjustments[p.id].status == 'pending' %}<p class="alert">Tahan pencatatan refund manual dan jangan mengirim refund tambahan sampai seluruh penyesuaian Midtrans pada transaksi ini direkonsiliasi.</p>
        {% elif p.status == 'verified' %}<p class="muted">Seluruh nominal pembayaran sudah tercatat direfund.</p>{% endif %}</article>{% else %}<p>Belum ada pengajuan pembayaran.</p>{% endfor %}</section>"""
        return page("Rekonsiliasi Pembayaran", body, payments=payments, proof_documents=proof_documents,
            refunds=refunds, refund_balances=refund_balances,
            payment_alerts=payment_alerts, provider_adjustments=provider_adjustments,
            duplicate_siblings=duplicate_siblings,
            duplicate_sibling_counts=duplicate_sibling_counts,
            status_filter=status_filter, total_payments=total_payments,
            page_number=page_number, total_pages=total_pages, page_size=page_size,
            cancelled_order_ids=cancelled_order_ids)

    @app.post("/admin/payments/<int:payment_id>/review")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def review_payment(payment_id):
        # Lock the parent order first so payment submissions and admin reviews
        # serialize on the same row; then refresh/lock the payment record itself.
        payment_ref = db.session.get(PaymentRecord, payment_id)
        if payment_ref is None:
            abort(404)
        order = Order.query.filter_by(id=payment_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        payment = PaymentRecord.query.filter_by(id=payment_id).with_for_update().populate_existing().first()
        if payment is None:
            abort(404)
        if payment.status != "submitted":
            abort(409, description="Pembayaran sudah pernah ditinjau.")
        if payment.method == "midtrans_snap":
            abort(409, description="Pembayaran Midtrans hanya dapat dikonfirmasi melalui webhook provider yang telah direkonsiliasi.")
        decision = request.form.get("decision")
        note = request.form.get("admin_note", "").strip()
        try:
            note = bounded_platform_text(note, "Catatan admin", 1000)
        except ValueError as exc:
            abort(400, description=str(exc))
        if decision not in ("verified", "rejected") or not note or len(note) > 500:
            abort(400, description="Keputusan dan catatan verifikasi wajib diisi.")
        if decision == "verified":
            if payment.method == "bank_transfer_manual":
                if payment.proof_document_id:
                    # New attempts must be reviewed against the exact document
                    # captured at submission; another proof on the same order
                    # must never silently substitute for it.
                    proof = OrderDocument.query.filter_by(
                        id=payment.proof_document_id,
                        order_id=order.id,
                        uploaded_by_company_id=order.buyer_company_id,
                    ).filter(func.lower(OrderDocument.document_type) == "bukti transfer").first()
                else:
                    # Backward compatibility for historical rows created
                    # before proof_document_id existed.
                    proof = OrderDocument.query.filter_by(
                        order_id=order.id,
                        uploaded_by_company_id=order.buyer_company_id,
                    ).filter(func.lower(OrderDocument.document_type) == "bukti transfer").order_by(
                        OrderDocument.created_at.desc(), OrderDocument.id.desc()
                    ).first()
                if proof is None:
                    abort(409, description="Bukti transfer yang terikat pada pengajuan pembayaran ini wajib tersedia sebelum pembayaran manual dapat diverifikasi.")
            invoice = ensure_order_invoice(order, current_user.id)
            try:
                payment_amount = Decimal(str(payment.amount))
                invoice_total = Decimal(str(invoice.total_amount)) if invoice is not None else Decimal("0")
            except (InvalidOperation, ValueError, TypeError):
                abort(409, description="Nominal pembayaran atau proforma invoice tidak valid.")
            if (invoice is None or not payment_amount.is_finite() or payment_amount <= 0
                    or payment_amount != payment_amount.to_integral_value()
                    or not invoice_total.is_finite() or invoice_total <= 0
                    or invoice_total != invoice_total.to_integral_value()
                    or payment_amount != invoice_total):
                abort(409, description="Nominal pembayaran harus berupa rupiah bulat dan sama dengan total proforma invoice.")
            duplicate_reference = PaymentRecord.query.filter(
                func.lower(func.trim(PaymentRecord.transaction_reference)) ==
                    payment.transaction_reference.strip().casefold(),
                PaymentRecord.id != payment.id,
                PaymentRecord.status == "verified",
            ).first()
            if duplicate_reference:
                abort(409, description="Referensi transfer yang sama sudah diverifikasi pada pembayaran lain.")
            duplicate_order_receipt = PaymentRecord.query.filter(
                PaymentRecord.order_id == payment.order_id,
                PaymentRecord.status == "verified",
                PaymentRecord.id != payment.id,
            ).with_for_update().first() is not None
        else:
            duplicate_order_receipt = False
        late_manual_receipt = decision == "verified" and order.status == "cancelled"
        payment.status = decision
        if late_manual_receipt:
            payment.admin_note = (
                "DANA DITERIMA SETELAH ORDER DIBATALKAN"
                + (" — DUPLIKAT PEMBAYARAN" if duplicate_order_receipt else "")
                + f" — {note}"
            )[:500]
        elif duplicate_order_receipt:
            payment.admin_note = f"DUPLIKAT PEMBAYARAN — {note}"[:500]
        else:
            payment.admin_note = note
        payment.reviewed_by_user_id = current_user.id
        payment.reviewed_at = utcnow()
        audit_event = (
            "MANUAL_PAYMENT_RECEIVED_AFTER_ORDER_CANCELLATION" if late_manual_receipt
            else ("MANUAL_DUPLICATE_PAYMENT_REQUIRES_REFUND" if duplicate_order_receipt
                else ("PAYMENT_VERIFIED" if decision == "verified" else "PAYMENT_REJECTED"))
        )
        db.session.add(AuditLog(actor_user_id=current_user.id,
            event=audit_event, object_type="order", object_id=payment.order_id,
            details=f"Pembayaran #{payment.id}: {decision}; {payment.admin_note}"[:500]))
        if late_manual_receipt:
            notify_admins("Transfer diterima setelah order dibatalkan",
                f"Admin memverifikasi transfer manual pembayaran #{payment.id} untuk order #{order.id} yang sudah dibatalkan. Order tetap dibatalkan; pastikan dana dikembalikan dan catat bukti refund.",
                url_for("admin_payments", status="all"))
            enqueue_admin_email(f"manual-payment-late-cancelled:{payment.id}",
                f"Perlu rekonsiliasi transfer · AlatHub #{order.id}",
                f"Transfer manual pembayaran #{payment.id} untuk order #{order.id} terverifikasi setelah order dibatalkan. Order tetap dibatalkan; admin harus memastikan dana dikembalikan dan mencatat bukti refund.",
                url_for("admin_payments", status="all"))
        if duplicate_order_receipt:
            sibling = PaymentRecord.query.filter(
                PaymentRecord.order_id == order.id,
                PaymentRecord.status == "verified",
                PaymentRecord.id != payment.id,
            ).order_by(PaymentRecord.id.asc()).first()
            if late_manual_receipt:
                db.session.add(AuditLog(actor_user_id=current_user.id,
                    event="MANUAL_DUPLICATE_PAYMENT_REQUIRES_REFUND",
                    object_type="order", object_id=order.id,
                    details=f"Transfer manual #{payment.id} terverifikasi setelah pembayaran #{sibling.id if sibling else 'lain'} pada order yang dibatalkan; admin wajib merekonsiliasi kedua penerimaan dan refund."))
            notify_admins("Kemungkinan pembayaran ganda transfer manual",
                f"Transfer manual pembayaran #{payment.id} untuk order #{order.id} terverifikasi, sementara pembayaran #{sibling.id if sibling else 'lain'} juga sudah terverifikasi. Tinjau kedua penerimaan dan proses refund bila diperlukan.",
                url_for("admin_payments", status="all"))
            enqueue_admin_email(f"manual-duplicate-paid:{payment.id}",
                f"Perlu pemeriksaan pembayaran ganda · AlatHub #{order.id}",
                f"Transfer manual pembayaran #{payment.id} untuk order #{order.id} terverifikasi setelah pembayaran #{sibling.id if sibling else 'lain'}. Admin wajib memeriksa kedua penerimaan dan memproses refund bila diperlukan.",
                url_for("admin_payments", status="all"))
        if not late_manual_receipt and not duplicate_order_receipt:
            notify_company(order.buyer_company_id, "Hasil verifikasi pembayaran",
                f"Pembayaran order #{order.id}: {decision}. Catatan: {note}", url_for("order_detail", order_id=order.id))
            notify_company(order.supplier_company_id, "Hasil verifikasi pembayaran",
                f"Pembayaran order #{order.id}: {decision}.", url_for("order_detail", order_id=order.id))
        db.session.commit()
        flash("Hasil pemeriksaan pembayaran tersimpan.")
        return redirect(url_for("admin_payments", status="all") if (late_manual_receipt or duplicate_order_receipt) else url_for("admin_payments"))


    @app.post("/admin/payments/<int:payment_id>/refund")
    @role_required("admin")
    @limiter.limit("20 per hour")
    def record_payment_refund(payment_id):
        # Serialize refunds with payment review and other refund requests by
        # locking the parent order before refreshing/locking the payment row.
        payment_ref = db.session.get(PaymentRecord, payment_id)
        if payment_ref is None:
            abort(404)
        order = Order.query.filter_by(id=payment_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        payment = PaymentRecord.query.filter_by(id=payment_id).with_for_update().populate_existing().first()
        if payment is None:
            abort(404)
        if payment.status != "verified":
            abort(409, description="Refund hanya dapat dicatat untuk pembayaran yang sudah diverifikasi.")
        provider_adjustment = PaymentProviderAdjustment.query.filter_by(
            payment_id=payment.id
        ).with_for_update().first()
        if provider_adjustment and provider_adjustment.status != "reconciled":
            abort(409, description="Refund manual ditahan sampai penyesuaian Midtrans direkonsiliasi oleh admin.")
        provider_adjustment_amount = (
            Decimal(str(provider_adjustment.amount))
            if provider_adjustment and provider_adjustment.amount is not None
            else Decimal("0")
        )
        try:
            paid_amount = Decimal(str(payment.amount))
        except (InvalidOperation, ValueError, TypeError):
            abort(409, description="Nominal pembayaran sumber refund tidak valid.")
        if (not paid_amount.is_finite() or paid_amount <= 0
                or paid_amount != paid_amount.to_integral_value()):
            abort(409, description="Refund ditolak karena nominal pembayaran sumber bukan rupiah bulat positif.")
        try:
            amount = Decimal(request.form.get("amount", "").strip())
            reference = require_platform_safe_text(request.form.get("transaction_reference", "").strip())
            note = require_platform_safe_text(request.form.get("admin_note", "").strip())
        except (ValueError, ArithmeticError) as exc:
            abort(400, description="Nominal, referensi, atau catatan refund tidak valid.")
        try:
            normalized_amount = amount.quantize(Decimal("0.01"))
        except InvalidOperation:
            abort(400, description="Nominal refund terlalu besar atau formatnya tidak valid.")
        if (not amount.is_finite() or amount <= 0 or normalized_amount != amount
                or amount != amount.to_integral_value()):
            abort(400, description="Nominal refund IDR harus berupa rupiah bulat tanpa pecahan.")
        reference = " ".join(reference.split())
        if not reference or len(reference) > 120 or not note or len(note) > 500:
            abort(400, description="Referensi dan catatan refund wajib diisi.")
        if PaymentRefund.query.filter(
            func.lower(func.trim(PaymentRefund.transaction_reference)) == reference.casefold()
        ).first():
            abort(409, description="Referensi transfer refund sudah pernah digunakan.")
        refunded_total = db.session.query(func.coalesce(func.sum(PaymentRefund.amount), 0)).filter_by(
            payment_id=payment.id
        ).scalar()
        if Decimal(str(refunded_total)) + provider_adjustment_amount + amount > Decimal(str(payment.amount)):
            abort(409, description="Total refund bank dan penyesuaian provider tidak boleh melebihi nominal pembayaran terverifikasi.")
        refund = PaymentRefund(payment_id=payment.id, recorded_by_user_id=current_user.id,
            amount=amount, transaction_reference=reference, admin_note=note)
        db.session.add(refund)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            abort(409, description="Referensi refund sudah digunakan pada transaksi lain.")
        db.session.add(AuditLog(actor_user_id=current_user.id, event="PAYMENT_REFUND_RECORDED",
            object_type="order", object_id=order.id,
            details=f"Refund #{refund.id} pembayaran #{payment.id}: Rp {amount}; referensi {reference}; {note}"[:500]))
        notify_company(order.buyer_company_id, "Refund pembayaran dicatat",
            f"Admin mencatat refund Rp {amount} untuk order #{order.id}. Referensi: {reference}.", url_for("order_detail", order_id=order.id))
        notify_company(order.supplier_company_id, "Refund pembayaran dicatat",
            f"Admin mencatat refund Rp {amount} untuk order #{order.id}.", url_for("order_detail", order_id=order.id))
        db.session.commit()
        flash("Catatan refund tersimpan. Pastikan dana benar-benar telah dikirim melalui bank.")
        return redirect(url_for("admin_payments", status="all"))

    @app.post("/admin/payments/<int:payment_id>/provider-adjustment/reconcile")
    @role_required("admin")
    @limiter.limit("20 per hour")
    def reconcile_provider_adjustment(payment_id):
        payment_ref = db.session.get(PaymentRecord, payment_id)
        if payment_ref is None:
            abort(404)
        order = Order.query.filter_by(id=payment_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        payment = PaymentRecord.query.filter_by(id=payment_id).with_for_update().populate_existing().first()
        adjustment = PaymentProviderAdjustment.query.filter_by(
            payment_id=payment_id
        ).with_for_update().first()
        if payment is None or adjustment is None:
            abort(404)
        if adjustment.status != "pending":
            abort(409, description="Penyesuaian provider sudah direkonsiliasi atau tidak lagi menunggu pemeriksaan.")
        if adjustment.currency != "IDR":
            abort(409, description="Mata uang penyesuaian provider tidak didukung.")
        if adjustment.amount is None:
            try:
                confirmed_amount = Decimal(request.form.get("provider_amount", "").strip())
            except (InvalidOperation, ValueError, TypeError):
                abort(400, description="Nominal provider yang telah dicocokkan wajib diisi.")
            if (not confirmed_amount.is_finite() or confirmed_amount <= 0
                    or confirmed_amount != confirmed_amount.to_integral_value()):
                abort(400, description="Nominal provider harus berupa rupiah bulat non-negatif.")
            adjustment.amount = confirmed_amount
        try:
            reference = " ".join(require_platform_safe_text(
                request.form.get("provider_reference", "").strip()
            ).split())
            note = require_platform_safe_text(request.form.get("admin_note", "").strip())
        except ValueError as exc:
            abort(400, description=str(exc))
        if not reference or len(reference) > 120 or not note or len(note) > 500:
            abort(400, description="Referensi provider/bank dan catatan rekonsiliasi wajib diisi.")
        adjustment.status = "reconciled"
        adjustment.provider_reference = reference
        adjustment.reconciliation_note = note
        adjustment.reviewed_by_user_id = current_user.id
        adjustment.reviewed_at = utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id,
            event="MIDTRANS_PROVIDER_ADJUSTMENT_RECONCILED",
            object_type="order", object_id=order.id,
            details=f"Penyesuaian provider pembayaran #{payment.id}: status={adjustment.provider_status}; amount={adjustment.amount}; ref={reference}; {note}"[:500]))
        db.session.commit()
        flash("Penyesuaian provider direkonsiliasi. Nilainya tetap dihitung sebagai pengurang dana bersih; tindakan ini bukan perintah transfer bank.")
        return redirect(url_for("admin_payments", status="all"))

    @app.post("/orders/<int:order_id>/status")
    @login_required
    @limiter.limit("30 per hour")
    def update_order_status(order_id):
        # Serialize lifecycle transitions against payment/refund operations.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        target = request.form.get("status", "")
        try:
            reason = bounded_platform_text(request.form.get("reason"), "Alasan perubahan", 1000)
        except ValueError as exc:
            abort(400, description=str(exc))
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        is_platform_admin = current_user.role == "admin"
        if not (is_buyer or is_supplier or is_platform_admin):
            abort(404)
        # Platform administrators have a deliberate operational override on
        # this route; do not infer tenant membership from an associated company_id.
        if not is_platform_admin:
            if target in ("supplier_confirmed", "in_progress"):
                require_company_role("owner", "admin", "procurement", "staff")
                # Lock the company row so a concurrent suspension/rejection
                # cannot race a new supplier fulfillment commitment.
                if is_supplier:
                    supplier_company = Company.query.filter_by(
                        id=order.supplier_company_id
                    ).with_for_update().populate_existing().first_or_404()
                    if supplier_company.verification_status != "verified":
                        abort(409, description="Perusahaan supplier harus terverifikasi untuk mengonfirmasi atau menjalankan order.")
            elif target == "completed":
                # Final commercial acceptance is reserved for accountable buyer
                # management/procurement, not operational staff.
                require_company_role("owner", "admin", "procurement")
                buyer_company = Company.query.filter_by(
                    id=order.buyer_company_id
                ).with_for_update().populate_existing().first_or_404()
                if buyer_company.verification_status != "verified":
                    abort(409, description="Perusahaan buyer harus terverifikasi untuk menyelesaikan order.")
            elif target == "cancelled":
                require_company_role("owner", "admin", "procurement")
        allowed = {
            "created": {"supplier_confirmed", "cancelled"},
            "supplier_confirmed": {"in_progress", "cancelled"},
            "in_progress": {"completed"},
            "completed": set(),
            "cancelled": set(),
        }
        if target not in allowed.get(order.status, set()):
            abort(409, description="Perubahan status order tidak diizinkan.")
        if target in ("supplier_confirmed", "in_progress") and not (is_supplier or current_user.role == "admin"):
            abort(403)
        if target == "completed" and not (is_buyer or current_user.role == "admin"):
            abort(403)
        if target == "completed" and Dispute.query.filter(
            Dispute.order_id == order.id,
            Dispute.status.in_(("open", "under_review")),
        ).first():
            abort(409, description="Order belum dapat diselesaikan selama masih ada sengketa terbuka atau dalam pemeriksaan. Selesaikan penanganan sengketa melalui admin terlebih dahulu.")
        if target == "completed":
            deliveries = OrderDelivery.query.filter_by(order_id=order.id).all()
            inventory_reservations = OrderInventoryReservation.query.filter_by(order_id=order.id).all()
            # Stock-backed spare-part orders must not bypass physical fulfillment
            # by simply omitting delivery rows. Rental/service RFQs without a
            # stock reservation retain their non-shipment completion workflow.
            if inventory_reservations and not deliveries:
                abort(409, description="Order spare part dengan reservasi stok wajib memiliki catatan pengiriman dan penerimaan buyer sebelum diselesaikan.")
            if deliveries:
                delivery_ids = [row.id for row in deliveries]
                receipts_by_delivery = {
                    row.delivery_id: row for row in GoodsReceipt.query.filter(
                        GoodsReceipt.order_id == order.id,
                        GoodsReceipt.delivery_id.in_(delivery_ids)
                    ).all()
                } if delivery_ids else {}
                for delivery in deliveries:
                    receipt = receipts_by_delivery.get(delivery.id)
                    if delivery.status != "delivered" or receipt is None or receipt.receipt_status != "accepted":
                        abort(409, description="Order dengan pengiriman fisik hanya dapat diselesaikan setelah seluruh pengiriman tiba dan hasil penerimaan buyer berstatus diterima.")
        if target in ("in_progress", "completed"):
            verified_payments = PaymentRecord.query.filter_by(
                order_id=order.id, status="verified"
            ).order_by(PaymentRecord.id.asc()).all()
            verified_payment_ids = [row.id for row in verified_payments]
            refund_totals = dict(
                db.session.query(
                    PaymentRefund.payment_id,
                    func.coalesce(func.sum(PaymentRefund.amount), 0),
                ).filter(PaymentRefund.payment_id.in_(verified_payment_ids))
                .group_by(PaymentRefund.payment_id).all()
            ) if verified_payment_ids else {}
            provider_adjustments = PaymentProviderAdjustment.query.filter(
                PaymentProviderAdjustment.payment_id.in_(verified_payment_ids)
            ).all() if verified_payment_ids else []
            pending_adjustments = [row for row in provider_adjustments if row.status != "reconciled"]
            if pending_adjustments:
                abort(409, description="Order diblokir: penyesuaian refund/chargeback Midtrans belum direkonsiliasi admin.")
            for provider_adjustment in provider_adjustments:
                if provider_adjustment.amount is None or provider_adjustment.currency != "IDR":
                    abort(409, description="Ledger penyesuaian Midtrans tidak lengkap; order diblokir sampai nominal diverifikasi.")
                refund_totals[provider_adjustment.payment_id] = (
                    Decimal(str(refund_totals.get(provider_adjustment.payment_id, 0)))
                    + Decimal(str(provider_adjustment.amount))
                )
            active_verified_payment_count = 0
            for verified_payment in verified_payments:
                refunded_total = Decimal(str(refund_totals.get(verified_payment.id, 0)))
                try:
                    verified_amount = Decimal(str(verified_payment.amount))
                except (InvalidOperation, ValueError, TypeError):
                    abort(409, description="Ledger pembayaran terverifikasi tidak valid; admin wajib merekonsiliasi nominal sebelum order dilanjutkan.")
                if (not verified_amount.is_finite() or verified_amount <= 0
                        or verified_amount != verified_amount.to_integral_value()
                        or not refunded_total.is_finite() or refunded_total < 0
                        or refunded_total > verified_amount):
                    abort(409, description="Ledger pembayaran/refund tidak konsisten atau melebihi nominal penerimaan; admin wajib merekonsiliasi sebelum order dilanjutkan.")
                # A provider-confirmed receipt remains historically verified,
                # but an exactly fully refunded duplicate is no longer retained
                # cash. Only receipts with a positive unreversed balance count
                # toward the one-payment order gate.
                if refunded_total < verified_amount:
                    active_verified_payment_count += 1
            if active_verified_payment_count == 0:
                abort(409, description="Pelaksanaan dan penyelesaian order memerlukan satu pembayaran terverifikasi dengan saldo dana yang belum direfund. Hak admin tidak menggantikan verifikasi dana.")
            if active_verified_payment_count > 1:
                abort(409, description="Order diblokir karena terdapat lebih dari satu pembayaran terverifikasi dengan saldo dana yang belum direfund. Admin wajib menyelesaikan rekonsiliasi pembayaran ganda dan refund penuh atas penerimaan berlebih sebelum order dapat dilanjutkan.")
            any_refund = PaymentRefund.query.join(PaymentRecord).filter(
                PaymentRecord.order_id == order.id
            ).first()
            if any_refund is not None:
                # A refund against the sole retained receipt still requires
                # manual resolution; a fully refunded duplicate receipt does not.
                refunded_active_receipt = False
                for verified_payment in verified_payments:
                    refunded_total = refund_totals.get(verified_payment.id, 0)
                    if (Decimal(str(refunded_total)) > 0
                            and Decimal(str(refunded_total)) < Decimal(str(verified_payment.amount))):
                        refunded_active_receipt = True
                        break
                if refunded_active_receipt:
                    abort(409, description="Order tidak dapat dilanjutkan setelah refund sebagian dicatat pada pembayaran yang masih memiliki saldo. Admin harus menyelesaikan penanganan sengketa dan status pembayaran terlebih dahulu.")
        if target == "cancelled" and order.status == "in_progress" and current_user.role != "admin":
            abort(403, description="Order yang sudah berjalan harus melalui proses sengketa/admin.")
        if target == "cancelled":
            pending_payment = PaymentRecord.query.filter_by(order_id=order.id, status="submitted").first()
            if pending_payment is not None:
                abort(409, description="Order tidak dapat dibatalkan selama pembayaran masih menunggu verifikasi. Admin harus menolak pembayaran terlebih dahulu.")
            verified_payments = PaymentRecord.query.filter_by(order_id=order.id, status="verified").all()
            verified_payment_ids = [row.id for row in verified_payments]
            refund_totals = dict(
                db.session.query(
                    PaymentRefund.payment_id,
                    func.coalesce(func.sum(PaymentRefund.amount), 0),
                ).filter(PaymentRefund.payment_id.in_(verified_payment_ids))
                .group_by(PaymentRefund.payment_id).all()
            ) if verified_payment_ids else {}
            for verified_payment in verified_payments:
                refunded_total = refund_totals.get(verified_payment.id, 0)
                # Cancellation requires an exact zero-balance reconciliation.
                # Treat an over-refund as ledger corruption, not as a completed refund.
                if Decimal(str(refunded_total)) != Decimal(str(verified_payment.amount)):
                    abort(409, description="Order hanya dapat dibatalkan setelah total refund sama persis dengan nominal setiap pembayaran terverifikasi. Selisih atau kelebihan refund wajib direkonsiliasi admin.")
        previous = order.status
        reservations = OrderInventoryReservation.query.filter_by(order_id=order.id, status="reserved").all()
        if target == "cancelled" and OrderDelivery.query.filter_by(order_id=order.id).first():
            abort(409, description="Order yang sudah memiliki catatan pengiriman tidak dapat dibatalkan langsung. Admin harus menyelesaikan status pengiriman, penerimaan barang, dan penanganan transaksi terlebih dahulu.")
        if target == "cancelled" and reservations:
            listing_ids = sorted({row.listing_id for row in reservations})
            locked_inventory = {
                row.id: row for row in Listing.query.filter(Listing.id.in_(listing_ids))
                    .order_by(Listing.id.asc()).with_for_update().populate_existing().all()
            }
            for reservation in reservations:
                listing = locked_inventory.get(reservation.listing_id)
                if listing is None:
                    abort(409, description="Listing inventori tidak ditemukan; hubungi administrator sebelum membatalkan order.")
                listing.stock_qty += reservation.quantity
                reservation.status = "released"
                reservation.released_at = utcnow()
            db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_PART_STOCK_RELEASED",
                object_type="order", object_id=order.id,
                details=f"Stok spare part dilepas kembali untuk {len(reservations)} baris order."))
        elif target == "completed" and reservations:
            for reservation in reservations:
                reservation.status = "consumed"
            db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_PART_STOCK_CONSUMED",
                object_type="order", object_id=order.id,
                details=f"Stok spare part difinalisasi untuk {len(reservations)} baris order."))
        order.status = target
        if target == "completed":
            ledger = CommissionLedger.query.filter_by(order_id=order.id).first()
            if ledger and ledger.status == "pending_completion":
                ledger.status = "due"
                db.session.add(AuditLog(actor_user_id=current_user.id, event="COMMISSION_BECAME_DUE",
                    object_type="order", object_id=order.id,
                    details=f"Komisi AlatHub Rp {ledger.commission_amount} jatuh tempo setelah order selesai."))
        db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_STATUS_CHANGED",
            object_type="order", object_id=order.id,
            details=(previous + " -> " + target + (": " + reason if reason else ""))[:500]))
        # Participant actions notify the counterparty; platform-admin actions
        # notify both sides so neither company misses an administrative change.
        recipient_company_ids = (
            [order.buyer_company_id, order.supplier_company_id]
            if current_user.role == "admin" and not (is_buyer or is_supplier)
            else [order.supplier_company_id if is_buyer else order.buyer_company_id]
        )
        if target == "completed":
            completed_ledger = CommissionLedger.query.filter_by(order_id=order.id).first()
            if completed_ledger and completed_ledger.status == "due":
                notify_company(order.supplier_company_id, "Komisi AlatHub jatuh tempo",
                    f"Order #{order.id} selesai. Komisi platform Rp {completed_ledger.commission_amount} tercatat jatuh tempo.",
                    url_for("order_detail", order_id=order.id))
        for recipient_company_id in recipient_company_ids:
            notify_company(recipient_company_id, "Status order diperbarui",
                f"Order #{order.id}: {previous} → {target}" + (f". Catatan: {reason}" if reason else ""),
                url_for("order_detail", order_id=order.id))
            enqueue_company_email(recipient_company_id, f"order-status:{order.id}:{target}",
                f"Status order berubah · AlatHub #{order.id}",
                f"Status order #{order.id} berubah dari {previous} menjadi {target}." + (f" Catatan: {reason}" if reason else ""),
                url_for("order_detail", order_id=order.id))
        db.session.commit()
        flash("Status order diperbarui.")
        return redirect(url_for("order_detail", order_id=order.id))

    @app.post("/orders/<int:order_id>/documents")
    @login_required
    @limiter.limit("10 per hour")
    def upload_order_document(order_id):
        # Keep document uploads consistent with cancellation and payment review.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not (is_buyer or is_supplier):
            abort(404)
        if is_supplier and Company.query.filter_by(
            id=order.supplier_company_id, verification_status="verified"
        ).first() is None:
            abort(404)
        require_company_role("owner", "admin", "procurement", "finance", "staff")
        if order.status == "cancelled":
            abort(409, description="Order yang dibatalkan tidak menerima dokumen.")
        uploaded = request.files.get("document")
        if uploaded is None or not uploaded.filename:
            abort(400, description="Pilih dokumen untuk diunggah.")
        try:
            # File names are screened like message bodies to prevent contact hand-offs.
            original_name = safe_upload_filename(uploaded.filename, "Nama dokumen")
        except ValueError as exc:
            abort(400, description=str(exc))
        extension = Path(original_name).suffix.lower()
        raw = uploaded.read(8 * 1024 * 1024 + 1)
        if not raw or len(raw) > 8 * 1024 * 1024:
            abort(400, description="Ukuran dokumen harus 1 byte sampai 8 MB.")
        signatures = {
            ".pdf": raw.startswith(b"%PDF-"),
            ".jpg": raw.startswith(b"\xff\xd8\xff"),
            ".jpeg": raw.startswith(b"\xff\xd8\xff"),
            ".png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
        }
        if extension not in signatures or not signatures[extension]:
            abort(400, description="Format atau isi file tidak valid. Gunakan PDF, JPG, atau PNG asli.")
        try:
            document_type = require_platform_safe_text(request.form.get("document_type", "").strip())
            if not document_type or len(document_type) > 40:
                raise ValueError("Keterangan dokumen wajib diisi (maksimal 40 karakter).")
        except ValueError as exc:
            abort(400, description=str(exc))
        if current_user.company_role == "finance" and document_type.casefold() not in FINANCE_ORDER_DOCUMENT_TYPES:
            abort(403, description="Finance hanya dapat mengunggah dokumen pembayaran dan invoice.")
        try:
            scan_upload(raw, app.config)
        except ValueError as exc:
            db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_DOCUMENT_MALWARE_REJECTED",
                object_type="order", object_id=order.id,
                details=f"Unggahan ditolak pemindai malware; ekstensi {extension}; ukuran {len(raw)} byte"))
            db.session.commit()
            abort(400, description=str(exc))
        except RuntimeError as exc:
            app.logger.exception("Order document malware scan unavailable")
            abort(503, description=str(exc))
        storage_name = secrets.token_hex(24) + extension
        storage_write_attempted = False
        try:
            # Mark the attempt before writing: a partial local write or an
            # ambiguous S3 network failure may still have created an object.
            storage_write_attempted = True
            save_private_file(storage_name, raw, app.config)
            doc = OrderDocument(order_id=order.id, uploaded_by_user_id=current_user.id,
                uploaded_by_company_id=current_user.company_id, original_name=original_name,
                storage_name=storage_name, document_type=document_type, size_bytes=len(raw))
            db.session.add(doc)
            db.session.flush()
            db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_DOCUMENT_UPLOADED",
                object_type="order", object_id=order.id, details=f"Dokumen #{doc.id}: {document_type} ({len(raw)} byte)"))
            other_company_id = order.supplier_company_id if current_user.company_id == order.buyer_company_id else order.buyer_company_id
            notify_company(other_company_id, "Dokumen order baru",
                f"Dokumen {document_type} ditambahkan pada order #{order.id}.",
                url_for("order_detail", order_id=order.id))
            enqueue_company_email(
                other_company_id, f"order-document:{doc.id}",
                f"Dokumen baru pada order #{order.id}",
                f"Dokumen {document_type} ({original_name}) ditambahkan pada order #{order.id}.",
                url_for("order_detail", order_id=order.id),
            )
            db.session.commit()
        except Exception:
            # Object storage is outside the SQL transaction. If persistence fails,
            # roll back metadata/audit/notifications and remove the attempted object.
            try:
                db.session.rollback()
            except Exception:
                app.logger.exception("Could not roll back failed order document transaction")
            if storage_write_attempted:
                try:
                    delete_private_file(storage_name, app.config)
                except Exception:
                    app.logger.exception("Could not clean up orphaned private order document")
            raise
        flash("Dokumen tersimpan secara privat pada order.")
        return redirect(url_for("order_detail", order_id=order.id))

    @app.get("/orders/<int:order_id>/documents/<int:document_id>")
    @login_required
    def download_order_document(order_id, document_id):
        order = db.get_or_404(Order, order_id)
        if current_user.role != "admin":
            is_buyer_member = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
            is_supplier_member = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
            if not (is_buyer_member or is_supplier_member):
                abort(404)
            require_active_company_membership()
            if is_supplier_member and Company.query.filter_by(
                id=order.supplier_company_id, verification_status="verified"
            ).first() is None:
                abort(404)
            # Match the document upload permission set for both parties.
            require_company_role("owner", "admin", "procurement", "finance", "staff")
        # Scope the document lookup to the already-authorized parent order;
        # unrelated document IDs are indistinguishable from missing documents.
        doc = OrderDocument.query.filter_by(id=document_id, order_id=order.id).first_or_404()
        if (current_user.role != "admin" and current_user.company_role == "finance"
                and doc.document_type.casefold() not in FINANCE_ORDER_DOCUMENT_TYPES):
            abort(404)
        try:
            raw = read_private_file(doc.storage_name, app.config)
        except FileNotFoundError:
            abort(404, description="File tidak tersedia pada penyimpanan saat ini.")
        mimetype = {"pdf": "application/pdf", "jpg": "image/jpeg",
            "jpeg": "image/jpeg", "png": "image/png"}.get(Path(doc.original_name).suffix.lower().lstrip("."), "application/octet-stream")
        response = send_file(BytesIO(raw), mimetype=mimetype, as_attachment=True,
            download_name=doc.original_name, max_age=0)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response

    @app.post("/orders/<int:order_id>/updates")
    @login_required
    @limiter.limit("30 per hour")
    def create_order_update(order_id):
        # Serialize fulfillment updates against refund initiation and order closure.
        order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not (is_buyer or is_supplier):
            abort(404)
        require_company_role("owner", "admin", "procurement", "staff")
        milestone = request.form.get("milestone", "").strip()
        # Lock and refresh the tenant company row before accepting a milestone;
        # this serializes fulfillment updates with verification-state changes.
        if is_supplier:
            supplier_company = Company.query.filter_by(
                id=order.supplier_company_id
            ).with_for_update().populate_existing().first_or_404()
            if supplier_company.verification_status != "verified":
                abort(409, description="Perusahaan supplier harus terverifikasi untuk mencatat progres order.")
        elif milestone in {"received", "acceptance"}:
            buyer_company = Company.query.filter_by(
                id=order.buyer_company_id
            ).with_for_update().populate_existing().first_or_404()
            if buyer_company.verification_status != "verified":
                abort(409, description="Perusahaan buyer harus terverifikasi untuk mencatat penerimaan atau penyelesaian order.")
        if order.status in {"cancelled", "completed"}:
            lifecycle_message = (
                "Order yang dibatalkan tidak menerima update."
                if order.status == "cancelled"
                else "Order yang telah selesai dikunci; gunakan sengketa atau dukungan admin untuk koreksi pascapenyelesaian."
            )
            abort(409, description=lifecycle_message)
        if PaymentRefund.query.join(PaymentRecord).filter(
            PaymentRecord.order_id == order.id
        ).first() is not None:
            abort(409, description="Update pelaksanaan dibekukan setelah refund mulai dicatat. Gunakan percakapan dan sengketa AlatHub untuk menyelesaikan kasus.")
        supplier_milestones = {"mobilization", "dispatched", "arrived", "work_started", "handover"}
        buyer_milestones = {"received", "acceptance"}
        allowed = supplier_milestones if is_supplier else buyer_milestones
        if milestone not in allowed:
            abort(400, description="Tahapan update tidak sesuai dengan peran perusahaan.")
        try:
            description = bounded_platform_text(request.form.get("description"), "Deskripsi", 5000)
            if not description:
                raise ValueError("Catatan pelaksanaan wajib diisi.")
            if len(description) > 2000:
                raise ValueError("Catatan maksimal 2.000 karakter.")
        except ValueError as exc:
            abort(400, description=str(exc))
        update = OrderUpdate(order_id=order.id, actor_user_id=current_user.id,
            actor_company_id=current_user.company_id, milestone=milestone, description=description)
        db.session.add(update)
        db.session.add(AuditLog(actor_user_id=current_user.id, event="ORDER_MILESTONE_RECORDED",
            object_type="order", object_id=order.id, details=(milestone + ": " + description)[:500]))
        other_company_id = order.supplier_company_id if is_buyer else order.buyer_company_id
        notify_company(other_company_id, "Update pelaksanaan order",
            f"Order #{order.id}: tahapan {milestone} diperbarui.",
            url_for("order_detail", order_id=order.id))
        db.session.commit()
        flash("Update pelaksanaan berhasil dicatat di AlatHub.")
        return redirect(url_for("order_detail", order_id=order.id))

    @app.route("/orders/<int:order_id>/dispute", methods=["GET", "POST"])
    @login_required
    @limiter.limit("20 per hour", methods=["POST"])
    def order_dispute(order_id):
        order = db.get_or_404(Order, order_id)
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not (is_buyer or is_supplier):
            abort(404)
        require_active_company_membership()
        if is_supplier:
            supplier_company = Company.query.filter_by(id=order.supplier_company_id).first()
            if supplier_company is None or supplier_company.verification_status == "suspended":
                abort(404)
        if request.method == "POST":
            # Serialize dispute creation with order completion and other lifecycle
            # transitions; refresh after acquiring the shared parent-order lock.
            order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first_or_404()
            is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
            is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
            if not (is_buyer or is_supplier):
                abort(404)
            require_active_company_membership()
            if is_supplier:
                supplier_company = Company.query.filter_by(
                    id=order.supplier_company_id
                ).with_for_update().populate_existing().first()
                if supplier_company is None or supplier_company.verification_status == "suspended":
                    abort(404)
            require_company_role("owner", "admin", "procurement", "finance", "staff")
            try:
                category = bounded_platform_text(
                    request.form.get("category"), "Kategori", 80, required=True
                )
                if category not in {"delivery", "quality", "payment", "scope", "other"}:
                    raise ValueError("Kategori kendala tidak valid.")
                description = bounded_platform_text(
                    request.form.get("description"), "Deskripsi", 5000, required=True
                )
                dispute = Dispute(order_id=order.id, opened_by_user_id=current_user.id,
                    category=category, description=description)
                db.session.add(dispute)
                db.session.flush()
                db.session.add(AuditLog(actor_user_id=current_user.id, event="DISPUTE_OPENED",
                    object_type="dispute", object_id=dispute.id))
                notify_admins("Sengketa order baru", f"Order #{order.id}: {category}",
                    url_for("admin_dashboard"))
                enqueue_admin_email(
                    f"dispute-opened:{dispute.id}",
                    f"Sengketa baru untuk order #{order.id}",
                    f"Perusahaan peserta mengajukan kendala kategori {category} pada order #{order.id}.",
                    url_for("admin_dispute_queue"),
                )
                other_company_id = order.supplier_company_id if current_user.company_id == order.buyer_company_id else order.buyer_company_id
                notify_company(other_company_id, "Kendala pada order",
                    f"Pihak lain mengajukan kendala pada order #{order.id}.",
                    url_for("order_dispute", order_id=order.id))
                enqueue_company_email(
                    other_company_id,
                    f"dispute-opened:{dispute.id}",
                    f"Ada kendala baru pada order #{order.id}",
                    f"Pihak lain mengajukan kendala kategori {category} pada order #{order.id}.",
                    url_for("order_dispute", order_id=order.id),
                )
                db.session.commit()
                flash("Kendala tercatat. Tim AlatHub dapat menindaklanjuti melalui admin.")
                return redirect(url_for("order_detail", order_id=order.id))
            except ValueError as exc:
                db.session.rollback()
                flash(str(exc))
        page_size = 25
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        disputes_query = Dispute.query.filter_by(order_id=order.id)
        disputes_total = disputes_query.count()
        disputes_pages = max(1, (disputes_total + page_size - 1) // page_size)
        page_number = min(page_number, disputes_pages)
        disputes = disputes_query.order_by(
            Dispute.created_at.desc(), Dispute.id.desc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        dispute_ids = [item.id for item in disputes]
        messages_by_dispute = {}
        dispute_message_counts = {}
        if dispute_ids:
            dispute_message_counts = dict(
                db.session.query(DisputeMessage.dispute_id, func.count(DisputeMessage.id))
                .filter(DisputeMessage.dispute_id.in_(dispute_ids))
                .group_by(DisputeMessage.dispute_id).all()
            )
            ranked_dispute_messages = db.session.query(
                DisputeMessage.id.label("message_id"),
                func.row_number().over(
                    partition_by=DisputeMessage.dispute_id,
                    order_by=(DisputeMessage.created_at.desc(), DisputeMessage.id.desc()),
                ).label("message_rank"),
            ).filter(DisputeMessage.dispute_id.in_(dispute_ids)).subquery()
            dispute_messages = DisputeMessage.query.join(
                ranked_dispute_messages,
                DisputeMessage.id == ranked_dispute_messages.c.message_id,
            ).filter(ranked_dispute_messages.c.message_rank <= 10).order_by(
                DisputeMessage.dispute_id.asc(),
                DisputeMessage.created_at.asc(), DisputeMessage.id.asc(),
            ).all()
            for item in dispute_messages:
                messages_by_dispute.setdefault(item.dispute_id, []).append(item)
        return page("Kendala Order", """
        <div class="panel"><h1>Kendala order #{{ order.id }}</h1><p>Status order: {{ order.status }}</p>
        <form method="post"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Kategori</label><select name="category" required><option value="delivery">Pengiriman / mobilisasi</option><option value="quality">Kualitas / kondisi barang</option><option value="payment">Pembayaran</option><option value="scope">Ruang lingkup pekerjaan</option><option value="other">Lainnya</option></select>
        <label>Uraian kendala</label><textarea name="description" maxlength="5000" required></textarea><button>Ajukan ke AlatHub</button></form>
        <h2>Riwayat kendala</h2>{% for d in disputes %}<article class="item"><b>{{ d.category }}</b> · {{ d.status }}<p>{{ d.description }}</p>{% if d.resolution_note %}<p>Catatan admin: {{ d.resolution_note }}</p>{% endif %}<h3>Diskusi</h3>{% if dispute_message_counts.get(d.id, 0) > 10 %}<p class="muted">Menampilkan 10 tanggapan terbaru dari {{ dispute_message_counts.get(d.id, 0) }}; riwayat lengkap tetap tersimpan.</p>{% endif %}{% for message in messages_by_dispute.get(d.id, []) %}<p><b>{% if message.author_company_id %}Peserta perusahaan{% else %}Tim AlatHub{% endif %}</b> · {{ message.created_at }}<br>{{ message.body }}</p>{% endfor %}{% if d.status in ["open", "under_review"] %}<form method="post" action="/disputes/{{ d.id }}/messages"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Tanggapan</label><textarea name="body" maxlength="3000" required></textarea><button>Kirim tanggapan</button></form>{% endif %}</article>{% else %}<p>Belum ada kendala.</p>{% endfor %}
        {% if disputes_total > 0 %}<p class="muted">Total {{ disputes_total }} kendala · Halaman {{ page_number }} dari {{ disputes_pages }}</p>
          {% if disputes_pages > 1 %}<nav aria-label="Navigasi riwayat kendala">
          {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('order_dispute', order_id=order.id, page=page_number-1) }}">Kendala lebih baru</a>{% endif %}
          {% if page_number < disputes_pages %}<a class="btn" href="{{ url_for('order_dispute', order_id=order.id, page=page_number+1) }}">Kendala lebih lama</a>{% endif %}
          </nav>{% endif %}{% endif %}</div>
        """, order=order, disputes=disputes, messages_by_dispute=messages_by_dispute,
            dispute_message_counts=dispute_message_counts, disputes_total=disputes_total, page_number=page_number, disputes_pages=disputes_pages)

    @app.post("/disputes/<int:dispute_id>/messages")
    @login_required
    @limiter.limit("30 per hour")
    def add_dispute_message(dispute_id):
        dispute_ref = db.get_or_404(Dispute, dispute_id)
        order = Order.query.filter_by(id=dispute_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        dispute = Dispute.query.filter_by(id=dispute_id, order_id=order.id).with_for_update().populate_existing().first()
        if dispute is None:
            abort(404)
        is_admin = current_user.role == "admin"
        is_buyer = current_user.role == "buyer" and current_user.company_id == order.buyer_company_id
        is_supplier = current_user.role == "supplier" and current_user.company_id == order.supplier_company_id
        if not is_admin and not (is_buyer or is_supplier):
            abort(404)
        if not is_admin:
            require_active_company_membership()
            if is_supplier:
                supplier_company = Company.query.filter_by(
                    id=order.supplier_company_id
                ).with_for_update().populate_existing().first()
                if supplier_company is None or supplier_company.verification_status == "suspended":
                    abort(404)
            require_company_role("owner", "admin", "procurement", "finance", "staff")
        if dispute.status not in ("open", "under_review"):
            abort(409, description="Diskusi sengketa telah ditutup.")
        try:
            body = bounded_platform_text(request.form.get("body"), "Pesan", 3000, required=True)
            if not body:
                raise ValueError("Pesan tidak boleh kosong.")
        except ValueError as exc:
            abort(400, description=str(exc))
        message = DisputeMessage(dispute_id=dispute.id, author_user_id=current_user.id,
            author_company_id=None if is_admin else current_user.company_id, body=body)
        db.session.add(message)
        db.session.flush()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="DISPUTE_MESSAGE_ADDED",
            object_type="dispute", object_id=dispute.id))
        if is_admin:
            notify_company(order.buyer_company_id, "Pesan baru pada sengketa",
                f"Tim AlatHub menambahkan pesan pada sengketa order #{order.id}.",
                url_for("order_dispute", order_id=order.id))
            notify_company(order.supplier_company_id, "Pesan baru pada sengketa",
                f"Tim AlatHub menambahkan pesan pada sengketa order #{order.id}.",
                url_for("order_dispute", order_id=order.id))
            enqueue_company_email(
                order.buyer_company_id, f"dispute-message:{message.id}",
                f"Pesan baru pada sengketa order #{order.id}",
                f"Tim AlatHub menambahkan pesan pada sengketa order #{order.id}.",
                url_for("order_dispute", order_id=order.id),
            )
            enqueue_company_email(
                order.supplier_company_id, f"dispute-message:{message.id}",
                f"Pesan baru pada sengketa order #{order.id}",
                f"Tim AlatHub menambahkan pesan pada sengketa order #{order.id}.",
                url_for("order_dispute", order_id=order.id),
            )
        else:
            other_company_id = order.supplier_company_id if current_user.company_id == order.buyer_company_id else order.buyer_company_id
            notify_company(other_company_id, "Pesan baru pada sengketa",
                f"Ada pesan baru pada sengketa order #{order.id}.",
                url_for("order_dispute", order_id=order.id))
            notify_admins("Pesan baru pada sengketa", f"Order #{order.id} memiliki tanggapan baru.",
                url_for("admin_dispute_queue"))
            enqueue_company_email(
                other_company_id, f"dispute-message:{message.id}",
                f"Pesan baru pada sengketa order #{order.id}",
                f"Ada pesan baru dari pihak lain pada sengketa order #{order.id}.",
                url_for("order_dispute", order_id=order.id),
            )
            enqueue_admin_email(
                f"dispute-message:{message.id}",
                f"Tanggapan baru pada sengketa order #{order.id}",
                f"Ada tanggapan baru dari peserta pada sengketa order #{order.id}.",
                url_for("admin_dispute_queue"),
            )
        db.session.commit()
        flash("Tanggapan sengketa berhasil dikirim.")
        if is_admin:
            return redirect(url_for("admin_dispute_queue"))
        return redirect(url_for("order_dispute", order_id=order.id))

    @app.post("/admin/dispute/<int:dispute_id>/resolve")
    @role_required("admin")
    @limiter.limit("60 per hour")
    def resolve_dispute(dispute_id):
        dispute_ref = db.get_or_404(Dispute, dispute_id)
        # Use the same order-first lock order as payment/refund and lifecycle
        # routes, then refresh the dispute before applying an admin decision.
        order = Order.query.filter_by(id=dispute_ref.order_id).with_for_update().populate_existing().first()
        if order is None:
            abort(404)
        dispute = Dispute.query.filter_by(id=dispute_id).with_for_update().populate_existing().first()
        if dispute is None or dispute.order_id != order.id:
            abort(404)
        if dispute.status not in ("open", "under_review"):
            abort(409)
        try:
            resolution = bounded_platform_text(
                request.form.get("resolution_note"), "Catatan penyelesaian", 5000
            )
            status = request.form.get("status", "")
            if status not in ("under_review", "resolved", "rejected"):
                raise ValueError("Status penyelesaian tidak valid.")
            if status in ("resolved", "rejected") and not resolution:
                raise ValueError("Catatan penyelesaian wajib diisi.")
        except ValueError as exc:
            abort(400, description=str(exc))
        dispute.status = status
        dispute.resolution_note = resolution
        if status in ("resolved", "rejected"):
            dispute.resolved_by_user_id = current_user.id
            dispute.resolved_at = utcnow()
        db.session.add(AuditLog(actor_user_id=current_user.id, event="DISPUTE_STATUS_CHANGED",
            object_type="dispute", object_id=dispute.id, details=status))
        notify_company(order.buyer_company_id, "Pembaruan sengketa",
            f"Sengketa order #{order.id} diperbarui: {status}. {resolution}",
            url_for("order_dispute", order_id=order.id))
        notify_company(order.supplier_company_id, "Pembaruan sengketa",
            f"Sengketa order #{order.id} diperbarui: {status}. {resolution}",
            url_for("order_dispute", order_id=order.id))
        enqueue_company_email(
            order.buyer_company_id, f"dispute-status:{dispute.id}:{status}",
            f"Status sengketa order #{order.id} diperbarui",
            f"Status sengketa menjadi {status}. Catatan AlatHub: {resolution}",
            url_for("order_dispute", order_id=order.id),
        )
        enqueue_company_email(
            order.supplier_company_id, f"dispute-status:{dispute.id}:{status}",
            f"Status sengketa order #{order.id} diperbarui",
            f"Status sengketa menjadi {status}. Catatan AlatHub: {resolution}",
            url_for("order_dispute", order_id=order.id),
        )
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.get("/admin/audit")
    @role_required("admin")
    def admin_audit():
        event_filter = request.args.get("event", "").strip()[:80]
        page_size = 50
        page_number = max(1, request.args.get("page", 1, type=int) or 1)
        query = AuditLog.query
        if event_filter:
            query = query.filter(AuditLog.event == event_filter)
        total_events = query.count()
        total_pages = max(1, (total_events + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        events = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset(
            (page_number - 1) * page_size
        ).limit(page_size).all()
        event_types = [row[0] for row in db.session.query(AuditLog.event).distinct().order_by(AuditLog.event).all()]
        return page("Audit Trail", """
        <div class="panel"><h1>Audit trail</h1>
        <p>Menampilkan {{ events|length }} dari {{ total_events }} aktivitas sesuai filter · Halaman {{ page_number }} dari {{ total_pages }}.</p>
        <form method="get"><label>Filter jenis aktivitas</label><select name="event">
        <option value="">Semua aktivitas</option>{% for item in event_types %}<option value="{{ item }}" {% if item == event_filter %}selected{% endif %}>{{ item }}</option>{% endfor %}
        </select><button>Filter</button> <a href="/admin/audit">Reset</a></form>
        {% for event in events %}<article class="item"><b>{{ event.event }}</b>
        <p>{{ event.object_type }} #{{ event.object_id or "—" }} · Pengguna #{{ event.actor_user_id or "system" }}</p>
        {% if event.details %}<p>{{ event.details }}</p>{% endif %}<small>{{ event.created_at }}</small></article>
        {% else %}<p>Belum ada aktivitas yang tercatat.</p>{% endfor %}
        {% if total_pages > 1 %}<nav aria-label="Navigasi audit trail">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('admin_audit', event=event_filter, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('admin_audit', event=event_filter, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}</div>
        """, events=events, event_types=event_types, event_filter=event_filter,
            total_events=total_events, page_number=page_number, total_pages=total_pages)

    @app.get("/admin/audit/export.csv")
    @role_required("admin")
    def export_admin_audit():
        event_filter = request.args.get("event", "").strip()[:80]
        try:
            start_text = request.args.get("date_from", "").strip()
            end_text = request.args.get("date_to", "").strip()
            start = datetime.strptime(start_text, "%Y-%m-%d").replace(tzinfo=timezone.utc) if start_text else None
            end = datetime.strptime(end_text, "%Y-%m-%d").replace(tzinfo=timezone.utc) if end_text else None
            if start and end and end < start:
                raise ValueError("Tanggal akhir tidak boleh sebelum tanggal mulai.")
        except ValueError as exc:
            abort(400, description=str(exc) or "Format tanggal harus YYYY-MM-DD.")

        query = AuditLog.query
        if event_filter:
            query = query.filter(AuditLog.event == event_filter)
        if start:
            query = query.filter(AuditLog.created_at >= start)
        if end:
            query = query.filter(AuditLog.created_at < end + timedelta(days=1))
        rows = query.order_by(AuditLog.created_at.asc(), AuditLog.id.asc()).limit(10001).all()
        truncated = len(rows) > 10000
        rows = rows[:10000]

        def safe_audit_cell(value):
            value = "" if value is None else str(value)
            if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r")):
                return "'" + value
            return value

        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["audit_id", "created_at_utc", "actor_user_id", "event", "object_type", "object_id", "details"])
        for row in rows:
            writer.writerow([row.id, row.created_at.isoformat(), row.actor_user_id or "system",
                safe_audit_cell(row.event), safe_audit_cell(row.object_type), row.object_id,
                safe_audit_cell(row.details)])
        if truncated:
            writer.writerow(["export_notice", "", "", "", "", "", "Hasil dibatasi maksimal 10000 aktivitas; persempit rentang tanggal untuk data lebih lengkap."])
        response = Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8")
        response.headers["Content-Disposition"] = f'attachment; filename="alathub-audit-{start_text or "all"}-{end_text or "all"}.csv"'
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/admin/reports")
    @role_required("admin")
    def admin_reports():
        return page("Laporan Operasional", """
        <section class="panel"><h1>Laporan Operasional AlatHub</h1>
        <p>Unduh rekap order, rekonsiliasi settlement per order, pembayaran per receipt, komisi, dan sengketa untuk rekonsiliasi internal. Baris settlement menggabungkan seluruh receipt terverifikasi dan refund yang tercatat untuk order dalam rentang tanggal order; pembayaran submitted ditampilkan terpisah dan tidak dihitung sebagai dana diterima. File CSV tidak memuat isi pesan privat atau dokumen.</p>
        <form method="get" action="/admin/reports/export.csv">
        <label>Tanggal mulai (UTC)</label><input type="date" name="date_from">
        <label>Tanggal akhir (UTC)</label><input type="date" name="date_to">
        <button>Unduh laporan CSV</button></form>
        <p>Rentang tanggal bersifat inklusif. Kosongkan kedua tanggal untuk seluruh riwayat.</p>
        <p><a href="/admin">Kembali ke control center</a></p></section>
        """)

    @app.get("/admin/reports/export.csv")
    @role_required("admin")
    def export_admin_reports():
        try:
            start_text = request.args.get("date_from", "").strip()
            end_text = request.args.get("date_to", "").strip()
            start = datetime.strptime(start_text, "%Y-%m-%d").replace(tzinfo=timezone.utc) if start_text else None
            end = datetime.strptime(end_text, "%Y-%m-%d").replace(tzinfo=timezone.utc) if end_text else None
            if start and end and end < start:
                raise ValueError("Tanggal akhir tidak boleh sebelum tanggal mulai.")
        except ValueError as exc:
            abort(400, description=str(exc) or "Format tanggal harus YYYY-MM-DD.")

        def within_range(query, model):
            if start:
                query = query.filter(model.created_at >= start)
            if end:
                exclusive_end = end.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
                query = query.filter(model.created_at < exclusive_end)
            return query

        def safe_cell(value):
            value = "" if value is None else str(value)
            if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r")):
                return "'" + value
            return value

        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["record_type", "record_id", "created_at_utc", "order_id", "buyer_company",
            "supplier_company", "status", "amount_idr", "reference_or_category", "notes",
            "gross_paid_idr", "refunded_idr", "net_retained_idr", "effective_payment_status",
            "provider_mode", "provider_order_id", "invoice_total_idr",
            "verified_gross_received_idr", "verified_refunded_idr", "verified_refund_overrun_idr",
            "verified_net_retained_idr", "pending_payment_idr", "outstanding_balance_idr",
            "overpayment_idr", "commission_basis_idr", "commission_rate_bps",
            "commission_amount_idr", "commission_status", "commission_payment_reference",
            "commission_paid_at", "commission_waived_at"])
        orders = within_range(Order.query, Order).order_by(Order.created_at.asc(), Order.id.asc()).limit(5001).all()
        truncated = len(orders) > 5000
        orders = orders[:5000]
        order_ids = [row.id for row in orders]
        invoices_by_order = {
            row.order_id: row for row in OrderInvoice.query.filter(
                OrderInvoice.order_id.in_(order_ids)
            ).all()
        } if order_ids else {}
        companies_by_id = {
            row.id: row for row in Company.query.filter(
                Company.id.in_({value for order in orders for value in
                    (order.buyer_company_id, order.supplier_company_id)})
            ).all()
        } if orders else {}
        # Reconcile the complete payment/refund history for selected orders in
        # SQL. Do not materialize an unbounded number of payment attempts or
        # refund rows merely to calculate the order-level settlement summary.
        refund_totals = db.session.query(
            PaymentRefund.payment_id.label("payment_id"),
            func.coalesce(func.sum(PaymentRefund.amount), 0).label("refunded"),
        ).join(
            PaymentRecord, PaymentRecord.id == PaymentRefund.payment_id
        ).filter(
            PaymentRecord.order_id.in_(order_ids)
        ).group_by(PaymentRefund.payment_id).subquery()
        settlement_rows = db.session.query(
            PaymentRecord.order_id.label("order_id"),
            func.coalesce(func.sum(case(
                (PaymentRecord.status == "verified", PaymentRecord.amount), else_=0
            )), 0).label("verified_gross"),
            func.coalesce(func.sum(case(
                (PaymentRecord.status == "verified",
                 func.coalesce(refund_totals.c.refunded, 0)), else_=0
            )), 0).label("verified_refunded"),
            func.coalesce(func.sum(case(
                (PaymentRecord.status == "verified",
                 case(
                     (func.coalesce(refund_totals.c.refunded, 0) > PaymentRecord.amount, 0),
                     else_=PaymentRecord.amount - func.coalesce(refund_totals.c.refunded, 0),
                 )), else_=0
            )), 0).label("verified_net"),
            func.coalesce(func.sum(case(
                (PaymentRecord.status == "verified",
                 case(
                     (func.coalesce(refund_totals.c.refunded, 0) > PaymentRecord.amount,
                      func.coalesce(refund_totals.c.refunded, 0) - PaymentRecord.amount),
                     else_=0,
                 )), else_=0
            )), 0).label("refund_overrun"),
            func.coalesce(func.sum(case(
                (PaymentRecord.status == "submitted", PaymentRecord.amount), else_=0
            )), 0).label("pending_amount"),
        ).outerjoin(
            refund_totals, refund_totals.c.payment_id == PaymentRecord.id
        ).filter(
            PaymentRecord.order_id.in_(order_ids)
        ).group_by(PaymentRecord.order_id).all() if order_ids else []
        settlement_by_order = {row.order_id: row for row in settlement_rows}
        commissions_by_order = {
            row.order_id: row for row in CommissionLedger.query.filter(
                CommissionLedger.order_id.in_(order_ids)
            ).all()
        } if order_ids else {}
        for order in orders:
            invoice = invoices_by_order.get(order.id)
            buyer = companies_by_id.get(order.buyer_company_id)
            supplier = companies_by_id.get(order.supplier_company_id)
            writer.writerow([safe_cell("order"), order.id, order.created_at.isoformat(), order.id,
                safe_cell(buyer.name if buyer else ""), safe_cell(supplier.name if supplier else ""),
                safe_cell(order.status), safe_cell(invoice.total_amount if invoice else ""),
                "", "", "", "", "", "", ""])
            settlement = settlement_by_order.get(order.id)
            verified_gross = Decimal(str(settlement.verified_gross)) if settlement else Decimal("0.00")
            verified_refunded = Decimal(str(settlement.verified_refunded)) if settlement else Decimal("0.00")
            verified_refund_overrun = Decimal(str(settlement.refund_overrun)) if settlement else Decimal("0.00")
            verified_net = Decimal(str(settlement.verified_net)) if settlement else Decimal("0.00")
            pending_amount = Decimal(str(settlement.pending_amount)) if settlement else Decimal("0.00")
            invoice_total = Decimal(str(invoice.total_amount)) if invoice else None
            outstanding = max(Decimal("0.00"), invoice_total - verified_net) if invoice_total is not None else ""
            overpayment = max(Decimal("0.00"), verified_net - invoice_total) if invoice_total is not None else ""
            commission = commissions_by_order.get(order.id)
            writer.writerow([safe_cell("order_settlement"), order.id,
                order.created_at.isoformat(), order.id,
                safe_cell(buyer.name if buyer else ""), safe_cell(supplier.name if supplier else ""),
                safe_cell(order.status), safe_cell(invoice_total if invoice_total is not None else ""),
                "", "Verified receipts less recorded refunds; pending receipts excluded",
                "", "", "", "", "", "",
                format(invoice_total, ".2f") if invoice_total is not None else "",
                format(verified_gross, ".2f"), format(verified_refunded, ".2f"),
                format(verified_refund_overrun, ".2f"), format(verified_net, ".2f"),
                format(pending_amount, ".2f"),
                format(outstanding, ".2f") if outstanding != "" else "",
                format(overpayment, ".2f") if overpayment != "" else "",
                str(commission.basis_amount) if commission else "",
                str(commission.rate_bps) if commission else "",
                str(commission.commission_amount) if commission else "",
                safe_cell(commission.status if commission else ""),
                safe_cell(commission.payment_reference if commission else ""),
                safe_cell(commission.paid_at.isoformat() if commission and commission.paid_at else ""),
                safe_cell(commission.waived_at.isoformat() if commission and commission.waived_at else "")])
        payments = within_range(PaymentRecord.query, PaymentRecord).order_by(PaymentRecord.created_at.asc(), PaymentRecord.id.asc()).limit(5001).all()
        truncated = truncated or len(payments) > 5000
        payments = payments[:5000]
        payment_refund_totals = {}
        if payments:
            payment_refund_totals = dict(
                db.session.query(PaymentRefund.payment_id, func.coalesce(func.sum(PaymentRefund.amount), 0))
                .filter(PaymentRefund.payment_id.in_([row.id for row in payments]))
                .group_by(PaymentRefund.payment_id).all()
            )
        for payment in payments:
            refunded_total = payment_refund_totals.get(payment.id, Decimal("0.00"))
            summary = summarize_payment_state(payment.amount, refunded_total, payment.status)
            payment_notes = (payment.admin_note or "") + (
                f" | Net retained (IDR thousands): {format(summary['net'] / Decimal('1000'), '.2f')}"
            )
            writer.writerow([safe_cell("payment"), payment.id, payment.created_at.isoformat(),
                payment.order_id, "", "", safe_cell(payment.status), safe_cell(payment.amount),
                safe_cell(payment.transaction_reference), safe_cell(payment_notes),
                safe_cell(summary["gross"]), safe_cell(summary["refunded"]), safe_cell(summary["net"]),
                safe_cell(summary["effective_status"]), safe_cell(payment.provider_mode or ""),
                safe_cell(payment.provider_order_id or "")])
        commissions = within_range(CommissionLedger.query, CommissionLedger).order_by(CommissionLedger.created_at.asc(), CommissionLedger.id.asc()).limit(5001).all()
        truncated = truncated or len(commissions) > 5000
        commissions = commissions[:5000]
        commission_supplier_ids = {row.supplier_company_id for row in commissions}
        commission_suppliers = {
            row.id: row for row in Company.query.filter(
                Company.id.in_(commission_supplier_ids)
            ).all()
        } if commission_supplier_ids else {}
        for ledger in commissions:
            supplier = commission_suppliers.get(ledger.supplier_company_id)
            writer.writerow([safe_cell("commission"), ledger.id, ledger.created_at.isoformat(),
                ledger.order_id, "", safe_cell(supplier.name if supplier else ""), safe_cell(ledger.status),
                safe_cell(ledger.commission_amount), safe_cell(ledger.payment_reference),
                safe_cell(ledger.admin_note), "", "", "", "", "", ""])
        disputes = within_range(Dispute.query, Dispute).order_by(Dispute.created_at.asc(), Dispute.id.asc()).limit(5001).all()
        truncated = truncated or len(disputes) > 5000
        disputes = disputes[:5000]
        for dispute in disputes:
            writer.writerow([safe_cell("dispute"), dispute.id, dispute.created_at.isoformat(),
                dispute.order_id, "", "", safe_cell(dispute.status), "",
                safe_cell(dispute.category), safe_cell(dispute.resolution_note), "", "", "", "", "", ""])
        if truncated:
            writer.writerow(["export_notice", "", "", "", "", "", "", "", "",
                "Hasil dibatasi maksimal 5000 baris untuk setiap jenis catatan; persempit rentang tanggal untuk data lebih lengkap.", "", "", "", "", "", ""])
        filename = f"alathub-operational-report-{start_text or 'all'}-{end_text or 'all'}.csv"
        response = Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8")
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/admin/operations")
    @role_required("admin")
    def admin_operations():
        """Privacy-safe operational pulse for administrators."""
        since = utcnow() - timedelta(days=30)
        count = lambda query: int(query.scalar() or 0)
        company_pending = count(db.session.query(func.count(Company.id)).filter(
            Company.verification_status == "pending"))
        listing_pending = count(db.session.query(func.count(Listing.id)).filter(
            Listing.status == "pending_review"))
        rfq_open = count(db.session.query(func.count(RFQ.id)).filter(RFQ.status == "open"))
        quote_recent = count(db.session.query(func.count(Quote.id)).filter(Quote.created_at >= since))
        quote_accepted = count(db.session.query(func.count(Quote.id)).filter(
            Quote.status == "accepted", Quote.created_at >= since))
        quote_conversion = (quote_accepted / quote_recent * 100) if quote_recent else 0.0
        orders_active = count(db.session.query(func.count(Order.id)).filter(
            Order.status.in_(("created", "supplier_confirmed", "in_progress"))))
        orders_completed = count(db.session.query(func.count(Order.id)).filter(
            Order.status == "completed", Order.created_at >= since))
        payments_pending = count(db.session.query(func.count(PaymentRecord.id)).filter(
            PaymentRecord.status == "submitted"))
        disputes_open = count(db.session.query(func.count(Dispute.id)).filter(
            Dispute.status.in_(("open", "under_review"))))
        deliveries_in_transit = count(db.session.query(func.count(OrderDelivery.id)).filter(
            OrderDelivery.status == "in_transit"))
        deliveries_awaiting_receipt = count(
            db.session.query(func.count(OrderDelivery.id))
            .outerjoin(GoodsReceipt, GoodsReceipt.delivery_id == OrderDelivery.id)
            .filter(OrderDelivery.status == "delivered", GoodsReceipt.id.is_(None))
        )
        warranty_claims_open = count(db.session.query(func.count(WarrantyClaim.id)).filter(
            WarrantyClaim.status.in_(("open", "under_review"))))
        disputes_oldest = Dispute.query.filter(
            Dispute.status.in_(("open", "under_review"))
        ).order_by(Dispute.created_at.asc()).first()
        oldest_hours = None
        if disputes_oldest:
            created = disputes_oldest.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            oldest_hours = max(0, int((utcnow() - created).total_seconds() // 3600))
        body = """
        <section class="panel"><h1>Ringkasan Operasional</h1>
        <p class="muted">Diperbarui {{ refreshed }} · Aktivitas 30 hari memakai waktu UTC. Angka ini untuk monitoring, bukan SLA kontraktual.</p>
        <div class="grid">
          <article class="item"><h2>Antrean verifikasi</h2><p>Perusahaan: <b>{{ company_pending }}</b></p><p>Listing: <b>{{ listing_pending }}</b></p></article>
          <article class="item"><h2>Pengadaan</h2><p>RFQ terbuka: <b>{{ rfq_open }}</b></p><p>Order aktif: <b>{{ orders_active }}</b></p><p>Order selesai (30 hari): <b>{{ orders_completed }}</b></p></article>
          <article class="item"><h2>Penawaran (30 hari)</h2><p>Penawaran: <b>{{ quote_recent }}</b></p><p>Diterima: <b>{{ quote_accepted }}</b></p><p>Rasio penerimaan: <b>{{ '%.1f'|format(quote_conversion) }}%</b></p></article>
          <article class="item"><h2>Pengiriman & garansi</h2><p>Pengiriman dalam perjalanan: <b>{{ deliveries_in_transit }}</b></p><p>Menunggu konfirmasi penerimaan: <b>{{ deliveries_awaiting_receipt }}</b></p><p>Klaim garansi aktif: <b>{{ warranty_claims_open }}</b></p></article>
          <article class="item"><h2>Pembayaran & sengketa</h2><p>Pembayaran menunggu review: <b>{{ payments_pending }}</b></p><p>Sengketa terbuka: <b>{{ disputes_open }}</b></p>{% if oldest_hours is not none %}<p>Sengketa tertua: <b>{{ oldest_hours }} jam</b></p>{% endif %}</article>
        </div>
        <p><a class="btn" href="/admin/payments">Review pembayaran</a> · <a class="btn" href="/admin/commission">Komisi</a> · <a class="btn" href="/admin/audit">Audit trail</a> · <a class="btn" href="/admin/reports">Laporan CSV</a></p>
        <p class="muted">Rasio penerimaan dihitung dari penawaran yang dibuat dalam 30 hari kalender UTC dan berstatus accepted. Ini bukan ukuran kualitas supplier; volume kecil perlu ditafsirkan hati-hati.</p>
        </section>"""
        return page("Ringkasan Operasional", body, refreshed=utcnow().strftime("%Y-%m-%d %H:%M UTC"),
            company_pending=company_pending, listing_pending=listing_pending, rfq_open=rfq_open,
            quote_recent=quote_recent, quote_accepted=quote_accepted, quote_conversion=quote_conversion,
            orders_active=orders_active, orders_completed=orders_completed,
            payments_pending=payments_pending, disputes_open=disputes_open, oldest_hours=oldest_hours,
            deliveries_in_transit=deliveries_in_transit,
            deliveries_awaiting_receipt=deliveries_awaiting_receipt,
            warranty_claims_open=warranty_claims_open)

    @app.get("/admin/disputes")
    @role_required("admin")
    def admin_dispute_queue():
        status_filter = request.args.get("status", "open").strip()
        age_filter = request.args.get("age", "all").strip()
        if status_filter not in ("open", "under_review", "all"):
            abort(400, description="Filter status sengketa tidak valid.")
        if age_filter not in ("all", "24", "72"):
            abort(400, description="Filter umur sengketa tidak valid.")
        query = Dispute.query.filter(Dispute.status.in_(("open", "under_review")))
        if status_filter != "all":
            query = query.filter(Dispute.status == status_filter)
        cutoff_hours = int(age_filter) if age_filter != "all" else None
        now = utcnow()
        if cutoff_hours is not None:
            query = query.filter(Dispute.created_at <= now - timedelta(hours=cutoff_hours))
        page_size = 50
        total_disputes = query.count()
        total_pages = max(1, (total_disputes + page_size - 1) // page_size)
        page_number = max(1, request.args.get("page", 1, type=int) or 1)
        page_number = min(page_number, total_pages)
        disputes = query.order_by(Dispute.created_at.asc(), Dispute.id.asc()).offset(
            (page_number - 1) * page_size
        ).limit(page_size).all()
        rows = []
        for dispute in disputes:
            created = dispute.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            age_hours = max(0, int((now - created).total_seconds() // 3600))
            rows.append({"dispute": dispute, "age_hours": age_hours,
                "priority": "Prioritas tinggi" if age_hours >= 72 else ("Perlu perhatian" if age_hours >= 24 else "Normal")})
        dispute_ids = [row["dispute"].id for row in rows]
        messages_by_dispute = {}
        message_counts = {}
        if dispute_ids:
            message_counts = dict(
                db.session.query(DisputeMessage.dispute_id, func.count(DisputeMessage.id))
                .filter(DisputeMessage.dispute_id.in_(dispute_ids))
                .group_by(DisputeMessage.dispute_id).all()
            )
            ranked_messages = db.session.query(
                DisputeMessage.id.label("message_id"),
                func.row_number().over(
                    partition_by=DisputeMessage.dispute_id,
                    order_by=(DisputeMessage.created_at.desc(), DisputeMessage.id.desc()),
                ).label("message_rank"),
            ).filter(DisputeMessage.dispute_id.in_(dispute_ids)).subquery()
            messages = DisputeMessage.query.join(
                ranked_messages, DisputeMessage.id == ranked_messages.c.message_id
            ).filter(ranked_messages.c.message_rank <= 10).order_by(
                DisputeMessage.dispute_id.asc(),
                DisputeMessage.created_at.asc(), DisputeMessage.id.asc(),
            ).all()
            for message in messages:
                messages_by_dispute.setdefault(message.dispute_id, []).append(message)
        body = """
        <section class="panel"><h1>Antrean Sengketa</h1>
        <p>Urutan paling lama lebih dahulu. Ambang 24/72 jam adalah indikator operasional internal, bukan SLA yang dijanjikan kepada pengguna.</p>
        <form method="get" class="item"><label>Status</label><select name="status">
        <option value="open" {% if status_filter == 'open' %}selected{% endif %}>Baru / terbuka</option>
        <option value="under_review" {% if status_filter == 'under_review' %}selected{% endif %}>Dalam pemeriksaan</option>
        <option value="all" {% if status_filter == 'all' %}selected{% endif %}>Semua aktif</option></select>
        <label>Umur minimum</label><select name="age">
        <option value="all" {% if age_filter == 'all' %}selected{% endif %}>Semua umur</option>
        <option value="24" {% if age_filter == '24' %}selected{% endif %}>24 jam</option>
        <option value="72" {% if age_filter == '72' %}selected{% endif %}>72 jam</option></select><button>Filter antrean</button></form>
        <p>{{ total_disputes }} sengketa aktif sesuai filter · Halaman {{ page_number }} dari {{ total_pages }} · 50 sengketa per halaman.</p>
        {% if total_pages > 1 %}<nav aria-label="Navigasi antrean sengketa">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('admin_dispute_queue', status=status_filter, age=age_filter, page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('admin_dispute_queue', status=status_filter, age=age_filter, page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        {% for row in rows %}<article class="item"><b>Order #{{ row.dispute.order_id }} · {{ row.dispute.category }}</b>
        <p>Status: {{ row.dispute.status }} · Umur: <b>{{ row.age_hours }} jam</b> · {{ row.priority }}</p>
        <p>{{ row.dispute.description }}</p><h3>Diskusi peserta</h3>
        {% if message_counts.get(row.dispute.id, 0) > 10 %}<p class="muted">Menampilkan 10 tanggapan terbaru dari {{ message_counts.get(row.dispute.id, 0) }}. Riwayat lengkap tersedia pada detail order.</p>{% endif %}
        {% for message in messages_by_dispute.get(row.dispute.id, []) %}<p><b>{% if message.author_company_id %}Peserta perusahaan{% else %}Tim AlatHub{% endif %}</b> · {{ message.created_at }}<br>{{ message.body }}</p>{% endfor %}
        <form method="post" action="/disputes/{{ row.dispute.id }}/messages"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><label>Tanggapan admin</label><textarea name="body" maxlength="3000" required></textarea><button>Kirim tanggapan</button></form>
        <form method="post" action="/admin/dispute/{{ row.dispute.id }}/resolve"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <select name="status"><option value="under_review">Dalam pemeriksaan</option><option value="resolved">Selesai</option><option value="rejected">Ditolak</option></select>
        <textarea name="resolution_note" placeholder="Catatan tindak lanjut / penyelesaian"></textarea><button>Perbarui sengketa</button></form></article>
        {% else %}<p>Tidak ada sengketa yang cocok dengan filter.</p>{% endfor %}
        </section>"""
        return page("Antrean Sengketa", body, rows=rows, messages_by_dispute=messages_by_dispute,
            message_counts=message_counts, status_filter=status_filter, age_filter=age_filter, total_disputes=total_disputes,
            page_number=page_number, total_pages=total_pages)

    @app.get("/admin/verifications")
    @role_required("admin")
    def admin_company_verifications():
        # Paginated, dedicated queue keeps every pending company reachable.
        page_size = 50
        try:
            page_number = max(1, int(request.args.get("page", "1")))
        except (TypeError, ValueError):
            page_number = 1
        pending_query = Company.query.filter(Company.verification_status == "pending")
        total_pending = pending_query.count()
        total_pages = max(1, (total_pending + page_size - 1) // page_size)
        page_number = min(page_number, total_pages)
        companies = pending_query.order_by(
            Company.created_at.asc(), Company.id.asc()
        ).offset((page_number - 1) * page_size).limit(page_size).all()
        body = """
        <section class="panel"><h1>Antrean Verifikasi Perusahaan</h1>
        <p>Daftar khusus perusahaan berstatus menunggu verifikasi, terpisah dari daftar umum admin.</p>
        <p><b>{{ total_pending }}</b> perusahaan menunggu verifikasi · Halaman {{ page_number }} dari {{ total_pages }} · {{ companies|length }} ditampilkan.</p>
        <p><a class="btn" href="/admin">Kembali ke Admin Control Center</a></p>
        {% for c in companies %}
        <article class="item"><h3>{{ c.name }}</h3>
        <p>{{ c.city }}, {{ c.province }} · Terdaftar {{ c.created_at }}</p>
        <p>Pengguna terdaftar:</p><ul>{% for member in c.users %}
        <li>{{ member.email }} · {{ member.role }} · {{ member.company_role }}{% if not member.is_active %} · Nonaktif{% endif %}</li>
        {% else %}<li>Tidak ada anggota</li>{% endfor %}</ul>
        <form method="post" action="/admin/company/{{ c.id }}/verify">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Verifikasi perusahaan</button></form>
        <form method="post" action="/admin/company/{{ c.id }}/reject">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Alasan penolakan</label><input name="reason" maxlength="400" required>
        <button class="secondary">Tolak perusahaan</button></form></article>
        {% else %}<p>Tidak ada perusahaan yang sedang menunggu verifikasi.</p>{% endfor %}
        {% if total_pages > 1 %}<nav aria-label="Navigasi antrean verifikasi">
        {% if page_number > 1 %}<a class="btn secondary" href="{{ url_for('admin_company_verifications', page=page_number - 1) }}">Sebelumnya</a>{% endif %}
        {% if page_number < total_pages %}<a class="btn" href="{{ url_for('admin_company_verifications', page=page_number + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}
        </section>"""
        return page("Verifikasi Perusahaan", body, companies=companies,
            total_pending=total_pending, page_number=page_number, total_pages=total_pages)

    @app.get("/admin")
    @role_required("admin")
    def admin_dashboard():
        search_text = request.args.get("q", "").strip()[:100]
        company_status = request.args.get("company_status", "").strip()
        listing_status = request.args.get("listing_status", "").strip()
        company_query = Company.query
        listing_query = Listing.query
        if company_status in ("pending", "verified", "rejected", "suspended"):
            company_query = company_query.filter(Company.verification_status == company_status)
        if listing_status in ("pending_review", "published", "paused", "rejected"):
            listing_query = listing_query.filter(Listing.status == listing_status)
        if search_text:
            pattern = "%" + search_text.replace("%", "\\%").replace("_", "\\_") + "%"
            company_query = company_query.filter(db.or_(
                Company.name.ilike(pattern, escape="\\"),
                Company.city.ilike(pattern, escape="\\"),
                Company.province.ilike(pattern, escape="\\"),
            ))
            listing_query = listing_query.filter(db.or_(
                Listing.title.ilike(pattern, escape="\\"),
                Listing.category.ilike(pattern, escape="\\"),
                Listing.city.ilike(pattern, escape="\\"),
                Listing.province.ilike(pattern, escape="\\"),
            ))
        company_page = request.args.get("company_page", 1, type=int)
        company_page = max(1, company_page or 1)
        company_page_size = 50
        company_total = company_query.count()
        company_pages = max(1, (company_total + company_page_size - 1) // company_page_size)
        company_page = min(company_page, company_pages)
        companies = (company_query.order_by(Company.created_at.desc(), Company.id.desc())
            .offset((company_page - 1) * company_page_size)
            .limit(company_page_size).all())
        listing_page = request.args.get("listing_page", 1, type=int)
        listing_page = max(1, listing_page or 1)
        listing_page_size = 50
        listing_total = listing_query.count()
        listing_pages = max(1, (listing_total + listing_page_size - 1) // listing_page_size)
        listing_page = min(listing_page, listing_pages)
        listings = (listing_query.order_by(Listing.created_at.desc(), Listing.id.desc())
            .offset((listing_page - 1) * listing_page_size)
            .limit(listing_page_size).all())
        disputes = Dispute.query.filter(Dispute.status.in_(("open", "under_review"))).order_by(Dispute.created_at.asc()).limit(100).all()
        # Surface decision provenance in the company control center. A current
        # verified status without a matching audit event is not silently treated
        # as proof of a historical approval (e.g. legacy/demo seeded records).
        company_ids = [company.id for company in companies]
        verification_events = {}
        if company_ids:
            ranked_verification_events = db.session.query(
                AuditLog.id.label("event_id"),
                func.row_number().over(
                    partition_by=AuditLog.object_id,
                    order_by=(AuditLog.created_at.desc(), AuditLog.id.desc()),
                ).label("event_rank"),
            ).filter(
                AuditLog.object_type == "company",
                AuditLog.object_id.in_(company_ids),
                AuditLog.event.in_(("COMPANY_VERIFIED", "COMPANY_RESTORED",
                    "COMPANY_SUSPENDED", "COMPANY_REJECTED")),
            ).subquery()
            events = AuditLog.query.join(
                ranked_verification_events,
                AuditLog.id == ranked_verification_events.c.event_id,
            ).filter(ranked_verification_events.c.event_rank == 1).all()
            verification_events = {event.object_id: event for event in events}
        verification_actor_ids = {
            event.actor_user_id for event in verification_events.values()
            if event.actor_user_id is not None
        }
        verification_actors = {
            user.id: user.email for user in User.query.filter(
                User.id.in_(verification_actor_ids)
            ).all()
        } if verification_actor_ids else {}
        return page("Admin", """<h1>Admin Control Center</h1><p><a class="btn" href="/admin/verifications">Antrean verifikasi perusahaan</a> · <a class="btn" href="/admin/audit">Lihat audit trail</a> · <a class="btn" href="/admin/audit/export.csv">Ekspor audit CSV</a> · <a class="btn" href="/admin/reports">Laporan operasional</a> · <a class="btn" href="/admin/disputes">Antrean sengketa</a> · <a class="btn" href="/admin/email-outbox">Antrean email</a> · <a class="btn" href="/admin/operations">Ringkasan operasional</a></p>
        <form method="get" class="panel"><label>Pencarian perusahaan / listing / lokasi</label><input name="q" value="{{ search_text }}" maxlength="100" placeholder="Nama perusahaan, excavator, spare part, kota">
        <div class="grid"><div><label>Status perusahaan</label><select name="company_status"><option value="">Semua</option>{% for s in ['pending','verified','rejected','suspended'] %}<option value="{{ s }}" {% if company_status == s %}selected{% endif %}>{{ s }}</option>{% endfor %}</select></div>
        <div><label>Status listing</label><select name="listing_status"><option value="">Semua</option>{% for s in ['pending_review','published','paused','rejected'] %}<option value="{{ s }}" {% if listing_status == s %}selected{% endif %}>{{ s }}</option>{% endfor %}</select></div></div><button>Filter data</button> <a href="/admin">Reset</a>
        <p class="muted">Perusahaan dan listing ditampilkan bertahap, masing-masing 50 data per halaman; gunakan filter untuk mempersempit hasil.</p></form>
        <h2>Perusahaan ({{ company_total }})</h2><p class="muted">Halaman {{ company_page }} dari {{ company_pages }} · 50 perusahaan per halaman.</p>
        {% if company_pages > 1 %}<nav aria-label="Navigasi halaman perusahaan">
        {% if company_page > 1 %}<a class="btn secondary" href="{{ url_for('admin_dashboard', q=search_text, company_status=company_status, listing_status=listing_status, company_page=company_page - 1) }}">Sebelumnya</a>{% endif %}
        {% if company_page < company_pages %}<a class="btn" href="{{ url_for('admin_dashboard', q=search_text, company_status=company_status, listing_status=listing_status, company_page=company_page + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}{% for c in companies %}
        <article class="item"><b>{{ c.name }}</b> — {{ c.verification_status }} · {{ c.city }}, {{ c.province }}
        {% set decision = verification_events.get(c.id) %}
        <p class="muted">Riwayat keputusan verifikasi:
        {% if decision %}{{ decision.event }} · {{ decision.created_at }} · {% if decision.actor_user_id %}{{ verification_actors.get(decision.actor_user_id, 'akun admin tidak tersedia') }}{% else %}aktor sistem{% endif %}{% if decision.details %} · {{ decision.details }}{% endif %}
        {% else %}belum tercatat pada audit trail yang tersedia{% endif %}</p>
        {% if c.verification_status == 'pending' %}<form method="post" action="/admin/company/{{ c.id }}/verify"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Verifikasi</button></form>
        <form method="post" action="/admin/company/{{ c.id }}/reject"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input name="reason" maxlength="400" placeholder="Alasan penolakan" required><button>Tolak perusahaan</button></form>{% endif %}
        {% if c.verification_status != 'suspended' %}<form method="post" action="/admin/company/{{ c.id }}/suspend"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input name="reason" maxlength="400" placeholder="Alasan penangguhan" required><button>Nonaktifkan perusahaan</button></form>{% else %}<form method="post" action="/admin/company/{{ c.id }}/restore"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Aktifkan kembali</button></form>{% endif %}
        <details><summary>Kelola akun anggota ({{ c.users|length }})</summary>{% for member in c.users %}<div class="item"><b>{{ member.email }}</b> · {{ member.role }} · {% if member.is_active and member.company_member_active %}Aktif{% elif not member.is_active %}Nonaktif oleh AlatHub (akun){% else %}Nonaktif oleh pengelola perusahaan (keanggotaan){% endif %}
        {% if member.role != 'admin' and c.verification_status == 'verified' %}{% if member.is_active and member.company_member_active %}<form method="post" action="/admin/user/{{ member.id }}/status"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input type="hidden" name="action" value="suspend"><input name="reason" maxlength="400" placeholder="Alasan penonaktifan akun" required><button>Nonaktifkan akun oleh AlatHub</button></form>{% elif not member.is_active %}<form method="post" action="/admin/user/{{ member.id }}/status"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input type="hidden" name="action" value="restore"><button>Aktifkan akun oleh AlatHub</button></form>{% else %}<small>Akses perusahaan dinonaktifkan oleh pengelola perusahaan.</small>{% endif %}{% endif %}</div>{% endfor %}</details></article>{% else %}<p>Tidak ada perusahaan yang cocok dengan filter.</p>{% endfor %}
        <h2>Listing ({{ listing_total }})</h2><p class="muted">Halaman {{ listing_page }} dari {{ listing_pages }} · 50 listing per halaman.</p>
        {% if listing_pages > 1 %}<nav aria-label="Navigasi halaman listing">
        {% if listing_page > 1 %}<a class="btn secondary" href="{{ url_for('admin_dashboard', q=search_text, company_status=company_status, listing_status=listing_status, company_page=company_page, listing_page=listing_page - 1) }}">Sebelumnya</a>{% endif %}
        {% if listing_page < listing_pages %}<a class="btn" href="{{ url_for('admin_dashboard', q=search_text, company_status=company_status, listing_status=listing_status, company_page=company_page, listing_page=listing_page + 1) }}">Berikutnya</a>{% endif %}
        </nav>{% endif %}{% for x in listings %}<article class="item">
        <h3>{{ x.title }} — {{ x.status }}</h3>
        <p><b>Supplier:</b> {{ x.company.name }} · {{ x.city }}, {{ x.province }}</p>
        <p><b>Jenis / kategori:</b> {{ x.listing_type }} · {{ x.category }}</p>
        <p><b>Brand / model / kapasitas:</b> {{ x.brand or '—' }} · {{ x.model or '—' }} · {{ x.capacity or '—' }}</p>
        <p><b>Kondisi:</b> {{ x.condition or '—' }} · <b>Stok/unit:</b> {{ x.stock_qty }}</p>
        <p><b>Harga indikatif:</b> {% if x.price_amount is not none %}Rp {{ '{:,.0f}'.format(x.price_amount).replace(',', '.') }}{% if x.price_unit %} / {{ x.price_unit }}{% endif %}{% else %}Belum dicantumkan{% endif %}</p>
        <p><b>Deskripsi:</b> {{ x.description or 'Tidak ada deskripsi.' }}</p>
        {% if x.photos %}<div class="grid">{% for photo in x.photos %}<a href="{{ url_for('view_listing_photo', photo_id=photo.id) }}"><img src="{{ url_for('view_listing_photo', photo_id=photo.id) }}" alt="Foto {{ x.title }} {{ loop.index }}" loading="lazy" style="width:100%;max-height:180px;object-fit:contain;border-radius:8px"></a>{% endfor %}</div>{% else %}<p class="muted">Belum ada foto listing.</p>{% endif %}
        {% if x.status == 'pending_review' %}<form method="post" action="/admin/listing/{{ x.id }}/publish"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button>Setujui</button></form>
        <form method="post" action="/admin/listing/{{ x.id }}/reject"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><input name="reason" maxlength="400" placeholder="Alasan penolakan" required><button>Tolak listing</button></form>{% endif %}</article>{% else %}<p>Tidak ada listing yang cocok dengan filter.</p>{% endfor %}
        <h2>Kendala / Sengketa (maksimal 100 terbaru)</h2>{% for d in disputes %}<article class="item"><b>Order #{{ d.order_id }}</b> · {{ d.category }} · {{ d.status }}<p>{{ d.description }}</p>
        <form method="post" action="/admin/dispute/{{ d.id }}/resolve"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <select name="status"><option value="under_review">Dalam pemeriksaan</option><option value="resolved">Selesai</option><option value="rejected">Ditolak</option></select>
        <textarea name="resolution_note" placeholder="Catatan tindak lanjut / penyelesaian"></textarea><button>Perbarui kendala</button></form></article>{% else %}<p>Tidak ada kendala terbuka.</p>{% endfor %}""", companies=companies, listings=listings, disputes=disputes,
            search_text=search_text, company_status=company_status, listing_status=listing_status,
            company_page=company_page, company_pages=company_pages, company_total=company_total,
            listing_page=listing_page, listing_pages=listing_pages, listing_total=listing_total,
            verification_events=verification_events, verification_actors=verification_actors)

    @app.post("/admin/company/<int:company_id>/verify")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def verify_company(company_id):
        company = Company.query.filter_by(id=company_id).with_for_update().populate_existing().first_or_404()
        if company.verification_status != "pending":
            abort(409, description="Hanya perusahaan berstatus menunggu verifikasi yang dapat diverifikasi.")
        company.verification_status = "verified"
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMPANY_VERIFIED", object_type="company", object_id=company.id))
        notify_company(
            company.id,
            "Perusahaan berhasil diverifikasi",
            "Verifikasi perusahaan telah disetujui. Anda kini dapat menggunakan fitur marketplace sesuai peran dan ketentuan AlatHub.",
            url_for("dashboard"),
        )
        enqueue_company_email(
            company.id,
            f"company-verified:{company.id}",
            "Perusahaan berhasil diverifikasi · AlatHub",
            "Verifikasi perusahaan telah disetujui. Anda kini dapat menggunakan fitur marketplace sesuai peran dan ketentuan AlatHub.",
            url_for("dashboard"),
        )
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/company/<int:company_id>/reject")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def reject_company(company_id):
        company = Company.query.filter_by(id=company_id).with_for_update().populate_existing().first_or_404()
        if company.verification_status != "pending":
            abort(409, description="Hanya perusahaan yang menunggu verifikasi dapat ditolak.")
        if any(member.role == "admin" for member in company.users):
            abort(409, description="Akun administrator tidak dapat ditolak melalui alur ini.")
        reason = safe_form_text("reason")
        if not reason or len(reason) > 400:
            abort(400, description="Alasan penolakan wajib diisi (maksimal 400 karakter).")
        company.verification_status = "rejected"
        # Rejected applicants keep sign-in access to read the decision and
        # correct their records; trading endpoints remain verification-gated.
        enqueue_company_email(
            company.id, f"company-rejected:{company.id}",
            "Pendaftaran perusahaan belum dapat disetujui · AlatHub",
            f"Pendaftaran {company.name} belum dapat disetujui. Alasan: {reason}. "
            "Silakan hubungi dukungan AlatHub melalui kanal resmi untuk tindak lanjut.",
            "/login",
        )
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMPANY_REJECTED",
            object_type="company", object_id=company.id, details=reason))
        notify_company(company.id, "Verifikasi perusahaan ditolak",
            f"Alasan penolakan: {reason}", url_for("dashboard"))
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/company/<int:company_id>/suspend")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def suspend_company(company_id):
        company = Company.query.filter_by(id=company_id).with_for_update().populate_existing().first_or_404()
        reason = safe_form_text("reason")
        if company.verification_status == "suspended":
            abort(409, description="Perusahaan sudah dinonaktifkan.")
        # Keep the prior compliance state: restoring a rejected/pending company
        # must never silently grant verified marketplace access.
        company.suspended_from_status = company.verification_status
        if any(member.role == "admin" for member in company.users):
            abort(409, description="Perusahaan yang memiliki akun administrator tidak dapat dinonaktifkan melalui alur ini.")
        if not reason or len(reason) > 400:
            abort(400, description="Alasan penangguhan wajib diisi (maksimal 400 karakter).")
        company.verification_status = "suspended"
        # Notify active members before the compliance lock disables their logins.
        enqueue_company_email(
            company.id, f"company-suspended:{company.id}",
            "Akses perusahaan ditangguhkan · AlatHub",
            f"Akses perusahaan {company.name} ditangguhkan oleh tim AlatHub. "
            f"Alasan: {reason}. Silakan hubungi dukungan melalui kanal resmi untuk tindak lanjut.",
            "/login",
        )
        for member in company.users:
            member.is_active = False
            member.auth_version += 1
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMPANY_SUSPENDED",
            object_type="company", object_id=company.id, details=reason))
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/company/<int:company_id>/restore")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def restore_company(company_id):
        company = Company.query.filter_by(id=company_id).with_for_update().populate_existing().first_or_404()
        if company.verification_status != "suspended":
            abort(409, description="Hanya perusahaan yang ditangguhkan dapat dipulihkan.")
        if any(member.role == "admin" for member in company.users):
            abort(409, description="Pemulihan akun administrator memerlukan prosedur khusus.")
        prior_status = company.suspended_from_status or "verified"
        if prior_status not in ("pending", "verified", "rejected"):
            prior_status = "pending"
        company.verification_status = prior_status
        company.suspended_from_status = None
        members = list(company.users)
        member_ids = [member.id for member in members]
        latest_account_event_rows = db.session.query(
            AuditLog.object_id.label("user_id"),
            AuditLog.event.label("event"),
            func.row_number().over(
                partition_by=AuditLog.object_id,
                order_by=(AuditLog.created_at.desc(), AuditLog.id.desc()),
            ).label("row_number"),
        ).filter(
            AuditLog.object_type == "user",
            AuditLog.object_id.in_(member_ids),
            AuditLog.event.in_(("USER_ACCOUNT_SUSPENDED", "USER_ACCOUNT_RESTORED")),
        ).subquery() if member_ids else None
        latest_account_events = {
            row.user_id: row.event for row in db.session.query(
                latest_account_event_rows.c.user_id,
                latest_account_event_rows.c.event,
            ).filter(latest_account_event_rows.c.row_number == 1).all()
        } if latest_account_event_rows is not None else {}
        for member in members:
            latest_account_event = latest_account_events.get(member.id)
            member.is_active = (
                prior_status == "verified"
                and latest_account_event != "USER_ACCOUNT_SUSPENDED"
            )
        db.session.add(AuditLog(actor_user_id=current_user.id, event="COMPANY_RESTORED",
            object_type="company", object_id=company.id,
            details=f"Status kepatuhan dipulihkan ke: {prior_status}."))
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/user/<int:user_id>/status")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def set_user_account_status(user_id):
        # Match the company -> user lock order used by company suspension and
        # restoration. This prevents a member status change from racing a
        # company-wide compliance transition or restoring access mid-suspension.
        member_snapshot = db.get_or_404(User, user_id)
        company = Company.query.filter_by(
            id=member_snapshot.company_id
        ).with_for_update().populate_existing().first_or_404()
        member = User.query.filter_by(
            id=user_id, company_id=company.id
        ).with_for_update().populate_existing().first_or_404()
        if member.role == "admin":
            abort(409, description="Akun administrator memerlukan prosedur pemulihan khusus.")
        if company.verification_status != "verified":
            abort(409, description="Akun hanya dapat dikelola saat perusahaan berstatus verified.")
        action = request.form.get("action", "")
        if action == "suspend":
            reason = safe_form_text("reason")
            if not reason or len(reason) > 400:
                abort(400, description="Alasan penonaktifan wajib diisi (maksimal 400 karakter).")
            if not member.is_active:
                abort(409, description="Akun sudah nonaktif.")
            member.is_active = False
            member.auth_version += 1
            event = "USER_ACCOUNT_SUSPENDED"
            details = reason
        elif action == "restore":
            if member.is_active:
                abort(409, description="Akun sudah aktif.")
            member.is_active = True
            member.auth_version += 1
            event = "USER_ACCOUNT_RESTORED"
            details = "Akun diaktifkan kembali oleh administrator."
        else:
            abort(400, description="Aksi status akun tidak valid.")
        db.session.add(AuditLog(actor_user_id=current_user.id, event=event,
            object_type="user", object_id=member.id, details=details))
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/listing/<int:listing_id>/reject")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def reject_listing(listing_id):
        listing = Listing.query.filter_by(id=listing_id).with_for_update().populate_existing().first_or_404()
        if listing.status != "pending_review":
            abort(409, description="Hanya listing yang menunggu review dapat ditolak.")
        reason = safe_form_text("reason")
        if not reason or len(reason) > 400:
            abort(400, description="Alasan penolakan wajib diisi (maksimal 400 karakter).")
        listing.status = "rejected"
        db.session.add(AuditLog(actor_user_id=current_user.id, event="LISTING_REJECTED",
            object_type="listing", object_id=listing.id, details=reason))
        notify_company(
            listing.company_id,
            "Listing belum disetujui",
            f"Listing {listing.title} belum dapat dipublikasikan. Alasan dari tim AlatHub: {reason}",
            url_for("dashboard"),
        )
        enqueue_company_email(
            listing.company_id,
            f"listing-rejected:{listing.id}",
            "Listing belum disetujui · AlatHub",
            f"Listing {listing.title} belum dapat dipublikasikan. Alasan dari tim AlatHub: {reason}",
            url_for("dashboard"),
        )
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/listing/<int:listing_id>/publish")
    @role_required("admin")
    @limiter.limit("30 per hour")
    def publish_listing(listing_id):
        listing = Listing.query.filter_by(id=listing_id).with_for_update().populate_existing().first_or_404()
        if listing.status != "pending_review":
            abort(409, description="Hanya listing yang menunggu review dapat dipublikasikan.")
        # Re-read compliance under a row lock before making the listing public.
        supplier_company = Company.query.filter_by(
            id=listing.company_id
        ).with_for_update().populate_existing().first_or_404()
        if supplier_company.verification_status != "verified":
            abort(409, description="Verifikasi perusahaan diperlukan.")
        listing.status = "published"
        db.session.add(AuditLog(actor_user_id=current_user.id, event="LISTING_PUBLISHED", object_type="listing", object_id=listing.id))
        notify_company(
            listing.company_id,
            "Listing berhasil dipublikasikan",
            f"Listing {listing.title} telah disetujui dan sekarang tampil di marketplace AlatHub.",
            url_for("dashboard"),
        )
        enqueue_company_email(
            listing.company_id,
            f"listing-published:{listing.id}",
            "Listing berhasil dipublikasikan · AlatHub",
            f"Listing {listing.title} telah disetujui dan sekarang tampil di marketplace AlatHub.",
            url_for("dashboard"),
        )
        db.session.commit()
        return redirect(url_for("admin_dashboard"))

    @app.get("/health/live")
    def liveness():
        """Lightweight process liveness probe; dependency checks belong to /health."""
        return {"status": "ok", "service": "alathub"}, 200

    @app.get("/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            return {"status": "ok", "service": "alathub", "database": "ready"}, 200
        except Exception:
            db.session.rollback()
            app.logger.exception("AlatHub health check could not reach the database")
            return {"status": "degraded", "service": "alathub", "database": "unavailable"}, 503

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'self'; object-src 'none'")
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # Authenticated pages can contain procurement, payment, invoice, and dispute data.
        # Prevent browsers and intermediary caches from retaining those responses.
        if current_user.is_authenticated:
            response.headers.setdefault("Cache-Control", "no-store, private")
            response.headers.setdefault("Pragma", "no-cache")
        if request.endpoint in {
            "request_password_reset", "reset_password", "accept_company_invitation"
        }:
            # Password-reset and invitation URLs contain bearer capabilities;
            # never cache them or disclose their paths through Referer headers.
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.errorhandler(429)
    def too_many_requests(error):
        return page("Terlalu banyak permintaan",
            "<div class='panel'><h1>Permintaan terlalu sering</h1><p>Silakan tunggu beberapa saat sebelum mencoba kembali.</p></div>"), 429

    @app.errorhandler(403)
    def forbidden(error):
        return page("Akses ditolak", "<div class='panel'><h1>Akses ditolak</h1><p>{{ message }}</p></div>", message=getattr(error, "description", "Anda tidak memiliki izin.")), 403

    @app.errorhandler(404)
    def not_found(error):
        return page("Tidak ditemukan", "<div class='panel'><h1>Halaman tidak ditemukan</h1></div>"), 404

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @__import__("click").option("--company", prompt="Nama perusahaan admin")
    @__import__("click").option("--province", prompt="Provinsi")
    @__import__("click").option("--city", prompt="Kota/Kabupaten")
    def create_admin_command(email, company, province, city):
        """Create an administrator interactively; no default credentials are shipped."""
        email_input = email.strip()
        try:
            if app.config.get("TESTING") and email_input.lower().endswith(".test"):
                local, separator, domain = email_input.rpartition("@")
                if (not separator or not local or len(local) > 64
                        or any(char.isspace() for char in email_input)
                        or not re.fullmatch(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+test", domain, re.IGNORECASE)):
                    raise EmailNotValidError("Invalid isolated test email")
                email = email_input.lower()
            else:
                email = validate_email(email_input, check_deliverability=False).normalized.lower()
        except EmailNotValidError as exc:
            raise click.ClickException("Email administrator tidak valid.") from exc
        if len(email) > 255:
            raise click.ClickException("Email administrator maksimal 255 karakter.")
        if User.query.filter_by(email=email).first():
            raise click.ClickException("Email sudah terdaftar.")
        company = company.strip()
        city = city.strip()
        if not company or len(company) > 180:
            raise click.ClickException("Nama perusahaan admin wajib diisi (maksimal 180 karakter).")
        if not city or len(city) > 100:
            raise click.ClickException("Kota/Kabupaten wajib diisi (maksimal 100 karakter).")
        canonical_province = normalize_province(province)
        if not canonical_province:
            raise click.ClickException("Gunakan salah satu dari 38 nama provinsi resmi Indonesia.")
        password = click.prompt("Password admin (minimal 16 karakter)", hide_input=True, confirmation_prompt=True)
        if len(password) < 16:
            raise click.ClickException("Password admin minimal 16 karakter.")
        organization = Company(name=company, province=canonical_province, city=city,
                               verification_status="verified")
        administrator = User(email=email, role="admin", company=organization)
        administrator.set_password(password)
        db.session.add_all([organization, administrator])
        db.session.flush()
        db.session.add(AuditLog(
            actor_user_id=None,
            event="ADMIN_ACCOUNT_CREATED",
            object_type="user",
            object_id=administrator.id,
            details="Akun administrator dibuat melalui perintah bootstrap CLI.",
        ))
        db.session.commit()
        click.echo("Akun administrator berhasil dibuat.")



    @app.cli.command("expire-part-stock-reservations")
    @click.option("--limit", default=100, type=click.IntRange(1, 500), show_default=True)
    def expire_part_stock_reservations_command(limit):
        """Release stock for unpaid awarded orders after the 24-hour reservation window."""
        due_ids = db.session.query(OrderInventoryReservation.order_id).join(
            Order, Order.id == OrderInventoryReservation.order_id
        ).filter(
            OrderInventoryReservation.status == "reserved",
            OrderInventoryReservation.expires_at.isnot(None),
            OrderInventoryReservation.expires_at <= utcnow(),
            Order.status.in_(("created", "supplier_confirmed")),
            # Exclude known active payment attempts before applying the batch
            # limit. Otherwise the oldest paid/pending reservations are skipped
            # below but keep occupying every bounded batch, starving unpaid orders.
            ~db.session.query(PaymentRecord.id).filter(
                PaymentRecord.order_id == OrderInventoryReservation.order_id,
                PaymentRecord.status.in_(("submitted", "verified")),
            ).exists(),
        ).distinct().order_by(OrderInventoryReservation.order_id.asc()).limit(limit).all()
        released_orders = 0
        released_lines = 0
        for (order_id,) in due_ids:
            order = Order.query.filter_by(id=order_id).with_for_update().populate_existing().first()
            if order is None or order.status not in ("created", "supplier_confirmed"):
                db.session.rollback()
                continue
            active_payment = PaymentRecord.query.filter(
                PaymentRecord.order_id == order.id,
                PaymentRecord.status.in_(("submitted", "verified")),
            ).first()
            if active_payment:
                db.session.rollback()
                continue
            reservations = OrderInventoryReservation.query.filter_by(
                order_id=order.id, status="reserved"
            ).filter(OrderInventoryReservation.expires_at <= utcnow()).all()
            if not reservations:
                db.session.rollback()
                continue
            listing_ids = sorted({row.listing_id for row in reservations})
            locked_listings = {
                row.id: row for row in Listing.query.filter(Listing.id.in_(listing_ids))
                    .order_by(Listing.id.asc()).with_for_update().populate_existing().all()
            }
            if any(listing_id not in locked_listings for listing_id in listing_ids):
                db.session.rollback()
                continue
            for reservation in reservations:
                locked_listings[reservation.listing_id].stock_qty += reservation.quantity
                reservation.status = "released"
                reservation.released_at = utcnow()
                released_lines += 1
            previous_status = order.status
            order.status = "cancelled"
            db.session.add(AuditLog(actor_user_id=None, event="ORDER_PART_STOCK_RESERVATION_EXPIRED",
                object_type="order", object_id=order.id,
                details=f"Order {previous_status} dibatalkan otomatis setelah reservasi stok 24 jam berakhir; {len(reservations)} baris stok dikembalikan."))
            for company_id, role_label in (
                (order.buyer_company_id, "buyer"),
                (order.supplier_company_id, "supplier"),
            ):
                notify_company(company_id, "Reservasi stok order berakhir",
                    f"Order #{order.id} dibatalkan otomatis karena belum ada pengajuan pembayaran dalam 24 jam. Stok spare part telah tersedia kembali.",
                    f"/orders/{order.id}")
                enqueue_company_email(company_id, f"inventory-reservation-expired:{order.id}:{role_label}",
                    f"Order dibatalkan · Reservasi stok berakhir · #{order.id}",
                    f"Order #{order.id} dibatalkan otomatis setelah 24 jam tanpa pengajuan pembayaran. Stok spare part telah dikembalikan.",
                    f"/orders/{order.id}")
            db.session.commit()
            released_orders += 1
        click.echo(f"Order kedaluwarsa: {released_orders}; baris stok dikembalikan: {released_lines}; diperiksa: {len(due_ids)}.")

    @app.cli.command("process-mail-outbox")
    @click.option("--limit", default=50, type=click.IntRange(1, 200), show_default=True)
    def process_mail_outbox_command(limit):
        """Deliver due transactional emails; retry transient SMTP errors safely."""
        delivered = 0
        failed = 0
        pending = EmailOutbox.query.filter(
            EmailOutbox.status.in_(("pending", "retry")),
            EmailOutbox.next_attempt_at <= utcnow(),
        ).order_by(EmailOutbox.id.asc()).limit(limit).all()
        for queued in pending:
            row = EmailOutbox.query.filter_by(id=queued.id).with_for_update().populate_existing().first()
            if row is None or row.status not in ("pending", "retry") or is_future_utc(row.next_attempt_at):
                db.session.rollback()
                continue
            try:
                sent = send_transactional_email(row.recipient_email, row.subject, row.body)
                if not sent:
                    db.session.rollback()
                    click.echo("SMTP belum dikonfigurasi; antrean email dipertahankan tanpa perubahan.")
                    break
                row.status = "sent"
                row.sent_at = utcnow()
                row.attempt_count += 1
                row.last_error = ""
                db.session.commit()
                delivered += 1
            except MailDeliveryError:
                row.attempt_count += 1
                row.last_error = "SMTP delivery failed."
                if row.attempt_count >= 8:
                    row.status = "dead"
                else:
                    row.status = "retry"
                    row.next_attempt_at = utcnow() + timedelta(minutes=min(1440, 5 * (2 ** (row.attempt_count - 1))))
                db.session.commit()
                failed += 1
        click.echo(f"Email terkirim: {delivered}; gagal/ditunda: {failed}; diperiksa: {len(pending)}.")

    @app.cli.command("init-db")
    def init_db_command():
        """Create the initial schema for a fresh database only."""
        db.create_all()
        print("AlatHub database schema created (existing tables preserved).")

    with app.app_context():
        if app.config.get("AUTO_CREATE_DB") or app.config.get("TESTING"):
            db.create_all()

    return app
