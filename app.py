import os, sqlite3, secrets, math, uuid, json, hashlib, zipfile, tempfile, shutil, stat, logging, time, re
from pathlib import Path
import click
from datetime import datetime, date, timezone, timedelta
from zoneinfo import ZoneInfo
from functools import wraps
from flask import Flask, g, request, redirect, url_for, session, flash, abort, render_template_string, send_from_directory, send_file, Response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from PIL import Image, UnidentifiedImageError
from database_backend import connect_database, PostgresConnectionFacade
from postgres_app_runtime import initialize_postgres_database
from transaction_attachments import initialize_transaction_attachment_schema, register_transaction_attachment_routes
from contact_moderation_appeals import initialize_contact_appeals_schema, register_contact_appeal_routes
from mail_delivery import send_company_invitation

APP_TZ = ZoneInfo('Asia/Jakarta')

def today_local():
    return datetime.now(APP_TZ).date()

RFQ_ITEMS_PREFIX = "ALATHUB_RFQ_ITEMS_V1:"

def parse_rfq_items(raw, kind):
    """Parse RFQ lines; optional fifth field is a requested part number."""
    items=[]
    for line_number,line in enumerate((raw or "").splitlines(),1):
        if not line.strip(): continue
        if len(items)>=20: raise ValueError("Maksimal 20 item dalam satu RFQ.")
        parts=[part.strip() for part in line.split("|")]
        if len(parts) not in (4,5): raise ValueError(f"Baris item {line_number}: Nama | Spesifikasi | Jumlah | Satuan | Part number (opsional).")
        name,specification,quantity_text,unit=parts[:4]
        part_number=parts[4] if len(parts)==5 else ""
        try: quantity=float(quantity_text)
        except (TypeError,ValueError): quantity=0
        if (not name or len(name)>120 or len(specification)>500 or not unit or len(unit)>30
                or len(part_number)>100 or not math.isfinite(quantity) or quantity<=0 or quantity>1e9):
            raise ValueError(f"Data item pada baris {line_number} tidak valid.")
        if kind=="parts" and quantity!=int(quantity):
            raise ValueError(f"Jumlah spare part pada baris {line_number} harus bilangan bulat.")
        items.append({"name":name,"specification":specification,"quantity":quantity,"unit":unit,"part_number":part_number})
    if not items: raise ValueError("Tambahkan minimal satu item RFQ.")
    return items

def rfq_items_for_row(rfq):
    specification=rfq["specification"] or ""
    if specification.startswith(RFQ_ITEMS_PREFIX):
        try:
            items=json.loads(specification[len(RFQ_ITEMS_PREFIX):])
            if isinstance(items,list) and 1<=len(items)<=20: return items
        except (TypeError,ValueError,json.JSONDecodeError): pass
    return [{"name":rfq["title"],"specification":specification,"quantity":rfq["quantity"],"unit":rfq["unit"]}]

def supplier_item_match(rfq_item, listings):
    """Indikasi pencocokan katalog: part number tepat diprioritaskan, listing generik menjadi fallback."""
    requested=(rfq_item.get("part_number") or "").strip().casefold()
    exact=[]; generic=[]
    for listing in listings:
        listed=(listing["part_number"] or "").strip().casefold()
        if requested and listed==requested: exact.append(listing)
        elif not listed or not requested: generic.append(listing)
    chosen=exact or generic
    return {"matched":bool(chosen),"match_type":"part_number" if exact else ("category_listing" if generic else "none"),
            "listing_ids":[int(row["id"]) for row in chosen]}

def supplier_rfq_match_summary(rfq, listings):
    eligible=[]
    for listing in listings:
        listing=dict(listing)
        if listing.get("kind",rfq["kind"])!=rfq["kind"] or listing.get("deal_type",rfq["deal_type"])!=rfq["deal_type"]:
            continue
        if listing.get("category") and listing["category"].strip().casefold()!=rfq["category"].strip().casefold():
            continue
        eligible.append(listing)
    results=[supplier_item_match(item,eligible) for item in rfq_items_for_row(rfq)]
    return {"matched_count":sum(1 for result in results if result["matched"]),
            "total_count":len(results),"items":results}


def save_listing_image(upload):
    if not upload or not upload.filename:
        return None
    try:
        image=Image.open(upload.stream)
        image_format=image.format
        if image_format not in ("JPEG","PNG","WEBP"):
            raise ValueError("Format gambar harus JPG, PNG, atau WEBP.")
        if image.width*image.height > 25000000:
            raise ValueError("Resolusi gambar terlalu besar.")
        image.verify()
        upload.stream.seek(0)
        image=Image.open(upload.stream)
        image.thumbnail((1600,1600))
        if image_format=="JPEG" and image.mode not in ("RGB","L"):
            image=image.convert("RGB")
        extension={"JPEG":".jpg","PNG":".png","WEBP":".webp"}[image_format]
        filename=uuid.uuid4().hex+extension
        os.makedirs(app.config["UPLOAD_FOLDER"],exist_ok=True)
        save_options={"optimize":True} if image_format in ("JPEG","PNG") else {"quality":85,"method":6}
        image.save(os.path.join(app.config["UPLOAD_FOLDER"],filename),format=image_format,**save_options)
        return filename
    except (UnidentifiedImageError,Image.DecompressionBombError,OSError,ValueError):
        raise ValueError("File gambar tidak valid. Gunakan JPG, PNG, atau WEBP.")

def valid_phone(value):
    allowed=set("0123456789+()- ")
    digits="".join(ch for ch in value if ch.isdigit())
    return bool(value) and all(ch in allowed for ch in value) and 8 <= len(digits) <= 15

app = Flask(__name__)

class SafeAccessJsonFormatter(logging.Formatter):
    """Emit only allow-listed request metadata; never log paths, query strings, or form data."""
    def format(self, record):
        payload={
            "timestamp":datetime.now(timezone.utc).isoformat(),
            "level":record.levelname,
            "logger":record.name,
            "event":record.getMessage(),
        }
        for key in ("request_id","method","endpoint","status_code","duration_ms"):
            value=getattr(record,key,None)
            if value is not None:
                payload[key]=value
        return json.dumps(payload,ensure_ascii=False,separators=(",",":"))

access_logger=logging.getLogger("alathub.access")
access_logger.setLevel(logging.INFO)
access_logger.propagate=False
if not access_logger.handlers:
    _access_handler=logging.StreamHandler()
    _access_handler.setFormatter(SafeAccessJsonFormatter())
    access_logger.addHandler(_access_handler)

_secret = os.environ.get("SECRET_KEY")
_is_production = os.environ.get("FLASK_ENV") == "production" or os.environ.get("RENDER") == "true"
if _is_production and (not _secret or len(_secret) < 32):
    raise RuntimeError("SECRET_KEY production wajib diatur dan minimal 32 karakter.")
app.config.update(
    SECRET_KEY=_secret or secrets.token_hex(32),
    DATABASE=os.environ.get("DATABASE_PATH", "instance/alathub.sqlite3"),
    DATABASE_BACKEND=os.environ.get("DATABASE_BACKEND", "sqlite").strip().lower(),
    DATABASE_URL=os.environ.get("DATABASE_URL", "").strip(),
    DATABASE_SCHEMA=os.environ.get("DATABASE_SCHEMA", "public").strip(),
    UPLOAD_FOLDER=os.environ.get("UPLOAD_FOLDER", os.path.join(os.path.dirname(__file__),"instance","uploads")),
    PUBLIC_BASE_URL=os.environ.get("PUBLIC_BASE_URL","").rstrip("/"),
    # Allow multipart framing overhead; each upload route enforces its own 5 MiB file limit.
    MAX_CONTENT_LENGTH=6*1024*1024,
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(os.environ.get("COOKIE_SECURE", "0") == "1" or _is_production),
)
# Render and the intended reverse-proxy deployment use one trusted proxy hop.
app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1,x_host=1)

_initialized_databases = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_migrations (
 version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('buyer','supplier','admin')),
 company TEXT NOT NULL, phone TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS companies (
 id INTEGER PRIMARY KEY,
 legal_name TEXT NOT NULL,
 normalized_name TEXT NOT NULL,
 account_type TEXT NOT NULL CHECK(account_type IN ('buyer','supplier')),
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','suspended')),
 verification_status TEXT NOT NULL DEFAULT 'pending' CHECK(verification_status IN ('pending','under_review','verified','rejected','suspended')),
 created_by INTEGER UNIQUE REFERENCES users(id),
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_companies_status_type ON companies(status,account_type);
CREATE TABLE IF NOT EXISTS company_memberships (
 id INTEGER PRIMARY KEY,
 company_id INTEGER NOT NULL REFERENCES companies(id),
 user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
 role TEXT NOT NULL CHECK(role IN ('owner','company_admin','procurement_manager','procurement_staff','finance','viewer','supplier_manager','supplier_staff')),
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('invited','active','suspended','removed')),
 invited_by INTEGER REFERENCES users(id),
 joined_at TEXT NOT NULL,
 created_at TEXT NOT NULL,
 UNIQUE(company_id,user_id)
);
CREATE INDEX IF NOT EXISTS idx_company_memberships_company ON company_memberships(company_id,status,role);
CREATE TABLE IF NOT EXISTS company_invitations (
 id INTEGER PRIMARY KEY,
 company_id INTEGER NOT NULL REFERENCES companies(id),
 email TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('company_admin','procurement_manager','procurement_staff','finance','viewer','supplier_manager','supplier_staff')),
 token_hash TEXT NOT NULL UNIQUE,
 invited_by INTEGER NOT NULL REFERENCES users(id),
 expires_at TEXT NOT NULL,
 accepted_at TEXT,
 revoked_at TEXT,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_company_invitations_email ON company_invitations(email,expires_at);
CREATE TABLE IF NOT EXISTS company_audit_events (
 id INTEGER PRIMARY KEY,
 company_id INTEGER NOT NULL REFERENCES companies(id),
 actor_user_id INTEGER REFERENCES users(id),
 target_user_id INTEGER REFERENCES users(id),
 event_type TEXT NOT NULL,
 detail TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_company_audit_events_company ON company_audit_events(company_id,created_at);
CREATE TRIGGER IF NOT EXISTS company_audit_events_no_update
 BEFORE UPDATE ON company_audit_events
 BEGIN SELECT RAISE(ABORT, 'company audit events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS company_audit_events_no_delete
 BEFORE DELETE ON company_audit_events
 BEGIN SELECT RAISE(ABORT, 'company audit events are append-only'); END;
CREATE TABLE IF NOT EXISTS site_visits (
 id INTEGER PRIMARY KEY,
 scope_type TEXT NOT NULL CHECK(scope_type IN ('rfq','order')),
 scope_id INTEGER NOT NULL,
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 proposed_by INTEGER NOT NULL REFERENCES users(id),
 location TEXT NOT NULL,
 scheduled_at TEXT NOT NULL,
 purpose TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled','completed','cancelled')),
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_site_visits_thread
 ON site_visits(scope_type,scope_id,buyer_id,supplier_id,scheduled_at);
CREATE TABLE IF NOT EXISTS site_visit_events (
 id INTEGER PRIMARY KEY,
 visit_id INTEGER NOT NULL REFERENCES site_visits(id),
 actor_id INTEGER REFERENCES users(id),
 event_type TEXT NOT NULL,
 note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_site_visit_events_visit ON site_visit_events(visit_id,created_at);
CREATE TRIGGER IF NOT EXISTS site_visit_events_no_update
 BEFORE UPDATE ON site_visit_events
 BEGIN SELECT RAISE(ABORT, 'site visit events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS site_visit_events_no_delete
 BEFORE DELETE ON site_visit_events
 BEGIN SELECT RAISE(ABORT, 'site visit events are append-only'); END;
CREATE TABLE IF NOT EXISTS order_commercial_invoices (
 id INTEGER PRIMARY KEY,
 order_id INTEGER NOT NULL REFERENCES orders(id),
 company_id INTEGER NOT NULL REFERENCES companies(id),
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 issued_by INTEGER NOT NULL REFERENCES users(id),
 invoice_number TEXT NOT NULL,
 currency TEXT NOT NULL DEFAULT 'IDR' CHECK(currency='IDR'),
 subtotal_amount REAL NOT NULL CHECK(subtotal_amount>0),
 tax_amount REAL NOT NULL DEFAULT 0 CHECK(tax_amount>=0),
 total_amount REAL NOT NULL CHECK(total_amount>0),
 due_at TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'issued' CHECK(status IN ('issued','acknowledged','disputed','void')),
 buyer_note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 UNIQUE(company_id,invoice_number)
);
CREATE INDEX IF NOT EXISTS idx_order_commercial_invoices_order ON order_commercial_invoices(order_id,status,created_at);
CREATE TABLE IF NOT EXISTS order_commercial_invoice_events (
 id INTEGER PRIMARY KEY,
 invoice_id INTEGER NOT NULL REFERENCES order_commercial_invoices(id),
 actor_id INTEGER NOT NULL REFERENCES users(id),
 event_type TEXT NOT NULL,
 from_status TEXT,
 to_status TEXT,
 note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_commercial_invoice_events_invoice ON order_commercial_invoice_events(invoice_id,created_at);
CREATE TRIGGER IF NOT EXISTS order_commercial_invoice_events_no_update
 BEFORE UPDATE ON order_commercial_invoice_events
 BEGIN SELECT RAISE(ABORT, 'commercial invoice events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS order_commercial_invoice_events_no_delete
 BEFORE DELETE ON order_commercial_invoice_events
 BEGIN SELECT RAISE(ABORT, 'commercial invoice events are append-only'); END;
CREATE TABLE IF NOT EXISTS warranty_claims (
 id INTEGER PRIMARY KEY,
 order_id INTEGER NOT NULL REFERENCES orders(id),
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 opened_by INTEGER NOT NULL REFERENCES users(id),
 category TEXT NOT NULL CHECK(category IN ('defect','performance','missing_parts','other')),
 description TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','under_review','approved','rejected','resolved')),
 resolution TEXT NOT NULL DEFAULT '',
 resolved_by INTEGER REFERENCES users(id),
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warranty_claims_order ON warranty_claims(order_id,status,created_at);
CREATE TABLE IF NOT EXISTS warranty_claim_events (
 id INTEGER PRIMARY KEY,
 claim_id INTEGER NOT NULL REFERENCES warranty_claims(id),
 actor_id INTEGER NOT NULL REFERENCES users(id),
 event_type TEXT NOT NULL,
 from_status TEXT,
 to_status TEXT,
 note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warranty_claim_events_claim ON warranty_claim_events(claim_id,created_at);
CREATE TRIGGER IF NOT EXISTS warranty_claim_events_no_update
 BEFORE UPDATE ON warranty_claim_events
 BEGIN SELECT RAISE(ABORT, 'warranty claim events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS warranty_claim_events_no_delete
 BEFORE DELETE ON warranty_claim_events
 BEGIN SELECT RAISE(ABORT, 'warranty claim events are append-only'); END;
CREATE TABLE IF NOT EXISTS order_deliveries (
 id INTEGER PRIMARY KEY,
 order_id INTEGER NOT NULL REFERENCES orders(id),
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 created_by INTEGER NOT NULL REFERENCES users(id),
 carrier TEXT NOT NULL,
 tracking_reference TEXT DEFAULT '',
 estimated_arrival TEXT,
 status TEXT NOT NULL DEFAULT 'prepared' CHECK(status IN ('prepared','in_transit','delivered','received','cancelled')),
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_deliveries_order ON order_deliveries(order_id,status,created_at);
CREATE TABLE IF NOT EXISTS order_delivery_events (
 id INTEGER PRIMARY KEY,
 delivery_id INTEGER NOT NULL REFERENCES order_deliveries(id),
 actor_id INTEGER NOT NULL REFERENCES users(id),
 event_type TEXT NOT NULL,
 from_status TEXT,
 to_status TEXT,
 note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_delivery_events_delivery ON order_delivery_events(delivery_id,created_at);
CREATE TRIGGER IF NOT EXISTS order_delivery_events_no_update
 BEFORE UPDATE ON order_delivery_events
 BEGIN SELECT RAISE(ABORT, 'delivery events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS order_delivery_events_no_delete
 BEFORE DELETE ON order_delivery_events
 BEGIN SELECT RAISE(ABORT, 'delivery events are append-only'); END;
CREATE TABLE IF NOT EXISTS goods_receipts (
 id INTEGER PRIMARY KEY,
 delivery_id INTEGER NOT NULL UNIQUE REFERENCES order_deliveries(id),
 order_id INTEGER NOT NULL REFERENCES orders(id),
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 received_by INTEGER NOT NULL REFERENCES users(id),
 receipt_status TEXT NOT NULL CHECK(receipt_status IN ('accepted','partial','rejected')),
 received_at TEXT NOT NULL,
 notes TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_goods_receipts_order ON goods_receipts(order_id,receipt_status,received_at);
CREATE TABLE IF NOT EXISTS conversation_messages (
 id INTEGER PRIMARY KEY,
 scope_type TEXT NOT NULL CHECK(scope_type IN ('rfq','order')),
 scope_id INTEGER NOT NULL,
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 sender_id INTEGER NOT NULL REFERENCES users(id),
 body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 4000),
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conversation_thread
 ON conversation_messages(scope_type,scope_id,buyer_id,supplier_id,id);
CREATE TABLE IF NOT EXISTS contact_moderation_events (
 id INTEGER PRIMARY KEY,
 context_type TEXT NOT NULL,
 context_id INTEGER,
 actor_id INTEGER NOT NULL REFERENCES users(id),
 reason_code TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contact_moderation_context
 ON contact_moderation_events(context_type,context_id,created_at);
CREATE TABLE IF NOT EXISTS conversation_moderation_events (
 id INTEGER PRIMARY KEY,
 scope_type TEXT NOT NULL,
 scope_id INTEGER NOT NULL,
 actor_id INTEGER NOT NULL REFERENCES users(id),
 reason_code TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conversation_moderation_scope
 ON conversation_moderation_events(scope_type,scope_id,created_at);
CREATE TABLE IF NOT EXISTS listings (
 id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES users(id),
 kind TEXT NOT NULL CHECK(kind IN ('equipment','parts')), deal_type TEXT NOT NULL DEFAULT 'sale' CHECK(deal_type IN ('sale','rent')), title TEXT NOT NULL,
 description TEXT NOT NULL, category TEXT NOT NULL, brand TEXT DEFAULT '',
 model TEXT DEFAULT '', location TEXT NOT NULL, price REAL, price_unit TEXT NOT NULL,
 condition TEXT DEFAULT '', part_number TEXT DEFAULT '', stock REAL,
 capacity TEXT DEFAULT '', manufacture_year INTEGER, warranty TEXT DEFAULT '',
 availability TEXT NOT NULL DEFAULT 'available', image_filename TEXT DEFAULT '', moderation_note TEXT DEFAULT '',
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','inactive')),
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rfqs (
 id INTEGER PRIMARY KEY, buyer_id INTEGER NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('equipment','parts')),
 deal_type TEXT NOT NULL DEFAULT 'sale' CHECK(deal_type IN ('sale','rent')),
 category TEXT NOT NULL, specification TEXT NOT NULL, quantity REAL NOT NULL,
 unit TEXT NOT NULL, location TEXT NOT NULL, needed_by TEXT,
 status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quotes (
 id INTEGER PRIMARY KEY, rfq_id INTEGER NOT NULL REFERENCES rfqs(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id), price REAL NOT NULL,
 currency TEXT NOT NULL DEFAULT 'IDR', price_unit TEXT NOT NULL,
 lead_time TEXT NOT NULL, valid_until TEXT NOT NULL, notes TEXT DEFAULT '',
 status TEXT NOT NULL DEFAULT 'submitted',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(rfq_id, supplier_id)
);
CREATE TABLE IF NOT EXISTS company_rfq_quote_claims (
 id INTEGER PRIMARY KEY,
 company_id INTEGER NOT NULL REFERENCES companies(id),
 rfq_id INTEGER NOT NULL REFERENCES rfqs(id),
 quote_id INTEGER NOT NULL UNIQUE REFERENCES quotes(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL,
 UNIQUE(company_id,rfq_id)
);
CREATE INDEX IF NOT EXISTS idx_company_rfq_quote_claims_company
 ON company_rfq_quote_claims(company_id,rfq_id);
CREATE TABLE IF NOT EXISTS quote_revision_history (
 id INTEGER PRIMARY KEY,
 quote_id INTEGER NOT NULL REFERENCES quotes(id),
 revision_number INTEGER NOT NULL CHECK(revision_number>=1),
 price REAL NOT NULL,
 currency TEXT NOT NULL DEFAULT 'IDR' CHECK(currency='IDR'),
 price_unit TEXT NOT NULL,
 lead_time TEXT NOT NULL,
 valid_until TEXT NOT NULL,
 notes TEXT DEFAULT '',
 commercial_terms TEXT NOT NULL DEFAULT '{}',
 actor_id INTEGER REFERENCES users(id),
 created_at TEXT NOT NULL,
 UNIQUE(quote_id,revision_number)
);
CREATE INDEX IF NOT EXISTS idx_quote_revision_history_quote
 ON quote_revision_history(quote_id,revision_number);
CREATE TRIGGER IF NOT EXISTS quote_revision_history_no_update
 BEFORE UPDATE ON quote_revision_history
 BEGIN SELECT RAISE(ABORT, 'quote revision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS quote_revision_history_no_delete
 BEFORE DELETE ON quote_revision_history
 BEGIN SELECT RAISE(ABORT, 'quote revision history is append-only'); END;
CREATE TABLE IF NOT EXISTS supplier_plan_assignments (
 supplier_id INTEGER PRIMARY KEY REFERENCES users(id),
 plan_code TEXT NOT NULL DEFAULT 'starter' CHECK(plan_code IN ('starter','growth','enterprise')),
 changed_by INTEGER REFERENCES users(id),
 changed_at TEXT NOT NULL,
 note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS company_verification_documents (
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id),
 document_type TEXT NOT NULL CHECK(document_type IN ('nib','npwp','deed','other')),
 stored_filename TEXT NOT NULL UNIQUE,
 original_filename TEXT NOT NULL,
 mime_type TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
 review_note TEXT DEFAULT '',
 uploaded_at TEXT NOT NULL,
 reviewed_at TEXT,
 reviewer_id INTEGER REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_company_docs_user ON company_verification_documents(user_id,status);
CREATE INDEX IF NOT EXISTS idx_company_docs_review ON company_verification_documents(status,uploaded_at);
CREATE TABLE IF NOT EXISTS notifications (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, message TEXT NOT NULL, link TEXT DEFAULT '/dashboard',
 read_at TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id,read_at,created_at);
CREATE TABLE IF NOT EXISTS login_attempts (
 ip TEXT PRIMARY KEY, attempts INTEGER NOT NULL DEFAULT 0,
 window_started TEXT NOT NULL, locked_until TEXT
);
CREATE TABLE IF NOT EXISTS orders (
 id INTEGER PRIMARY KEY, rfq_id INTEGER NOT NULL REFERENCES rfqs(id),
 quote_id INTEGER NOT NULL UNIQUE REFERENCES quotes(id),
 buyer_id INTEGER NOT NULL REFERENCES users(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 status TEXT NOT NULL CHECK(status IN ('awaiting_supplier_confirmation','confirmed','in_progress','completed','cancelled','declined')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_disputes (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), opened_by INTEGER NOT NULL REFERENCES users(id),
 category TEXT NOT NULL CHECK(category IN ('delivery','quality','payment_terms','cancellation','other')),
 description TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','investigating','resolved','rejected')),
 resolution TEXT DEFAULT '', resolved_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_disputes_status ON order_disputes(status,created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_order_disputes_one_active_per_order ON order_disputes(order_id) WHERE status IN ('open','investigating');
CREATE TABLE IF NOT EXISTS order_events (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
 actor_id INTEGER REFERENCES users(id), from_status TEXT, to_status TEXT NOT NULL,
 note TEXT DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS billing_invoices (
 id INTEGER PRIMARY KEY,
 invoice_number TEXT NOT NULL UNIQUE,
 order_id INTEGER REFERENCES orders(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 buyer_id INTEGER REFERENCES users(id),
 invoice_type TEXT NOT NULL CHECK(invoice_type IN ('supplier_plan','verification_service','commission','order_reference')),
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','issued','partially_paid','paid','void','overdue')),
 currency TEXT NOT NULL DEFAULT 'IDR' CHECK(currency='IDR'),
 subtotal_amount INTEGER NOT NULL DEFAULT 0 CHECK(subtotal_amount>=0),
 tax_amount INTEGER NOT NULL DEFAULT 0 CHECK(tax_amount>=0),
 total_amount INTEGER NOT NULL DEFAULT 0 CHECK(total_amount>=0),
 snapshot_json TEXT NOT NULL DEFAULT '{}',
 external_payment_reference TEXT DEFAULT '',
 issued_at TEXT,
 due_at TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_billing_invoices_supplier ON billing_invoices(supplier_id,status,created_at);
CREATE INDEX IF NOT EXISTS idx_billing_invoices_order ON billing_invoices(order_id);
CREATE TABLE IF NOT EXISTS billing_invoice_events (
 id INTEGER PRIMARY KEY,
 invoice_id INTEGER NOT NULL REFERENCES billing_invoices(id),
 actor_id INTEGER REFERENCES users(id),
 from_status TEXT,
 to_status TEXT NOT NULL,
 source TEXT NOT NULL DEFAULT 'manual',
 external_reference TEXT DEFAULT '',
 note TEXT DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoice_events_invoice ON billing_invoice_events(invoice_id,created_at);
CREATE TABLE IF NOT EXISTS billing_payments (
 id INTEGER PRIMARY KEY,
 invoice_id INTEGER NOT NULL REFERENCES billing_invoices(id),
 amount INTEGER NOT NULL CHECK(amount>0),
 payment_method TEXT NOT NULL CHECK(payment_method IN ('bank_transfer','cash','other')),
 external_reference TEXT NOT NULL,
 received_at TEXT NOT NULL,
 recorded_by INTEGER NOT NULL REFERENCES users(id),
 note TEXT DEFAULT '',
 created_at TEXT NOT NULL,
 UNIQUE(invoice_id,external_reference)
);
CREATE INDEX IF NOT EXISTS idx_billing_payments_invoice ON billing_payments(invoice_id,received_at);
CREATE TABLE IF NOT EXISTS billing_payment_reversals (
 id INTEGER PRIMARY KEY,
 payment_id INTEGER NOT NULL UNIQUE REFERENCES billing_payments(id),
 invoice_id INTEGER NOT NULL REFERENCES billing_invoices(id),
 amount INTEGER NOT NULL CHECK(amount>0),
 reason TEXT NOT NULL,
 reversed_by INTEGER NOT NULL REFERENCES users(id),
 reversed_at TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payment_reversals_invoice ON billing_payment_reversals(invoice_id,reversed_at);
CREATE TRIGGER IF NOT EXISTS billing_payment_reversals_no_update BEFORE UPDATE ON billing_payment_reversals BEGIN SELECT RAISE(ABORT, 'payment reversals are append-only'); END;
CREATE TRIGGER IF NOT EXISTS billing_payment_reversals_no_delete BEFORE DELETE ON billing_payment_reversals BEGIN SELECT RAISE(ABORT, 'payment reversals are append-only'); END;
CREATE TRIGGER IF NOT EXISTS billing_invoice_events_no_update
BEFORE UPDATE ON billing_invoice_events
BEGIN
 SELECT RAISE(ABORT, 'billing invoice events are append-only');
END;
CREATE TRIGGER IF NOT EXISTS billing_invoice_events_no_delete
BEFORE DELETE ON billing_invoice_events
BEGIN
 SELECT RAISE(ABORT, 'billing invoice events are append-only');
END;
CREATE INDEX IF NOT EXISTS idx_orders_buyer ON orders(buyer_id,status);
CREATE INDEX IF NOT EXISTS idx_orders_supplier ON orders(supplier_id,status);
CREATE TABLE IF NOT EXISTS platform_commission_policies (
 id INTEGER PRIMARY KEY,
 rate_bps INTEGER NOT NULL CHECK(rate_bps BETWEEN 0 AND 1000),
 effective_at TEXT NOT NULL,
 changed_by INTEGER NOT NULL REFERENCES users(id),
 reason TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_commission_policy_effective ON platform_commission_policies(effective_at DESC,id DESC);
CREATE TABLE IF NOT EXISTS commission_accruals (
 id INTEGER PRIMARY KEY,
 order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
 supplier_id INTEGER NOT NULL REFERENCES users(id),
 currency TEXT NOT NULL DEFAULT 'IDR' CHECK(currency='IDR'),
 basis_amount INTEGER NOT NULL CHECK(basis_amount>=0),
 rate_bps INTEGER NOT NULL CHECK(rate_bps BETWEEN 0 AND 1000),
 commission_amount INTEGER NOT NULL CHECK(commission_amount>=0),
 status TEXT NOT NULL DEFAULT 'pending_review' CHECK(status IN ('pending_review','approved','void')),
 reviewed_by INTEGER REFERENCES users(id),
 reviewed_at TEXT,
 review_note TEXT DEFAULT '',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_commission_accruals_status ON commission_accruals(status,created_at);
CREATE TRIGGER IF NOT EXISTS commission_accruals_no_delete BEFORE DELETE ON commission_accruals BEGIN SELECT RAISE(ABORT, 'commission accruals cannot be deleted'); END;
CREATE TABLE IF NOT EXISTS commission_accrual_invoices (
 accrual_id INTEGER PRIMARY KEY REFERENCES commission_accruals(id),
 invoice_id INTEGER NOT NULL UNIQUE REFERENCES billing_invoices(id),
 created_by INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS commission_accrual_invoices_no_update BEFORE UPDATE ON commission_accrual_invoices BEGIN SELECT RAISE(ABORT, 'commission invoice links are immutable'); END;
CREATE TRIGGER IF NOT EXISTS commission_accrual_invoices_no_delete BEFORE DELETE ON commission_accrual_invoices BEGIN SELECT RAISE(ABORT, 'commission invoice links are immutable'); END;
CREATE TABLE IF NOT EXISTS order_commission_snapshots (
 order_id INTEGER PRIMARY KEY REFERENCES orders(id),
 policy_id INTEGER REFERENCES platform_commission_policies(id),
 rate_bps INTEGER NOT NULL CHECK(rate_bps BETWEEN 0 AND 1000),
 currency TEXT NOT NULL DEFAULT 'IDR' CHECK(currency='IDR'),
 quoted_price REAL NOT NULL,
 price_unit TEXT NOT NULL,
 captured_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_logs (
 id INTEGER PRIMARY KEY, actor_id INTEGER, action TEXT NOT NULL,
 entity TEXT NOT NULL, entity_id INTEGER, detail TEXT DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_listings_public ON listings(status,kind);
CREATE INDEX IF NOT EXISTS idx_rfqs_kind_status ON rfqs(kind,status);
CREATE INDEX IF NOT EXISTS idx_quotes_rfq ON quotes(rfq_id,status);
CREATE TABLE IF NOT EXISTS listing_reports (
 id INTEGER PRIMARY KEY,
 listing_id INTEGER NOT NULL REFERENCES listings(id),
 reporter_id INTEGER NOT NULL REFERENCES users(id),
 category TEXT NOT NULL CHECK(category IN ('misleading','fraud_suspected','incorrect_info','prohibited','other')),
 description TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','reviewed','actioned','dismissed')),
 admin_note TEXT DEFAULT '',
 reviewed_by INTEGER REFERENCES users(id),
 created_at TEXT NOT NULL,
 reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_listing_reports_status ON listing_reports(status,created_at);
"""

def validate_database_path(path):
    # This helper validates SQLite paths only. Never let a PostgreSQL URL become
    # a local SQLite filename and silently create a misleading database file.
    if isinstance(path, str) and (path.startswith("postgres://") or path.startswith("postgresql://")):
        raise RuntimeError(
            "PostgreSQL URL tidak boleh dipasang pada DATABASE_PATH; "
            "gunakan DATABASE_BACKEND=postgresql dan DATABASE_URL."
        )
    if not isinstance(path, str) or not path.strip() or "://" in path:
        raise RuntimeError("DATABASE_PATH harus berupa path file SQLite lokal yang valid.")
    return path


def db():
    if "db" not in g:
        backend = app.config.get("DATABASE_BACKEND", "sqlite")
        if backend == "sqlite":
            path = validate_database_path(app.config["DATABASE"])
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            g.db = sqlite3.connect(path, timeout=5)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys=ON")
            g.db.execute("PRAGMA busy_timeout=5000")
        elif backend == "postgresql":
            database_url = app.config.get("DATABASE_URL", "")
            if not database_url.startswith(("postgres://", "postgresql://")):
                raise RuntimeError("DATABASE_URL PostgreSQL wajib diisi saat DATABASE_BACKEND=postgresql.")
            schema = app.config.get("DATABASE_SCHEMA", "public")
            raw = connect_database("postgresql", database_url, postgres_schema=schema)
            g.db = PostgresConnectionFacade(raw)
        else:
            raise RuntimeError("DATABASE_BACKEND hanya mendukung sqlite atau postgresql.")
    return g.db

@app.teardown_appcontext
def close_db(_=None):
    conn = g.pop("db", None)
    if conn: conn.close()

def audit(action, entity, entity_id=None, detail=""):
    db().execute("INSERT INTO audit_logs(actor_id,action,entity,entity_id,detail,created_at) VALUES(?,?,?,?,?,?)",
                 (session.get("uid"), action, entity, entity_id, detail[:500], datetime.now(timezone.utc).isoformat()))

def notify_user(user_id,title,message,link="/dashboard"):
    db().execute("INSERT INTO notifications(user_id,title,message,link,created_at) VALUES(?,?,?,?,?)",
                 (user_id,title,message,link,datetime.now(timezone.utc).isoformat()))


def migrate_legacy_company_accounts(conn):
    """Give each legacy buyer/supplier account its own organization boundary.

    Company names are not proof of common ownership. Never merge accounts merely
    because their free-text company names match; that could expose commercial data.
    """
    rows=conn.execute(
        """SELECT u.id,u.role,u.company,u.created_at FROM users u
           WHERE u.role IN ('buyer','supplier')
             AND NOT EXISTS (SELECT 1 FROM company_memberships m WHERE m.user_id=u.id)
           ORDER BY u.id"""
    ).fetchall()
    for user in rows:
        legal_name=(user["company"] or "").strip()
        if not legal_name:
            continue
        normalized=" ".join(legal_name.casefold().split())
        now=datetime.now(timezone.utc).isoformat()
        conn.execute(
            """INSERT INTO companies
               (legal_name,normalized_name,account_type,status,verification_status,created_by,created_at,updated_at)
               VALUES(?,?,?,'active','pending',?,?,?)""",
            (legal_name,normalized,user["role"],user["id"],user["created_at"] or now,now)
        )
        company=conn.execute("SELECT id FROM companies WHERE created_by=?",(user["id"],)).fetchone()
        if not company:
            raise RuntimeError("Gagal membuat company record untuk akun lama.")
        conn.execute(
            """INSERT INTO company_memberships
               (company_id,user_id,role,status,joined_at,created_at)
               VALUES(?,?,'owner','active',?,?)""",
            (company["id"],user["id"],user["created_at"] or now,now)
        )


def init_db():
    backend=app.config.get("DATABASE_BACKEND", "sqlite")
    if backend=="postgresql":
        database_url=app.config.get("DATABASE_URL", "")
        schema=app.config.get("DATABASE_SCHEMA", "public")
        cache_key=f"postgresql:{database_url}:{schema}"
        if cache_key in _initialized_databases:
            return
        conn=db()
        initialize_postgres_database(conn.raw_connection)
        conn.commit()
        _initialized_databases.add(cache_key)
        return
    if backend!="sqlite":
        raise RuntimeError("DATABASE_BACKEND hanya mendukung sqlite atau postgresql.")
    path=app.config["DATABASE"]
    if path in _initialized_databases:
        return
    conn=db()
    conn.executescript(SCHEMA)
    initialize_transaction_attachment_schema(conn)
    initialize_contact_appeals_schema(conn)
    migrate_legacy_company_accounts(conn)
    # One commercial quotation per buyer/supplier organization, including legacy quotations.
    conn.execute("""INSERT OR IGNORE INTO company_rfq_quote_claims
        (company_id,rfq_id,quote_id,supplier_id,created_at)
        SELECT m.company_id,q.rfq_id,q.id,q.supplier_id,q.created_at
        FROM quotes q JOIN company_memberships m ON m.user_id=q.supplier_id
        WHERE m.status='active'""")
    # Idempotent additive migrations for databases created by earlier AlatHub iterations.
    user_columns={row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "phone" not in user_columns:
        conn.execute("ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''")
    order_columns={row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()}
    if "accepted_snapshot" not in order_columns:
        conn.execute("ALTER TABLE orders ADD COLUMN accepted_snapshot TEXT NOT NULL DEFAULT '{}'")
    quote_columns={row["name"] for row in conn.execute("PRAGMA table_info(quotes)").fetchall()}
    if "commercial_terms" not in quote_columns:
        conn.execute("ALTER TABLE quotes ADD COLUMN commercial_terms TEXT NOT NULL DEFAULT '{}'")
    rfq_columns={row["name"] for row in conn.execute("PRAGMA table_info(rfqs)").fetchall()}
    if "deal_type" not in rfq_columns:
        conn.execute("ALTER TABLE rfqs ADD COLUMN deal_type TEXT NOT NULL DEFAULT 'sale'")
    existing={row["name"] for row in conn.execute("PRAGMA table_info(listings)").fetchall()}
    additions={
        "deal_type":"TEXT NOT NULL DEFAULT 'sale'",
        "condition":"TEXT DEFAULT ''",
        "part_number":"TEXT DEFAULT ''",
        "stock":"REAL",
        "capacity":"TEXT DEFAULT ''",
        "manufacture_year":"INTEGER",
        "warranty":"TEXT DEFAULT ''",
        "availability":"TEXT NOT NULL DEFAULT 'available'",
        "image_filename":"TEXT DEFAULT ''",
        "moderation_note":"TEXT DEFAULT ''",
    }
    for name, definition in additions.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE listings ADD COLUMN {name} {definition}")
    conn.commit()
    migrate_order_attempts(conn)
    conn.commit()
    # Record the migration state after all compatibility upgrades have succeeded.
    # Legacy databases are baselined only after their columns and order constraints
    # have been upgraded by the idempotent migration routines above.
    migration_rows=[
        (1,"initial marketplace schema"),
        (2,"listing and RFQ additive fields"),
        (3,"multiple order attempts per RFQ"),
        (4,"private supplier company verification documents"),
        (5,"manual supplier plan assignment and listing entitlements"),
        (6,"listing reports and admin moderation"),
        (7,"structured commercial terms for quotations"),
        (8,"accepted order commercial snapshot and disputes"),
        (9,"invoice records and append-only billing status events"),
        (10,"manual invoice payment ledger and reconciliation records"),
        (11,"append-only full payment reversals"),
        (12,"platform commission policy and accepted-order snapshots"),
        (13,"commission accrual review ledger"),
        (14,"commission accrual invoice issuance links"),
        (15,"append-only quotation revision history"),
        (16,"company accounts, memberships, invitations and audit foundation"),
        (17,"RFQ- and order-scoped buyer-supplier conversations and contact moderation"),
        (18,"transaction-scoped site visit scheduling and append-only visit events"),
        (19,"one quotation claim per supplier organization per RFQ"),
        (20,"order delivery tracking, append-only events and goods receipts"),
        (21,"warranty claims and append-only claim event history"),
        (22,"supplier commercial invoices and buyer acknowledgement events"),
        (23,"cross-workflow contact moderation metadata audit"),
        (24,"private immutable transaction evidence attachments"),
        (25,"contact moderation appeals and append-only review decisions"),
    ]
    for version,name in migration_rows:
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
            (version,name,datetime.now(timezone.utc).isoformat())
        )
    conn.commit()
    _initialized_databases.add(path)

@app.cli.command("db-status")
def db_status():
    """Show backend, migration history, and database integrity/constraint status."""
    init_db()
    conn=db()
    versions=conn.execute("SELECT version,name,applied_at FROM schema_migrations ORDER BY version").fetchall()
    if app.config.get("DATABASE_BACKEND", "sqlite")=="postgresql":
        unvalidated=conn.execute(
            "SELECT count(*) FROM pg_constraint WHERE connamespace=current_schema()::regnamespace AND NOT convalidated"
        ).fetchone()[0]
        click.echo("Engine: PostgreSQL")
        click.echo("Schema: "+str(app.config.get("DATABASE_SCHEMA", "public")))
        click.echo("Connection: OK")
        click.echo("Unvalidated constraints: "+str(unvalidated))
        click.echo("Applied schema migrations:")
        for row in versions:
            click.echo(f"- {row['version']:04d} {row['name']} ({row['applied_at']})")
        if unvalidated:
            raise click.ClickException("PostgreSQL contains unvalidated constraints.")
        return
    integrity=conn.execute("PRAGMA integrity_check").fetchone()[0]
    foreign_key_violations=conn.execute("PRAGMA foreign_key_check").fetchall()
    click.echo("Engine: SQLite")
    click.echo("Database: "+str(app.config["DATABASE"]))
    click.echo("Integrity: "+integrity)
    click.echo("Foreign key violations: "+str(len(foreign_key_violations)))
    for violation in foreign_key_violations[:20]:
        click.echo(f"- table={violation['table']} rowid={violation['rowid']} parent={violation['parent']} fk={violation['fkid']}")
    click.echo("Applied schema migrations:")
    for row in versions:
        click.echo(f"- {row['version']:04d} {row['name']} ({row['applied_at']})")
    if integrity!="ok" or foreign_key_violations:
        raise click.ClickException("Database integrity or foreign-key check failed.")

def migrate_order_attempts(conn):
    # Earlier MVP versions allowed only one order per RFQ. Rebuild the two
    # related tables so a declined supplier can be replaced by another supplier.
    unique_rfq=False
    for idx in conn.execute("PRAGMA index_list(orders)").fetchall():
        if idx["unique"]:
            cols=[row["name"] for row in conn.execute(f'PRAGMA index_info("{idx["name"]}")').fetchall()]
            if cols==["rfq_id"]:
                unique_rfq=True
                break
    if not unique_rfq:
        return
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN")
    conn.execute("ALTER TABLE order_events RENAME TO order_events_legacy")
    conn.execute("ALTER TABLE orders RENAME TO orders_legacy")
    conn.execute("""CREATE TABLE orders (
        id INTEGER PRIMARY KEY, rfq_id INTEGER NOT NULL REFERENCES rfqs(id),
        quote_id INTEGER NOT NULL UNIQUE REFERENCES quotes(id),
        buyer_id INTEGER NOT NULL REFERENCES users(id),
        supplier_id INTEGER NOT NULL REFERENCES users(id),
        status TEXT NOT NULL CHECK(status IN ('awaiting_supplier_confirmation','confirmed','in_progress','completed','cancelled','declined')),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE order_events (
        id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
        actor_id INTEGER REFERENCES users(id), from_status TEXT, to_status TEXT NOT NULL,
        note TEXT DEFAULT '', created_at TEXT NOT NULL
    )""")
    conn.execute("INSERT INTO orders SELECT id,rfq_id,quote_id,buyer_id,supplier_id,status,created_at,updated_at FROM orders_legacy")
    conn.execute("INSERT INTO order_events SELECT id,order_id,actor_id,from_status,to_status,note,created_at FROM order_events_legacy")
    conn.execute("DROP TABLE order_events_legacy")
    conn.execute("DROP TABLE orders_legacy")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_buyer ON orders(buyer_id,status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_supplier ON orders(supplier_id,status)")
    conn.commit()
    conn.execute("PRAGMA foreign_keys=ON")

@app.before_request
def prepare():
    # Generate an internal correlation ID; never trust a caller-supplied ID.
    g.request_id=uuid.uuid4().hex
    g.request_started=time.perf_counter()
    init_db()
    if request.method == "POST":
        token = session.get("_csrf")
        supplied = request.form.get("_csrf", "")
        if not token or not secrets.compare_digest(token, supplied):
            abort(400, "Invalid CSRF token")

@app.errorhandler(413)
def upload_too_large(_error):
    # Flask rejects oversized multipart requests before route-level validation.
    # Return a clear, non-sensitive response instead of the default HTML traceback page.
    return ("Permintaan terlalu besar. Ukuran unggahan maksimal 5 MB.", 413,
            {"Content-Type": "text/plain; charset=utf-8"})

@app.after_request
def security_headers(response):
    request_id=getattr(g,"request_id",None)
    if request_id:
        response.headers["X-Request-ID"]=request_id
        access_logger.info(
            "http_request",
            extra={
                "request_id":request_id,
                "method":request.method,
                "endpoint":request.endpoint or "unmatched",
                "status_code":response.status_code,
                "duration_ms":round((time.perf_counter()-getattr(g,"request_started",time.perf_counter()))*1000,2),
            },
        )
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' https: data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    if app.config["SESSION_COOKIE_SECURE"]:
        response.headers["Strict-Transport-Security"]="max-age=31536000; includeSubDomains"
    return response

@app.context_processor
def common():
    if "_csrf" not in session: session["_csrf"] = secrets.token_urlsafe(32)
    me=current_user()
    unread_count=db().execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read_at IS NULL",(me["id"],)).fetchone()[0] if me else 0
    return {"me": me, "csrf": session["_csrf"], "unread_count": unread_count}

def current_user():
    uid = session.get("uid")
    return db().execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone() if uid else None


def company_membership_for_user(user_id=None):
    uid=user_id or (current_user()["id"] if current_user() else None)
    if not uid:
        return None
    return db().execute(
        """SELECT m.*,c.legal_name,c.account_type,c.status AS company_status,
                  c.verification_status,c.id AS organization_id
           FROM company_memberships m JOIN companies c ON c.id=m.company_id
           WHERE m.user_id=? AND m.status='active' AND c.status='active'""",
        (uid,)
    ).fetchone()


def company_member_ids(account_type=None, user_id=None):
    """Active user IDs in the current user's active organization and account type."""
    membership=company_membership_for_user(user_id)
    if not membership:
        return []
    if account_type and membership["account_type"]!=account_type:
        return []
    rows=db().execute(
        """SELECT m.user_id FROM company_memberships m
           JOIN users u ON u.id=m.user_id
           WHERE m.company_id=? AND m.status='active' AND u.active=1
             AND u.role=? ORDER BY m.user_id""",
        (membership["company_id"],membership["account_type"])
    ).fetchall()
    ids=[int(row["user_id"]) for row in rows]
    return ids


def notify_company_members(owner_user_id,title,message,link="/dashboard",exclude_user_id=None):
    """Notify every active member of the organization that owns a legacy record."""
    rows=db().execute(
        """SELECT m.user_id FROM company_memberships m
           JOIN company_memberships owner_m ON owner_m.company_id=m.company_id
           JOIN companies c ON c.id=m.company_id
           JOIN users u ON u.id=m.user_id AND u.active=1
           WHERE owner_m.user_id=? AND owner_m.status='active'
             AND m.status='active' AND c.status='active'
           ORDER BY m.user_id""",
        (owner_user_id,)
    ).fetchall()
    for row in rows:
        if exclude_user_id is None or int(row["user_id"])!=int(exclude_user_id):
            notify_user(row["user_id"],title,message,link)


def same_company_member(owner_user_id, actor_user_id=None):
    """Check that actor and legacy record owner share one active organization."""
    actor_id=int(actor_user_id or current_user()["id"])
    row=db().execute(
        """SELECT 1 FROM company_memberships owner_m
           JOIN company_memberships actor_m ON actor_m.company_id=owner_m.company_id
           JOIN companies c ON c.id=owner_m.company_id
           JOIN users owner_u ON owner_u.id=owner_m.user_id AND owner_u.active=1
           JOIN users actor_u ON actor_u.id=actor_m.user_id AND actor_u.active=1
           WHERE owner_m.user_id=? AND actor_m.user_id=?
             AND owner_m.status='active' AND actor_m.status='active'
             AND c.status='active' LIMIT 1""",
        (owner_user_id,actor_id)
    ).fetchone()
    return bool(row)


def company_permission(action, account_type=None):
    """Explicit role permission check; fail closed for unknown roles/actions."""
    membership=company_membership_for_user()
    actor=current_user()
    if not membership or not actor:
        return False
    if account_type and membership["account_type"]!=account_type:
        return False
    role=membership["role"]
    permissions={
        "owner":{"read","send_message","propose_site_visit","manage_delivery","receive_goods","open_warranty","manage_warranty","issue_invoice","acknowledge_invoice","create_rfq","manage_rfq","accept_quote","manage_listing","submit_quote","manage_order","manage_finance","manage_dispute","invite_members"},
        "company_admin":{"read","send_message","propose_site_visit","manage_delivery","receive_goods","open_warranty","manage_warranty","issue_invoice","acknowledge_invoice","create_rfq","manage_rfq","accept_quote","manage_listing","submit_quote","manage_order","manage_finance","manage_dispute","invite_members"},
        "procurement_manager":{"read","send_message","propose_site_visit","receive_goods","open_warranty","acknowledge_invoice","create_rfq","manage_rfq","accept_quote","manage_order","manage_dispute"},
        "procurement_staff":{"read","send_message","propose_site_visit","receive_goods","open_warranty","create_rfq","submit_quote"},
        "supplier_manager":{"read","send_message","propose_site_visit","manage_delivery","manage_warranty","issue_invoice","manage_listing","submit_quote","manage_order","manage_dispute"},
        "supplier_staff":{"read","send_message","propose_site_visit","submit_quote"},
        "finance":{"read","send_message","manage_finance","acknowledge_invoice"},
        "viewer":{"read"},
    }
    return action in permissions.get(role,set())


def create_company_for_user(user_id,email,account_type,legal_name):
    legal_name=(legal_name or "").strip()
    normalized=" ".join(legal_name.casefold().split())
    if not normalized:
        raise ValueError("Nama perusahaan wajib diisi.")
    now=datetime.now(timezone.utc).isoformat()
    conn=db()
    # Never auto-merge organizations by a user-entered company name.
    # An organization is created by an authenticated account owner; invitations
    # are the only supported path for adding another member.
    cur=conn.execute(
        """INSERT INTO companies
           (legal_name,normalized_name,account_type,status,verification_status,created_by,created_at,updated_at)
           VALUES(?,?,?,'active','pending',?,?,?)""",
        (legal_name,normalized,account_type,user_id,now,now)
    )
    company_id=cur.lastrowid
    conn.execute(
        """INSERT INTO company_memberships
           (company_id,user_id,role,status,joined_at,created_at)
           VALUES(?,?,'owner','active',?,?)""",
        (company_id,user_id,now,now)
    )
    conn.execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,target_user_id,event_type,detail,created_at)
           VALUES(?,?,?,'member_owner_created','Initial company owner',?)""",
        (company_id,user_id,user_id,now)
    )
    return company_id



def login_required(fn):
    @wraps(fn)
    def wrapped(*a, **kw):
        if not current_user(): return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapped

def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        @login_required
        def wrapped(*a, **kw):
            if current_user()["role"] not in roles: abort(403)
            return fn(*a, **kw)
        return wrapped
    return deco

BASE = """
<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · AlatHub</title><meta name="description" content="AlatHub adalah marketplace B2B Indonesia untuk jual, sewa alat berat, dan pengadaan spare part melalui RFQ dan perbandingan penawaran."><meta name="robots" content="index,follow"><meta property="og:type" content="website"><meta property="og:site_name" content="AlatHub"><meta property="og:title" content="{{ title }} · AlatHub"><meta property="og:description" content="Marketplace B2B alat berat dan suku cadang Indonesia."><link rel="canonical" href="{{ request.base_url }}"><style>
:root{font-family:Arial,sans-serif;color:#172033;background:#f4f6fa}body{margin:0}header{background:#10243a;color:white;padding:16px 5%;display:flex;justify-content:space-between;gap:15px;flex-wrap:wrap}a{color:#087e8b;text-decoration:none}header a{color:white;margin-right:14px}.wrap{max-width:1100px;margin:28px auto;padding:0 18px}.card{background:white;border:1px solid #e1e6ee;border-radius:12px;padding:18px;margin:12px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}input,select,textarea{box-sizing:border-box;width:100%;padding:11px;margin:6px 0 14px;border:1px solid #ccd4df;border-radius:7px}button,.btn{background:#087e8b;color:white;border:0;border-radius:7px;padding:10px 15px;cursor:pointer;display:inline-block}small,.muted{color:#657386}.pill{background:#e8f4f5;border-radius:20px;padding:4px 9px;font-size:12px}label{font-weight:600}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid #e4e9ef}footer{padding:25px;text-align:center;color:#778}h1{font-size:30px}.flash{padding:12px;background:#fff4d6;border-radius:8px;margin:10px 0}
header strong{font-size:22px;letter-spacing:.2px}header nav{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header a:hover{text-decoration:underline}.wrap{min-height:70vh}h1,h2,h3{line-height:1.25}h2{margin-top:28px}button:hover,.btn:hover{background:#066874;color:#fff}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid #7ccbd2;outline-offset:2px}input:focus,select:focus,textarea:focus{border-color:#087e8b;box-shadow:0 0 0 2px #087e8b22}textarea{min-height:110px;resize:vertical}table{display:block;overflow-x:auto;white-space:nowrap}th{background:#f7f9fc}footer a{color:#087e8b}footer a:hover{text-decoration:underline}.card h3{margin-top:10px}.pill{display:inline-block}
@media(max-width:640px){header{padding:14px 18px}header nav{width:100%;gap:10px}header nav a{margin-right:2px}.wrap{margin:18px auto;padding:0 12px}h1{font-size:26px}.card{padding:14px}button,.btn{padding:10px 12px}}
</style></head><body><header><strong>AlatHub</strong><nav><a href="/">Beranda</a><a href="/marketplace">Marketplace</a><a href="/about">Tentang</a><a href="/faq">FAQ</a>{% if me %}<a href="/dashboard">Dashboard</a>{% if me.role == "admin" %}<a href="/admin/commission">Komisi</a><a href="/admin/commission/accruals">Akrual komisi</a><a href="/admin/commission/invoices">Invoice komisi</a><a href="/admin/billing">Billing</a><a href="/admin/disputes">Sengketa</a>{% endif %}<a href="/company">Organisasi</a><a href="/conversations">Pesan</a><a href="/moderation/appeals">Banding moderasi</a><a href="/profile">Profil</a><a href="/notifications">Notifikasi ({{unread_count}})</a><form style="display:inline" method="post" action="/logout"><input type="hidden" name="_csrf" value="{{csrf}}"><button>Keluar</button></form>{% else %}<a href="/login">Masuk</a><a href="/register">Daftar</a>{% endif %}</nav></header><main class="wrap">
{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{{body|safe}}</main><footer>AlatHub · Marketplace B2B alat berat dan suku cadang Indonesia<br><a href="/terms">Syarat dan Ketentuan</a> · <a href="/privacy">Kebijakan Privasi</a></footer></body></html>
"""
def page(title, body, **ctx):
    return render_template_string(BASE, title=title, body=render_template_string(body, **ctx))

@app.errorhandler(413)
def request_too_large(_error):
    return page("File terlalu besar", """<div class=card><h1>File terlalu besar</h1><p>Ukuran file maksimum adalah 5 MB.</p><a class=btn href="/">Kembali ke beranda</a></div>"""), 413

@app.errorhandler(400)
def bad_request(_error):
    return page("Permintaan tidak valid", """<div class=card><h1>Permintaan tidak valid</h1><p>Form tidak dapat diproses. Muat ulang halaman dan coba kembali.</p><a class=btn href="/">Kembali ke beranda</a></div>"""), 400

@app.errorhandler(403)
def forbidden(_error):
    return page("Akses ditolak", """<div class=card><h1>Akses ditolak</h1><p>Akun Anda tidak memiliki izin untuk membuka atau mengubah data ini.</p><a class=btn href="/dashboard">Ke dashboard</a></div>"""), 403

@app.errorhandler(404)
def not_found(_error):
    return page("Halaman tidak ditemukan", """<div class=card><h1>Halaman tidak ditemukan</h1><p>Halaman atau listing yang Anda cari tidak tersedia.</p><a class=btn href="/">Kembali ke beranda</a></div>"""), 404

@app.route("/")
def home():
    rows = db().execute("SELECT * FROM listings WHERE status='approved' AND supplier_id IN (SELECT id FROM users WHERE active=1) ORDER BY id DESC LIMIT 6").fetchall()
    body = """<h1>Temukan alat berat dan spare part untuk proyek Anda</h1><p class=muted>Marketplace B2B nasional dengan permintaan penawaran (RFQ) dan perbandingan quotation.</p><p><a class=btn href=/marketplace>Lihat Marketplace</a> <a class=btn href=/rfq/new>Buat RFQ</a></p><h2>Listing terbaru</h2><div class=grid>{% for x in rows %}<div class=card>{% if x.image_filename %}<img src="/media/{{x.image_filename}}" alt="{{x.title}}" style="width:100%;max-height:170px;object-fit:cover;border-radius:8px">{% endif %}<span class=pill>{{x.kind}}</span><h3><a href=/listing/{{x.id}}>{{x.title}}</a></h3><p>{{x.location}} · {{'Sewa' if x.deal_type=='rent' else 'Jual'}} · {{x.price or 'Hubungi pemasok'}} {{x.price_unit}}</p></div>{% else %}<p>Belum ada listing.</p>{% endfor %}</div>"""
    return page("Beranda", body, rows=rows)

@app.route("/robots.txt")
def robots_txt():
    base=app.config["PUBLIC_BASE_URL"] or request.url_root.rstrip("/")
    body="User-agent: *\nAllow: /\nDisallow: /dashboard\nDisallow: /profile\nDisallow: /notifications\nDisallow: /admin\nDisallow: /login\nDisallow: /register\nDisallow: /rfq/\nDisallow: /quote/\nDisallow: /order/\nSitemap: "+base+"/sitemap.xml\n"
    return Response(body,mimetype="text/plain")

@app.route("/sitemap.xml")
def sitemap_xml():
    base=app.config["PUBLIC_BASE_URL"] or request.url_root.rstrip("/")
    urls=[base+url_for(endpoint) for endpoint in ("home","marketplace","about","faq","terms","privacy")]
    listings=db().execute("""SELECT l.id FROM listings l JOIN users u ON u.id=l.supplier_id
        WHERE l.status='approved' AND u.active=1 ORDER BY l.id DESC LIMIT 5000""").fetchall()
    urls.extend(base+url_for("listing_detail",listing_id=row["id"]) for row in listings)
    entries="".join(f"<url><loc>{url}</loc></url>" for url in urls)
    xml='<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+entries+"</urlset>"
    return Response(xml,mimetype="application/xml")

@app.route("/about")
def about():
    return page("Tentang AlatHub", """<div class=card><h1>Tentang AlatHub</h1>
    <p>AlatHub adalah marketplace B2B Indonesia yang mempertemukan perusahaan yang membutuhkan alat berat dan suku cadang dengan pemilik unit, dealer, distributor, dan pemasok.</p>
    <p>Alur transaksi awal: pemasok menerbitkan listing, admin memoderasi listing, buyer menerbitkan RFQ, pemasok mengirim quotation, buyer memilih penawaran, lalu order dikelola langsung oleh buyer dan pemasok.</p>
    <p>AlatHub pada tahap awal tidak menahan dana dan tidak menyediakan escrow.</p></div>""")

@app.route("/faq")
def faq():
    return page("FAQ", """<div class=card><h1>Pertanyaan umum</h1>
    <h3>Bagaimana cara membeli atau menyewa?</h3><p>Buat akun buyer, terbitkan RFQ berisi jenis kebutuhan, spesifikasi, jumlah, dan lokasi. Pemasok yang cocok dapat mengirim quotation.</p>
    <h3>Bagaimana cara menjadi pemasok?</h3><p>Daftar sebagai supplier, lengkapi profil perusahaan, lalu kirim listing alat berat atau spare part untuk dimoderasi admin.</p>
    <h3>Apakah AlatHub menerima pembayaran?</h3><p>Tidak pada tahap MVP. Pembayaran dan pelaksanaan kontrak diatur langsung antara buyer dan pemasok.</p>
    <h3>Apakah semua listing langsung tampil?</h3><p>Tidak. Listing baru berstatus pending sampai disetujui admin.</p></div>""")

@app.route("/terms")
def terms():
    return page("Syarat dan Ketentuan", """<div class=card><h1>Syarat dan Ketentuan AlatHub</h1><p class=muted><b>Dokumen rancangan awal — wajib ditinjau penasihat hukum sebelum peluncuran publik.</b></p>
    <h3>1. Peran platform</h3><p>AlatHub menyediakan sarana digital B2B untuk listing, RFQ, quotation, purchase order, komunikasi transaksi, pengiriman, goods receipt, invoice komersial, sengketa, dan klaim garansi. AlatHub bukan pihak dalam kontrak jual-beli, sewa, pengiriman, atau jasa antara pengguna.</p>
    <h3>2. Akun perusahaan dan kewenangan</h3><p>Pengguna yang membuat organisasi bertindak sebagai owner. Owner dapat mengundang anggota, menetapkan peran, menangguhkan akses, dan mengalihkan kepemilikan. Setiap anggota wajib menggunakan akun sendiri dan hanya bertindak sesuai kewenangan perusahaan. Perusahaan bertanggung jawab atas tindakan anggota yang diberi akses.</p>
    <h3>3. Tanggung jawab pengguna</h3><p>Buyer dan pemasok wajib memberikan informasi yang benar, memeriksa spesifikasi, legalitas, kondisi unit/barang, harga, pajak, pengiriman, garansi, dan syarat kontrak sebelum menyepakati transaksi. Pengguna bertanggung jawab atas pemenuhan kewajiban komersialnya.</p>
    <h3>4. Komunikasi dan anti-disintermediasi</h3><p>Pengguna wajib menggunakan kanal komunikasi dan catatan transaksi AlatHub untuk negosiasi, quotation, PO, invoice, dan tindak lanjut. Pengguna dilarang memasukkan nomor kontak pribadi, email, akun sosial, atau tautan kontak eksternal ke area yang dibatasi. Kunjungan lokasi, inspeksi, demo, dan koordinasi keselamatan tetap diperbolehkan dan dapat dicatat di platform. Filter otomatis tidak sempurna dan bukan jaminan seluruh kontak terdeteksi.</p>
    <h3>5. Pengiriman, invoice, dan garansi</h3><p>Status pengiriman, goods receipt, invoice komersial, sengketa, dan klaim garansi merupakan catatan transaksi berdasarkan input pengguna. AlatHub tidak menjamin kebenaran fisik barang, bukti pengiriman, jumlah, pajak, atau penyelesaian garansi. Pengguna wajib memeriksa dokumen dan barang secara independen.</p>
    <h3>6. Pembayaran</h3><p>AlatHub tidak menerima, menahan, atau menyalurkan dana pada tahap saat ini. Penerbitan atau pengakuan invoice di AlatHub bukan bukti pembayaran, bukan faktur pajak, dan bukan konfirmasi settlement. Pembayaran dilakukan sesuai perjanjian para pihak melalui kanal yang sah.</p>
    <h3>7. Moderasi dan penegakan</h3><p>AlatHub dapat meninjau, menolak, menonaktifkan, atau membatasi listing, pesan, undangan, dan akun yang melanggar kebijakan. Keputusan moderasi dapat mempertimbangkan audit trail dan pemeriksaan manusia. Moderasi bukan jaminan kualitas atau kebenaran seluruh informasi pemasok.</p>
    <h3>8. Pembatasan</h3><p>Pengguna dilarang menyalahgunakan platform, mengunggah informasi palsu, mengakses data tanpa izin, membagikan kredensial, atau mengganggu keamanan dan ketersediaan layanan.</p></div>""")

@app.route("/privacy")
def privacy():
    return page("Kebijakan Privasi", """<div class=card><h1>Kebijakan Privasi AlatHub</h1><p class=muted><b>Dokumen rancangan awal — wajib ditinjau penasihat hukum dan diselaraskan dengan praktik operasional sebelum peluncuran publik.</b></p>
    <h3>1. Data yang diproses</h3><p>Data akun seperti nama legal perusahaan, email, nomor telepon pribadi, peran, keanggotaan organisasi, undangan, listing, spesifikasi, RFQ, quotation, PO, komunikasi internal, jadwal kunjungan, data pengiriman, goods receipt, invoice, sengketa, klaim garansi, notifikasi, alamat IP untuk keamanan login, serta catatan audit dan moderasi.</p>
    <h3>2. Tujuan penggunaan</h3><p>Data digunakan untuk membuat dan mengelola akun perusahaan, memberi akses berdasarkan peran, mencocokkan RFQ dengan pemasok, memfasilitasi quotation dan order, mendokumentasikan pemenuhan dan layanan purna jual, menjaga keamanan, mencegah penyalahgunaan, dan menyelesaikan sengketa.</p>
    <h3>3. Akses dan berbagi data</h3><p>Data transaksi dibagikan kepada anggota aktif organisasi buyer dan supplier yang menjadi pihak transaksi sesuai hak akses. Nomor telepon pribadi tidak ditampilkan otomatis kepada lawan transaksi. Petugas AlatHub yang berwenang dapat mengakses data untuk administrasi, moderasi, keamanan, dan penanganan sengketa. Data tidak boleh diakses oleh perusahaan lain hanya karena nama perusahaannya sama.</p>
    <h3>4. Moderasi</h3><p>AlatHub dapat memproses teks untuk mendeteksi pola nomor telepon, email, akun sosial, atau tautan kontak eksternal. Konten yang ditolak pada alur tertentu tidak disimpan; metadata alasan moderasi dapat disimpan untuk audit. Pemeriksaan otomatis dapat salah mendeteksi atau melewatkan informasi dan belum mencakup OCR seluruh dokumen/gambar.</p>
    <h3>5. Keamanan dan retensi</h3><p>AlatHub menerapkan kontrol akses, hashing kata sandi, perlindungan CSRF, pembatasan percobaan login, dan pencatatan aktivitas penting. Catatan transaksi dan audit dapat disimpan untuk kebutuhan keamanan, pembuktian transaksi, dan penanganan sengketa. Jadwal retensi, prosedur permintaan akses/penghapusan, dasar pemrosesan, dan kontak privasi harus ditetapkan sebelum peluncuran publik.</p>
    <h3>6. Layanan pihak ketiga</h3><p>Integrasi payment provider, email delivery, carrier API, dan layanan pihak ketiga lainnya belum diaktifkan pada tahap ini. Jika diaktifkan, jenis data yang dibagikan dan tujuan pemrosesannya harus dijelaskan sebelum peluncuran fitur.</p></div>""")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        email=request.form.get("email","").strip().lower()
        company=request.form.get("company","").strip()
        phone=request.form.get("phone","").strip()
        role=request.form.get("role","")
        password=request.form.get("password","")
        if not email or "@" not in email or not company or role not in ("buyer","supplier") or len(password)<10 or not valid_phone(phone):
            flash("Lengkapi data perusahaan, email, nomor telepon valid, dan kata sandi minimal 10 karakter."); return redirect(url_for("register"))
        try:
            cur=db().execute("INSERT INTO users(email,password_hash,role,company,phone,created_at) VALUES(?,?,?,?,?,?)",
                             (email,generate_password_hash(password),role,company,phone,datetime.now(timezone.utc).isoformat()))
            create_company_for_user(cur.lastrowid,email,role,company)
            db().commit(); flash("Akun dan organisasi perusahaan berhasil dibuat. Silakan masuk."); return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            db().rollback()
            flash("Email sudah terdaftar.")
    return page("Daftar", """<div class=card><h1>Daftar AlatHub</h1><form method=post><input type=hidden name=_csrf value="{{csrf}}"><label>Nama perusahaan</label><input name=company required><label>Nomor telepon / WhatsApp</label><input name=phone type=tel placeholder="+62..." required><label>Email</label><input name=email type=email required><label>Peran</label><select name=role><option value=buyer>Pembeli</option><option value=supplier>Pemasok</option></select><label>Kata sandi (min. 10 karakter)</label><input name=password type=password minlength=10 required><button>Buat akun</button></form></div>""")

@app.route("/supplier/verification",methods=["GET","POST"])
@role_required("supplier")
def supplier_verification():
    membership=company_membership_for_user()
    if not membership or membership["account_type"]!="supplier" or membership["role"] not in ("owner","company_admin","supplier_manager","finance"):
        abort(403)
    supplier_ids=company_member_ids("supplier")
    supplier_marks=",".join("?" for _ in supplier_ids)
    if request.method=="POST":
        upload=request.files.get("document")
        doc_type=request.form.get("document_type","")
        if doc_type not in ("nib","npwp","deed","other") or not upload or not upload.filename:
            flash("Pilih jenis dokumen dan lampirkan file.")
            return redirect(url_for("supplier_verification"))
        original=os.path.basename(upload.filename).strip()[:180]
        extension=os.path.splitext(original)[1].lower()
        allowed={".pdf":"application/pdf",".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png"}
        if extension not in allowed:
            flash("Dokumen hanya menerima PDF, JPG, atau PNG.")
            return redirect(url_for("supplier_verification"))
        raw=upload.stream.read(5*1024*1024+1)
        if len(raw)>5*1024*1024:
            flash("Ukuran dokumen maksimal 5 MB.")
            return redirect(url_for("supplier_verification"))
        mime=allowed[extension]
        if mime=="application/pdf":
            if not raw.startswith(b"%PDF-"):
                flash("File PDF tidak valid.")
                return redirect(url_for("supplier_verification"))
        else:
            try:
                img=Image.open(__import__("io").BytesIO(raw))
                if (mime=="image/jpeg" and img.format!="JPEG") or (mime=="image/png" and img.format!="PNG"):
                    raise ValueError()
                if img.width*img.height>25000000: raise ValueError()
                img.verify()
            except Exception:
                flash("File gambar tidak valid.")
                return redirect(url_for("supplier_verification"))
        stored=uuid.uuid4().hex+extension
        folder=os.path.join(app.config["UPLOAD_FOLDER"],"private","company-documents")
        os.makedirs(folder,exist_ok=True)
        target=os.path.join(folder,stored)
        # Write the private file first, then commit its metadata. If the database
        # operation fails, remove the orphaned file so storage and metadata stay aligned.
        with open(target,"xb") as stream:
            stream.write(raw)
        try:
            db().execute("""INSERT INTO company_verification_documents
                (user_id,document_type,stored_filename,original_filename,mime_type,status,uploaded_at)
                VALUES(?,?,?,?,?,'pending',?)""",
                (current_user()["id"],doc_type,stored,original,mime,datetime.now(timezone.utc).isoformat()))
            audit("company_document_uploaded","company_document",None,doc_type)
            db().commit()
        except Exception:
            db().rollback()
            try:
                os.remove(target)
            except FileNotFoundError:
                pass
            raise
        flash("Dokumen terkirim dan menunggu pemeriksaan admin.")
        return redirect(url_for("supplier_verification"))
    docs=db().execute("SELECT d.*,u.email AS uploaded_by_email FROM company_verification_documents d JOIN users u ON u.id=d.user_id WHERE d.user_id IN ({}) ORDER BY d.id DESC".format(supplier_marks),
                      supplier_ids).fetchall()
    return page("Verifikasi perusahaan","""<div class=card><h1>Verifikasi perusahaan supplier</h1>
    <p>Status menunjukkan hasil pemeriksaan dokumen secara internal oleh tim AlatHub. Persetujuan dokumen bukan verifikasi ke instansi pemerintah, bukan jaminan keabsahan legalitas, dan bukan sertifikasi perusahaan. Dokumen hanya dapat dilihat oleh anggota organisasi supplier dengan peran owner, company admin, supplier manager, atau finance, serta admin AlatHub.</p>
    <form method=post enctype=multipart/form-data><input type=hidden name=_csrf value="{{csrf}}">
    <label>Jenis dokumen</label><select name=document_type required><option value=nib>NIB</option><option value=npwp>NPWP</option><option value=deed>Akta perusahaan</option><option value=other>Dokumen pendukung lain</option></select>
    <label>File (PDF/JPG/PNG, maksimal 5 MB)</label><input type=file name=document accept=".pdf,.jpg,.jpeg,.png" required><button>Kirim dokumen</button></form></div>
    <div class=card><h2>Riwayat dokumen</h2><table><tr><th>Jenis</th><th>File</th><th>Status</th><th>Catatan admin</th></tr>
    {% for d in docs %}<tr><td>{{d.document_type|upper}}</td><td><a href="{{url_for('company_document_download',document_id=d.id)}}">{{d.original_filename}}</a></td><td>{{d.status}}</td><td>{{d.review_note or '—'}}</td></tr>{% else %}<tr><td colspan=4>Belum ada dokumen.</td></tr>{% endfor %}</table></div>""",docs=docs)

@app.get("/company-document/<int:document_id>")
@login_required
def company_document_download(document_id):
    me=current_user()
    doc=db().execute("SELECT * FROM company_verification_documents WHERE id=?",(document_id,)).fetchone()
    if not doc: abort(404)
    if me["role"]!="admin":
        membership=company_membership_for_user()
        if not membership or membership["account_type"]!="supplier" or membership["role"] not in ("owner","company_admin","supplier_manager","finance") or not same_company_member(doc["user_id"],me["id"]):
            abort(403)
    # Stored names are generated UUIDs, never user paths. Validate the
    # database value as well as the resolved path before serving sensitive files.
    stored=doc["stored_filename"] or ""
    if not re.fullmatch(r"[0-9a-f]{32}[.](?:pdf|jpg|jpeg|png)",stored):
        abort(404)
    folder=os.path.realpath(os.path.join(app.config["UPLOAD_FOLDER"],"private","company-documents"))
    path=os.path.realpath(os.path.join(folder,stored))
    if os.path.commonpath((folder,path))!=folder or not os.path.isfile(path):
        abort(404)
    expected_mime={".pdf":"application/pdf",".jpg":"image/jpeg",
                   ".jpeg":"image/jpeg",".png":"image/png"}.get(os.path.splitext(stored)[1])
    if expected_mime!=doc["mime_type"]:
        abort(404)
    response=send_file(path,mimetype=doc["mime_type"],as_attachment=True,
                       download_name=doc["original_filename"],conditional=True)
    # Verification documents contain sensitive company and tax information.
    # Prevent shared/proxy/browser caches from retaining private downloads.
    response.headers["Cache-Control"]="private, no-store, max-age=0"
    response.headers["Pragma"]="no-cache"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Content-Security-Policy"]="sandbox"
    return response

@app.post("/admin/company-document/<int:document_id>/<action>")
@role_required("admin")
def review_company_document(document_id,action):
    if action not in ("approved","rejected"): abort(404)
    doc=db().execute("SELECT * FROM company_verification_documents WHERE id=?",(document_id,)).fetchone()
    if not doc: abort(404)
    if doc["status"]!="pending":
        flash("Dokumen ini sudah diperiksa.")
        return redirect(url_for("dashboard"))
    note=request.form.get("reason","").strip()[:500]
    if action=="rejected" and len(note)<10:
        flash("Alasan penolakan wajib diisi minimal 10 karakter.")
        return redirect(url_for("dashboard"))
    changed=db().execute("""UPDATE company_verification_documents SET status=?,review_note=?,reviewed_at=?,reviewer_id=?
        WHERE id=? AND status='pending'""",
        (action,note,datetime.now(timezone.utc).isoformat(),current_user()["id"],document_id))
    # The status check above is only an early UX check. The conditional UPDATE is
    # the concurrency boundary: another admin may have reviewed the same row
    # after our SELECT. Never emit duplicate notifications/audit events or let a
    # stale reviewer overwrite the first decision.
    if changed.rowcount != 1:
        db().rollback()
        abort(409, "Dokumen sudah diproses oleh admin lain.")
    notify_user(doc["user_id"],"Hasil verifikasi perusahaan",
                "Dokumen perusahaan disetujui." if action=="approved" else "Dokumen perusahaan ditolak. Alasan: "+note,
                "/supplier/verification")
    audit("company_document_"+action,"company_document",document_id,note)
    db().commit()
    flash("Hasil pemeriksaan dokumen disimpan.")
    return redirect(url_for("dashboard"))

@app.get("/company")
@login_required
def company_home():
    membership=company_membership_for_user()
    if not membership:
        abort(403)
    company_id=membership["company_id"]
    members=db().execute(
        """SELECT m.user_id,m.role,m.status,m.joined_at,u.email,u.company,u.active
           FROM company_memberships m JOIN users u ON u.id=m.user_id
           WHERE m.company_id=? ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'company_admin' THEN 1 ELSE 2 END,m.id""",
        (company_id,)
    ).fetchall()
    invitations=db().execute(
        """SELECT id,email,role,expires_at,created_at,revoked_at,
                  CASE WHEN revoked_at IS NOT NULL THEN 'revoked'
                       WHEN expires_at<=? THEN 'expired' ELSE 'active' END AS invitation_status
           FROM company_invitations
           WHERE company_id=? AND accepted_at IS NULL
           ORDER BY id DESC LIMIT 50""",
        (datetime.now(timezone.utc).isoformat(),company_id)
    ).fetchall()
    events=db().execute(
        """SELECT e.event_type,e.detail,e.created_at,actor.email AS actor_email,target.email AS target_email
           FROM company_audit_events e
           LEFT JOIN users actor ON actor.id=e.actor_user_id
           LEFT JOIN users target ON target.id=e.target_user_id
           WHERE e.company_id=? ORDER BY e.id DESC LIMIT 100""",
        (company_id,)
    ).fetchall()
    can_manage=membership["role"] in ("owner","company_admin")
    is_owner=membership["role"]=="owner"
    return page("Organisasi perusahaan","""<div class=card>
      <h1>Organisasi perusahaan</h1><p><b>{{company.legal_name}}</b></p>
      <p>Jenis akun: {{company.account_type}} · Status organisasi: {{company.company_status}} · Pemeriksaan dokumen: {{company.verification_status}}</p>
      <p class=muted>Persetujuan dokumen adalah pemeriksaan internal AlatHub, bukan verifikasi pemerintah.</p>
      </div>
      <div class=card><h2>Anggota perusahaan</h2><table><tr><th>Email</th><th>Peran</th><th>Status</th><th>Bergabung</th><th>Aksi</th></tr>
      {% for m in members %}<tr><td>{{m.email}}</td><td>{{m.role}}</td><td>{{m.status}}</td><td>{{m.joined_at[:10]}}</td><td>{% if can_manage and m.role!='owner' and m.email!=me.email %}<form method=post action="/company/members/{{m.user_id}}/role"><input type=hidden name=_csrf value="{{csrf}}"><select name=role>{% if company.account_type=='buyer' %}<option value=company_admin>Company Admin</option><option value=procurement_manager>Procurement Manager</option><option value=procurement_staff>Procurement Staff</option><option value=finance>Finance</option><option value=viewer>Viewer</option>{% else %}<option value=company_admin>Company Admin</option><option value=supplier_manager>Supplier Manager</option><option value=supplier_staff>Supplier Staff</option><option value=finance>Finance</option><option value=viewer>Viewer</option>{% endif %}</select><button>Ubah peran</button></form><form method=post action="/company/members/{{m.user_id}}/status"><input type=hidden name=_csrf value="{{csrf}}"><button name=status value="{{'suspended' if m.status=='active' else 'active'}}">{{'Nonaktifkan' if m.status=='active' else 'Aktifkan'}}</button></form>{% else %}—{% endif %}</td></tr>{% else %}<tr><td colspan=5>Belum ada anggota.</td></tr>{% endfor %}</table></div>
      {% if can_manage %}<div class=card><h2>Undang anggota</h2>
      <form method=post action=/company/invitations><input type=hidden name=_csrf value="{{csrf}}">
      <label>Email anggota</label><input type=email name=email required>
      <label>Hak akses</label><select name=role required>
      {% if company.account_type=='buyer' %}<option value=company_admin>Company Admin</option><option value=procurement_manager>Procurement Manager</option><option value=procurement_staff>Procurement Staff</option><option value=finance>Finance</option><option value=viewer>Viewer</option>
      {% else %}<option value=company_admin>Company Admin</option><option value=supplier_manager>Supplier Manager</option><option value=supplier_staff>Supplier Staff</option><option value=finance>Finance</option><option value=viewer>Viewer</option>{% endif %}
      </select><button>Buat undangan</button></form>
      <p class=muted>Undangan berlaku 7 hari. Salin tautan undangan dan kirimkan melalui kanal perusahaan yang Anda pilih.</p>
      </div>
      <div class=card><h2>Undangan aktif</h2><table><tr><th>Email</th><th>Peran</th><th>Kedaluwarsa</th><th>Status</th><th>Aksi</th></tr>
      {% for inv in invitations %}<tr><td>{{inv.email}}</td><td>{{inv.role}}</td><td>{{inv.expires_at[:10]}}</td><td>{{inv.invitation_status}}</td><td><form method=post action="/company/invitations/{{inv.id}}/resend"><input type=hidden name=_csrf value="{{csrf}}"><button>Buat ulang tautan</button></form>{% if inv.invitation_status=='active' %}<form method=post action="/company/invitations/{{inv.id}}/revoke"><input type=hidden name=_csrf value="{{csrf}}"><button class=danger>Cabut</button></form>{% endif %}</td></tr>{% else %}<tr><td colspan=5>Tidak ada undangan.</td></tr>{% endfor %}</table></div>{% endif %}
      {% if is_owner %}<div class=card><h2>Alih kepemilikan organisasi</h2><p>Alihkan peran owner kepada anggota aktif. Akun owner lama akan menjadi Company Admin dan seluruh perubahan dicatat.</p><form method=post action=/company/transfer-owner><input type=hidden name=_csrf value="{{csrf}}"><label>Owner baru</label><select name=target_user_id required>{% for m in members if m.status=='active' and m.role!='owner' %}<option value="{{m.user_id}}">{{m.email}} · {{m.role}}</option>{% endfor %}</select><label>Ketik TRANSFER untuk konfirmasi</label><input name=confirmation required pattern="TRANSFER"><button class=danger>Alihkan kepemilikan</button></form></div>{% endif %}
      <div class=card><h2>Riwayat aktivitas organisasi</h2><table><tr><th>Waktu</th><th>Aktivitas</th><th>Pelaku</th><th>Anggota terkait</th><th>Detail</th></tr>
      {% for e in events %}<tr><td>{{e.created_at[:16]}}</td><td>{{e.event_type}}</td><td>{{e.actor_email or 'Sistem'}}</td><td>{{e.target_email or '—'}}</td><td>{{e.detail}}</td></tr>{% else %}<tr><td colspan=5>Belum ada aktivitas.</td></tr>{% endfor %}</table></div>
      """,company=membership,members=members,invitations=invitations,events=events,can_manage=can_manage,is_owner=is_owner)


@app.post("/company/invitations")
@login_required
def company_create_invitation():
    membership=company_membership_for_user()
    if not membership or membership["role"] not in ("owner","company_admin"):
        abort(403)
    email=request.form.get("email","").strip().lower()
    role=request.form.get("role","")
    buyer_roles={"company_admin","procurement_manager","procurement_staff","finance","viewer"}
    supplier_roles={"company_admin","supplier_manager","supplier_staff","finance","viewer"}
    allowed=buyer_roles if membership["account_type"]=="buyer" else supplier_roles
    if (not re.fullmatch(r"[^@\\s]+@[^@\\s]+\\.[^@\\s]+",email)
            or len(email)>254 or any(ch in email for ch in "\\r\\n") or role not in allowed):
        flash("Email atau hak akses undangan tidak valid.")
        return redirect(url_for("company_home"))
    existing=db().execute("SELECT id FROM users WHERE email=?",(email,)).fetchone()
    if existing:
        existing_membership=db().execute("SELECT company_id FROM company_memberships WHERE user_id=?",(existing["id"],)).fetchone()
        if existing_membership:
            flash("Email tersebut sudah terhubung ke organisasi. Gunakan akun anggota yang belum terhubung.")
            return redirect(url_for("company_home"))
        if existing["role"]!=membership["account_type"]:
            flash("Jenis akun email tersebut tidak sesuai dengan organisasi.")
            return redirect(url_for("company_home"))
    raw_token=secrets.token_urlsafe(32)
    token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now=datetime.now(timezone.utc)
    expires=(now+timedelta(days=7)).isoformat()
    conn=db()
    conn.execute(
        """INSERT INTO company_invitations
           (company_id,email,role,token_hash,invited_by,expires_at,created_at)
           VALUES(?,?,?,?,?,?,?)""",
        (membership["company_id"],email,role,token_hash,current_user()["id"],expires,now.isoformat())
    )
    conn.execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,event_type,detail,created_at)
           VALUES(?,?, 'member_invited', ?,?)""",
        (membership["company_id"],current_user()["id"],email+" | "+role,now.isoformat())
    )
    audit("company_member_invited","company",membership["company_id"],email+" | "+role)
    conn.commit()
    invite_path=url_for("company_accept_invitation",token=raw_token,_external=False)
    invite_url=(app.config["PUBLIC_BASE_URL"]+invite_path) if app.config.get("PUBLIC_BASE_URL") else url_for("company_accept_invitation",token=raw_token,_external=True)
    email_sent,_mail_status=send_company_invitation(
        recipient=email,company_name=membership["legal_name"],role=role.replace("_"," "),
        invitation_url=invite_url,expires_at=expires[:19])
    return page("Undangan AlatHub","""<div class=card><h1>Undangan berhasil dibuat</h1>
      <p>Undangan untuk {{email}} berlaku sampai {{expires}}.</p>
      {% if email_sent %}<p class=pill>Email undangan berhasil dikirim melalui SMTP terkonfigurasi.</p>
      {% else %}<p class=muted>Email belum terkirim atau SMTP belum dikonfigurasi. Salin tautan berikut dan kirimkan secara privat.</p>{% endif %}
      <textarea readonly>{{invite_url}}</textarea><p class=muted>Token undangan hanya ditampilkan sekali. Jangan bagikan tautan ini di ruang publik.</p>
      <a class=btn href=/company>Kembali ke organisasi</a></div>""",
      email=email,expires=expires[:10],invite_url=invite_url,email_sent=email_sent)








@app.post("/company/transfer-owner")
@login_required
def company_transfer_owner():
    actor=current_user()
    membership=company_membership_for_user()
    if not membership or membership["role"]!="owner":
        abort(403)
    if request.form.get("confirmation")!="TRANSFER":
        abort(400)
    target_id=request.form.get("target_user_id",type=int)
    if not target_id or target_id==actor["id"]:
        abort(400)
    conn=db()
    if app.config.get("DATABASE_BACKEND")=="postgresql":
        conn.execute("SELECT id FROM companies WHERE id=? FOR UPDATE",(membership["company_id"],)).fetchone()
    elif not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    target=conn.execute(
        """SELECT * FROM company_memberships
           WHERE company_id=? AND user_id=? AND status='active'""",
        (membership["company_id"],target_id)
    ).fetchone()
    current=conn.execute(
        """SELECT * FROM company_memberships
           WHERE company_id=? AND user_id=? AND role='owner' AND status='active'""",
        (membership["company_id"],actor["id"])
    ).fetchone()
    if not target or target["role"]=="owner" or not current:
        conn.rollback()
        abort(409)
    now=datetime.now(timezone.utc).isoformat()
    conn.execute("UPDATE company_memberships SET role='company_admin' WHERE id=?",(current["id"],))
    conn.execute("UPDATE company_memberships SET role='owner' WHERE id=?",(target["id"],))
    conn.execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,target_user_id,event_type,detail,created_at)
           VALUES(?,?,?,'company_owner_transferred',?,?)""",
        (membership["company_id"],actor["id"],target_id,
         "Previous owner became company_admin; new owner assigned",now)
    )
    audit("company_owner_transferred","company",membership["company_id"],"New owner user_id="+str(target_id))
    notify_company_members(target_id,"Kepemilikan organisasi dialihkan",
        "Anda sekarang menjadi owner organisasi AlatHub.","/company")
    conn.commit()
    flash("Kepemilikan organisasi berhasil dialihkan.")
    return redirect(url_for("company_home"))

@app.post("/company/members/<int:member_user_id>/role")
@login_required
def company_member_role(member_user_id):
    actor=current_user()
    membership=company_membership_for_user()
    if not membership or membership["role"] not in ("owner","company_admin"):
        abort(403)
    target=db().execute(
        """SELECT m.*,u.email FROM company_memberships m
           JOIN users u ON u.id=m.user_id
           WHERE m.company_id=? AND m.user_id=?""",
        (membership["company_id"],member_user_id)
    ).fetchone()
    if not target or target["role"]=="owner" or member_user_id==actor["id"]:
        abort(404)
    if target["role"]=="company_admin" and membership["role"]!="owner":
        abort(403)
    new_role=request.form.get("role","")
    allowed=({"company_admin","procurement_manager","procurement_staff","finance","viewer"}
             if membership["account_type"]=="buyer" else
             {"company_admin","supplier_manager","supplier_staff","finance","viewer"})
    if new_role not in allowed:
        abort(400)
    if new_role=="company_admin" and membership["role"]!="owner":
        abort(403)
    if target["role"]=="company_admin" and membership["role"]!="owner":
        abort(403)
    now=datetime.now(timezone.utc).isoformat()
    changed=db().execute(
        "UPDATE company_memberships SET role=? WHERE id=? AND role<>?",
        (new_role,target["id"],new_role)
    )
    if changed.rowcount!=1:
        db().rollback()
        abort(409)
    db().execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,target_user_id,event_type,detail,created_at)
           VALUES(?,?,?,?,?,?)""",
        (membership["company_id"],actor["id"],member_user_id,
         "member_role_changed",target["role"]+" -> "+new_role,now)
    )
    audit("company_member_role_changed","company",membership["company_id"],target["email"]+" | "+new_role)
    db().commit()
    flash("Hak akses anggota perusahaan diperbarui.")
    return redirect(url_for("company_home"))

@app.post("/company/members/<int:member_user_id>/status")
@login_required
def company_member_status(member_user_id):
    actor=current_user()
    membership=company_membership_for_user()
    if not membership or membership["role"] not in ("owner","company_admin"):
        abort(403)
    target=db().execute(
        """SELECT m.*,u.email FROM company_memberships m
           JOIN users u ON u.id=m.user_id
           WHERE m.company_id=? AND m.user_id=?""",
        (membership["company_id"],member_user_id)
    ).fetchone()
    if not target or target["role"]=="owner" or member_user_id==actor["id"]:
        abort(404)
    if target["role"]=="company_admin" and membership["role"]!="owner":
        abort(403)
    status=request.form.get("status")
    if status not in ("active","suspended"):
        abort(400)
    now=datetime.now(timezone.utc).isoformat()
    changed=db().execute(
        """UPDATE company_memberships SET status=?
           WHERE id=? AND status<>?""",
        (status,target["id"],status)
    )
    if changed.rowcount!=1:
        db().rollback()
        abort(409)
    db().execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,target_user_id,event_type,detail,created_at)
           VALUES(?,?,?,?,?,?)""",
        (membership["company_id"],actor["id"],member_user_id,
         "member_"+status,"Membership status changed to "+status,now)
    )
    audit("company_member_"+status,"company",membership["company_id"],target["email"])
    db().commit()
    flash("Status anggota perusahaan diperbarui.")
    return redirect(url_for("company_home"))




@app.post("/company/invitations/<int:invitation_id>/resend")
@login_required
def company_resend_invitation(invitation_id):
    actor=current_user()
    membership=company_membership_for_user()
    if not membership or membership["role"] not in ("owner","company_admin"):
        abort(403)
    old=db().execute(
        """SELECT * FROM company_invitations
           WHERE id=? AND company_id=? AND accepted_at IS NULL""",
        (invitation_id,membership["company_id"])
    ).fetchone()
    if not old:
        abort(404)
    existing=db().execute("SELECT id,role FROM users WHERE email=?",(old["email"],)).fetchone()
    if existing:
        existing_membership=db().execute(
            "SELECT company_id FROM company_memberships WHERE user_id=?",(existing["id"],)
        ).fetchone()
        if existing_membership or existing["role"]!=membership["account_type"]:
            abort(409,"Akun undangan sudah terhubung atau jenis akunnya tidak sesuai.")
    now=datetime.now(timezone.utc)
    raw_token=secrets.token_urlsafe(32)
    token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires=(now+timedelta(days=7)).isoformat()
    conn=db()
    conn.execute(
        "UPDATE company_invitations SET revoked_at=? WHERE id=? AND accepted_at IS NULL AND revoked_at IS NULL",
        (now.isoformat(),invitation_id)
    )
    cur=conn.execute(
        """INSERT INTO company_invitations
           (company_id,email,role,token_hash,invited_by,expires_at,created_at)
           VALUES(?,?,?,?,?,?,?)""",
        (membership["company_id"],old["email"],old["role"],token_hash,actor["id"],expires,now.isoformat())
    )
    conn.execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,event_type,detail,created_at)
           VALUES(?,?, 'invitation_resent', ?,?)""",
        (membership["company_id"],actor["id"],old["email"]+" | invitation #"+str(cur.lastrowid),now.isoformat())
    )
    audit("company_invitation_resent","company",membership["company_id"],old["email"])
    conn.commit()
    invite_url=url_for("company_accept_invitation",token=raw_token,_external=True)
    email_sent,_mail_status=send_company_invitation(
        recipient=old["email"],company_name=membership["legal_name"],role=old["role"].replace("_"," "),
        invitation_url=invite_url,expires_at=expires[:19])
    return page("Tautan undangan baru","""<div class=card><h1>Tautan undangan diperbarui</h1>
      <p>Tautan sebelumnya sudah dicabut. Undangan untuk {{email}} berlaku sampai {{expires}}.</p>
      {% if email_sent %}<p class=pill>Email undangan baru berhasil dikirim.</p>
      {% else %}<p class=muted>Email belum terkirim atau SMTP belum dikonfigurasi. Salin tautan berikut dan kirimkan secara privat.</p>{% endif %}
      <textarea readonly>{{invite_url}}</textarea><p class=muted>Token hanya ditampilkan sekali. Bagikan secara privat.</p>
      <a class=btn href=/company>Kembali ke organisasi</a></div>""",
      email=old["email"],expires=expires[:10],invite_url=invite_url,email_sent=email_sent)

@app.post("/company/invitations/<int:invitation_id>/revoke")
@login_required
def company_revoke_invitation(invitation_id):
    actor=current_user()
    membership=company_membership_for_user()
    if not membership or membership["role"] not in ("owner","company_admin"):
        abort(403)
    now=datetime.now(timezone.utc).isoformat()
    changed=db().execute(
        """UPDATE company_invitations SET revoked_at=?
           WHERE id=? AND company_id=? AND accepted_at IS NULL AND revoked_at IS NULL""",
        (now,invitation_id,membership["company_id"])
    )
    if changed.rowcount!=1:
        db().rollback()
        abort(404)
    db().execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,event_type,detail,created_at)
           VALUES(?,?, 'invitation_revoked', ?,?)""",
        (membership["company_id"],actor["id"],"Invitation #"+str(invitation_id),now)
    )
    audit("company_invitation_revoked","company",membership["company_id"],str(invitation_id))
    db().commit()
    flash("Undangan berhasil dicabut.")
    return redirect(url_for("company_home"))

@app.route("/company/invitations/<token>",methods=["GET","POST"])
def company_accept_invitation(token):
    if len(token)<32 or len(token)>128:
        abort(404)
    token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest()
    invitation=db().execute(
        """SELECT i.*,c.legal_name,c.account_type,c.status AS company_status
           FROM company_invitations i JOIN companies c ON c.id=i.company_id
           WHERE i.token_hash=?""",(token_hash,)
    ).fetchone()
    now=datetime.now(timezone.utc)
    if (not invitation or invitation["accepted_at"] or invitation["revoked_at"]
            or invitation["company_status"]!="active"
            or datetime.fromisoformat(invitation["expires_at"])<=now):
        abort(404)
    if request.method=="GET":
        me=current_user()
        if me and me["email"]==invitation["email"]:
            body="""<div class=card><h1>Terima undangan organisasi</h1><p>Anda diundang bergabung dengan {{company}} sebagai {{role}}.</p><form method=post><input type=hidden name=_csrf value="{{csrf}}"><button>Terima undangan</button></form></div>"""
            return page("Terima undangan",body,company=invitation["legal_name"],role=invitation["role"])
        if me:
            abort(403)
        body="""<div class=card><h1>Aktivasi undangan organisasi</h1><p>Undangan untuk {{email}} dari {{company}}.</p>
        <form method=post><input type=hidden name=_csrf value="{{csrf}}">
        <label>Nama perusahaan</label><input value="{{company}}" disabled>
        <label>Nomor telepon</label><input name=phone type=tel required>
        <label>Kata sandi (minimal 10 karakter)</label><input name=password type=password minlength=10 required>
        <button>Buat akun dan terima undangan</button></form></div>"""
        return page("Aktivasi undangan",body,email=invitation["email"],company=invitation["legal_name"])
    me=current_user()
    conn=db()
    if me:
        if me["email"]!=invitation["email"]:
            abort(403)
        user_id=me["id"]
    else:
        if conn.execute("SELECT id FROM users WHERE email=?",(invitation["email"],)).fetchone():
            flash("Email sudah memiliki akun. Masuk terlebih dahulu, lalu buka kembali tautan undangan.")
            return redirect(url_for("login"))
        phone=request.form.get("phone","").strip()
        password=request.form.get("password","")
        if not valid_phone(phone) or len(password)<10:
            flash("Nomor telepon atau kata sandi tidak valid.")
            return redirect(url_for("company_accept_invitation",token=token))
        cur=conn.execute(
            """INSERT INTO users(email,password_hash,role,company,phone,created_at)
               VALUES(?,?,?,?,?,?)""",
            (invitation["email"],generate_password_hash(password),invitation["account_type"],
             invitation["legal_name"],phone,now.isoformat())
        )
        user_id=cur.lastrowid
    if conn.execute("SELECT id FROM company_memberships WHERE user_id=?",(user_id,)).fetchone():
        conn.rollback()
        flash("Akun ini sudah menjadi anggota organisasi lain.")
        return redirect(url_for("login"))
    accepted=conn.execute(
        """UPDATE company_invitations SET accepted_at=?
           WHERE id=? AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>?""",
        (now.isoformat(),invitation["id"],now.isoformat())
    )
    if accepted.rowcount!=1:
        conn.rollback()
        abort(409)
    conn.execute(
        """INSERT INTO company_memberships
           (company_id,user_id,role,status,invited_by,joined_at,created_at)
           VALUES(?,?,?,'active',?,?,?)""",
        (invitation["company_id"],user_id,invitation["role"],invitation["invited_by"],now.isoformat(),now.isoformat())
    )
    conn.execute(
        """INSERT INTO company_audit_events
           (company_id,actor_user_id,target_user_id,event_type,detail,created_at)
           VALUES(?,?,?,'member_joined',?,?)""",
        (invitation["company_id"],user_id,user_id,invitation["role"],now.isoformat())
    )
    audit("company_member_joined","company",invitation["company_id"],invitation["email"])
    conn.commit()
    session.clear()
    session["uid"]=user_id
    session["_csrf"]=secrets.token_urlsafe(32)
    flash("Anda berhasil bergabung dengan organisasi perusahaan.")
    return redirect(url_for("company_home"))


@app.route("/profile",methods=["GET","POST"])
@login_required
def profile():
    actor=current_user()
    membership=company_membership_for_user()
    if not membership:
        abort(403)
    can_edit_company=membership["role"] in ("owner","company_admin")
    if request.method=="POST":
        phone=request.form.get("phone","").strip()
        if not valid_phone(phone):
            flash("Nomor telepon pribadi yang valid wajib diisi.")
            return redirect(url_for("profile"))
        db().execute("UPDATE users SET phone=? WHERE id=?",(phone,actor["id"]))
        if can_edit_company:
            company=request.form.get("company","").strip()
            if not company or len(company)>200:
                db().rollback()
                flash("Nama legal perusahaan wajib diisi dan maksimal 200 karakter.")
                return redirect(url_for("profile"))
            normalized=" ".join(company.casefold().split())
            now=datetime.now(timezone.utc).isoformat()
            db().execute(
                "UPDATE companies SET legal_name=?,normalized_name=?,updated_at=? WHERE id=?",
                (company,normalized,now,membership["company_id"])
            )
            db().execute(
                """UPDATE users SET company=?
                   WHERE id IN (SELECT user_id FROM company_memberships
                                WHERE company_id=?)""",
                (company,membership["company_id"])
            )
            db().execute(
                """INSERT INTO company_audit_events
                   (company_id,actor_user_id,event_type,detail,created_at)
                   VALUES(?,?, 'company_profile_updated', ?,?)""",
                (membership["company_id"],actor["id"],"Legal company name updated",now)
            )
        audit("profile_updated","user",actor["id"])
        db().commit()
        flash("Profil berhasil diperbarui.")
        return redirect(url_for("profile"))
    body="""<div class=card><h1>Profil akun dan organisasi</h1>
    <form method=post><input type=hidden name=_csrf value="{{csrf}}">
    {% if can_edit_company %}<label>Nama legal perusahaan</label><input name=company value="{{company_name}}" required maxlength=200>
    {% else %}<p>Organisasi: <b>{{company_name}}</b></p><p class=muted>Perubahan nama legal perusahaan hanya dapat dilakukan owner atau company admin.</p>{% endif %}
    <label>Nomor telepon pribadi / administrasi akun</label><input name=phone type=tel value="{{me.phone}}" required>
    <button>Simpan profil</button></form></div>"""
    return page("Profil",body,company_name=membership["legal_name"],can_edit_company=can_edit_company)

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=db().execute("SELECT * FROM users WHERE email=?",(request.form.get("email","").lower().strip(),)).fetchone()
        ip = request.remote_addr or "unknown"
        now = datetime.now(timezone.utc)
        attempt = db().execute("SELECT * FROM login_attempts WHERE ip=?", (ip,)).fetchone()
        if attempt and attempt["locked_until"] and datetime.fromisoformat(attempt["locked_until"]) > now:
            flash("Terlalu banyak percobaan. Silakan coba kembali setelah 15 menit.")
            return redirect(url_for("login"))
        if u and u["active"] and check_password_hash(u["password_hash"],request.form.get("password","")):
            db().execute("DELETE FROM login_attempts WHERE ip=?", (ip,)); db().commit()
            session.clear(); session["uid"]=u["id"]; session["_csrf"]=secrets.token_urlsafe(32)
            return redirect(url_for("dashboard"))
        if not attempt or (now - datetime.fromisoformat(attempt["window_started"])).total_seconds() > 900:
            db().execute("INSERT INTO login_attempts(ip,attempts,window_started,locked_until) VALUES(?,?,?,NULL) ON CONFLICT(ip) DO UPDATE SET attempts=excluded.attempts,window_started=excluded.window_started,locked_until=excluded.locked_until", (ip,1,now.isoformat()))
        else:
            count = attempt["attempts"] + 1
            from datetime import timedelta
            locked = (now + timedelta(minutes=15)).isoformat() if count >= 5 else None
            db().execute("UPDATE login_attempts SET attempts=?,locked_until=? WHERE ip=?", (count,locked,ip))
        db().commit()
        flash("Email atau kata sandi tidak sesuai.")
    return page("Masuk", """<div class=card><h1>Masuk</h1><form method=post><input type=hidden name=_csrf value="{{csrf}}"><label>Email</label><input name=email type=email required><label>Kata sandi</label><input name=password type=password required><button>Masuk</button></form></div>""")

@app.post("/logout")
@login_required
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/marketplace")
def marketplace():
    kind=request.args.get("kind","")
    deal_type=request.args.get("deal_type","")
    q=request.args.get("q","").strip()
    location=request.args.get("location","").strip()
    min_price_raw=request.args.get("min_price","").strip()
    max_price_raw=request.args.get("max_price","").strip()
    try: min_price=float(min_price_raw) if min_price_raw else None
    except ValueError: min_price=None
    try: max_price=float(max_price_raw) if max_price_raw else None
    except ValueError: max_price=None
    if min_price is not None and (not math.isfinite(min_price) or min_price<0): min_price=None
    if max_price is not None and (not math.isfinite(max_price) or max_price<0): max_price=None
    sort=request.args.get("sort","newest")
    page_no=max(1,request.args.get("page",1,type=int))
    per_page=12
    where=" FROM listings l JOIN users u ON u.id=l.supplier_id WHERE l.status='approved' AND u.active=1"
    args=[]
    if kind in ("equipment","parts"):
        where+=" AND l.kind=?"; args.append(kind)
    if deal_type in ("sale","rent"):
        where+=" AND l.deal_type=?"; args.append(deal_type)
    if q:
        where+=" AND (l.title LIKE ? OR l.brand LIKE ? OR l.model LIKE ? OR l.category LIKE ? OR l.part_number LIKE ?)"
        args.extend([f"%{q}%"]*5)
    if location:
        where+=" AND l.location LIKE ?"; args.append(f"%{location}%")
    if min_price is not None:
        where+=" AND l.price>=?"; args.append(min_price)
    if max_price is not None:
        where+=" AND l.price<=?"; args.append(max_price)
    conn=db()
    total=conn.execute("SELECT COUNT(*)"+where,args).fetchone()[0]
    order_by={"price_asc":"CASE WHEN l.price IS NULL THEN 1 ELSE 0 END,l.price ASC,l.id DESC","price_desc":"CASE WHEN l.price IS NULL THEN 1 ELSE 0 END,l.price DESC,l.id DESC"}.get(sort,"l.id DESC")
    if sort not in ("newest","price_asc","price_desc"): sort="newest"
    rows=conn.execute("SELECT l.*,u.company"+where+" ORDER BY "+order_by+" LIMIT ? OFFSET ?",args+[per_page,(page_no-1)*per_page]).fetchall()
    pages=max(1,(total+per_page-1)//per_page)
    return page("Marketplace", """<h1>Marketplace</h1>
    <form method=get class=card><div class=grid><div><label>Kata kunci</label><input name=q value="{{q}}" placeholder="Nama alat, brand, model, part number"></div><div><label>Jenis transaksi</label><select name=deal_type><option value="">Semua</option><option value=sale {% if deal_type=='sale' %}selected{% endif %}>Jual</option><option value=rent {% if deal_type=='rent' %}selected{% endif %}>Sewa</option></select></div><div><label>Jenis barang</label><select name=kind><option value="">Semua</option><option value=equipment {% if kind=='equipment' %}selected{% endif %}>Alat berat</option><option value=parts {% if kind=='parts' %}selected{% endif %}>Spare part</option></select></div><div><label>Lokasi</label><input name=location value="{{location}}" placeholder="Kota / provinsi"></div><div><label>Harga minimum (Rp)</label><input name=min_price type=number min=0 step=1 value="{{min_price_raw}}"></div><div><label>Harga maksimum (Rp)</label><input name=max_price type=number min=0 step=1 value="{{max_price_raw}}"></div><div><label>Urutkan</label><select name=sort><option value=newest {% if sort=='newest' %}selected{% endif %}>Terbaru</option><option value=price_asc {% if sort=='price_asc' %}selected{% endif %}>Harga terendah</option><option value=price_desc {% if sort=='price_desc' %}selected{% endif %}>Harga tertinggi</option></select></div></div><button>Cari listing</button> <a href=/marketplace>Reset</a></form>
    <p class=muted>{{total}} listing ditemukan · Halaman {{page_no}} dari {{pages}}</p>
    <div class=grid>{% for x in rows %}<div class=card>{% if x.image_filename %}<img src="/media/{{x.image_filename}}" alt="{{x.title}}" style="width:100%;height:180px;object-fit:cover;border-radius:8px">{% endif %}<span class=pill>{{'Alat berat' if x.kind=='equipment' else 'Spare part'}}</span><h3><a href=/listing/{{x.id}}>{{x.title}}</a></h3><p>{{x.category}} · {{x.brand}} {{x.model}} · {{'Sewa' if x.deal_type=='rent' else 'Jual'}}</p><p>{{x.location}} · {{x.company}}</p>{% if x.part_number %}<p>Part number: {{x.part_number}}</p>{% endif %}<b>{{'Rp {:,.0f}'.format(x.price) if x.price else 'Hubungi pemasok'}} / {{x.price_unit}}</b></div>{% else %}<p>Belum ada listing yang sesuai pencarian.</p>{% endfor %}</div>
    {% if pages>1 %}<p>{% if page_no>1 %}<a href="{{url_for('marketplace',kind=kind,deal_type=deal_type,q=q,location=location,min_price=min_price_raw,max_price=max_price_raw,sort=sort,page=page_no-1)}}">← Sebelumnya</a>{% endif %} {% if page_no<pages %}<a href="{{url_for('marketplace',kind=kind,deal_type=deal_type,q=q,location=location,min_price=min_price_raw,max_price=max_price_raw,sort=sort,page=page_no+1)}}">Berikutnya →</a>{% endif %}</p>{% endif %}""",rows=rows,kind=kind,deal_type=deal_type,q=q,location=location,min_price_raw=min_price_raw,max_price_raw=max_price_raw,sort=sort,total=total,page_no=page_no,pages=pages)

@app.route("/listing/<int:listing_id>")
def listing_detail(listing_id):
    x=db().execute("SELECT l.*,u.company,u.active AS supplier_active FROM listings l JOIN users u ON u.id=l.supplier_id WHERE l.id=?",(listing_id,)).fetchone()
    viewer=current_user()
    if not x or (x["status"]!="approved" and (not viewer or (viewer["role"]!="admin" and viewer["id"]!=x["supplier_id"]))) or (not x["supplier_active"] and (not viewer or viewer["role"]!="admin")): abort(404)
    return page(x["title"],"""<div class=card>{% if x.image_filename %}<img src="/media/{{x.image_filename}}" alt="{{x.title}}" style="width:100%;max-height:420px;object-fit:contain;border-radius:8px">{% endif %}<span class=pill>{{x.kind}}</span><h1>{{x.title}}</h1><p>{{x.description}}</p><p>{{x.category}} · {{x.brand}} {{x.model}} · {{'Sewa' if x.deal_type=='rent' else 'Jual'}}</p><p>Lokasi: {{x.location}}</p><p>Kondisi: {{x.condition or 'Tidak disebutkan'}} · Ketersediaan: {{x.availability}}</p>{% if x.part_number %}<p>Part number: {{x.part_number}} · Stok: {{x.stock if x.stock is not none else 'Konfirmasi pemasok'}}</p>{% endif %}{% if x.capacity %}<p>Kapasitas: {{x.capacity}}</p>{% endif %}{% if x.manufacture_year %}<p>Tahun produksi: {{x.manufacture_year}}</p>{% endif %}{% if x.warranty %}<p>Garansi: {{x.warranty}}</p>{% endif %}<h2>{{'Rp {:,.0f}'.format(x.price) if x.price else 'Harga berdasarkan permintaan'}} / {{x.price_unit}}</h2><p>Pemasok: {{x.company}}</p>{% if me and me.role in ['buyer'] and me.id!=x.supplier_id %}<hr><h3>Laporkan listing</h3><form method=post action="/listing/{{x.id}}/report"><input type=hidden name=_csrf value='{{csrf}}'><label>Kategori</label><select name=category required><option value=misleading>Informasi menyesatkan</option><option value=fraud_suspected>Dugaan penipuan</option><option value=incorrect_info>Informasi tidak akurat</option><option value=prohibited>Barang/iklan terlarang</option><option value=other>Lainnya</option></select><label>Jelaskan laporan (minimal 20 karakter)</label><textarea name=description minlength=20 maxlength=2000 required></textarea><button>Kirim laporan</button></form>{% elif not me %}<p><a href=/login>Masuk sebagai buyer untuk melaporkan listing</a></p>{% endif %}</div>""",x=x)

@app.route("/media/<filename>")
def listing_media(filename):
    listing=db().execute("""SELECT l.status,l.supplier_id,u.active AS supplier_active
        FROM listings l JOIN users u ON u.id=l.supplier_id WHERE l.image_filename=?""",(filename,)).fetchone()
    viewer=current_user()
    if not listing or ((listing["status"]!="approved" or not listing["supplier_active"]) and
       (not viewer or (viewer["role"]!="admin" and viewer["id"]!=listing["supplier_id"]))):
        abort(404)
    response=send_from_directory(app.config["UPLOAD_FOLDER"],filename,
                                   max_age=86400 if listing["status"]=="approved" and listing["supplier_active"] else 0)
    response.headers["X-Content-Type-Options"]="nosniff"
    if listing["status"]!="approved" or not listing["supplier_active"]:
        # Owner/admin previews of unpublished media must never enter shared caches.
        response.headers["Cache-Control"]="private, no-store, max-age=0"
        response.headers["Pragma"]="no-cache"
    return response

@app.route("/listing/new",defaults={"listing_id":None},methods=["GET","POST"])
@app.route("/listing/<int:listing_id>/edit",methods=["GET","POST"])
@role_required("supplier")
def listing_new(listing_id):
    if not company_permission("manage_listing","supplier"):
        abort(403)
    member_ids=company_member_ids("supplier")
    member_marks=",".join("?" for _ in member_ids)
    existing=None
    if listing_id is not None:
        existing=db().execute("SELECT * FROM listings WHERE id=? AND supplier_id IN ({})".format(member_marks),(listing_id,*member_ids)).fetchone()
        if not existing: abort(404)
    if request.method=="POST":
        f=request.form
        title=f.get("title","").strip(); desc=f.get("description","").strip(); loc=f.get("location","").strip()
        kind=f.get("kind",""); deal_type=f.get("deal_type","sale"); category=f.get("category","").strip(); price=f.get("price","").strip()
        price_unit=f.get("price_unit","").strip(); availability=f.get("availability","available")
        if not title or not desc or not loc or kind not in ("equipment","parts") or deal_type not in ("sale","rent") or (kind=="parts" and deal_type!="sale") or not category or not price_unit or availability not in ("available","limited","on_request"):
            flash("Lengkapi data listing dan pilih ketersediaan yang valid."); return redirect(url_for("listing_new",listing_id=listing_id))
        try: price_value=float(price) if price else None
        except ValueError: price_value=None
        if price and (price_value is None or not math.isfinite(price_value) or price_value<0):
            flash("Harga tidak valid."); return redirect(url_for("listing_new",listing_id=listing_id))
        try:
            stock=float(f.get("stock","")) if f.get("stock","").strip() else None
            year=int(f.get("manufacture_year","")) if f.get("manufacture_year","").strip() else None
        except ValueError:
            flash("Stok atau tahun produksi tidak valid."); return redirect(url_for("listing_new",listing_id=listing_id))
        if stock is not None and (not math.isfinite(stock) or stock < 0):
            flash("Stok tidak boleh negatif."); return redirect(url_for("listing_new",listing_id=listing_id))
        condition=f.get("condition","").strip()
        part_number=f.get("part_number","").strip()
        warranty=f.get("warranty","").strip()
        blocked_reason=first_contact_reason((title,desc,category,loc,condition,warranty))
        if blocked_reason:
            record_contact_moderation("listing",listing_id or None,blocked_reason)
            flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke listing. Gunakan kanal transaksi AlatHub.")
            return redirect(url_for("listing_new",listing_id=listing_id))
        if kind=="parts":
            if not part_number or not condition or stock is None or not warranty:
                flash("Spare part wajib memiliki part number, kondisi, stok, dan ketentuan garansi. Jika tidak ada garansi, tulis 'Tidak ada garansi'.")
                return redirect(url_for("listing_new",listing_id=listing_id))
            if not stock.is_integer():
                flash("Stok spare part harus berupa jumlah unit bulat.")
                return redirect(url_for("listing_new",listing_id=listing_id))
            if stock==0 and availability!="on_request":
                flash("Stok nol hanya dapat ditandai by request.")
                return redirect(url_for("listing_new",listing_id=listing_id))
        if year is not None and not (1950 <= year <= today_local().year + 1):
            flash("Tahun produksi tidak valid."); return redirect(url_for("listing_new",listing_id=listing_id))
        if listing_id is None:
            plan=db().execute("SELECT plan_code FROM supplier_plan_assignments WHERE supplier_id IN ({}) ORDER BY changed_at DESC LIMIT 1".format(member_marks),member_ids).fetchone()
            plan_code=plan["plan_code"] if plan else "starter"
            limits={"starter":10,"growth":50,"enterprise":None}
            cap=limits[plan_code]
            if cap is not None:
                count=db().execute("SELECT COUNT(*) FROM listings WHERE supplier_id IN ({})".format(member_marks),member_ids).fetchone()[0]
                if count>=cap:
                    flash(f"Batas listing paket {plan_code.title()} adalah {cap}. Hubungi admin untuk penyesuaian paket.")
                    return redirect(url_for("dashboard"))
        old_image=existing["image_filename"] if existing else ""
        try:
            uploaded_image=save_listing_image(request.files.get("image"))
        except ValueError as exc:
            flash(str(exc)); return redirect(url_for("listing_new",listing_id=listing_id))
        image_filename=uploaded_image or (existing["image_filename"] if existing else "")
        values=(kind,deal_type,title,desc,category,f.get("brand","").strip(),f.get("model","").strip(),loc,price_value,price_unit,condition,part_number,stock,f.get("capacity","").strip(),year,warranty,availability,image_filename)
        try:
            if listing_id is None:
                cur=db().execute("""INSERT INTO listings(supplier_id,kind,deal_type,title,description,category,brand,model,location,price,price_unit,condition,part_number,stock,capacity,manufacture_year,warranty,availability,image_filename,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(current_user()["id"],*values,datetime.now(timezone.utc).isoformat()))
                audit("listing_submitted","listing",cur.lastrowid)
                flash("Listing dikirim untuk moderasi admin.")
            else:
                db().execute("""UPDATE listings SET kind=?,deal_type=?,title=?,description=?,category=?,brand=?,model=?,location=?,price=?,price_unit=?,condition=?,part_number=?,stock=?,capacity=?,manufacture_year=?,warranty=?,availability=?,image_filename=?,status='pending',moderation_note='' WHERE id=? AND supplier_id IN ({})""".format(member_marks),(*values,listing_id,*member_ids))
                audit("listing_updated","listing",listing_id)
                flash("Listing diperbarui dan dikirim ulang untuk moderasi admin.")
            for admin in db().execute("SELECT id FROM users WHERE role='admin' AND active=1").fetchall():
                notify_user(admin["id"],"Listing menunggu moderasi",f"{title} dikirim oleh {current_user()['company']}.","/dashboard")
            db().commit()
    
        except Exception:
            db().rollback()
            if uploaded_image:
                try:
                    os.remove(os.path.join(app.config["UPLOAD_FOLDER"],uploaded_image))
                except FileNotFoundError:
                    pass
            raise
        if old_image and uploaded_image and old_image!=uploaded_image:
            try: os.remove(os.path.join(app.config["UPLOAD_FOLDER"],old_image))
            except FileNotFoundError: pass
        return redirect(url_for("dashboard"))
    body="""<div class=card><h1>{{'Edit listing' if editing else 'Tambah listing'}}</h1><form method=post enctype=multipart/form-data><input type=hidden name=_csrf value="{{csrf}}"><label>Jenis</label><select name=kind><option value=equipment {% if x and x.kind=='equipment' %}selected{% endif %}>Alat berat</option><option value=parts {% if x and x.kind=='parts' %}selected{% endif %}>Spare part</option></select><label>Jenis transaksi</label><select name=deal_type><option value=sale {% if not x or x.deal_type=='sale' %}selected{% endif %}>Jual</option><option value=rent {% if x and x.deal_type=='rent' %}selected{% endif %}>Sewa (khusus alat berat)</option></select><label>Nama produk</label><input name=title value="{{x.title if x else ''}}" required><label>Kategori</label><input name=category list=alathub-categories value="{{x.category if x else ''}}" required><datalist id=alathub-categories><option value=Excavator><option value=Bulldozer><option value="Dump Truck"><option value="Wheel Loader"><option value="Motor Grader"><option value=Crane><option value=Compactor><option value=Forklift><option value="Generator Set"><option value=Engine><option value=Hydraulic><option value=Undercarriage><option value=Filter><option value=Electrical><option value=Tyre><option value=GET><option value=Lubricants></datalist><label>Brand</label><input name=brand value="{{x.brand if x else ''}}"><label>Model / part number</label><input name=model value="{{x.model if x else ''}}"><label>Foto produk / unit (JPG, PNG, WEBP; maks. 5 MB)</label><input type=file name=image accept="image/jpeg,image/png,image/webp">{% if x and x.image_filename %}<p><img src="/media/{{x.image_filename}}" alt="Foto listing" style="max-width:220px;border-radius:8px"></p>{% endif %}<label>Deskripsi / spesifikasi</label><textarea name=description required>{{x.description if x else ''}}</textarea><label>Lokasi kota / provinsi</label><input name=location value="{{x.location if x else ''}}" required><label>Kondisi barang / unit</label><input name=condition value="{{x.condition if x else ''}}" placeholder="Baru / bekas / siap operasi"><label>Part number (wajib untuk spare part)</label><input name=part_number value="{{x.part_number if x else ''}}"><label>Stok (wajib untuk spare part; jumlah unit bulat)</label><input name=stock type=number min=0 step=1 value="{{x.stock if x and x.stock is not none else ''}}"><label>Kapasitas / spesifikasi utama alat</label><input name=capacity value="{{x.capacity if x else ''}}"><label>Tahun produksi (jika relevan)</label><input name=manufacture_year type=number min=1950 value="{{x.manufacture_year if x and x.manufacture_year else ''}}"><label>Garansi (wajib untuk spare part; tulis "Tidak ada garansi" bila tidak tersedia)</label><input name=warranty value="{{x.warranty if x else ''}}"><label>Ketersediaan</label><select name=availability><option value=available {% if not x or x.availability=='available' %}selected{% endif %}>Tersedia</option><option value=limited {% if x and x.availability=='limited' %}selected{% endif %}>Terbatas</option><option value=on_request {% if x and x.availability=='on_request' %}selected{% endif %}>By request</option></select><label>Harga (IDR, opsional)</label><input name=price type=number min=0 step=0.01 value="{{x.price if x and x.price is not none else ''}}"><label>Satuan harga</label><input name=price_unit value="{{x.price_unit if x else ''}}" placeholder="per hari / per unit / per set" required><button>{{'Simpan perubahan' if editing else 'Kirim untuk moderasi'}}</button></form></div>"""
    return page("Edit listing" if existing else "Tambah listing",body,x=existing,editing=bool(existing))

def contact_sharing_reason(text_value):
    """Return a moderation reason without retaining or logging submitted content."""
    import re
    value=(text_value or "").casefold()
    if re.search(r"[a-z0-9._%+-]+\s*(?:@|\[at\]|\(at\))\s*[a-z0-9.-]+\s*(?:\.|\[dot\]|\(dot\))\s*[a-z]{2,}", value):
        return "email"
    if re.search(r"(?:https?://|www\.|t\.me/|wa\.me/|bit\.ly/|tinyurl\.com/|instagram\.com/|facebook\.com/)", value):
        return "external_link"
    if re.search(r"(?:whats\s*app|wa\.me|telegram|t\.me|instagram|facebook|linkedin)\s*[:@/]\s*[a-z0-9_.+-]{3,}", value):
        return "social_handle"
    if re.search(r"(?<![a-z0-9])(?:\+62|62|0)[\s().-]*(?:8[0-9][\s().-]*){3,}[0-9\s().-]{3,}(?![a-z0-9])", value):
        return "phone_number"
    return None

def record_contact_moderation(context_type,context_id,reason_code):
    """Record moderation metadata only; never persist rejected user-submitted content."""
    actor=current_user()
    now=datetime.now(timezone.utc).isoformat()
    db().execute(
        """INSERT INTO contact_moderation_events
           (context_type,context_id,actor_id,reason_code,created_at)
           VALUES(?,?,?,?,?)""",
        (context_type,context_id,actor["id"],reason_code,now)
    )
    audit("contact_sharing_blocked",context_type,context_id,reason_code)
    db().commit()


def first_contact_reason(values):
    for value in values:
        reason=contact_sharing_reason(value)
        if reason:
            return reason
    return None


def conversation_pair(scope_type, scope_id, other_user_id, actor_id):
    """Resolve a canonical buyer/supplier pair and authorize any active member of either company."""
    membership=company_membership_for_user(actor_id)
    if not membership:
        abort(404)
    if scope_type == "rfq":
        if membership["account_type"]=="buyer":
            row=db().execute(
                """SELECT r.id,r.buyer_id,q.supplier_id
                   FROM rfqs r JOIN quotes q ON q.rfq_id=r.id
                   WHERE r.id=? AND q.supplier_id=?""",
                (scope_id,other_user_id)
            ).fetchone()
        else:
            supplier_ids=company_member_ids("supplier",actor_id)
            marks=",".join("?" for _ in supplier_ids)
            row=db().execute(
                """SELECT r.id,r.buyer_id,q.supplier_id
                   FROM rfqs r JOIN quotes q ON q.rfq_id=r.id
                   WHERE r.id=? AND r.buyer_id=? AND q.supplier_id IN ({})""".format(marks),
                (scope_id,other_user_id,*supplier_ids)
            ).fetchone()
    elif scope_type == "order":
        row=db().execute(
            "SELECT id,buyer_id,supplier_id FROM orders WHERE id=?",
            (scope_id,)
        ).fetchone()
    else:
        abort(404)
    if not row:
        abort(404)
    buyer_id=int(row["buyer_id"]); supplier_id=int(row["supplier_id"])
    buyer_side=same_company_member(buyer_id,actor_id)
    supplier_side=same_company_member(supplier_id,actor_id)
    if not (buyer_side or supplier_side):
        abort(404)
    expected_other=supplier_id if buyer_side else buyer_id
    if int(other_user_id)!=int(expected_other):
        abort(404)
    return buyer_id,supplier_id

def render_conversation(scope_type,scope_id,other_user_id):
    actor=current_user()
    buyer_id,supplier_id=conversation_pair(scope_type,scope_id,other_user_id,actor["id"])
    rows=db().execute(
        """SELECT m.id,m.sender_id,m.body,m.created_at,u.company AS sender_company
           FROM conversation_messages m JOIN users u ON u.id=m.sender_id
           WHERE m.scope_type=? AND m.scope_id=? AND m.buyer_id=? AND m.supplier_id=?
           ORDER BY m.id ASC LIMIT 300""",
        (scope_type,scope_id,buyer_id,supplier_id)
    ).fetchall()
    visits=db().execute(
        """SELECT v.*,u.company AS proposer_company FROM site_visits v
           JOIN users u ON u.id=v.proposed_by
           WHERE v.scope_type=? AND v.scope_id=? AND v.buyer_id=? AND v.supplier_id=?
           ORDER BY v.scheduled_at DESC LIMIT 50""",
        (scope_type,scope_id,buyer_id,supplier_id)
    ).fetchall()
    other=db().execute("SELECT company FROM users WHERE id=? AND active=1",(other_user_id,)).fetchone()
    if not other: abort(404)
    body="""<div class=card><h1>Pesan transaksi</h1>
    <p class=muted>{{scope_label}} #{{scope_id}} · Mitra: {{other.company}}</p>
    <p>Gunakan ruang ini untuk diskusi teknis, klarifikasi, revisi penawaran, dan koordinasi transaksi. Nomor telepon, email pribadi, akun media sosial, serta tautan kontak langsung tidak diperbolehkan. Kunjungan lokasi dan inspeksi fisik diperbolehkan; jadwal dan tindak lanjut dicatat di AlatHub.</p>
    <h2>Jadwal inspeksi / kunjungan lokasi</h2>
    {% for v in visits %}<div class=card><b>{{v.status|upper}}</b><p>{{v.scheduled_at}} · {{v.location}}</p><p>{{v.purpose}}</p><small>Diajukan oleh {{v.proposer_company}}</small></div>{% else %}<p>Belum ada jadwal kunjungan.</p>{% endfor %}
    <form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=site_visit>
    <label>Lokasi kunjungan / titik temu</label><input name=visit_location minlength=5 maxlength=250 required placeholder="Nama site, gate, workshop, atau alamat lokasi">
    <label>Tanggal dan waktu (WIB)</label><input type=datetime-local name=scheduled_at required>
    <label>Tujuan / agenda</label><textarea name=visit_purpose minlength=20 maxlength=500 required placeholder="Inspeksi unit, pemeriksaan part, demo teknis, atau klarifikasi pekerjaan"></textarea>
    <button>Ajukan jadwal kunjungan</button></form>
    <h2>Riwayat pesan</h2>
    {% for m in rows %}<div class=card><b>{{'Anda' if m.sender_id==actor_id else m.sender_company}}</b><p style="white-space:pre-wrap">{{m.body}}</p><small>{{m.created_at}}</small></div>{% else %}<p>Belum ada pesan. Mulai diskusi melalui AlatHub.</p>{% endfor %}
    <form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=message>
    <label>Pesan</label><textarea name=body minlength=1 maxlength=4000 required placeholder="Tuliskan kebutuhan teknis atau koordinasi transaksi..."></textarea><button>Kirim pesan</button></form>
    <p><a href=/conversations>Kembali ke daftar pesan</a></p></div>"""
    if request.method=="POST":
        now=datetime.now(timezone.utc).isoformat()
        action=request.form.get("action","message")
        recipient=supplier_id if actor["id"]==buyer_id else buyer_id
        if action=="site_visit":
            if not company_permission("propose_site_visit"):
                abort(403)
            location=request.form.get("visit_location","").strip()
            purpose=request.form.get("visit_purpose","").strip()
            raw_datetime=request.form.get("scheduled_at","").strip()
            try:
                scheduled=datetime.fromisoformat(raw_datetime)
                if scheduled.tzinfo is None:
                    scheduled=scheduled.replace(tzinfo=APP_TZ)
                scheduled=scheduled.astimezone(APP_TZ)
            except (TypeError,ValueError):
                scheduled=None
            if not scheduled or scheduled<=datetime.now(APP_TZ) or not 5<=len(location)<=250 or not 20<=len(purpose)<=500:
                flash("Lokasi, agenda minimal 20 karakter, dan jadwal kunjungan mendatang wajib diisi dengan benar.")
                return redirect(request.url)
            blocked_reason=first_contact_reason((location,purpose))
            if blocked_reason:
                record_contact_moderation(scope_type,scope_id,blocked_reason)
                flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke jadwal kunjungan.")
                return redirect(request.url)
            cur=db().execute(
                """INSERT INTO site_visits
                   (scope_type,scope_id,buyer_id,supplier_id,proposed_by,location,scheduled_at,purpose,status,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,'scheduled',?,?)""",
                (scope_type,scope_id,buyer_id,supplier_id,actor["id"],location,
                 scheduled.astimezone(timezone.utc).isoformat(),purpose,now,now)
            )
            db().execute(
                """INSERT INTO site_visit_events(visit_id,actor_id,event_type,note,created_at)
                   VALUES(?,?,'visit_proposed',?,?)""",
                (cur.lastrowid,actor["id"],"Jadwal inspeksi/kunjungan diajukan",now)
            )
            notify_company_members(recipient,"Usulan kunjungan lokasi",f"Ada usulan kunjungan untuk {scope_type.upper()} #{scope_id}. Buka menu Pesan untuk melihat jadwal.","/conversations")
            audit("site_visit_proposed",scope_type,scope_id)
            db().commit()
            flash("Usulan kunjungan lokasi berhasil dicatat dan dikirim ke mitra transaksi.")
            return redirect(request.url)
        if action!="message":
            abort(400)
        if not company_permission("send_message"):
            abort(403)
        message=request.form.get("body","").strip()
        if not message or len(message)>4000:
            flash("Pesan wajib diisi dan maksimal 4.000 karakter.")
            return redirect(request.url)
        reason=contact_sharing_reason(message)
        if reason:
            db().execute(
                """INSERT INTO conversation_moderation_events
                   (scope_type,scope_id,actor_id,reason_code,created_at) VALUES(?,?,?,?,?)""",
                (scope_type,scope_id,actor["id"],reason,now)
            )
            record_contact_moderation("conversation",scope_id,reason)
            audit("conversation_contact_blocked",scope_type,scope_id,reason)
            db().commit()
            flash("Pesan tidak dikirim karena terdeteksi informasi kontak atau tautan di luar AlatHub. Hapus informasi kontak dan kirim ulang.")
            return redirect(request.url)
        db().execute(
            """INSERT INTO conversation_messages
               (scope_type,scope_id,buyer_id,supplier_id,sender_id,body,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (scope_type,scope_id,buyer_id,supplier_id,actor["id"],message,now)
        )
        notify_company_members(recipient,"Pesan transaksi baru",f"Ada pesan baru pada {scope_type.upper()} #{scope_id}.","/conversations")
        audit("conversation_message_sent",scope_type,scope_id)
        db().commit()
        return redirect(request.url)
    return page("Pesan transaksi",body,scope_label="RFQ" if scope_type=="rfq" else "Order",
                scope_id=scope_id,other=other,rows=rows,visits=visits,actor_id=actor["id"])

@app.route("/conversations")
@login_required
def conversations():
    actor=current_user()
    membership=company_membership_for_user()
    if not membership:
        abort(403)
    buyer_ids=company_member_ids("buyer") if membership["account_type"]=="buyer" else [-1]
    supplier_ids=company_member_ids("supplier") if membership["account_type"]=="supplier" else [-1]
    buyer_marks=",".join("?" for _ in buyer_ids)
    supplier_marks=",".join("?" for _ in supplier_ids)
    rows=db().execute(
        """SELECT 'rfq' AS scope_type,r.id AS scope_id,r.title AS subject,
                  CASE WHEN r.buyer_id IN ({buyer_marks}) THEN q.supplier_id ELSE r.buyer_id END AS other_id,
                  CASE WHEN r.buyer_id IN ({buyer_marks}) THEN us.company ELSE ub.company END AS other_company,
                  (SELECT max(m.id) FROM conversation_messages m
                   WHERE m.scope_type='rfq' AND m.scope_id=r.id
                     AND m.buyer_id=r.buyer_id AND m.supplier_id=q.supplier_id) AS last_message_id
           FROM rfqs r JOIN quotes q ON q.rfq_id=r.id
           JOIN users ub ON ub.id=r.buyer_id JOIN users us ON us.id=q.supplier_id
           WHERE r.buyer_id IN ({buyer_marks}) OR q.supplier_id IN ({supplier_marks})
           UNION ALL
           SELECT 'order' AS scope_type,o.id AS scope_id,r.title AS subject,
                  CASE WHEN o.buyer_id IN ({buyer_marks}) THEN o.supplier_id ELSE o.buyer_id END AS other_id,
                  CASE WHEN o.buyer_id IN ({buyer_marks}) THEN us.company ELSE ub.company END AS other_company,
                  (SELECT max(m.id) FROM conversation_messages m
                   WHERE m.scope_type='order' AND m.scope_id=o.id
                     AND m.buyer_id=o.buyer_id AND m.supplier_id=o.supplier_id) AS last_message_id
           FROM orders o JOIN rfqs r ON r.id=o.rfq_id
           JOIN users ub ON ub.id=o.buyer_id JOIN users us ON us.id=o.supplier_id
           WHERE o.buyer_id IN ({buyer_marks}) OR o.supplier_id IN ({supplier_marks})
           ORDER BY last_message_id DESC,scope_type,scope_id DESC LIMIT 200""".format(
                buyer_marks=buyer_marks,supplier_marks=supplier_marks),
        tuple(buyer_ids)*6+tuple(supplier_ids)*2
    ).fetchall()
    body="""<h1>Pesan transaksi</h1><p class=muted>Setiap percakapan terikat pada RFQ atau order dan hanya dapat diakses anggota aktif dari organisasi buyer dan supplier yang terkait.</p>
    {% for c in rows %}<div class=card><b>{{c.subject}}</b><p>{{c.scope_type|upper}} #{{c.scope_id}} · {{c.other_company}}</p>
    <a class=btn href="/conversation/{{c.scope_type}}/{{c.scope_id}}/{{c.other_id}}">Buka percakapan</a></div>{% else %}<div class=card><p>Belum ada percakapan. Percakapan RFQ tersedia setelah supplier mengirim quotation.</p></div>{% endfor %}"""
    return page("Pesan",body,rows=rows)


@app.route("/conversation/<scope_type>/<int:scope_id>/<int:other_user_id>",methods=["GET","POST"])
@login_required
def conversation_detail(scope_type,scope_id,other_user_id):
    return render_conversation(scope_type,scope_id,other_user_id)


@app.route("/rfq/new",methods=["GET","POST"])
@role_required("buyer")
def rfq_new():
    if not company_permission("create_rfq","buyer"):
        abort(403)
    if request.method=="POST":
        f=request.form
        title=f.get("title","").strip()
        items_text=f.get("items","").strip()
        if items_text:
            try: items=parse_rfq_items(items_text,f.get("kind"))
            except ValueError as exc:
                flash(str(exc)); return redirect(url_for("rfq_new"))
            qty=float(len(items)); rfq_unit="line items"
            specification=RFQ_ITEMS_PREFIX+json.dumps(items,ensure_ascii=False,separators=(",",":"))
        else:
            try: qty=float(f.get("quantity","0"))
            except ValueError: qty=0
            rfq_unit=f.get("unit","").strip()
            specification=f.get("specification","").strip()
        category=f.get("category","").strip()
        unit=rfq_unit
        location=f.get("location","").strip()
        needed_by=f.get("needed_by","").strip()
        try:
            needed_date=date.fromisoformat(needed_by) if needed_by else None
        except ValueError:
            needed_date=None
        deal_type=f.get("deal_type","sale")
        if not title or f.get("kind") not in ("equipment","parts") or deal_type not in ("sale","rent") or (f.get("kind")=="parts" and deal_type!="sale") or not math.isfinite(qty) or qty<=0 or not unit or not location or not category or (needed_by and (needed_date is None or needed_date<today_local())):
            flash("Lengkapi data RFQ, pastikan jumlah valid, dan tanggal kebutuhan tidak keliru."); return redirect(url_for("rfq_new"))
        blocked_reason=first_contact_reason((title,specification,category,location))
        if blocked_reason:
            record_contact_moderation("rfq",None,blocked_reason)
            flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke RFQ. Gunakan komunikasi internal AlatHub.")
            return redirect(url_for("rfq_new"))
        cur=db().execute("""INSERT INTO rfqs(buyer_id,title,kind,deal_type,category,specification,quantity,unit,location,needed_by,created_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(current_user()["id"],title,f["kind"],deal_type,category,specification,qty,unit,location,needed_by or None,datetime.now(timezone.utc).isoformat()))
        audit("rfq_created","rfq",cur.lastrowid)
        suppliers=db().execute("""SELECT DISTINCT l.supplier_id FROM listings l JOIN users u ON u.id=l.supplier_id
            WHERE l.status='approved' AND u.active=1 AND l.kind=? AND l.deal_type=?
            AND lower(trim(l.category))=lower(trim(?))""",(f["kind"],deal_type,category)).fetchall()
        for supplier in suppliers:
            notify_company_members(supplier["supplier_id"],"RFQ baru tersedia",f"{title} sesuai dengan kategori listing perusahaan Anda.","/dashboard")
        db().commit(); flash("RFQ berhasil diterbitkan."); return redirect(url_for("dashboard"))
    return page("Buat RFQ", """<div class=card><h1>Buat permintaan penawaran</h1><form method=post><input type=hidden name=_csrf value="{{csrf}}"><label>Judul kebutuhan</label><input name=title required><label>Jenis</label><select name=kind><option value=equipment>Alat berat</option><option value=parts>Spare part</option></select><label>Jenis transaksi</label><select name=deal_type><option value=sale>Jual</option><option value=rent>Sewa (khusus alat berat)</option></select><label>Kategori</label><input name=category list=alathub-categories required><datalist id=alathub-categories><option value=Excavator><option value=Bulldozer><option value="Dump Truck"><option value="Wheel Loader"><option value="Motor Grader"><option value=Crane><option value=Compactor><option value=Forklift><option value="Generator Set"><option value=Engine><option value=Hydraulic><option value=Undercarriage><option value=Filter><option value=Electrical><option value=Tyre><option value=GET><option value=Lubricants></datalist><label>Daftar item (opsional; satu item per baris)</label><textarea name=items rows=6 placeholder="Filter oli | OEM CAT 320D | 10 | pcs | 1R-1808&#10;Filter solar | OEM CAT 320D | 10 | pcs | 1R-0750"></textarea><p class=muted>Format: Nama item | Spesifikasi | Jumlah | Satuan | Part number (opsional). Maksimal 20 item. Semua item dalam satu RFQ memakai kategori dan jenis transaksi yang sama. Jika daftar item diisi, kolom tunggal di bawah tidak digunakan.</p><label>Spesifikasi tunggal (jika tanpa daftar item)</label><textarea name=specification></textarea><label>Jumlah tunggal</label><input name=quantity type=number min=0.01 step=0.01><label>Satuan tunggal</label><input name=unit placeholder="unit / pcs / set"><label>Lokasi proyek</label><input name=location required><label>Dibutuhkan tanggal (WIB)</label><input name=needed_by type=date><button>Terbitkan RFQ</button></form></div>""")

@app.post("/rfq/<int:rfq_id>/cancel")
@role_required("buyer")
def rfq_cancel(rfq_id):
    if not company_permission("manage_rfq","buyer"):
        abort(403)
    rfq=db().execute("SELECT * FROM rfqs WHERE id=?",(rfq_id,)).fetchone()
    if not rfq or not same_company_member(rfq["buyer_id"]) or rfq["status"]!="open":
        abort(403)
    changed=db().execute("UPDATE rfqs SET status='cancelled' WHERE id=? AND buyer_id=? AND status='open'",(rfq_id,rfq["buyer_id"]))
    if changed.rowcount!=1:
        db().rollback()
        abort(409)
    db().execute("UPDATE quotes SET status='rejected' WHERE rfq_id=? AND status='submitted'",(rfq_id,))
    audit("rfq_cancelled","rfq",rfq_id)
    suppliers=db().execute("SELECT DISTINCT supplier_id FROM quotes WHERE rfq_id=?",(rfq_id,)).fetchall()
    for supplier in suppliers:
        notify_company_members(supplier["supplier_id"],"RFQ dibatalkan",f"Buyer membatalkan RFQ: {rfq['title']}.","/dashboard")
    db().commit()
    flash("RFQ dibatalkan.")
    return redirect(url_for("dashboard"))

@app.route("/quote/<int:rfq_id>",methods=["GET","POST"])
@role_required("supplier")
def quote_new(rfq_id):
    if not company_permission("submit_quote","supplier"):
        abort(403)
    membership=company_membership_for_user()
    if not membership:
        abort(403)
    company_id=membership["company_id"]
    member_ids=company_member_ids("supplier")
    member_marks=",".join("?" for _ in member_ids)
    r=db().execute("SELECT * FROM rfqs WHERE id=? AND status='open'",(rfq_id,)).fetchone()
    if not r: abort(404)
    matched = db().execute("SELECT 1 FROM listings WHERE supplier_id IN ({}) AND status='approved' AND kind=? AND deal_type=? AND lower(trim(category))=lower(trim(?)) LIMIT 1".format(member_marks), (*member_ids,r["kind"],r["deal_type"],r["category"])).fetchone()
    if not matched: abort(403)
    existing=db().execute("""SELECT q.id,q.status,q.valid_until FROM company_rfq_quote_claims c
        JOIN quotes q ON q.id=c.quote_id WHERE c.company_id=? AND c.rfq_id=?""",
        (company_id,rfq_id)).fetchone()
    if existing and existing["status"]!="submitted":
        abort(403)
    if existing and existing["valid_until"]<today_local().isoformat():
        expired=db().execute(
            "UPDATE quotes SET status='expired' WHERE id=? AND status='submitted' AND valid_until<?",
            (existing["id"],today_local().isoformat())
        )
        if expired.rowcount!=1:
            db().rollback()
            abort(409,"Status quotation berubah. Muat ulang dashboard.")
        db().commit()
        flash("Masa berlaku quotation sudah berakhir dan tidak dapat diperpanjang melalui revisi.")
        return redirect(url_for("dashboard"))
    if request.method=="POST":
        f=request.form
        try: price=float(f.get("price","0") or 0)
        except ValueError: price=0
        rfq_items=rfq_items_for_row(r)
        line_price_text=f.get("line_item_prices","").strip()
        line_items=[]
        if line_price_text:
            line_prices=[line.strip() for line in line_price_text.splitlines() if line.strip()]
            if len(line_prices)!=len(rfq_items):
                flash("Jumlah harga per item harus sama dengan jumlah item RFQ."); return redirect(url_for("quote_new",rfq_id=rfq_id))
            stock_lines=[line.strip() for line in f.get("line_item_stock","").splitlines() if line.strip()]
            if len(rfq_items)>1 and len(stock_lines)!=len(rfq_items):
                flash("Isi stok tersedia per item sesuai urutan RFQ."); return redirect(url_for("quote_new",rfq_id=rfq_id))
            try:
                for index,(item,unit_price_text) in enumerate(zip(rfq_items,line_prices)):
                    unit_price=float(unit_price_text); line_total=unit_price*float(item["quantity"])
                    available=float(stock_lines[index]) if stock_lines else None
                    if not math.isfinite(unit_price) or unit_price<=0 or unit_price>1e15 or not math.isfinite(line_total) or line_total>1e15:
                        raise ValueError()
                    if available is not None and (not math.isfinite(available) or available<0 or available>1e12):
                        raise ValueError()
                    if r["kind"]=="parts" and available is not None and available!=int(available): raise ValueError()
                    line_items.append({**item,"unit_price":unit_price,"line_total":line_total,
                        "available_quantity":available,"requested_quantity":float(item["quantity"]),
                        "stock_shortfall":max(0,float(item["quantity"])-available) if available is not None else None})
                price=sum(item["line_total"] for item in line_items)
            except (TypeError,ValueError,OverflowError):
                flash("Harga dan stok per item harus berupa angka valid; stok tidak boleh negatif."); return redirect(url_for("quote_new",rfq_id=rfq_id))
        elif len(rfq_items)>1:
            flash("RFQ multi-item wajib diisi harga satuan untuk setiap item."); return redirect(url_for("quote_new",rfq_id=rfq_id))
        valid=f.get("valid_until","")
        try:
            valid_date=date.fromisoformat(valid) if valid else None
        except ValueError:
            valid_date=None
        if not math.isfinite(price) or price<=0 or not f.get("price_unit") or not f.get("lead_time") or valid_date is None or valid_date<today_local():
            flash("Periksa harga, satuan, lead time, dan masa berlaku penawaran."); return redirect(url_for("quote_new",rfq_id=rfq_id))
        money_fields=("mobilization_cost","shipping_cost","tax_amount","discount_amount","deposit_amount")
        money={}
        try:
            for field in money_fields:
                money[field]=float(f.get(field) or 0)
            available_quantity=float(f.get("available_quantity") or 0)
        except (TypeError,ValueError):
            money={}; available_quantity=-1
        if (not money or any(not math.isfinite(value) or value<0 or value>1e15 for value in money.values())
                or not math.isfinite(available_quantity) or available_quantity<0 or available_quantity>1e12):
            flash("Komponen biaya dan jumlah stok harus berupa angka nol atau lebih dalam batas yang wajar.")
            return redirect(url_for("quote_new",rfq_id=rfq_id))
        base_amount=price
        total_amount=base_amount+money["mobilization_cost"]+money["shipping_cost"]+money["tax_amount"]-money["discount_amount"]
        if total_amount<=0 or total_amount>1e15 or money["discount_amount"]>base_amount+money["mobilization_cost"]+money["shipping_cost"]+money["tax_amount"]:
            flash("Total penawaran harus lebih dari nol dan diskon tidak boleh melebihi subtotal beserta pajak.")
            return redirect(url_for("quote_new",rfq_id=rfq_id))
        stock_status=f.get("stock_status","confirm")
        if stock_status not in ("ready","limited","indent","confirm","not_applicable"):
            flash("Status ketersediaan barang tidak valid."); return redirect(url_for("quote_new",rfq_id=rfq_id))
        if r["kind"]=="parts" and available_quantity!=int(available_quantity):
            flash("Jumlah stok spare part harus berupa bilangan bulat.")
            return redirect(url_for("quote_new",rfq_id=rfq_id))
        if r["kind"]=="parts" and stock_status in ("ready","limited") and available_quantity<=0:
            flash("Untuk spare part yang tersedia atau terbatas, jumlah stok harus lebih dari nol.")
            return redirect(url_for("quote_new",rfq_id=rfq_id))
        delivery_estimate=f.get("delivery_estimate","").strip()
        warranty_terms=f.get("warranty_terms","").strip()
        return_terms=f.get("return_terms","").strip()
        exclusions=f.get("exclusions","").strip()
        part_number=f.get("part_number","").strip()
        item_condition=f.get("item_condition","").strip()
        blocked_reason=first_contact_reason((f.get("notes",""),delivery_estimate,warranty_terms,return_terms,exclusions))
        if blocked_reason:
            record_contact_moderation("quotation",rfq_id,blocked_reason)
            flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke quotation. Gunakan komunikasi internal AlatHub.")
            return redirect(url_for("quote_new",rfq_id=rfq_id))
        if not delivery_estimate or not warranty_terms or not return_terms or not exclusions:
            flash("Ketentuan pengiriman/mobilisasi, garansi, retur/pengembalian, dan pengecualian wajib dijelaskan. Jika tidak berlaku, tulis 'Tidak berlaku'.")
            return redirect(url_for("quote_new",rfq_id=rfq_id))
        if len(part_number)>100 or len(item_condition)>100:
            flash("Part number dan kondisi barang maksimal 100 karakter."); return redirect(url_for("quote_new",rfq_id=rfq_id))
        terms={"line_items":line_items,"price_breakdown":{"base_amount":base_amount,"mobilization_cost":money["mobilization_cost"],
                "shipping_cost":money["shipping_cost"],"tax_amount":money["tax_amount"],
                "discount_amount":money["discount_amount"],"total_amount":total_amount},
            "mobilization_cost":money["mobilization_cost"],"shipping_cost":money["shipping_cost"],
            "tax_amount":money["tax_amount"],"discount_amount":money["discount_amount"],
            "deposit_amount":money["deposit_amount"],"total_amount":total_amount,
            "stock_status":stock_status,"available_quantity":available_quantity,
            "part_number":part_number[:100],"item_condition":item_condition[:100],
            "operator_included":f.get("operator_included")=="yes","fuel_included":f.get("fuel_included")=="yes",
            "warranty_terms":warranty_terms[:500],"return_terms":return_terms[:500],
            "delivery_estimate":delivery_estimate[:200],"exclusions":exclusions[:1000]}
        # Keep quotes.price as the final commercial amount so existing comparison,
        # acceptance, order snapshots, and commission calculations remain consistent.
        price=total_amount
        commercial_terms=json.dumps(terms,ensure_ascii=False)
        now=datetime.now(timezone.utc).isoformat()
        existing=db().execute("""SELECT q.* FROM company_rfq_quote_claims c
            JOIN quotes q ON q.id=c.quote_id WHERE c.company_id=? AND c.rfq_id=?""",
            (company_id,rfq_id)).fetchone()
        if existing and existing["status"] != "submitted":
            flash("Penawaran yang sudah diputuskan buyer tidak dapat direvisi."); return redirect(url_for("dashboard"))
        if existing:
            next_revision=db().execute(
                "SELECT COALESCE(MAX(revision_number),0)+1 AS next_revision "
                "FROM quote_revision_history WHERE quote_id=?",
                (existing["id"],)
            ).fetchone()["next_revision"]
            archived=db().execute("""INSERT INTO quote_revision_history
                (quote_id,revision_number,price,currency,price_unit,lead_time,valid_until,
                 notes,commercial_terms,actor_id,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(quote_id,revision_number) DO NOTHING""",
                (existing["id"],next_revision,existing["price"],existing["currency"],
                 existing["price_unit"],existing["lead_time"],existing["valid_until"],
                 existing["notes"],existing["commercial_terms"] or "{}",current_user()["id"],now))
            if archived.rowcount!=1:
                db().rollback()
                abort(409,"Revisi quotation sudah dicatat oleh sesi lain. Muat ulang dashboard.")
            changed=db().execute("""UPDATE quotes SET price=?,price_unit=?,lead_time=?,valid_until=?,notes=?,commercial_terms=?,updated_at=?
                WHERE id=? AND status='submitted'""",
                (price,f["price_unit"],f["lead_time"],valid,f.get("notes",""),commercial_terms,now,existing["id"]))
            if changed.rowcount!=1:
                db().rollback()
                abort(409,"Quotation sudah diputuskan buyer dan tidak dapat direvisi.")
            audit("quote_revised","quote",existing["id"],f"Revisi ke-{next_revision+1}")
        else:
            cur=db().execute("""INSERT INTO quotes(rfq_id,supplier_id,price,price_unit,lead_time,valid_until,notes,commercial_terms,created_at,updated_at)
             VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(rfq_id,supplier_id) DO NOTHING""",
             (rfq_id,current_user()["id"],price,f["price_unit"],f["lead_time"],valid,f.get("notes",""),commercial_terms,now,now))
            if cur.rowcount!=1:
                db().rollback()
                abort(409,"Quotation untuk RFQ ini sudah dibuat oleh sesi lain. Muat ulang dashboard.")
            try:
                db().execute("""INSERT INTO company_rfq_quote_claims
                    (company_id,rfq_id,quote_id,supplier_id,created_at)
                    VALUES(?,?,?,?,?)""",
                    (company_id,rfq_id,cur.lastrowid,current_user()["id"],now))
            except Exception:
                db().rollback()
                abort(409,"Perusahaan Anda sudah mengirim quotation untuk RFQ ini. Muat ulang dashboard.")
            audit("quote_submitted","quote",cur.lastrowid)
        notify_company_members(r["buyer_id"],"Penawaran baru diterima",f"{current_user()['company']} mengirim atau memperbarui penawaran untuk {r['title']}.","/dashboard")
        db().commit(); flash("Penawaran berhasil disimpan."); return redirect(url_for("dashboard"))
    return page("Kirim penawaran", """<div class=card><h1>{{r.title}}</h1><p>{{r.category}} · {{r.quantity}} {{r.unit}} · {{r.location}} · {{'Sewa' if r.deal_type=='rent' else 'Jual'}}</p>{% for item in rfq_items %}<p><b>{{item.name}}</b> · {{item.quantity}} {{item.unit}}<br><small>{{item.specification}}</small></p>{% endfor %}<p>Dibutuhkan: {{r.needed_by or 'Tanggal belum ditentukan'}}</p><form method=post><input type=hidden name=_csrf value="{{csrf}}">{% if rfq_items|length>1 %}<h3>Harga per item</h3><ol>{% for item in rfq_items %}<li><b>{{item.name}}</b> — {{item.quantity}} {{item.unit}}<br><small>{{item.specification}}</small></li>{% endfor %}</ol><label>Harga satuan per item (IDR; satu angka per baris sesuai urutan)</label><textarea name=line_item_prices rows={{rfq_items|length}} required placeholder="250000&#10;175000"></textarea><p class=muted>Subtotal dasar dihitung otomatis dari harga satuan × jumlah.</p><label>Stok tersedia per item (satu jumlah per baris)</label><textarea name=line_item_stock rows={{rfq_items|length}} required placeholder="10&#10;4"></textarea><p class=muted>Stok adalah deklarasi supplier, bukan reservasi otomatis.</p>{% else %}<h3>Item RFQ</h3><p>{{rfq_items[0].name}} — {{rfq_items[0].quantity}} {{rfq_items[0].unit}} · {{rfq_items[0].specification}}</p><label>Harga satuan item (IDR; opsional)</label><textarea name=line_item_prices rows=2 placeholder="250000"></textarea>{% endif %}<label>Nilai dasar penawaran (IDR; digunakan jika harga satuan item tidak diisi)</label><input name=price type=number min=1 step=0.01 {% if rfq_items|length==1 %}required{% endif %}><label>Satuan / basis harga</label><input name=price_unit placeholder="total RFQ / per unit / per hari / per bulan" required><label>Lead time / durasi pemenuhan</label><input name=lead_time required><label>Berlaku sampai (WIB)</label><input name=valid_until type=date min="{{today}}" required><h3>Rincian harga (IDR)</h3><p class=muted>Nilai total dihitung otomatis di server: nilai dasar + mobilisasi + pengiriman + pajak - diskon. Deposit dicatat terpisah dan tidak ditambahkan ke total.</p><label>Biaya mobilisasi (IDR)</label><input name=mobilization_cost type=number min=0 step=0.01 value=0><label>Biaya pengiriman / freight (IDR)</label><input name=shipping_cost type=number min=0 step=0.01 value=0><label>Pajak / pungutan (IDR; isi sesuai perlakuan transaksi)</label><input name=tax_amount type=number min=0 step=0.01 value=0><label>Diskon (IDR)</label><input name=discount_amount type=number min=0 step=0.01 value=0><label>Deposit / uang jaminan (IDR; terpisah dari total)</label><input name=deposit_amount type=number min=0 step=0.01 value=0><h3>Ketersediaan dan spesifikasi</h3><label>Status ketersediaan</label><select name=stock_status><option value=confirm>Konfirmasi ke pemasok</option><option value=ready>Siap / tersedia</option><option value=limited>Stok terbatas</option><option value=indent>Indent / pemesanan</option><option value=not_applicable>Tidak berlaku (jasa/sewa)</option></select><label>Jumlah stok tersedia (unit; spare part yang tersedia wajib diisi)</label><input name=available_quantity type=number min=0 step=0.01 value=0><label>Part number (jika spare part)</label><input name=part_number maxlength=100><label>Kondisi barang / unit</label><input name=item_condition maxlength=100 placeholder="Baru / OEM / aftermarket / refurbished / bekas"><label>Operator termasuk?</label><select name=operator_included><option value=no>Tidak</option><option value=yes>Ya</option></select><label>BBM termasuk?</label><select name=fuel_included><option value=no>Tidak</option><option value=yes>Ya</option></select><label>Estimasi pengiriman / mobilisasi (wajib; tulis "Tidak berlaku" jika tidak relevan)</label><input name=delivery_estimate maxlength=200 required placeholder="Estimasi 3 hari / buyer pickup / tidak berlaku"><label>Garansi (wajib; jelaskan atau tulis tidak ada)</label><textarea name=warranty_terms maxlength=500 required placeholder="Garansi 30 hari untuk komponen tertentu / tidak ada garansi"></textarea><label>Ketentuan retur / pengembalian (wajib; jelaskan atau tulis tidak berlaku)</label><textarea name=return_terms maxlength=500 required placeholder="Retur 7 hari untuk barang belum dipasang / tidak berlaku"></textarea><label>Pengecualian / biaya yang tidak termasuk (wajib; tulis tidak ada jika tidak ada)</label><textarea name=exclusions maxlength=1000 required placeholder="Pajak dan biaya tol tidak termasuk / tidak ada pengecualian"></textarea><label>Catatan tambahan</label><textarea name=notes></textarea><button>Kirim penawaran</button></form></div>""",r=r,rfq_items=rfq_items_for_row(r),today=today_local().isoformat())

@app.route("/quote/<int:quote_id>/decision/<decision>",methods=["POST"])
@role_required("buyer")
def quote_decision(quote_id,decision):
    if decision not in ("accepted","rejected"): abort(404)
    if not company_permission("accept_quote","buyer"):
        abort(403)
    q=db().execute("SELECT q.*,r.buyer_id,r.status AS rfq_status FROM quotes q JOIN rfqs r ON r.id=q.rfq_id WHERE q.id=?",(quote_id,)).fetchone()
    if not q or not same_company_member(q["buyer_id"]) or q["status"]!="submitted" or q["rfq_status"]!="open": abort(403)
    if decision == "accepted" and q["valid_until"] < today_local().isoformat():
        expired=db().execute(
            "UPDATE quotes SET status='expired' WHERE id=? AND status='submitted' AND valid_until<?",
            (quote_id,today_local().isoformat())
        )
        if expired.rowcount!=1:
            db().rollback()
            abort(409,"Status quotation berubah. Muat ulang dashboard.")
        db().commit()
        flash("Masa berlaku penawaran sudah berakhir dan tidak dapat diterima.")
        return redirect(url_for("dashboard"))
    if decision=="accepted":
        # Claim the RFQ and quotation atomically. The accepted row is re-read
        # after its conditional status update so the immutable order snapshot
        # cannot use stale values from a concurrent supplier revision.
        claimed=db().execute("UPDATE rfqs SET status='awarded' WHERE id=? AND status='open'",(q["rfq_id"],))
        if claimed.rowcount!=1:
            db().rollback()
            abort(409)
        accepted=db().execute("UPDATE quotes SET status='accepted' WHERE id=? AND status='submitted'",(quote_id,))
        if accepted.rowcount!=1:
            db().rollback()
            abort(409)
        accepted_quote=db().execute(
            "SELECT price,currency,price_unit,lead_time,valid_until,notes,commercial_terms "
            "FROM quotes WHERE id=? AND status='accepted'",
            (quote_id,)
        ).fetchone()
        if not accepted_quote:
            db().rollback()
            abort(409,"Quotation tidak dapat dikunci untuk penerimaan.")
        now=datetime.now(timezone.utc).isoformat()
        snapshot={"quote_id":quote_id,"price":accepted_quote["price"],"price_unit":accepted_quote["price_unit"],"lead_time":accepted_quote["lead_time"],"valid_until":accepted_quote["valid_until"],"notes":accepted_quote["notes"],"commercial_terms":json.loads(accepted_quote["commercial_terms"] or "{}"),"accepted_at":now}
        cur=db().execute("INSERT INTO orders(rfq_id,quote_id,buyer_id,supplier_id,status,accepted_snapshot,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                         (q["rfq_id"],quote_id,q["buyer_id"],q["supplier_id"],"awaiting_supplier_confirmation",json.dumps(snapshot,ensure_ascii=False),now,now))
        order_id=cur.lastrowid
        policy=db().execute("SELECT * FROM platform_commission_policies WHERE effective_at<=? ORDER BY effective_at DESC,id DESC LIMIT 1",(now,)).fetchone()
        policy_id=policy["id"] if policy else None
        rate_bps=policy["rate_bps"] if policy else 0
        db().execute("""INSERT INTO order_commission_snapshots
            (order_id,policy_id,rate_bps,currency,quoted_price,price_unit,captured_at)
            VALUES(?,?,?,?,?,?,?)""",
            (order_id,policy_id,rate_bps,accepted_quote["currency"],accepted_quote["price"],accepted_quote["price_unit"],now))
        db().execute("INSERT INTO order_events(order_id,actor_id,from_status,to_status,note,created_at) VALUES(?,?,?,?,?,?)",
                     (order_id,current_user()["id"],None,"awaiting_supplier_confirmation",f"Order dibuat dari quotation #{quote_id}",now))
        audit("order_created","order",order_id)
    else:
        rejected=db().execute("UPDATE quotes SET status='rejected' WHERE id=? AND status='submitted'",(quote_id,))
        if rejected.rowcount!=1:
            db().rollback()
            abort(409,"Status quotation berubah. Muat ulang dashboard.")
    notify_company_members(q["supplier_id"],"Keputusan quotation",f"Buyer {decision} penawaran perusahaan Anda untuk RFQ #{q['rfq_id']}.","/dashboard")
    audit("quote_"+decision,"quote",quote_id); db().commit(); flash("Keputusan penawaran disimpan."); return redirect(url_for("dashboard"))

@app.post("/order/<int:order_id>/dispute")
@login_required
def open_order_dispute(order_id):
    order=db().execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
    actor=current_user()
    if not order or not (same_company_member(order["buyer_id"]) or same_company_member(order["supplier_id"])): abort(404)
    if not company_permission("manage_dispute"):
        abort(403)
    if order["status"] in ("cancelled","declined"): abort(400)
    category=request.form.get("category","")
    description=request.form.get("description","").strip()
    if category not in ("delivery","quality","payment_terms","cancellation","other") or len(description)<30 or len(description)>3000:
        flash("Kategori dan uraian sengketa minimal 30 karakter wajib diisi.")
        return redirect(url_for("dashboard"))
    blocked_reason=contact_sharing_reason(description)
    if blocked_reason:
        record_contact_moderation("order_dispute",order_id,blocked_reason)
        flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke sengketa.")
        return redirect(url_for("dashboard"))
    active=db().execute("SELECT id FROM order_disputes WHERE order_id=? AND status IN ('open','investigating')",(order_id,)).fetchone()
    if active:
        flash("Masih ada sengketa aktif untuk order ini.")
        return redirect(url_for("dashboard"))
    now=datetime.now(timezone.utc).isoformat()
    cur=db().execute("INSERT INTO order_disputes(order_id,opened_by,category,description,created_at,updated_at) VALUES(?,?,?,?,?,?)",(order_id,actor["id"],category,description,now,now))
    other=order["supplier_id"] if same_company_member(order["buyer_id"],actor["id"]) else order["buyer_id"]
    notify_company_members(other,"Sengketa order dibuka",f"Sengketa #{cur.lastrowid} pada order #{order_id}.","/dashboard")
    admins=db().execute("SELECT id FROM users WHERE role='admin' AND active=1").fetchall()
    for admin in admins: notify_user(admin["id"],"Sengketa order baru",f"Sengketa #{cur.lastrowid} pada order #{order_id}.","/admin/disputes")
    audit("order_dispute_opened","order_dispute",cur.lastrowid,category)
    db().commit(); flash("Sengketa berhasil dicatat."); return redirect(url_for("dashboard"))

@app.route("/admin/commission",methods=["GET","POST"])
@role_required("admin")
def admin_commission():
    conn=db()
    if request.method=="POST":
        raw=request.form.get("rate_percent","").strip()
        reason=request.form.get("reason","").strip()[:500]
        try:
            from decimal import Decimal, InvalidOperation
            rate=Decimal(raw)
            rate_bps=int(rate*100)
        except (InvalidOperation,ValueError,TypeError):
            abort(400)
        if rate<Decimal("0") or rate>Decimal("10") or rate*100!=rate_bps or len(reason)<10:
            flash("Komisi harus 0–10%, maksimal dua angka desimal, dengan alasan minimal 10 karakter.")
            return redirect(url_for("admin_commission"))
        now=datetime.now(timezone.utc).isoformat()
        conn.execute("""INSERT INTO platform_commission_policies(rate_bps,effective_at,changed_by,reason,created_at)
            VALUES(?,?,?,?,?)""",(rate_bps,now,current_user()["id"],reason,now))
        audit("commission_policy_created","commission_policy",None,f"Rate {rate}%: {reason}")
        conn.commit()
        flash("Kebijakan komisi baru tersimpan. Kebijakan ini berlaku untuk order yang diterima setelah waktu efektif.")
        return redirect(url_for("admin_commission"))
    current=conn.execute("SELECT p.*,u.email AS admin_email FROM platform_commission_policies p JOIN users u ON u.id=p.changed_by ORDER BY p.effective_at DESC,p.id DESC LIMIT 1").fetchone()
    policies=conn.execute("SELECT p.*,u.email AS admin_email FROM platform_commission_policies p JOIN users u ON u.id=p.changed_by ORDER BY p.id DESC LIMIT 100").fetchall()
    body="""<h1>Kebijakan komisi marketplace</h1>
    <div class=card><p><b>Tarif saat ini:</b> {% if current %}{{'%.2f'|format(current.rate_bps/100)}}%{% else %}0% (belum dikonfigurasi; komisi nonaktif){% endif %}</p>
    <p>Tarif baru hanya disimpan sebagai kebijakan dan snapshot order. Invoice/penagihan komisi belum otomatis aktif. Pastikan dasar pengenaan, pajak, pembatalan, dan perjanjian supplier ditetapkan sebelum komersialisasi.</p></div>
    <form method=post><input type=hidden name=_csrf value='{{csrf}}'>
    <label>Tarif komisi (%)</label><input name=rate_percent type=number min=0 max=10 step=0.01 required>
    <label>Alasan/perubahan kebijakan</label><textarea name=reason minlength=10 maxlength=500 required></textarea>
    <button>Simpan kebijakan baru</button></form>
    <h2>Riwayat kebijakan</h2><table><tr><th>Tarif</th><th>Efektif (UTC)</th><th>Admin</th><th>Alasan</th></tr>
    {% for p in policies %}<tr><td>{{'%.2f'|format(p.rate_bps/100)}}%</td><td>{{p.effective_at}}</td><td>{{p.admin_email}}</td><td>{{p.reason}}</td></tr>{% else %}<tr><td colspan=4>Belum ada kebijakan.</td></tr>{% endfor %}</table>"""
    return page("Kebijakan komisi",body,current=current,policies=policies)

@app.route("/admin/commission/accruals",methods=["GET","POST"])
@role_required("admin")
def admin_commission_accruals():
    if request.method=="POST":
        accrual_id=request.form.get("accrual_id",type=int)
        action=request.form.get("action","")
        note=request.form.get("review_note","").strip()[:1000]
        if not accrual_id or action not in ("approve","void") or len(note)<10:
            flash("Tindakan dan alasan pemeriksaan minimal 10 karakter wajib diisi.")
            return redirect(url_for("admin_commission_accruals"))
        row=db().execute("SELECT * FROM commission_accruals WHERE id=?",(accrual_id,)).fetchone()
        if not row: abort(404)
        if row["status"]!="pending_review": abort(409)
        new_status="approved" if action=="approve" else "void"
        now=datetime.now(timezone.utc).isoformat()
        changed=db().execute("""UPDATE commission_accruals SET status=?,reviewed_by=?,reviewed_at=?,
            review_note=?,updated_at=? WHERE id=? AND status='pending_review'""",
            (new_status,current_user()["id"],now,note,now,accrual_id))
        if changed.rowcount!=1: db().rollback(); abort(409)
        audit("commission_accrual_"+new_status,"commission_accrual",accrual_id,note)
        if new_status=="approved":
            notify_user(row["supplier_id"],"Akrual komisi disetujui",
                f"Akrual komisi untuk order #{row['order_id']} telah disetujui admin. Rincian dapat dikonfirmasi melalui AlatHub.",
                "/billing/invoices")
        db().commit()
        flash("Status akrual komisi diperbarui. Persetujuan ini belum menerbitkan invoice atau memproses pembayaran.")
        return redirect(url_for("admin_commission_accruals"))
    rows=db().execute("""SELECT a.*,u.company,o.status AS order_status
        FROM commission_accruals a JOIN users u ON u.id=a.supplier_id
        JOIN orders o ON o.id=a.order_id ORDER BY CASE a.status WHEN 'pending_review' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,a.id DESC""").fetchall()
    body="""<h1>Pemeriksaan akrual komisi</h1>
    <p>Akrual dibuat saat order selesai berdasarkan snapshot harga quotation dan tarif yang disimpan ketika buyer menerima quotation. Nilai ini adalah dasar pemeriksaan, bukan invoice atau bukti dana diterima.</p>
    {% for a in rows %}<div class=card><b>Order #{{a.order_id}} · {{a.company}}</b>
    <p>Basis IDR {{'{:,.0f}'.format(a.basis_amount)}} × {{'%.2f'|format(a.rate_bps/100)}}% = <b>IDR {{'{:,.0f}'.format(a.commission_amount)}}</b></p>
    <p>Status: {{a.status}} · Order: {{a.order_status}}</p><p>{{a.review_note}}</p>
    {% if a.status=='pending_review' %}<form method=post><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=accrual_id value={{a.id}}><label>Catatan pemeriksaan</label><textarea name=review_note minlength=10 maxlength=1000 required></textarea><button name=action value=approve>Setujui akrual</button><button class=danger name=action value=void>Batalkan akrual</button></form>{% endif %}</div>
    {% else %}<p>Belum ada akrual komisi.</p>{% endfor %}"""
    return page("Pemeriksaan akrual komisi",body,rows=rows)

@app.route("/admin/commission/invoices",methods=["GET","POST"])
@role_required("admin")
def admin_commission_invoices():
    conn=db()
    if request.method=="POST":
        accrual_id=request.form.get("accrual_id",type=int)
        due_days=request.form.get("due_days",type=int)
        note=request.form.get("invoice_note","").strip()[:500]
        if not accrual_id or due_days not in (7,14,30,45,60) or len(note)<10:
            flash("Akrual, jatuh tempo, dan catatan invoice wajib valid.")
            return redirect(url_for("admin_commission_invoices"))
        # Lock the accrual before checking its approval state or creating
        # its one-to-one invoice link. This serializes invoice creation against
        # a concurrent approval/void decision and duplicate admin submissions.
        if app.config.get("DATABASE_BACKEND")=="postgresql":
            conn.execute("SELECT id FROM commission_accruals WHERE id=? FOR UPDATE",
                (accrual_id,)).fetchone()
        elif not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        accrual=conn.execute("""SELECT a.*,u.company,u.email FROM commission_accruals a
            JOIN users u ON u.id=a.supplier_id WHERE a.id=?""",(accrual_id,)).fetchone()
        if not accrual: abort(404)
        if accrual["status"]!="approved": abort(409)
        if accrual["commission_amount"]<=0: abort(400)
        if conn.execute("SELECT 1 FROM commission_accrual_invoices WHERE accrual_id=?",(accrual_id,)).fetchone():
            flash("Invoice untuk akrual ini sudah pernah dibuat.")
            return redirect(url_for("admin_commission_invoices"))
        now_dt=datetime.now(timezone.utc); now=now_dt.isoformat()
        due=(now_dt+timedelta(days=due_days)).isoformat()
        draft_no="DRAFT-COM-"+now_dt.strftime("%Y%m%d%H%M%S")+"-"+secrets.token_hex(3).upper()
        snapshot={"description":f"Komisi AlatHub untuk order #{accrual['order_id']}",
            "accrual_id":accrual_id,"order_id":accrual["order_id"],
            "basis_amount":accrual["basis_amount"],"rate_bps":accrual["rate_bps"],
            "commission_amount":accrual["commission_amount"],"review_note":accrual["review_note"],
            "invoice_note":note,"created_by":current_user()["id"],
            "tax_review_required":True,"commercial_status":"draft",
            "tax_invoice_note":"Dokumen tagihan komersial AlatHub; bukan Faktur Pajak."}
        try:
            cur=conn.execute("""INSERT INTO billing_invoices
                (invoice_number,order_id,supplier_id,invoice_type,status,currency,subtotal_amount,tax_amount,total_amount,snapshot_json,created_at,updated_at)
                VALUES(?,?,?,'commission','draft','IDR',?,0,?,?,?,?)""",
                (draft_no,accrual["order_id"],accrual["supplier_id"],accrual["commission_amount"],
                 accrual["commission_amount"],json.dumps(snapshot,ensure_ascii=False),now,now))
            invoice_id=cur.lastrowid
            conn.execute("""INSERT INTO commission_accrual_invoices(accrual_id,invoice_id,created_by,created_at)
                VALUES(?,?,?,?)""",(accrual_id,invoice_id,current_user()["id"],now))
        except sqlite3.IntegrityError:
            conn.rollback()
            flash("Invoice untuk akrual ini sudah dibuat atau terjadi konflik. Periksa daftar invoice.")
            return redirect(url_for("admin_commission_invoices"))
        conn.execute("""INSERT INTO billing_invoice_events(invoice_id,actor_id,from_status,to_status,source,note,created_at)
            VALUES(?,? ,NULL,'draft','commission_accrual',?,?)""",
            (invoice_id,current_user()["id"],f"Draft komisi dari akrual #{accrual_id}. {note}",now))
        audit("commission_invoice_drafted","billing_invoice",invoice_id,f"Akrual #{accrual_id}; {note}")
        notify_user(accrual["supplier_id"],"Draft invoice komisi dibuat",
            f"Draft invoice komisi untuk order #{accrual['order_id']} telah dibuat dan menunggu pemeriksaan admin. Belum menjadi tagihan jatuh tempo.",
            "/billing/invoices")
        conn.commit()
        flash("Draft invoice komisi dibuat. Periksa dasar komersial dan pajak sebelum menerbitkan.")
        return redirect(url_for("admin_commission_invoices"))
    rows=conn.execute("""SELECT a.*,u.company,l.invoice_id,i.invoice_number,i.status AS invoice_status
        FROM commission_accruals a JOIN users u ON u.id=a.supplier_id
        LEFT JOIN commission_accrual_invoices l ON l.accrual_id=a.id
        LEFT JOIN billing_invoices i ON i.id=l.invoice_id
        WHERE a.status='approved' ORDER BY a.id DESC LIMIT 250""").fetchall()
    body="""<h1>Invoice komisi</h1><p>Hanya akrual yang disetujui admin dapat dibuatkan draft invoice. Satu akrual hanya dapat ditautkan ke satu invoice. Draft belum menjadi tagihan sampai diperiksa dan diterbitkan melalui administrasi invoice.</p>
    {% for a in rows %}<div class=card><b>Order #{{a.order_id}} · {{a.company}}</b>
    <p>Basis IDR {{'{:,.0f}'.format(a.basis_amount)}} × {{'%.2f'|format(a.rate_bps/100)}}% = IDR {{'{:,.0f}'.format(a.commission_amount)}}</p>
    {% if a.invoice_id %}<p>Invoice: {{a.invoice_number}} · {{a.invoice_status}}</p>
    {% else %}<form method=post><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=accrual_id value={{a.id}}>
    <label>Jatuh tempo (hari)</label><select name=due_days><option value=14>14 hari</option><option value=7>7 hari</option><option value=30>30 hari</option><option value=45>45 hari</option><option value=60>60 hari</option></select>
    <label>Catatan dasar invoice</label><textarea name=invoice_note minlength=10 maxlength=500 required></textarea>
    <button>Buat draft invoice</button></form>{% endif %}</div>
    {% else %}<p>Belum ada akrual komisi yang disetujui.</p>{% endfor %}"""
    return page("Invoice komisi",body,rows=rows)







@app.route("/admin/commercial-invoices",methods=["GET","POST"])
@role_required("admin")
def admin_commercial_invoices():
    if request.method=="POST":
        invoice_id=request.form.get("invoice_id",type=int)
        decision=request.form.get("decision","")
        note=request.form.get("resolution","").strip()[:2000]
        if not invoice_id or decision not in ("acknowledged","void") or len(note)<20:
            flash("Keputusan mediasi invoice dan alasan minimal 20 karakter wajib diisi.")
            return redirect(url_for("admin_commercial_invoices"))
        blocked_reason=contact_sharing_reason(note)
        if blocked_reason:
            record_contact_moderation("commercial_invoice",invoice_id,blocked_reason)
            flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke catatan mediasi invoice.")
            return redirect(url_for("admin_commercial_invoices"))
        invoice=db().execute("SELECT * FROM order_commercial_invoices WHERE id=?",(invoice_id,)).fetchone()
        if not invoice or invoice["status"]!="disputed":
            abort(409)
        now=datetime.now(timezone.utc).isoformat()
        changed=db().execute(
            """UPDATE order_commercial_invoices SET status=?,buyer_note=?,updated_at=?
               WHERE id=? AND status='disputed'""",
            (decision,note,now,invoice_id)
        )
        if changed.rowcount!=1:
            db().rollback()
            abort(409)
        db().execute(
            """INSERT INTO order_commercial_invoice_events
               (invoice_id,actor_id,event_type,from_status,to_status,note,created_at)
               VALUES(?,?,'admin_mediated','disputed',?,?,?)""",
            (invoice_id,current_user()["id"],decision,note,now)
        )
        notify_company_members(invoice["buyer_id"],"Mediasi sengketa invoice",
            f"Admin memutuskan invoice {invoice['invoice_number']}: {decision}.","/order/"+str(invoice["order_id"])+"/invoices")
        notify_company_members(invoice["supplier_id"],"Mediasi sengketa invoice",
            f"Admin memutuskan invoice {invoice['invoice_number']}: {decision}.","/order/"+str(invoice["order_id"])+"/invoices")
        audit("commercial_invoice_admin_"+decision,"commercial_invoice",invoice_id,note)
        db().commit()
        flash("Keputusan mediasi invoice berhasil dicatat.")
        return redirect(url_for("admin_commercial_invoices"))
    rows=db().execute(
        """SELECT i.*,b.company AS buyer_company,s.company AS supplier_company
           FROM order_commercial_invoices i
           JOIN users b ON b.id=i.buyer_id JOIN users s ON s.id=i.supplier_id
           ORDER BY CASE i.status WHEN 'disputed' THEN 0 WHEN 'issued' THEN 1 ELSE 2 END,i.id DESC
           LIMIT 500"""
    ).fetchall()
    body="""<h1>Mediasi invoice komersial</h1>{% for i in rows %}<div class=card><b>{{i.invoice_number}} · {{i.status|upper}}</b>
    <p>Order #{{i.order_id}} · Buyer {{i.buyer_company}} · Supplier {{i.supplier_company}}</p>
    <p>Total IDR {{'{:,.0f}'.format(i.total_amount)}} · Jatuh tempo {{i.due_at}}</p><p>Catatan buyer: {{i.buyer_note}}</p>
    {% if i.status=='disputed' %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=invoice_id value="{{i.id}}"><textarea name=resolution minlength=20 maxlength=2000 required placeholder="Alasan mediasi minimal 20 karakter"></textarea><button name=decision value=acknowledged>Akui invoice</button><button name=decision value=void class=danger>Batalkan invoice</button></form>{% endif %}</div>{% else %}<p>Belum ada invoice komersial.</p>{% endfor %}"""
    return page("Mediasi invoice komersial",body,rows=rows)

@app.route("/admin/warranty-claims",methods=["GET","POST"])
@role_required("admin")
def admin_warranty_claims():
    if request.method=="POST":
        claim_id=request.form.get("claim_id",type=int)
        status=request.form.get("status","")
        note=request.form.get("resolution","").strip()[:2000]
        if not claim_id or status not in ("resolved","rejected") or len(note)<20:
            flash("Keputusan mediasi dan catatan minimal 20 karakter wajib diisi.")
            return redirect(url_for("admin_warranty_claims"))
        blocked_reason=contact_sharing_reason(note)
        if blocked_reason:
            record_contact_moderation("warranty_claim",claim_id,blocked_reason)
            flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke catatan mediasi.")
            return redirect(url_for("admin_warranty_claims"))
        claim=db().execute("SELECT * FROM warranty_claims WHERE id=?",(claim_id,)).fetchone()
        if not claim or claim["status"] not in ("open","under_review","approved"):
            abort(409)
        now=datetime.now(timezone.utc).isoformat()
        changed=db().execute(
            """UPDATE warranty_claims SET status=?,resolution=?,resolved_by=?,updated_at=?
               WHERE id=? AND status IN ('open','under_review','approved')""",
            (status,note,current_user()["id"],now,claim_id)
        )
        if changed.rowcount!=1:
            db().rollback()
            abort(409)
        db().execute(
            """INSERT INTO warranty_claim_events
               (claim_id,actor_id,event_type,from_status,to_status,note,created_at)
               VALUES(?,?,'admin_mediated',?,?,?,?)""",
            (claim_id,current_user()["id"],claim["status"],status,note,now)
        )
        notify_company_members(claim["buyer_id"],"Mediasi klaim garansi",
            f"Admin memperbarui klaim garansi #{claim_id}: {status}.","/order/"+str(claim["order_id"])+"/warranty")
        notify_company_members(claim["supplier_id"],"Mediasi klaim garansi",
            f"Admin memperbarui klaim garansi #{claim_id}: {status}.","/order/"+str(claim["order_id"])+"/warranty")
        audit("warranty_claim_admin_"+status,"warranty_claim",claim_id,note)
        db().commit()
        flash("Hasil mediasi klaim garansi dicatat.")
        return redirect(url_for("admin_warranty_claims"))
    rows=db().execute(
        """SELECT c.*,o.id AS order_ref,b.company AS buyer_company,s.company AS supplier_company
           FROM warranty_claims c JOIN orders o ON o.id=c.order_id
           JOIN users b ON b.id=c.buyer_id JOIN users s ON s.id=c.supplier_id
           ORDER BY CASE c.status WHEN 'open' THEN 0 WHEN 'under_review' THEN 1 WHEN 'approved' THEN 2 ELSE 3 END,c.id DESC"""
    ).fetchall()
    body="""<h1>Mediasi klaim garansi</h1>{% for c in rows %}<div class=card><b>Klaim #{{c.id}} · Order #{{c.order_ref}} · {{c.status}}</b>
    <p>Buyer: {{c.buyer_company}} · Supplier: {{c.supplier_company}} · {{c.category}}</p><p>{{c.description}}</p>{% if c.resolution %}<p>Catatan terakhir: {{c.resolution}}</p>{% endif %}
    {% if c.status in ['open','under_review','approved'] %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=claim_id value="{{c.id}}"><textarea name=resolution minlength=20 maxlength=2000 required placeholder="Keputusan mediasi minimal 20 karakter"></textarea><button name=status value=resolved>Mediasi selesai</button><button name=status value=rejected class=danger>Tolak klaim</button></form>{% endif %}</div>{% else %}<p>Belum ada klaim garansi.</p>{% endfor %}"""
    return page("Mediasi klaim garansi",body,rows=rows)

@app.route("/admin/contact-moderation")
@role_required("admin")
def admin_contact_moderation():
    rows=db().execute(
        """SELECT e.*,u.email,u.company FROM contact_moderation_events e
           JOIN users u ON u.id=e.actor_id
           ORDER BY e.id DESC LIMIT 500"""
    ).fetchall()
    body="""<h1>Audit moderasi kontak</h1><p>Halaman ini hanya menampilkan metadata deteksi. Isi input yang ditolak tidak disimpan.</p><p><a class=btn href=/admin/contact-moderation/appeals>Kelola banding moderasi</a></p>
    <table><tr><th>Waktu (UTC)</th><th>Pelaku</th><th>Konteks</th><th>ID konteks</th><th>Alasan</th></tr>
    {% for e in rows %}<tr><td>{{e.created_at[:19]}}</td><td>{{e.company}} · {{e.email}}</td><td>{{e.context_type}}</td><td>{{e.context_id or '—'}}</td><td>{{e.reason_code}}</td></tr>{% else %}<tr><td colspan=5>Belum ada peristiwa moderasi.</td></tr>{% endfor %}</table>"""
    return page("Audit moderasi kontak",body,rows=rows)

@app.route("/admin/disputes",methods=["GET","POST"])
@role_required("admin")
def admin_disputes():
    if request.method=="POST":
        dispute_id=request.form.get("dispute_id",type=int); status=request.form.get("status",""); resolution=request.form.get("resolution","").strip()[:2000]
        if status not in ("investigating","resolved","rejected") or not dispute_id: abort(400)
        d=db().execute("SELECT * FROM order_disputes WHERE id=?",(dispute_id,)).fetchone()
        if not d: abort(404)
        if d["status"] not in ("open","investigating"): abort(409)
        if status in ("resolved","rejected") and len(resolution)<20:
            flash("Catatan penyelesaian minimal 20 karakter."); return redirect(url_for("admin_disputes"))
        blocked_reason=contact_sharing_reason(resolution)
        if blocked_reason:
            record_contact_moderation("order_dispute",dispute_id,blocked_reason)
            flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke catatan sengketa.")
            return redirect(url_for("admin_disputes"))
        now=datetime.now(timezone.utc).isoformat()
        changed=db().execute("""UPDATE order_disputes
            SET status=?,resolution=?,resolved_by=?,updated_at=?
            WHERE id=? AND status IN ('open','investigating')""",
            (status,resolution,current_user()["id"],now,dispute_id))
        if changed.rowcount!=1:
            db().rollback()
            abort(409)
        notify_company_members(d["opened_by"],"Status sengketa diperbarui",f"Sengketa #{dispute_id}: {status}. {resolution}","/dashboard")
        audit("order_dispute_"+status,"order_dispute",dispute_id,resolution)
        db().commit(); flash("Status sengketa diperbarui."); return redirect(url_for("admin_disputes"))
    rows=db().execute("SELECT d.*,o.id AS order_ref,u.company AS opener FROM order_disputes d JOIN orders o ON o.id=d.order_id JOIN users u ON u.id=d.opened_by ORDER BY CASE d.status WHEN 'open' THEN 0 WHEN 'investigating' THEN 1 ELSE 2 END,d.id DESC").fetchall()
    body="""<h1>Penanganan sengketa order</h1>{% for d in rows %}<div class=card><b>Sengketa #{{d.id}} · Order #{{d.order_ref}}</b><p>{{d.category}} · {{d.status}} · {{d.opener}}</p><p>{{d.description}}</p>{% if d.status in ['open','investigating'] %}<form method=post><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=dispute_id value={{d.id}}><textarea name=resolution required minlength=20 maxlength=2000 placeholder='Catatan penanganan'></textarea><button name=status value=investigating>Dalam investigasi</button> <button name=status value=resolved>Selesaikan</button> <button name=status value=rejected>Tolak</button></form>{% else %}<p>{{d.resolution}}</p>{% endif %}</div>{% else %}<p>Belum ada sengketa.</p>{% endfor %}"""
    return page("Sengketa order",body,rows=rows)







@app.route("/order/<int:order_id>/invoices",methods=["GET","POST"])
@login_required
def order_commercial_invoices(order_id):
    from decimal import Decimal, InvalidOperation
    order=db().execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
    actor=current_user()
    if not order:
        abort(404)
    buyer_side=same_company_member(order["buyer_id"],actor["id"])
    supplier_side=same_company_member(order["supplier_id"],actor["id"])
    if not (buyer_side or supplier_side):
        abort(404)
    can_issue=supplier_side and company_permission("issue_invoice","supplier")
    can_acknowledge=buyer_side and company_permission("acknowledge_invoice","buyer")
    membership=company_membership_for_user()
    invoices=db().execute(
        """SELECT i.*,issuer.company AS issuer_company FROM order_commercial_invoices i
           JOIN users issuer ON issuer.id=i.issued_by
           WHERE i.order_id=? ORDER BY i.id DESC""",
        (order_id,)
    ).fetchall()
    events=db().execute(
        """SELECT e.*,u.company AS actor_company FROM order_commercial_invoice_events e
           JOIN order_commercial_invoices i ON i.id=e.invoice_id
           JOIN users u ON u.id=e.actor_id
           WHERE i.order_id=? ORDER BY e.id""",
        (order_id,)
    ).fetchall()
    try:
        accepted_snapshot=json.loads(order["accepted_snapshot"] or "{}")
        order_total=Decimal(str(accepted_snapshot.get("price",0)))
    except Exception:
        order_total=Decimal("0")
    if request.method=="POST":
        action=request.form.get("action","")
        now=datetime.now(timezone.utc).isoformat()
        if action=="issue_invoice":
            if not can_issue or order["status"] not in ("confirmed","in_progress","completed"):
                abort(403)
            invoice_number=request.form.get("invoice_number","").strip()
            due_raw=request.form.get("due_at","").strip()
            try:
                subtotal=Decimal(request.form.get("subtotal_amount",""))
                tax=Decimal(request.form.get("tax_amount","0") or "0")
                due_date=date.fromisoformat(due_raw)
            except (InvalidOperation,ValueError,TypeError):
                flash("Nomor invoice, subtotal, pajak, atau tanggal jatuh tempo tidak valid.")
                return redirect(request.url)
            total=subtotal+tax
            blocked_reason=contact_sharing_reason(invoice_number)
            if blocked_reason:
                record_contact_moderation("commercial_invoice",order_id,blocked_reason)
                flash("Nomor invoice tidak boleh berisi informasi kontak atau tautan.")
                return redirect(request.url)
            if (not 3<=len(invoice_number)<=80
                    or not subtotal.is_finite() or not tax.is_finite()
                    or subtotal<=0 or tax<0 or total<=0 or total>Decimal("1e15")
                    or due_date<today_local() or due_date>(today_local()+timedelta(days=365))
                    or order_total<=0):
                flash("Periksa nomor invoice, nilai, dan jatuh tempo (maksimal 365 hari).")
                return redirect(request.url)
            conn=db()
            if app.config.get("DATABASE_BACKEND")=="postgresql":
                conn.execute("SELECT id FROM orders WHERE id=? FOR UPDATE",(order_id,)).fetchone()
            elif not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            locked=conn.execute("SELECT accepted_snapshot FROM orders WHERE id=?",(order_id,)).fetchone()
            try:
                locked_total=Decimal(str(json.loads(locked["accepted_snapshot"] or "{}").get("price",0)))
            except Exception:
                locked_total=Decimal("0")
            already=conn.execute(
                "SELECT COALESCE(SUM(total_amount),0) FROM order_commercial_invoices WHERE order_id=? AND status<>'void'",
                (order_id,)
            ).fetchone()[0]
            remaining=locked_total-Decimal(str(already or 0))
            if total>remaining:
                conn.rollback()
                flash("Nilai invoice melebihi sisa nilai PO/quotation yang diterima.")
                return redirect(request.url)
            try:
                cur=conn.execute(
                    """INSERT INTO order_commercial_invoices
                       (order_id,company_id,buyer_id,supplier_id,issued_by,invoice_number,currency,
                        subtotal_amount,tax_amount,total_amount,due_at,status,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,'IDR',?,?,?,?,'issued',?,?)""",
                    (order_id,membership["company_id"],order["buyer_id"],order["supplier_id"],
                     actor["id"],invoice_number,float(subtotal),float(tax),float(total),due_date.isoformat(),now,now)
                )
            except Exception:
                conn.rollback()
                flash("Nomor invoice sudah digunakan atau terjadi konflik. Periksa kembali daftar invoice.")
                return redirect(request.url)
            conn.execute(
                """INSERT INTO order_commercial_invoice_events
                   (invoice_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'invoice_issued',NULL,'issued',?,?)""",
                (cur.lastrowid,actor["id"],"Invoice diterbitkan supplier",now)
            )
            notify_company_members(order["buyer_id"],"Invoice supplier diterbitkan",
                f"Supplier menerbitkan invoice {invoice_number} untuk order #{order_id}.","/order/"+str(order_id)+"/invoices")
            audit("commercial_invoice_issued","commercial_invoice",cur.lastrowid,invoice_number)
            conn.commit()
            flash("Invoice komersial berhasil diterbitkan di AlatHub.")
            return redirect(request.url)
        invoice_id=request.form.get("invoice_id",type=int)
        invoice=db().execute(
            "SELECT * FROM order_commercial_invoices WHERE id=? AND order_id=?",
            (invoice_id,order_id)
        ).fetchone() if invoice_id else None
        if not invoice:
            abort(404)
        if action=="buyer_decision":
            if not can_acknowledge or invoice["status"]!="issued":
                abort(403)
            decision=request.form.get("decision","")
            note=request.form.get("buyer_note","").strip()
            if decision not in ("acknowledged","disputed") or (decision=="disputed" and len(note)<20) or len(note)>2000:
                flash("Pilih keputusan invoice yang valid. Alasan sengketa minimal 20 karakter.")
                return redirect(request.url)
            blocked_reason=contact_sharing_reason(note)
            if blocked_reason:
                record_contact_moderation("commercial_invoice",invoice_id,blocked_reason)
                flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke catatan invoice.")
                return redirect(request.url)
            if decision=="acknowledged" and not note:
                note="Buyer mengakui rincian invoice."
            changed=db().execute(
                """UPDATE order_commercial_invoices SET status=?,buyer_note=?,updated_at=?
                   WHERE id=? AND status='issued'""",
                (decision,note,now,invoice_id)
            )
            if changed.rowcount!=1:
                db().rollback()
                abort(409)
            db().execute(
                """INSERT INTO order_commercial_invoice_events
                   (invoice_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (invoice_id,actor["id"],"buyer_"+decision,"issued",decision,note,now)
            )
            notify_company_members(order["supplier_id"],"Keputusan invoice buyer",
                f"Buyer memperbarui invoice {invoice['invoice_number']}: {decision}.","/order/"+str(order_id)+"/invoices")
            audit("commercial_invoice_"+decision,"commercial_invoice",invoice_id,note)
            db().commit()
            flash("Keputusan invoice berhasil dicatat.")
            return redirect(request.url)
        if action=="void_invoice":
            if not can_issue or invoice["status"] not in ("issued","disputed"):
                abort(403)
            note=request.form.get("void_note","").strip()
            if len(note)<10 or len(note)>500:
                flash("Alasan pembatalan invoice minimal 10 karakter.")
                return redirect(request.url)
            blocked_reason=contact_sharing_reason(note)
            if blocked_reason:
                record_contact_moderation("commercial_invoice",invoice_id,blocked_reason)
                flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke alasan pembatalan invoice.")
                return redirect(request.url)
            changed=db().execute(
                """UPDATE order_commercial_invoices SET status='void',updated_at=?
                   WHERE id=? AND status IN ('issued','disputed')""",
                (now,invoice_id)
            )
            if changed.rowcount!=1:
                db().rollback()
                abort(409)
            db().execute(
                """INSERT INTO order_commercial_invoice_events
                   (invoice_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'supplier_void',?, 'void',?,?)""",
                (invoice_id,actor["id"],invoice["status"],note,now)
            )
            notify_company_members(order["buyer_id"],"Invoice supplier dibatalkan",
                f"Invoice {invoice['invoice_number']} untuk order #{order_id} dibatalkan supplier: {note}",
                "/order/"+str(order_id)+"/invoices")
            audit("commercial_invoice_void","commercial_invoice",invoice_id,note)
            db().commit()
            flash("Invoice dibatalkan dengan catatan audit.")
            return redirect(request.url)
        abort(400)
    body="""<div class=card><h1>Invoice komersial order</h1>
    <p>Order #{{order.id}} · Status {{order.status}} · Nilai quotation/PO IDR {{'{:,.0f}'.format(order_total)}}</p>
    <p><a href="{{url_for('transaction_evidence_workspace',order_id=order.id)}}">Dokumen &amp; bukti transaksi</a></p>
    <p>Invoice ini diterbitkan supplier kepada buyer. AlatHub mencatat dan memfasilitasi pengakuan/sengketa invoice; pembayaran tetap melalui kanal pembayaran yang sah dan bukan dana titipan AlatHub.</p>
    {% if can_issue %}<h2>Terbitkan invoice</h2><form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=issue_invoice>
    <label>Nomor invoice supplier</label><input name=invoice_number minlength=3 maxlength=80 required>
    <label>Subtotal (IDR)</label><input name=subtotal_amount type=number min=1 step=0.01 required>
    <label>Pajak (IDR)</label><input name=tax_amount type=number min=0 step=0.01 value=0 required>
    <label>Jatuh tempo</label><input name=due_at type=date required>
    <button>Terbitkan invoice</button></form>{% endif %}
    <h2>Daftar invoice</h2>{% for i in invoices %}<div class=card><b>{{i.invoice_number}} · {{i.status|upper}}</b>
    <p>Subtotal IDR {{'{:,.0f}'.format(i.subtotal_amount)}} · Pajak IDR {{'{:,.0f}'.format(i.tax_amount)}} · <b>Total IDR {{'{:,.0f}'.format(i.total_amount)}}</b></p>
    <p>Jatuh tempo {{i.due_at}} · Diterbitkan {{i.created_at[:16]}} oleh {{i.issuer_company}}</p>
    {% if i.buyer_note %}<p>Catatan buyer: {{i.buyer_note}}</p>{% endif %}
    {% if can_acknowledge and i.status=='issued' %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=buyer_decision><input type=hidden name=invoice_id value="{{i.id}}"><label>Catatan / alasan sengketa</label><textarea name=buyer_note maxlength=2000></textarea><button name=decision value=acknowledged>Akui invoice</button><button name=decision value=disputed class=danger>Sengketakan invoice</button></form>{% endif %}
    {% if can_issue and i.status in ['issued','disputed'] %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=void_invoice><input type=hidden name=invoice_id value="{{i.id}}"><label>Alasan pembatalan invoice</label><input name=void_note minlength=10 maxlength=500 required><button class=danger>Batalkan invoice</button></form>{% endif %}
    </div>{% else %}<p>Belum ada invoice komersial.</p>{% endfor %}
    <h2>Riwayat invoice</h2><table><tr><th>Waktu</th><th>Perubahan</th><th>Pelaku</th><th>Catatan</th></tr>{% for e in events %}<tr><td>{{e.created_at[:16]}}</td><td>{{e.from_status or '—'}} → {{e.to_status or '—'}}</td><td>{{e.actor_company}}</td><td>{{e.note}}</td></tr>{% else %}<tr><td colspan=4>Belum ada aktivitas.</td></tr>{% endfor %}</table>
    <p><a href=/dashboard>Kembali ke dashboard</a></p></div>"""
    return page("Invoice komersial",body,order=order,invoices=invoices,events=events,
                can_issue=can_issue,can_acknowledge=can_acknowledge,order_total=float(order_total))

@app.route("/order/<int:order_id>/warranty",methods=["GET","POST"])
@login_required
def order_warranty_workspace(order_id):
    order=db().execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
    actor=current_user()
    if not order:
        abort(404)
    buyer_side=same_company_member(order["buyer_id"],actor["id"])
    supplier_side=same_company_member(order["supplier_id"],actor["id"])
    if not (buyer_side or supplier_side):
        abort(404)
    can_open=buyer_side and company_permission("open_warranty","buyer")
    can_respond=supplier_side and company_permission("manage_warranty","supplier")
    try:
        accepted_snapshot=json.loads(order["accepted_snapshot"] or "{}")
    except (TypeError,ValueError):
        accepted_snapshot={}
    commercial_terms=accepted_snapshot.get("commercial_terms",{}) if isinstance(accepted_snapshot,dict) else {}
    warranty_terms=str(commercial_terms.get("warranty_terms","") or "")
    normalized_warranty=warranty_terms.casefold()
    warranty_allowed=bool(warranty_terms.strip()) and not any(
        phrase in normalized_warranty for phrase in ("tidak ada garansi","tanpa garansi","tidak berlaku")
    )
    claims=db().execute(
        """SELECT c.*,opener.company AS opener_company,handler.company AS handler_company
           FROM warranty_claims c
           JOIN users opener ON opener.id=c.opened_by
           LEFT JOIN users handler ON handler.id=c.resolved_by
           WHERE c.order_id=? ORDER BY c.id DESC""",
        (order_id,)
    ).fetchall()
    events=db().execute(
        """SELECT e.*,u.company AS actor_company FROM warranty_claim_events e
           JOIN warranty_claims c ON c.id=e.claim_id
           JOIN users u ON u.id=e.actor_id
           WHERE c.order_id=? ORDER BY e.id""",
        (order_id,)
    ).fetchall()
    if request.method=="POST":
        action=request.form.get("action","")
        now=datetime.now(timezone.utc).isoformat()
        if action=="open_claim":
            if not can_open or order["status"]!="completed" or not warranty_allowed:
                abort(403)
            category=request.form.get("category","")
            description=request.form.get("description","").strip()
            if category not in ("defect","performance","missing_parts","other") or len(description)<30 or len(description)>3000:
                flash("Kategori dan uraian klaim garansi minimal 30 karakter wajib diisi.")
                return redirect(request.url)
            blocked_reason=contact_sharing_reason(description)
            if blocked_reason:
                record_contact_moderation("warranty_claim",order_id,blocked_reason)
                flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke klaim garansi.")
                return redirect(request.url)
            cur=db().execute(
                """INSERT INTO warranty_claims
                   (order_id,buyer_id,supplier_id,opened_by,category,description,status,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,'open',?,?)""",
                (order_id,order["buyer_id"],order["supplier_id"],actor["id"],category,description,now,now)
            )
            db().execute(
                """INSERT INTO warranty_claim_events
                   (claim_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'claim_opened',NULL,'open',?,?)""",
                (cur.lastrowid,actor["id"],description[:500],now)
            )
            notify_company_members(order["supplier_id"],"Klaim garansi baru",
                f"Buyer membuka klaim garansi untuk order #{order_id}.","/order/"+str(order_id)+"/warranty")
            audit("warranty_claim_opened","warranty_claim",cur.lastrowid,category)
            db().commit()
            flash("Klaim garansi berhasil dicatat dan dikirim ke supplier.")
            return redirect(request.url)
        if action=="respond_claim":
            if not can_respond:
                abort(403)
            claim_id=request.form.get("claim_id",type=int)
            claim=db().execute(
                "SELECT * FROM warranty_claims WHERE id=? AND order_id=?",
                (claim_id,order_id)
            ).fetchone() if claim_id else None
            if not claim:
                abort(404)
            new_status=request.form.get("status","")
            note=request.form.get("resolution","").strip()
            allowed={
                "under_review":("open",),
                "approved":("open","under_review"),
                "rejected":("open","under_review"),
                "resolved":("approved",),
            }
            if new_status not in allowed or claim["status"] not in allowed[new_status]:
                abort(409)
            if len(note)<10 or len(note)>2000 or (new_status in ("approved","rejected","resolved") and len(note)<20):
                flash("Catatan supplier minimal 10 karakter; keputusan final minimal 20 karakter.")
                return redirect(request.url)
            blocked_reason=contact_sharing_reason(note)
            if blocked_reason:
                record_contact_moderation("warranty_response",claim_id,blocked_reason)
                flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke tanggapan klaim garansi.")
                return redirect(request.url)
            changed=db().execute(
                """UPDATE warranty_claims SET status=?,resolution=?,resolved_by=?,updated_at=?
                   WHERE id=? AND status=?""",
                (new_status,note,actor["id"] if new_status in ("rejected","resolved") else None,
                 now,claim_id,claim["status"])
            )
            if changed.rowcount!=1:
                db().rollback()
                abort(409)
            db().execute(
                """INSERT INTO warranty_claim_events
                   (claim_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (claim_id,actor["id"],"supplier_"+new_status,claim["status"],new_status,note,now)
            )
            notify_company_members(order["buyer_id"],"Pembaruan klaim garansi",
                f"Supplier memperbarui klaim garansi #{claim_id}: {new_status}.","/order/"+str(order_id)+"/warranty")
            audit("warranty_claim_"+new_status,"warranty_claim",claim_id,note)
            db().commit()
            flash("Tanggapan supplier berhasil dicatat.")
            return redirect(request.url)
        abort(400)
    body="""<div class=card><h1>Klaim garansi</h1><p>Order #{{order.id}} · {{order.status}}</p>
    <p><a href="{{url_for('transaction_evidence_workspace',order_id=order.id)}}">Dokumen &amp; bukti transaksi</a></p>
    <p>Ketentuan garansi pada quotation yang diterima: {{warranty_terms or 'Tidak tercatat'}}.</p>
    {% if can_open and order.status=='completed' and warranty_allowed %}<h2>Buka klaim garansi</h2>
    <form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=open_claim>
    <label>Kategori</label><select name=category><option value=defect>Cacat / kerusakan</option><option value=performance>Kinerja tidak sesuai</option><option value=missing_parts>Komponen kurang</option><option value=other>Lainnya</option></select>
    <label>Uraian klaim (30–3.000 karakter)</label><textarea name=description minlength=30 maxlength=3000 required></textarea><button>Kirim klaim garansi</button></form>
    {% elif can_open and not warranty_allowed %}<p class=muted>Quotation yang diterima tidak mencatat garansi yang dapat diklaim.</p>{% endif %}
    <h2>Riwayat klaim</h2>
    {% for c in claims %}<div class=card><b>Klaim #{{c.id}} · {{c.status|upper}}</b><p>{{c.category}} · Dibuka oleh {{c.opener_company}} · {{c.created_at[:16]}}</p><p>{{c.description}}</p>{% if c.resolution %}<p>Tanggapan supplier: {{c.resolution}}</p>{% endif %}
    {% if can_respond and c.status in ['open','under_review','approved'] %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=respond_claim><input type=hidden name=claim_id value="{{c.id}}"><label>Tindakan</label><select name=status>{% if c.status=='open' %}<option value=under_review>Dalam pemeriksaan</option>{% endif %}{% if c.status in ['open','under_review'] %}<option value=approved>Setujui klaim</option><option value=rejected>Tolak klaim</option>{% endif %}{% if c.status=='approved' %}<option value=resolved>Tandai selesai</option>{% endif %}</select><label>Catatan / tindakan perbaikan</label><textarea name=resolution minlength=10 maxlength=2000 required></textarea><button>Kirim tanggapan</button></form>{% endif %}</div>
    {% else %}<p>Belum ada klaim garansi.</p>{% endfor %}
    <h2>Audit klaim</h2><table><tr><th>Waktu</th><th>Aktivitas</th><th>Pelaku</th><th>Catatan</th></tr>{% for e in events %}<tr><td>{{e.created_at[:16]}}</td><td>{{e.from_status or '—'}} → {{e.to_status or '—'}}</td><td>{{e.actor_company}}</td><td>{{e.note}}</td></tr>{% else %}<tr><td colspan=4>Belum ada aktivitas.</td></tr>{% endfor %}</table>
    <p><a href=/dashboard>Kembali ke dashboard</a></p></div>"""
    return page("Klaim garansi",body,order=order,claims=claims,events=events,
                can_open=can_open,can_respond=can_respond,warranty_terms=warranty_terms,
                warranty_allowed=warranty_allowed)

@app.route("/order/<int:order_id>/delivery",methods=["GET","POST"])
@login_required
def order_delivery_workspace(order_id):
    order=db().execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
    actor=current_user()
    if not order:
        abort(404)
    buyer_side=same_company_member(order["buyer_id"],actor["id"])
    supplier_side=same_company_member(order["supplier_id"],actor["id"])
    if not (buyer_side or supplier_side):
        abort(404)
    can_create= supplier_side and company_permission("manage_delivery","supplier")
    can_receive= buyer_side and company_permission("receive_goods","buyer")
    deliveries=db().execute(
        """SELECT d.*,g.receipt_status,g.notes AS receipt_notes,g.received_at,
                  creator.company AS created_by_company,receiver.company AS received_by_company
           FROM order_deliveries d
           LEFT JOIN goods_receipts g ON g.delivery_id=d.id
           JOIN users creator ON creator.id=d.created_by
           LEFT JOIN users receiver ON receiver.id=g.received_by
           WHERE d.order_id=? ORDER BY d.id DESC""",
        (order_id,)
    ).fetchall()
    events=db().execute(
        """SELECT e.*,u.company AS actor_company FROM order_delivery_events e
           JOIN order_deliveries d ON d.id=e.delivery_id
           JOIN users u ON u.id=e.actor_id
           WHERE d.order_id=? ORDER BY e.id""",
        (order_id,)
    ).fetchall()
    if request.method=="POST":
        action=request.form.get("action","")
        now=datetime.now(timezone.utc).isoformat()
        if action=="create_delivery":
            if not can_create or order["status"] not in ("confirmed","in_progress"):
                abort(403)
            carrier=request.form.get("carrier","").strip()
            tracking=request.form.get("tracking_reference","").strip()
            eta_raw=request.form.get("estimated_arrival","").strip()
            try:
                eta=datetime.fromisoformat(eta_raw) if eta_raw else None
                if eta and eta.tzinfo is None:
                    eta=eta.replace(tzinfo=APP_TZ)
                if eta:
                    eta=eta.astimezone(timezone.utc)
            except ValueError:
                eta=None
                eta_raw="invalid"
            if (not 2<=len(carrier)<=100 or len(tracking)>120 or eta_raw=="invalid"
                    or (eta is not None and eta<=datetime.now(timezone.utc))):
                flash("Nama ekspedisi/armada, nomor referensi, atau estimasi tiba tidak valid. Estimasi tiba harus berada di masa depan.")
                return redirect(request.url)
            blocked_reason=first_contact_reason((carrier,tracking))
            if blocked_reason:
                record_contact_moderation("order_delivery",order_id,blocked_reason)
                flash("Kolom ekspedisi dan nomor referensi tidak boleh berisi nomor kontak, email, atau tautan pribadi.")
                return redirect(request.url)
            cur=db().execute(
                """INSERT INTO order_deliveries
                   (order_id,buyer_id,supplier_id,created_by,carrier,tracking_reference,estimated_arrival,status,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,'prepared',?,?)""",
                (order_id,order["buyer_id"],order["supplier_id"],actor["id"],carrier,tracking,
                 eta.isoformat() if eta else None,now,now)
            )
            db().execute(
                """INSERT INTO order_delivery_events
                   (delivery_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'delivery_created',NULL,'prepared',?,?)""",
                (cur.lastrowid,actor["id"],"Data pengiriman dibuat",now)
            )
            notify_company_members(order["buyer_id"],"Pengiriman order disiapkan",
                f"Supplier menyiapkan pengiriman untuk order #{order_id}.","/order/"+str(order_id)+"/delivery")
            audit("order_delivery_created","order_delivery",cur.lastrowid)
            db().commit()
            flash("Data pengiriman berhasil dicatat.")
            return redirect(request.url)
        delivery_id=request.form.get("delivery_id",type=int)
        delivery=db().execute(
            "SELECT * FROM order_deliveries WHERE id=? AND order_id=?",
            (delivery_id,order_id)
        ).fetchone() if delivery_id else None
        if not delivery:
            abort(404)
        old=delivery["status"]
        if action in ("dispatch","mark_delivered"):
            if not can_create:
                abort(403)
            new_status={"dispatch":("prepared","in_transit"),
                        "mark_delivered":("in_transit","delivered")}[action][1]
            required_old={"dispatch":"prepared","mark_delivered":"in_transit"}[action]
            if old!=required_old:
                abort(409)
            note=request.form.get("note","").strip()[:500]
            blocked_reason=contact_sharing_reason(note)
            if blocked_reason:
                record_contact_moderation("order_delivery",delivery_id,blocked_reason)
                flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke catatan pengiriman.")
                return redirect(request.url)
            changed=db().execute(
                "UPDATE order_deliveries SET status=?,updated_at=? WHERE id=? AND status=?",
                (new_status,now,delivery_id,required_old)
            )
            if changed.rowcount!=1:
                db().rollback()
                abort(409)
            db().execute(
                """INSERT INTO order_delivery_events
                   (delivery_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (delivery_id,actor["id"],"delivery_"+new_status,old,new_status,note,now)
            )
            notify_company_members(order["buyer_id"],"Status pengiriman diperbarui",
                f"Pengiriman untuk order #{order_id}: {new_status}.","/order/"+str(order_id)+"/delivery")
            audit("order_delivery_"+new_status,"order_delivery",delivery_id,note)
            db().commit()
            flash("Status pengiriman diperbarui.")
            return redirect(request.url)
        if action=="receive_goods":
            if not can_receive or old!="delivered":
                abort(403)
            receipt_status=request.form.get("receipt_status","")
            notes=request.form.get("receipt_notes","").strip()
            if receipt_status not in ("accepted","partial","rejected") or len(notes)<10 or len(notes)>2000:
                flash("Status penerimaan dan catatan minimal 10 karakter wajib diisi.")
                return redirect(request.url)
            cur=db().execute(
                """INSERT INTO goods_receipts
                   (delivery_id,order_id,buyer_id,supplier_id,received_by,receipt_status,received_at,notes,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (delivery_id,order_id,order["buyer_id"],order["supplier_id"],actor["id"],
                 receipt_status,now,notes,now)
            )
            new_status="cancelled" if receipt_status=="rejected" else "received"
            changed=db().execute(
                "UPDATE order_deliveries SET status=?,updated_at=? WHERE id=? AND status='delivered'",
                (new_status,now,delivery_id)
            )
            if changed.rowcount!=1:
                db().rollback()
                abort(409)
            db().execute(
                """INSERT INTO order_delivery_events
                   (delivery_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'goods_receipt_recorded',?,?,?,?)""",
                (delivery_id,actor["id"],old,new_status,receipt_status+": "+notes,now)
            )
            notify_company_members(order["supplier_id"],"Penerimaan barang dicatat",
                f"Buyer mencatat penerimaan untuk pengiriman order #{order_id}: {receipt_status}.","/order/"+str(order_id)+"/delivery")
            audit("goods_receipt_"+receipt_status,"order_delivery",delivery_id,notes)
            db().commit()
            flash("Penerimaan barang berhasil dicatat.")
            return redirect(request.url)
        abort(400)
    body="""<div class=card><h1>Pengiriman dan penerimaan barang</h1>
    <p><b>Order #{{order.id}}</b> · {{order.status}} · RFQ #{{order.rfq_id}}</p>
    <p><a href="{{url_for('transaction_evidence_workspace',order_id=order.id)}}">Dokumen &amp; bukti transaksi</a></p>
    <p>Data pengiriman, status perjalanan, dan goods receipt menjadi bagian dari riwayat transaksi AlatHub.</p>
    {% if can_create and order.status in ['confirmed','in_progress'] %}<h2>Tambah pengiriman</h2>
    <form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=action value=create_delivery>
    <label>Ekspedisi / armada</label><input name=carrier minlength=2 maxlength=100 required>
    <label>Nomor resi / referensi (opsional)</label><input name=tracking_reference maxlength=120>
    <label>Estimasi tiba (WIB, opsional)</label><input type=datetime-local name=estimated_arrival>
    <button>Catat pengiriman</button></form>{% endif %}
    <h2>Daftar pengiriman</h2>
    {% for d in deliveries %}<div class=card><b>Pengiriman #{{d.id}} · {{d.status|upper}}</b>
    <p>{{d.carrier}} · Referensi: {{d.tracking_reference or 'Belum tersedia'}} · Estimasi tiba: {{d.estimated_arrival or 'Belum ditentukan'}}</p>
    {% if d.receipt_status %}<p>Goods receipt: <b>{{d.receipt_status|upper}}</b> · {{d.received_at}} · {{d.receipt_notes}}</p>{% endif %}
    {% if can_create and d.status=='prepared' %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=delivery_id value="{{d.id}}"><input type=hidden name=action value=dispatch><button>Berangkatkan / kirim</button></form>
    {% elif can_create and d.status=='in_transit' %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=delivery_id value="{{d.id}}"><input type=hidden name=action value=mark_delivered><label>Catatan pengiriman</label><input name=note maxlength=500><button>Tandai tiba di lokasi</button></form>
    {% elif can_receive and d.status=='delivered' %}<form method=post><input type=hidden name=_csrf value="{{csrf}}"><input type=hidden name=delivery_id value="{{d.id}}"><input type=hidden name=action value=receive_goods><label>Hasil penerimaan</label><select name=receipt_status><option value=accepted>Diterima sesuai</option><option value=partial>Diterima sebagian / ada kekurangan</option><option value=rejected>Ditolak / tidak sesuai</option></select><label>Catatan penerimaan (min. 10 karakter)</label><textarea name=receipt_notes minlength=10 maxlength=2000 required></textarea><button>Simpan goods receipt</button></form>{% endif %}
    </div>{% else %}<p>Belum ada data pengiriman.</p>{% endfor %}
    <h2>Riwayat status pengiriman</h2><table><tr><th>Waktu</th><th>Aktivitas</th><th>Pelaku</th><th>Catatan</th></tr>
    {% for e in events %}<tr><td>{{e.created_at[:16]}}</td><td>{{e.event_type}} · {{e.from_status or '—'}} → {{e.to_status or '—'}}</td><td>{{e.actor_company}}</td><td>{{e.note}}</td></tr>{% else %}<tr><td colspan=4>Belum ada riwayat.</td></tr>{% endfor %}</table>
    <p><a href=/dashboard>Kembali ke dashboard</a></p></div>"""
    return page("Pengiriman order",body,order=order,deliveries=deliveries,events=events,
                can_create=can_create,can_receive=can_receive)

@app.route("/order/<int:order_id>/transition/<action>",methods=["POST"])
@login_required
def order_transition(order_id,action):
    order=db().execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
    if not order: abort(404)
    actor=current_user()
    buyer_side=same_company_member(order["buyer_id"])
    supplier_side=same_company_member(order["supplier_id"])
    if not company_permission("manage_order") or not (buyer_side or supplier_side):
        abort(403)
    old=order["status"]
    new=None
    if actor["role"]=="supplier" and supplier_side:
        allowed={
            ("awaiting_supplier_confirmation","confirm"):"confirmed",
            ("awaiting_supplier_confirmation","decline"):"declined",
            ("confirmed","start"):"in_progress",
            ("in_progress","complete"):"completed",
        }
        new=allowed.get((old,action))
    elif actor["role"]=="buyer" and buyer_side:
        if action=="cancel" and old in ("awaiting_supplier_confirmation","confirmed"):
            new="cancelled"
    if not new: abort(403)
    transition_note=request.form.get("reason","").strip()[:500]
    if new=="cancelled" and len(transition_note)<20:
        flash("Alasan pembatalan minimal 20 karakter.")
        return redirect(url_for("dashboard"))
    blocked_reason=contact_sharing_reason(transition_note) if transition_note else None
    if blocked_reason:
        record_contact_moderation("order",order_id,blocked_reason)
        flash("Informasi kontak pribadi atau tautan eksternal tidak boleh dimasukkan ke catatan perubahan order.")
        return redirect(url_for("dashboard"))
    if new=="completed":
        delivery_stats=db().execute(
            """SELECT COUNT(*) AS active_deliveries,
                      SUM(CASE WHEN d.status='received' AND g.receipt_status IN ('accepted','partial') THEN 1 ELSE 0 END) AS accepted_deliveries,
                      SUM(CASE WHEN d.status NOT IN ('received','cancelled') THEN 1 ELSE 0 END) AS pending_deliveries
               FROM order_deliveries d LEFT JOIN goods_receipts g ON g.delivery_id=d.id
               WHERE d.order_id=? AND d.status<>'cancelled'""",
            (order_id,)
        ).fetchone()
        if (not delivery_stats or delivery_stats["active_deliveries"]==0
                or delivery_stats["accepted_deliveries"]!=delivery_stats["active_deliveries"]
                or delivery_stats["pending_deliveries"]>0):
            flash("Order belum dapat diselesaikan. Pastikan setiap pengiriman aktif sudah tiba dan goods receipt buyer telah dicatat.")
            return redirect(url_for("dashboard"))
    if new=="cancelled":
        active_dispute=db().execute("SELECT id FROM order_disputes WHERE order_id=? AND status IN ('open','investigating')",(order_id,)).fetchone()
        if active_dispute:
            flash("Order memiliki sengketa aktif. Pembatalan harus melalui penanganan admin.")
            return redirect(url_for("dashboard"))
    now=datetime.now(timezone.utc).isoformat()
    changed=db().execute("UPDATE orders SET status=?,updated_at=? WHERE id=? AND status=?",(new,now,order_id,old))
    if changed.rowcount!=1:
        db().rollback()
        abort(409)
    if new=="confirmed":
        db().execute("UPDATE quotes SET status='rejected' WHERE rfq_id=? AND id<>? AND status='submitted'",(order["rfq_id"],order["quote_id"]))
    if new=="completed":
        existing_accrual=db().execute("SELECT id FROM commission_accruals WHERE order_id=?",(order_id,)).fetchone()
        if not existing_accrual:
            snap=db().execute("SELECT * FROM order_commission_snapshots WHERE order_id=?",(order_id,)).fetchone()
            if snap and snap["rate_bps"]>0 and snap["currency"]=="IDR":
                from decimal import Decimal, ROUND_HALF_UP
                basis=Decimal(str(snap["quoted_price"])).quantize(Decimal("1"),rounding=ROUND_HALF_UP)
                amount=(basis*Decimal(snap["rate_bps"])/Decimal(10000)).quantize(Decimal("1"),rounding=ROUND_HALF_UP)
                db().execute("""INSERT INTO commission_accruals
                    (order_id,supplier_id,currency,basis_amount,rate_bps,commission_amount,status,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,'pending_review',?,?)""",
                    (order_id,order["supplier_id"],"IDR",int(basis),snap["rate_bps"],int(amount),now,now))
                notify_admins=db().execute("SELECT id FROM users WHERE role='admin' AND active=1").fetchall()
                for admin_row in notify_admins:
                    notify_user(admin_row["id"],"Akrual komisi perlu ditinjau",
                        f"Order #{order_id} selesai. Akrual indikatif IDR {int(amount)} menunggu pemeriksaan admin.",
                        "/admin/commission/accruals")
    elif new=="declined":
        db().execute("UPDATE quotes SET status='declined' WHERE id=? AND status='accepted'",(order["quote_id"],))
        db().execute("UPDATE rfqs SET status='open' WHERE id=?",(order["rfq_id"],))
    elif new=="cancelled":
        db().execute("UPDATE quotes SET status='rejected' WHERE id=? AND status='accepted'",(order["quote_id"],))
        db().execute("UPDATE rfqs SET status='cancelled' WHERE id=?",(order["rfq_id"],))
    db().execute("INSERT INTO order_events(order_id,actor_id,from_status,to_status,note,created_at) VALUES(?,?,?,?,?,?)",
                 (order_id,actor["id"],old,new,transition_note or "Perubahan status oleh pengguna",now))
    counterpart=order["buyer_id"] if actor["role"]=="supplier" else order["supplier_id"]
    labels={"confirmed":"Order dikonfirmasi pemasok","declined":"Pemasok menolak order; RFQ dibuka kembali","in_progress":"Pekerjaan dimulai","completed":"Pekerjaan ditandai selesai","cancelled":"Order dibatalkan buyer"}
    notify_company_members(counterpart,labels.get(new,"Status order berubah"),f"Order #{order_id}: {old} → {new}.","/dashboard")
    audit("order_"+new,"order",order_id)
    db().commit()
    flash("Status order diperbarui.")
    return redirect(url_for("dashboard"))

@app.route("/admin/listing/<int:listing_id>/<action>",methods=["POST"])
@role_required("admin")
def moderate_listing(listing_id,action):
    if action not in ("approved","rejected","inactive"):
        abort(404)
    listing=db().execute(
        "SELECT supplier_id,title,moderation_note,status FROM listings WHERE id=?",
        (listing_id,)
    ).fetchone()
    if not listing:
        abort(404)
    allowed_previous={
        "approved":("pending","inactive","rejected"),
        "rejected":("pending",),
        "inactive":("approved",),
    }
    if listing["status"] not in allowed_previous[action]:
        abort(409,"Status listing sudah berubah. Muat ulang dashboard.")
    reason=request.form.get("reason","").strip()[:500]
    if action in ("rejected","inactive") and len(reason)<10:
        flash("Alasan penolakan atau penonaktifan wajib diisi minimal 10 karakter.")
        return redirect(url_for("dashboard"))
    note=reason if action in ("rejected","inactive") else ""
    changed=db().execute(
        "UPDATE listings SET status=?,moderation_note=? WHERE id=? AND status=?",
        (action,note,listing_id,listing["status"])
    )
    if changed.rowcount!=1:
        db().rollback()
        abort(409,"Listing telah dimoderasi oleh admin lain. Muat ulang dashboard.")
    message=f"Listing {listing['title']} sekarang berstatus {action}."
    if action in ("rejected","inactive"):
        message+=f" Alasan: {reason}"
    notify_user(listing["supplier_id"],"Status listing diperbarui",message,"/dashboard")
    audit("listing_"+action,"listing",listing_id,reason)
    db().commit()
    flash("Status listing diperbarui.")
    return redirect(url_for("dashboard"))

@app.route("/admin/user/<int:user_id>/toggle",methods=["POST"])
@role_required("admin")
def toggle_user(user_id):
    if user_id==current_user()["id"]:
        abort(400)
    target=db().execute(
        "SELECT id,company,role,active FROM users WHERE id=? AND role<>'admin'",
        (user_id,)
    ).fetchone()
    if not target:
        abort(404)
    reason=request.form.get("reason","").strip()[:500]
    if len(reason)<10:
        flash("Alasan perubahan status akun wajib diisi minimal 10 karakter.")
        return redirect(url_for("dashboard"))
    previous_active=int(target["active"])
    new_active=0 if previous_active else 1
    changed=db().execute(
        "UPDATE users SET active=? WHERE id=? AND role<>'admin' AND active=?",
        (new_active,user_id,previous_active)
    )
    # Conditional update prevents concurrent admins from overwriting one another.
    if changed.rowcount!=1:
        db().rollback()
        abort(409,"Status akun telah diubah oleh admin lain. Muat ulang dashboard.")
    action="account_activated" if new_active else "account_deactivated"
    status_label="diaktifkan kembali" if new_active else "dinonaktifkan"
    audit(action,"user",user_id,reason)
    notify_user(
        user_id,
        "Status akun diperbarui",
        f"Akun perusahaan {target['company']} {status_label} oleh admin. Alasan: {reason}",
        "/dashboard" if new_active else "/login"
    )
    db().commit()
    flash(f"Akun {target['company']} berhasil {status_label}.")
    return redirect(url_for("dashboard"))

@app.post("/admin/supplier-plan/<int:supplier_id>")
@role_required("admin")
def admin_supplier_plan(supplier_id):
    plan=request.form.get("plan_code","")
    if plan not in ("starter","growth","enterprise"):
        flash("Paket supplier tidak valid.")
        return redirect(url_for("dashboard"))
    supplier=db().execute("SELECT id,role FROM users WHERE id=? AND role='supplier'",(supplier_id,)).fetchone()
    if not supplier: abort(404)
    note=request.form.get("note","").strip()[:300]
    if len(note)<10:
        flash("Alasan perubahan paket wajib diisi minimal 10 karakter.")
        return redirect(url_for("dashboard"))
    db().execute("""INSERT INTO supplier_plan_assignments(supplier_id,plan_code,changed_by,changed_at,note)
        VALUES(?,?,?,?,?) ON CONFLICT(supplier_id) DO UPDATE SET plan_code=excluded.plan_code,
        changed_by=excluded.changed_by,changed_at=excluded.changed_at,note=excluded.note""",
        (supplier_id,plan,current_user()["id"],datetime.now(timezone.utc).isoformat(),note))
    audit("supplier_plan_changed","supplier",supplier_id,plan+" "+note)
    notify_user(supplier_id,"Paket supplier diperbarui","Paket akun Anda sekarang: "+plan.title()+".","/dashboard")
    db().commit()
    flash("Paket supplier diperbarui. Ini penetapan manual admin, bukan bukti pembayaran.")
    return redirect(url_for("dashboard"))

@app.route("/billing/invoices")
@role_required("supplier")
def supplier_invoices():
    if not company_permission("manage_finance","supplier"):
        abort(403)
    supplier_ids=company_member_ids("supplier")
    supplier_marks=",".join("?" for _ in supplier_ids)
    invoices=db().execute("""SELECT i.id,i.invoice_number,i.invoice_type,i.status,i.currency,
        i.subtotal_amount,i.tax_amount,i.total_amount,i.snapshot_json,i.issued_at,i.due_at,
        i.created_at,i.updated_at,COALESCE(SUM(p.amount),0)-COALESCE(SUM(r.amount),0) AS paid_amount
        FROM billing_invoices i LEFT JOIN billing_payments p ON p.invoice_id=i.id
        LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id
        WHERE i.supplier_id IN ({}) GROUP BY i.id ORDER BY i.id DESC LIMIT 100""".format(supplier_marks),
        supplier_ids).fetchall()
    payments=db().execute("""SELECT p.invoice_id,p.amount,p.payment_method,p.external_reference,
        p.received_at,p.note,i.invoice_number,r.amount AS reversed_amount,r.reason AS reversal_reason
        FROM billing_payments p JOIN billing_invoices i ON i.id=p.invoice_id
        LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id
        WHERE i.supplier_id IN ({}) ORDER BY p.id DESC LIMIT 250""".format(supplier_marks),supplier_ids).fetchall()
    body="""<h1>Invoice perusahaan</h1><p class=muted>Daftar dan riwayat ini hanya menampilkan invoice milik perusahaan Anda. Pembayaran dicatat manual oleh admin; status ini bukan konfirmasi langsung dari bank atau payment gateway.</p>
    <table><tr><th>Nomor</th><th>Jenis</th><th>Total</th><th>Dibayar</th><th>Sisa</th><th>Status</th><th>Terbit</th><th>Jatuh tempo</th></tr>
    {% for i in invoices %}<tr><td>{{i.invoice_number}}</td><td>{{i.invoice_type}}</td><td>Rp {{'{:,.0f}'.format(i.total_amount)}}</td><td>Rp {{'{:,.0f}'.format(i.paid_amount)}}</td><td>Rp {{'{:,.0f}'.format([i.total_amount-i.paid_amount,0]|max)}}</td><td>{{i.status}}</td><td>{{(i.issued_at or '—')[:16]}}</td><td>{{(i.due_at or '—')[:16]}}</td></tr>{% else %}<tr><td colspan=8>Belum ada invoice untuk perusahaan Anda.</td></tr>{% endfor %}</table>
    <h2>Riwayat pembayaran</h2><table><tr><th>Invoice</th><th>Waktu diterima</th><th>Nominal</th><th>Metode</th><th>Referensi</th><th>Status transaksi</th><th>Catatan</th></tr>
    {% for p in payments %}<tr><td>{{p.invoice_number}}</td><td>{{p.received_at[:16]}} UTC</td><td>Rp {{'{:,.0f}'.format(p.amount)}}</td><td>{{p.payment_method}}</td><td>{{p.external_reference}}</td><td>{% if p.reversed_amount %}<b>Dikoreksi penuh</b>: {{p.reversal_reason}}{% else %}Aktif{% endif %}</td><td>{{p.note or '—'}}</td></tr>{% else %}<tr><td colspan=6>Belum ada pembayaran yang tercatat.</td></tr>{% endfor %}</table>"""
    return page("Invoice perusahaan",body,invoices=invoices,payments=payments)

@app.route("/admin/billing", methods=["GET","POST"])
@role_required("admin")
def admin_billing():
    conn=db()
    if request.method=="POST" and request.form.get("action")=="reverse_payment":
        try:
            payment_id=int(request.form.get("payment_id",""))
        except (TypeError,ValueError):
            abort(400)
        reason=request.form.get("reversal_reason","").strip()[:500]
        if len(reason)<10:
            flash("Alasan koreksi wajib diisi minimal 10 karakter.")
            return redirect(url_for("admin_billing"))
        # Resolve the invoice first, then serialize every balance-changing
        # operation on that invoice. PostgreSQL uses a row lock; SQLite starts
        # an immediate write transaction before reading the balance.
        payment_ref=conn.execute(
            "SELECT invoice_id FROM billing_payments WHERE id=?",(payment_id,)
        ).fetchone()
        if not payment_ref: abort(404)
        if app.config.get("DATABASE_BACKEND")=="postgresql":
            conn.execute("SELECT id FROM billing_invoices WHERE id=? FOR UPDATE",
                (payment_ref["invoice_id"],)).fetchone()
        elif not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        payment=conn.execute("""SELECT p.*,i.status,i.total_amount,i.supplier_id,i.invoice_number
            FROM billing_payments p JOIN billing_invoices i ON i.id=p.invoice_id WHERE p.id=?""",
            (payment_id,)).fetchone()
        if not payment: abort(404)
        if conn.execute("SELECT 1 FROM billing_payment_reversals WHERE payment_id=?",(payment_id,)).fetchone():
            flash("Pembayaran ini sudah pernah dikoreksi; reversal ganda ditolak.")
            return redirect(url_for("admin_billing"))
        now=datetime.now(timezone.utc).isoformat()
        try:
            conn.execute("""INSERT INTO billing_payment_reversals
                (payment_id,invoice_id,amount,reason,reversed_by,reversed_at,created_at)
                VALUES(?,?,?,?,?,?,?)""",
                (payment_id,payment["invoice_id"],payment["amount"],reason,current_user()["id"],now,now))
        except sqlite3.IntegrityError:
            conn.rollback()
            flash("Pembayaran sudah dikoreksi oleh proses lain.")
            return redirect(url_for("admin_billing"))
        net_paid=conn.execute("""SELECT COALESCE(SUM(p.amount),0)-COALESCE(SUM(r.amount),0)
            FROM billing_payments p LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id
            WHERE p.invoice_id=?""",(payment["invoice_id"],)).fetchone()[0]
        new_status="paid" if net_paid>=payment["total_amount"] else ("partially_paid" if net_paid>0 else "issued")
        updated=conn.execute("""UPDATE billing_invoices SET status=?,updated_at=?
            WHERE id=? AND status IN ('issued','partially_paid','overdue','paid')""",
            (new_status,now,payment["invoice_id"])).rowcount
        if updated!=1:
            conn.rollback()
            flash("Status invoice berubah; koreksi dibatalkan. Muat ulang halaman.")
            return redirect(url_for("admin_billing"))
        conn.execute("""INSERT INTO billing_invoice_events
            (invoice_id,actor_id,from_status,to_status,source,external_reference,note,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (payment["invoice_id"],current_user()["id"],payment["status"],new_status,
             "payment_reversal",payment["external_reference"],
             f"Koreksi penuh pembayaran IDR {payment['amount']}. Alasan: {reason}. Sisa pembayaran bersih IDR {net_paid}.",now))
        audit("billing_payment_reversed","billing_payment",payment_id,reason)
        notify_user(payment["supplier_id"],"Koreksi pembayaran invoice",
            f"Pembayaran {payment['external_reference']} pada invoice {payment['invoice_number']} dikoreksi penuh. Status invoice: {new_status}. Hubungi admin untuk rincian.",
            "/billing/invoices")
        conn.commit()
        flash("Koreksi pembayaran dicatat sebagai reversal penuh. Catatan asli tetap tersimpan.")
        return redirect(url_for("admin_billing"))
    if request.method=="POST" and request.form.get("action")=="record_payment":
        try:
            invoice_id=int(request.form.get("invoice_id",""))
            amount=int(request.form.get("amount",""))
        except (TypeError,ValueError):
            abort(400)
        method=request.form.get("payment_method","")
        reference=request.form.get("external_reference","").strip()
        note=request.form.get("payment_note","").strip()[:500]
        if amount<=0 or method not in ("bank_transfer","cash","other") or len(reference)<4 or len(reference)>120:
            flash("Nominal, metode, atau referensi pembayaran tidak valid.")
            return redirect(url_for("admin_billing"))
        # Serialize payment postings by invoice so two distinct references
        # cannot both spend the same outstanding balance.
        if app.config.get("DATABASE_BACKEND")=="postgresql":
            conn.execute("SELECT id FROM billing_invoices WHERE id=? FOR UPDATE",
                (invoice_id,)).fetchone()
        elif not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        invoice=conn.execute("SELECT * FROM billing_invoices WHERE id=?",(invoice_id,)).fetchone()
        if not invoice: abort(404)
        if invoice["status"] not in ("issued","partially_paid","overdue"):
            flash("Pembayaran hanya dapat dicatat untuk invoice yang sudah diterbitkan dan belum lunas.")
            return redirect(url_for("admin_billing"))
        paid=conn.execute("""SELECT COALESCE(SUM(p.amount),0)-COALESCE(SUM(r.amount),0) FROM billing_payments p LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id WHERE p.invoice_id=?""",(invoice_id,)).fetchone()[0]
        outstanding=invoice["total_amount"]-paid
        if amount>outstanding:
            flash("Nominal pembayaran melebihi sisa tagihan.")
            return redirect(url_for("admin_billing"))
        now=datetime.now(timezone.utc).isoformat()
        try:
            conn.execute("""INSERT INTO billing_payments
                (invoice_id,amount,payment_method,external_reference,received_at,recorded_by,note,created_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                (invoice_id,amount,method,reference,now,current_user()["id"],note,now))
        except sqlite3.IntegrityError:
            conn.rollback()
            flash("Referensi pembayaran ini sudah pernah dicatat untuk invoice tersebut.")
            return redirect(url_for("admin_billing"))
        new_paid=paid+amount
        new_status="paid" if new_paid==invoice["total_amount"] else "partially_paid"
        updated=conn.execute("""UPDATE billing_invoices SET status=?,external_payment_reference=?,updated_at=?
            WHERE id=? AND status IN ('issued','partially_paid','overdue')""",
            (new_status,reference,now,invoice_id)).rowcount
        if updated!=1:
            conn.rollback()
            flash("Status invoice berubah bersamaan. Pembayaran tidak dicatat; muat ulang halaman.")
            return redirect(url_for("admin_billing"))
        conn.execute("""INSERT INTO billing_invoice_events
            (invoice_id,actor_id,from_status,to_status,source,external_reference,note,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (invoice_id,current_user()["id"],invoice["status"],new_status,"manual_payment",reference,
             f"Pembayaran IDR {amount}; akumulasi IDR {new_paid}/{invoice['total_amount']}. {note}",now))
        audit("billing_payment_recorded","billing_invoice",invoice_id,f"{amount} IDR; ref={reference}")
        notify_user(invoice["supplier_id"],"Pembayaran invoice diperbarui",
            f"Pembayaran IDR {amount:,} tercatat untuk {invoice['invoice_number']}. Status: {new_status}.",
            "/billing/invoices")
        conn.commit()
        flash("Pembayaran berhasil dicatat secara manual. Ini bukan konfirmasi dari payment gateway.")
        return redirect(url_for("admin_billing"))
    if request.method=="POST" and request.form.get("action")=="issue_draft":
        try:
            invoice_id=int(request.form.get("invoice_id",""))
            due_days=int(request.form.get("due_days","14"))
        except (TypeError,ValueError):
            abort(400)
        if not 1<=due_days<=90:
            flash("Jatuh tempo harus antara 1 sampai 90 hari.")
            return redirect(url_for("admin_billing"))
        invoice=conn.execute("SELECT * FROM billing_invoices WHERE id=?",(invoice_id,)).fetchone()
        if not invoice: abort(404)
        if invoice["status"]!="draft":
            flash("Hanya draft yang dapat diterbitkan; status invoice tidak diubah.")
            return redirect(url_for("admin_billing"))
        now_dt=datetime.now(timezone.utc)
        now=now_dt.isoformat()
        due=(now_dt+timedelta(days=due_days)).isoformat()
        final_number="INV-"+now_dt.strftime("%Y%m%d")+"-"+secrets.token_hex(4).upper()
        snapshot=json.loads(invoice["snapshot_json"] or "{}")
        snapshot.update({
            "invoice_number":final_number,
            "issued_by":current_user()["id"],
            "issued_at":now,
            "due_at":due,
            "commercial_status":"issued",
            "tax_invoice_note":"Dokumen tagihan komersial AlatHub; bukan Faktur Pajak."
        })
        updated=conn.execute("""UPDATE billing_invoices
            SET invoice_number=?,status='issued',issued_at=?,due_at=?,snapshot_json=?,updated_at=?
            WHERE id=? AND status='draft'""",
            (final_number,now,due,json.dumps(snapshot,ensure_ascii=False),now,invoice_id)).rowcount
        if updated!=1:
            conn.rollback()
            flash("Draft berubah atau penerbitan tidak berhasil. Muat ulang daftar invoice.")
            return redirect(url_for("admin_billing"))
        conn.execute("""INSERT INTO billing_invoice_events
            (invoice_id,actor_id,from_status,to_status,source,note,created_at)
            VALUES(?,?,'draft','issued','admin_manual',?,?)""",
            (invoice_id,current_user()["id"],f"Invoice diterbitkan; jatuh tempo {due_days} hari.",now))
        audit("billing_invoice_issued","billing_invoice",invoice_id,final_number)
        notify_user(invoice["supplier_id"],"Invoice diterbitkan",f"Invoice {final_number} telah diterbitkan dengan jatuh tempo {due_days} hari. Periksa rincian pada dashboard invoice.","/billing/invoices")
        conn.commit()
        flash("Invoice komersial diterbitkan. Dokumen ini bukan Faktur Pajak.")
        return redirect(url_for("admin_billing"))
    if request.method=="POST" and request.form.get("action")=="void_draft":
        try:
            invoice_id=int(request.form.get("invoice_id",""))
        except (TypeError,ValueError):
            abort(400)
        invoice=conn.execute("SELECT * FROM billing_invoices WHERE id=?",(invoice_id,)).fetchone()
        if not invoice: abort(404)
        if invoice["status"]!="draft":
            flash("Hanya draft yang dapat dibatalkan; status invoice tidak diubah.")
            return redirect(url_for("admin_billing"))
        now=datetime.now(timezone.utc).isoformat()
        updated=conn.execute("UPDATE billing_invoices SET status='void',updated_at=? WHERE id=? AND status='draft'",(now,invoice_id)).rowcount
        if updated!=1:
            conn.rollback()
            flash("Status draft sudah berubah atau pembatalan tidak berhasil. Muat ulang daftar invoice.")
            return redirect(url_for("admin_billing"))
        conn.execute("""INSERT INTO billing_invoice_events
            (invoice_id,actor_id,from_status,to_status,source,note,created_at)
            VALUES(?,?,'draft','void','admin_manual','Draft dibatalkan oleh admin',?)""",
            (invoice_id,current_user()["id"],now))
        audit("billing_draft_voided","billing_invoice",invoice_id,invoice["invoice_number"])
        notify_user(invoice["supplier_id"],"Draft invoice dibatalkan",f"Draft {invoice['invoice_number']} telah dibatalkan dan bukan tagihan yang harus dibayar.","/billing/invoices")
        conn.commit()
        flash("Draft invoice dibatalkan. Riwayat perubahan disimpan.")
        return redirect(url_for("admin_billing"))
    if request.method=="POST":
        supplier_id=request.form.get("supplier_id","").strip()
        invoice_type=request.form.get("invoice_type","")
        description=request.form.get("description","").strip()
        try:
            supplier_id=int(supplier_id)
            subtotal=int(request.form.get("subtotal_amount",""))
            tax=int(request.form.get("tax_amount","0"))
        except (TypeError,ValueError):
            flash("Supplier dan nominal invoice harus berupa angka yang valid.")
            return redirect(url_for("admin_billing"))
        if invoice_type not in ("supplier_plan","verification_service") or subtotal<0 or tax<0 or subtotal+tax<=0 or len(description)<8 or len(description)>500:
            flash("Jenis invoice, nominal, atau uraian tidak valid. Invoice harus bernilai lebih dari nol.")
            return redirect(url_for("admin_billing"))
        supplier=conn.execute("SELECT id FROM users WHERE id=? AND role='supplier' AND active=1",(supplier_id,)).fetchone()
        if not supplier: abort(404)
        now=datetime.now(timezone.utc).isoformat()
        invoice_number="DRAFT-"+datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")+"-"+secrets.token_hex(3).upper()
        snapshot={"description":description,"created_by":current_user()["id"],"commercial_status":"draft","tax_review_required":True}
        cur=conn.execute("""INSERT INTO billing_invoices
            (invoice_number,supplier_id,invoice_type,status,currency,subtotal_amount,tax_amount,total_amount,snapshot_json,created_at,updated_at)
            VALUES(?,?,?,'draft','IDR',?,?,?,?,?,?)""",
            (invoice_number,supplier_id,invoice_type,subtotal,tax,subtotal+tax,json.dumps(snapshot,ensure_ascii=False),now,now))
        invoice_id=cur.lastrowid
        conn.execute("""INSERT INTO billing_invoice_events
            (invoice_id,actor_id,from_status,to_status,source,note,created_at)
            VALUES(?,?,NULL,'draft','admin_manual','Draft invoice dibuat',?)""",
            (invoice_id,current_user()["id"],now))
        audit("billing_invoice_drafted","billing_invoice",invoice_id,invoice_number)
        notify_user(supplier_id,"Draft invoice dibuat",f"AlatHub membuat draft invoice {invoice_number}. Invoice belum diterbitkan dan belum menjadi tagihan jatuh tempo.","/billing/invoices")
        conn.commit()
        flash("Draft invoice berhasil dibuat. Periksa ketentuan pajak dan identitas sebelum penerbitan.")
        return redirect(url_for("admin_billing"))
    invoices=conn.execute("""SELECT i.*,u.company,u.email,
        COALESCE(SUM(p.amount),0)-COALESCE(SUM(r.amount),0) AS paid_amount
        FROM billing_invoices i JOIN users u ON u.id=i.supplier_id
        LEFT JOIN billing_payments p ON p.invoice_id=i.id
        LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id
        GROUP BY i.id ORDER BY i.id DESC LIMIT 200""").fetchall()
    suppliers=conn.execute("SELECT id,company,email FROM users WHERE role='supplier' AND active=1 ORDER BY company").fetchall()
    events=conn.execute("""SELECT e.*,i.invoice_number FROM billing_invoice_events e
        JOIN billing_invoices i ON i.id=e.invoice_id ORDER BY e.id DESC LIMIT 100""").fetchall()
    payment_rows=conn.execute("""SELECT p.*,i.invoice_number,u.company,
        r.id AS reversal_id,r.reason AS reversal_reason
        FROM billing_payments p JOIN billing_invoices i ON i.id=p.invoice_id
        JOIN users u ON u.id=i.supplier_id
        LEFT JOIN billing_payment_reversals r ON r.payment_id=p.id
        ORDER BY p.id DESC LIMIT 200""").fetchall()
    receivables=conn.execute("""SELECT
        COALESCE(SUM(CASE WHEN i.status IN ('issued','partially_paid','overdue') THEN i.total_amount-COALESCE(p.paid,0) ELSE 0 END),0) AS outstanding,
        COALESCE(SUM(CASE WHEN i.status='paid' THEN i.total_amount ELSE 0 END),0) AS settled,
        COALESCE(SUM(CASE WHEN i.status='draft' THEN 1 ELSE 0 END),0) AS draft_count,
        COALESCE(SUM(CASE WHEN i.status IN ('issued','partially_paid','overdue') AND i.due_at IS NOT NULL AND i.due_at< ? THEN i.total_amount-COALESCE(p.paid,0) ELSE 0 END),0) AS overdue
        FROM billing_invoices i LEFT JOIN
        (SELECT bp.invoice_id,SUM(bp.amount)-COALESCE(SUM(br.amount),0) AS paid
         FROM billing_payments bp LEFT JOIN billing_payment_reversals br ON br.payment_id=bp.id
         GROUP BY bp.invoice_id) p ON p.invoice_id=i.id""",
        (datetime.now(timezone.utc).isoformat(),)).fetchone()
    body="""<h1>Administrasi invoice</h1>
    <div class=grid>
      <div class=card><small>Total piutang terbuka</small><h2>Rp {{'{:,.0f}'.format(receivables.outstanding)}}</h2></div>
      <div class=card><small>Total invoice lunas</small><h2>Rp {{'{:,.0f}'.format(receivables.settled)}}</h2></div>
      <div class=card><small>Piutang lewat jatuh tempo</small><h2>Rp {{'{:,.0f}'.format(receivables.overdue)}}</h2></div>
      <div class=card><small>Draft menunggu penerbitan</small><h2>{{receivables.draft_count}}</h2></div>
    </div>
    <div class=card><h2>Buat draft invoice supplier</h2><p class=muted>Fitur ini hanya membuat draft internal. Tidak menerbitkan faktur pajak, tidak menagih, dan tidak menerima pembayaran.</p>
    <form method=post><input type=hidden name=_csrf value='{{csrf}}'>
    <label>Supplier</label><select name=supplier_id required><option value=''>Pilih supplier</option>{% for s in suppliers %}<option value={{s.id}}>{{s.company}} · {{s.email}}</option>{% endfor %}</select>
    <label>Jenis</label><select name=invoice_type required><option value=supplier_plan>Paket supplier</option><option value=verification_service>Layanan verifikasi</option></select>
    <label>Uraian (8–500 karakter)</label><textarea name=description minlength=8 maxlength=500 required></textarea>
    <label>Subtotal (IDR)</label><input type=number name=subtotal_amount min=0 step=1 required>
    <label>Pajak (IDR; isi setelah ditinjau)</label><input type=number name=tax_amount min=0 step=1 value=0 required>
    <button>Buat draft</button></form></div>
    <h2>Daftar invoice</h2><table><tr><th>Nomor</th><th>Supplier</th><th>Jenis</th><th>Total</th><th>Dibayar</th><th>Sisa</th><th>Status</th><th>Dibuat</th></tr>
    {% for i in invoices %}<tr><td>{{i.invoice_number}}</td><td>{{i.company}}<br><small>{{i.email}}</small></td><td>{{i.invoice_type}}</td><td>Rp {{'{:,.0f}'.format(i.total_amount)}}</td><td>Rp {{'{:,.0f}'.format(i.paid_amount)}}</td><td>Rp {{'{:,.0f}'.format([i.total_amount-i.paid_amount,0]|max)}}</td><td>{{i.status}}</td><td>{{i.created_at[:16]}} UTC</td><td>{% if i.status in ('issued','partially_paid','overdue') %}<form method=post class=inline><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=action value=record_payment><input type=hidden name=invoice_id value={{i.id}}><label>Nominal pembayaran (IDR)</label><input type=number name=amount min=1 step=1 required><label>Metode</label><select name=payment_method><option value=bank_transfer>Transfer bank</option><option value=cash>Tunai</option><option value=other>Lainnya</option></select><label>Referensi unik</label><input name=external_reference minlength=4 maxlength=120 required><label>Catatan</label><input name=payment_note maxlength=500><button>Catat pembayaran</button></form>{% elif i.status=='draft' %}<form method=post class=inline><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=action value=issue_draft><input type=hidden name=invoice_id value={{i.id}}><label>Jatuh tempo (hari)</label><input type=number name=due_days min=1 max=90 value=14 required><button>Terbitkan</button></form><form method=post><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=action value=void_draft><input type=hidden name=invoice_id value={{i.id}}><button class=danger>Batalkan draft</button></form>{% else %}—{% endif %}</td></tr>{% else %}<tr><td colspan=6>Belum ada invoice.</td></tr>{% endfor %}</table>
    <h2>Riwayat pembayaran dan koreksi</h2><table><tr><th>Invoice</th><th>Supplier</th><th>Referensi</th><th>Nominal</th><th>Status</th><th>Koreksi</th></tr>
    {% for p in payment_rows %}<tr><td>{{p.invoice_number}}</td><td>{{p.company}}</td><td>{{p.external_reference}}</td><td>Rp {{'{:,.0f}'.format(p.amount)}}</td><td>{{p.payment_method}}</td><td>{% if p.reversal_id %}Dikoreksi: {{p.reversal_reason}}{% else %}<form method=post><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=action value=reverse_payment><input type=hidden name=payment_id value={{p.id}}><input name=reversal_reason minlength=10 maxlength=500 placeholder="Alasan koreksi wajib" required><button class=danger>Koreksi penuh</button></form>{% endif %}</td></tr>{% else %}<tr><td colspan=6>Belum ada pembayaran.</td></tr>{% endfor %}</table>
    <h2>Riwayat perubahan</h2><table><tr><th>Invoice</th><th>Perubahan</th><th>Sumber</th><th>Waktu</th></tr>{% for e in events %}<tr><td>{{e.invoice_number}}</td><td>{{e.from_status or '—'}} → {{e.to_status}}</td><td>{{e.source}}</td><td>{{e.created_at[:16]}} UTC</td></tr>{% else %}<tr><td colspan=4>Belum ada riwayat.</td></tr>{% endfor %}</table>"""
    return page("Administrasi invoice",body,invoices=invoices,suppliers=suppliers,events=events,receivables=receivables,payment_rows=payment_rows)

@app.route("/notifications")
@login_required
def notifications():
    rows=db().execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100",(current_user()["id"],)).fetchall()
    body="""<h1>Notifikasi</h1><div class=grid>{% for n in rows %}<div class=card><b>{{n.title}}</b><p>{{n.message}}</p><small>{{n.created_at[:16]}} UTC · {{'Sudah dibaca' if n.read_at else 'Belum dibaca'}}</small><p><a href="{{n.link}}">Buka terkait</a></p>{% if not n.read_at %}<form method=post action=/notifications/{{n.id}}/read><input type=hidden name=_csrf value='{{csrf}}'><button>Tandai dibaca</button></form>{% endif %}</div>{% else %}<p>Belum ada notifikasi.</p>{% endfor %}</div>"""
    return page("Notifikasi",body,rows=rows)

@app.post("/notifications/<int:notification_id>/read")
@login_required
def notification_read(notification_id):
    cur=db().execute("UPDATE notifications SET read_at=? WHERE id=? AND user_id=? AND read_at IS NULL",
                     (datetime.now(timezone.utc).isoformat(),notification_id,current_user()["id"]))
    if not cur.rowcount: abort(404)
    db().commit()
    return redirect(url_for("notifications"))

@app.post("/listing/<int:listing_id>/report")
@login_required
def report_listing(listing_id):
    listing=db().execute("SELECT id,supplier_id,title,status FROM listings WHERE id=?",(listing_id,)).fetchone()
    if not listing or listing["status"]!="approved": abort(404)
    if listing["supplier_id"]==current_user()["id"]: abort(403)
    category=request.form.get("category","").strip()
    description=request.form.get("description","").strip()
    allowed={"misleading","fraud_suspected","incorrect_info","prohibited","other"}
    if category not in allowed or len(description)<20 or len(description)>2000:
        flash("Pilih kategori dan jelaskan laporan 20–2.000 karakter.")
        return redirect(url_for("listing_detail",listing_id=listing_id))
    pending=db().execute("SELECT id FROM listing_reports WHERE listing_id=? AND reporter_id=? AND status='pending'",(listing_id,current_user()["id"])).fetchone()
    if pending:
        flash("Laporan Anda untuk listing ini masih ditinjau.")
        return redirect(url_for("listing_detail",listing_id=listing_id))
    cur=db().execute("""INSERT INTO listing_reports(listing_id,reporter_id,category,description,created_at)
        VALUES(?,?,?,?,?)""",(listing_id,current_user()["id"],category,description,datetime.now(timezone.utc).isoformat()))
    report_id=cur.lastrowid
    admins=db().execute("SELECT id FROM users WHERE role='admin' AND active=1").fetchall()
    for admin in admins:
        notify_user(admin["id"],"Laporan listing baru",f"Laporan #{report_id} untuk listing {listing['title']}.","/admin/reports")
    audit("listing_report_created","listing_report",report_id,category)
    db().commit()
    flash("Laporan dikirim kepada tim moderasi.")
    return redirect(url_for("listing_detail",listing_id=listing_id))

@app.route("/admin/reports",methods=["GET","POST"])
@role_required("admin")
def admin_reports():
    if request.method=="POST":
        report_id=request.form.get("report_id",type=int)
        status=request.form.get("status","")
        note=request.form.get("admin_note","").strip()[:1000]
        if status not in ("reviewed","actioned","dismissed") or not report_id:
            abort(400)
        report=db().execute("SELECT id,listing_id,reporter_id,status FROM listing_reports WHERE id=?",(report_id,)).fetchone()
        if not report: abort(404)
        if report["status"]!="pending" and report["status"]!="reviewed":
            flash("Laporan ini sudah ditutup.")
            return redirect(url_for("admin_reports"))
        if status in ("actioned","dismissed") and len(note)<10:
            flash("Catatan keputusan minimal 10 karakter.")
            return redirect(url_for("admin_reports"))
        changed=db().execute("""UPDATE listing_reports SET status=?,admin_note=?,reviewed_by=?,reviewed_at=?
            WHERE id=? AND status=?""",
            (status,note,current_user()["id"],datetime.now(timezone.utc).isoformat(),report_id,report["status"]))
        if changed.rowcount!=1:
            db().rollback()
            abort(409,"Laporan telah diproses oleh admin lain. Muat ulang daftar moderasi.")
        notify_user(report["reporter_id"],"Status laporan diperbarui",f"Laporan #{report_id}: {status}. {note}","/dashboard")
        if status=="actioned":
            listing=db().execute("SELECT supplier_id,title,status FROM listings WHERE id=?",(report["listing_id"],)).fetchone()
            if listing and listing["status"]=="approved":
                moderation_reason=f"Dinonaktifkan setelah laporan #{report_id}: {note}"[:500]
                disabled=db().execute(
                    "UPDATE listings SET status='inactive',moderation_note=? WHERE id=? AND status='approved'",
                    (moderation_reason,report["listing_id"])
                )
                if disabled.rowcount==1:
                    notify_user(listing["supplier_id"],"Listing dinonaktifkan setelah peninjauan",f"Listing {listing['title']} dinonaktifkan. Hubungi admin untuk klarifikasi.","/dashboard")
        audit("listing_report_"+status,"listing_report",report_id,note)
        db().commit()
        flash("Keputusan laporan disimpan.")
        return redirect(url_for("admin_reports"))
    rows=db().execute("""SELECT r.*,l.title,u.company AS reporter_company,u.email
        FROM listing_reports r JOIN listings l ON l.id=r.listing_id
        JOIN users u ON u.id=r.reporter_id ORDER BY CASE r.status WHEN 'pending' THEN 0 WHEN 'reviewed' THEN 1 ELSE 2 END,r.id DESC""").fetchall()
    body="""<h1>Moderasi laporan listing</h1><p class=muted>Laporan merupakan sinyal untuk ditinjau; laporan tidak otomatis membuktikan pelanggaran.</p>
    {% for r in rows %}<div class=card><b>#{{r.id}} · {{r.title}}</b><p>{{r.category}} · {{r.status}}</p><p>{{r.description}}</p><small>Pelapor: {{r.reporter_company}} ({{r.email}}) · {{r.created_at}}</small>
    {% if r.status in ['pending','reviewed'] %}<form method=post><input type=hidden name=_csrf value='{{csrf}}'><input type=hidden name=report_id value={{r.id}}><label>Catatan keputusan</label><textarea name=admin_note required minlength=10 maxlength=1000>{{r.admin_note}}</textarea><button name=status value=reviewed>Dalam peninjauan</button> <button name=status value=actioned>Ambil tindakan / nonaktifkan listing</button> <button name=status value=dismissed>Tutup tanpa tindakan</button></form>{% else %}<p>Catatan admin: {{r.admin_note}}</p>{% endif %}</div>{% else %}<p>Belum ada laporan.</p>{% endfor %}"""
    return page("Moderasi laporan",body,rows=rows)

@app.route("/health")
def health():
    try:
        conn=db()
        conn.execute("SELECT 1").fetchone()
        if app.config.get("DATABASE_BACKEND", "sqlite")=="postgresql":
            tables=conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema=current_schema() AND table_type='BASE TABLE'"
            ).fetchall()
            available={row["table_name"] for row in tables}
            database_label="postgresql"
        else:
            tables=conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            available={row["name"] for row in tables}
            database_label="ok"
        required={
            "users","listings","rfqs","quotes","orders","notifications","audit_logs",
            "company_verification_documents","listing_reports","order_disputes",
            "billing_invoices","billing_invoice_events","billing_payments",
            "billing_payment_reversals","platform_commission_policies",
            "commission_accruals","commission_accrual_invoices","quote_revision_history",
        }
        missing=sorted(required-available)
        if missing:
            return {"status":"error","database":database_label,
                    "schema_status":"incomplete","missing_tables":missing},503
        if app.config.get("DATABASE_BACKEND", "sqlite")=="postgresql":
            return {"status":"ok","database":"postgresql",
                    "schema":app.config.get("DATABASE_SCHEMA","public"),
                    "schema_status":"ready","missing_tables":[]},200
        foreign_key_violations=conn.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_violations:
            return {"status":"error","database":"ok","schema_status":"ready",
                    "missing_tables":[],"foreign_key_violations":len(foreign_key_violations)},503
        return {"status":"ok","database":"ok","schema_status":"ready","missing_tables":[]},200
    except Exception:
        return {"status":"error","database":"unavailable"},503

@app.route("/dashboard")
@login_required
def dashboard():
    u=current_user(); conn=db()
    if u["role"]=="admin":
        member_ids=[u["id"]]
    else:
        if not company_membership_for_user():
            abort(403)
        member_ids=company_member_ids()
        if not member_ids:
            abort(403)
    member_marks=",".join("?" for _ in member_ids)
    member_params=tuple(member_ids)
    membership=company_membership_for_user() if u["role"]!="admin" else None
    can_create_rfq=company_permission("create_rfq","buyer") if membership else False
    can_manage_rfq=company_permission("manage_rfq","buyer") if membership else False
    can_accept_quote=company_permission("accept_quote","buyer") if membership else False
    can_manage_listing=company_permission("manage_listing","supplier") if membership else False
    can_submit_quote=company_permission("submit_quote","supplier") if membership else False
    can_manage_order=company_permission("manage_order") if membership else False
    can_manage_dispute=company_permission("manage_dispute") if membership else False
    can_manage_finance=company_permission("manage_finance","supplier") if membership else False
    if u["role"]=="supplier":
        listings=conn.execute("SELECT * FROM listings WHERE supplier_id IN ({}) ORDER BY id DESC".format(member_marks),member_params).fetchall()
        rfqs=conn.execute("SELECT * FROM rfqs WHERE status='open' AND EXISTS (SELECT 1 FROM listings l WHERE l.supplier_id IN ({}) AND l.status='approved' AND l.kind=rfqs.kind AND l.deal_type=rfqs.deal_type AND lower(trim(l.category))=lower(trim(rfqs.category))) AND NOT EXISTS (SELECT 1 FROM quotes q WHERE q.rfq_id=rfqs.id AND q.supplier_id IN ({}) AND q.status<>'submitted') ORDER BY id DESC".format(member_marks,member_marks),member_params+member_params).fetchall()
        quotes=conn.execute("SELECT q.*,r.title FROM quotes q JOIN rfqs r ON r.id=q.rfq_id WHERE q.supplier_id IN ({}) ORDER BY q.id DESC".format(member_marks),member_params).fetchall()
        orders=conn.execute("SELECT o.*,r.title,NULL AS buyer_phone FROM orders o JOIN rfqs r ON r.id=o.rfq_id WHERE o.supplier_id IN ({}) ORDER BY o.id DESC".format(member_marks),member_params).fetchall()
        order_events=conn.execute("SELECT e.*,o.id AS order_id FROM order_events e JOIN orders o ON o.id=e.order_id WHERE o.supplier_id IN ({}) ORDER BY e.id".format(member_marks),member_params).fetchall()
    elif u["role"]=="buyer":
        listings=[]; rfqs=conn.execute("SELECT * FROM rfqs WHERE buyer_id IN ({}) ORDER BY id DESC".format(member_marks),member_params).fetchall()
        quotes=conn.execute("SELECT q.*,r.title,r.status AS rfq_status,u.company AS supplier_company,NULL AS supplier_phone FROM quotes q JOIN rfqs r ON r.id=q.rfq_id JOIN users u ON u.id=q.supplier_id WHERE r.buyer_id IN ({}) ORDER BY q.id DESC".format(member_marks),member_params).fetchall()
        orders=conn.execute("SELECT o.*,r.title,NULL AS supplier_phone FROM orders o JOIN rfqs r ON r.id=o.rfq_id WHERE o.buyer_id IN ({}) ORDER BY o.id DESC".format(member_marks),member_params).fetchall()
        order_events=conn.execute("SELECT e.*,o.id AS order_id FROM order_events e JOIN orders o ON o.id=e.order_id WHERE o.buyer_id IN ({}) ORDER BY e.id".format(member_marks),member_params).fetchall()
    else:
        listings=conn.execute("SELECT l.*,u.company FROM listings l JOIN users u ON u.id=l.supplier_id ORDER BY l.id DESC").fetchall()
        rfqs=conn.execute("SELECT r.*,u.company FROM rfqs r JOIN users u ON u.id=r.buyer_id ORDER BY r.id DESC").fetchall()
        quotes=conn.execute("SELECT q.*,r.title,u.company FROM quotes q JOIN rfqs r ON r.id=q.rfq_id JOIN users u ON u.id=q.supplier_id ORDER BY q.id DESC").fetchall()
        orders=conn.execute("SELECT o.*,r.title,b.company AS buyer_company,b.phone AS buyer_phone,s.company AS supplier_company,s.phone AS supplier_phone FROM orders o JOIN rfqs r ON r.id=o.rfq_id JOIN users b ON b.id=o.buyer_id JOIN users s ON s.id=o.supplier_id ORDER BY o.id DESC").fetchall()
        order_events=conn.execute("SELECT e.*,o.id AS order_id FROM order_events e JOIN orders o ON o.id=e.order_id ORDER BY e.id").fetchall()
    if u["role"]=="admin":
        quote_revision_history=conn.execute("SELECT h.* FROM quote_revision_history h ORDER BY h.quote_id,h.revision_number DESC").fetchall()
    elif u["role"]=="supplier":
        quote_revision_history=conn.execute(
            "SELECT h.* FROM quote_revision_history h JOIN quotes q ON q.id=h.quote_id "
            "WHERE q.supplier_id IN ({}) ORDER BY h.quote_id,h.revision_number DESC".format(member_marks),member_params
        ).fetchall()
    else:
        quote_revision_history=conn.execute(
            "SELECT h.* FROM quote_revision_history h JOIN quotes q ON q.id=h.quote_id "
            "JOIN rfqs r ON r.id=q.rfq_id WHERE r.buyer_id IN ({}) ORDER BY h.quote_id,h.revision_number DESC".format(member_marks),
            member_params
        ).fetchall()
    disputes=conn.execute("SELECT d.*,o.buyer_id,o.supplier_id,o.status AS order_status FROM order_disputes d JOIN orders o ON o.id=d.order_id WHERE o.buyer_id IN ({}) OR o.supplier_id IN ({}) ORDER BY d.id DESC".format(member_marks,member_marks),member_params+member_params).fetchall() if u["role"] in ("buyer","supplier") else []
    rfq_items_map={rfq["id"]:rfq_items_for_row(rfq) for rfq in rfqs}
    rfq_match_map={}
    if u["role"]=="supplier":
        catalog=conn.execute("SELECT id,part_number,kind,deal_type,category FROM listings WHERE supplier_id IN ({}) AND status='approved'".format(member_marks),member_params).fetchall()
        for rfq in rfqs:
            rfq_match_map[rfq["id"]]=supplier_rfq_match_summary(rfq,catalog)
    quote_terms={q["id"]:json.loads(q["commercial_terms"] or "{}") for q in quotes}
    revision_terms={rev["id"]:json.loads(rev["commercial_terms"] or "{}") for rev in quote_revision_history}
    order_snapshots={o["id"]:json.loads(o["accepted_snapshot"] or "{}") for o in orders}
    users=conn.execute("SELECT u.id,u.email,u.role,u.company,u.active,COALESCE(p.plan_code,'starter') AS plan_code FROM users u LEFT JOIN supplier_plan_assignments p ON p.supplier_id=u.id ORDER BY u.id").fetchall() if u["role"]=="admin" else []
    company_docs=conn.execute("""SELECT d.*,u.company,u.email FROM company_verification_documents d
        JOIN users u ON u.id=d.user_id WHERE d.status='pending' ORDER BY d.id""").fetchall() if u["role"]=="admin" else []
    supplier_doc_status=conn.execute("SELECT status FROM company_verification_documents WHERE user_id IN ({}) ORDER BY id DESC LIMIT 1".format(member_marks),member_params).fetchone() if u["role"]=="supplier" else None
    supplier_plan=conn.execute("SELECT plan_code FROM supplier_plan_assignments WHERE supplier_id IN ({}) ORDER BY changed_at DESC LIMIT 1".format(member_marks),member_params).fetchone() if u["role"]=="supplier" else None
    supplier_listing_count=conn.execute("SELECT COUNT(*) FROM listings WHERE supplier_id IN ({})".format(member_marks),member_params).fetchone()[0] if u["role"]=="supplier" else 0
    supplier_plans=conn.execute("SELECT p.supplier_id,p.plan_code,u.company,u.email FROM supplier_plan_assignments p JOIN users u ON u.id=p.supplier_id ORDER BY u.company").fetchall() if u["role"]=="admin" else []
    account_status_events=conn.execute("""SELECT l.action,l.detail,l.created_at,
        target.company AS target_company,actor.company AS actor_company
        FROM audit_logs l
        LEFT JOIN users target ON l.entity='user' AND target.id=l.entity_id
        LEFT JOIN users actor ON actor.id=l.actor_id
        WHERE l.action IN ('account_deactivated','account_activated')
        ORDER BY l.id DESC LIMIT 50""").fetchall() if u["role"]=="admin" else []
    stats={}
    if u["role"]=="admin":
        stats={
            "users":conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "suppliers":conn.execute("SELECT COUNT(*) FROM users WHERE role='supplier' AND active=1").fetchone()[0],
            "buyers":conn.execute("SELECT COUNT(*) FROM users WHERE role='buyer' AND active=1").fetchone()[0],
            "pending_listings":conn.execute("SELECT COUNT(*) FROM listings WHERE status='pending'").fetchone()[0],
            "open_rfqs":conn.execute("SELECT COUNT(*) FROM rfqs WHERE status='open'").fetchone()[0],
            "active_orders":conn.execute("SELECT COUNT(*) FROM orders WHERE status IN ('awaiting_supplier_confirmation','confirmed','in_progress')").fetchone()[0],
        }
    body="""<h1>Dashboard {{u.company}}</h1><p class=muted>Peran: {{u.role}}</p>
    {% if u.role=='admin' %}<p><a class=btn href=/admin/reports>Moderasi laporan listing</a> <a class=btn href=/admin/disputes>Penanganan sengketa</a> <a class=btn href=/admin/warranty-claims>Mediasi klaim garansi</a> <a class=btn href=/admin/commercial-invoices>Mediasi invoice komersial</a> <a class=btn href=/admin/contact-moderation>Audit moderasi kontak</a> <a class=btn href=/admin/contact-moderation/appeals>Banding moderasi</a> <a class=btn href=/admin/billing>Administrasi invoice</a></p><div class=grid><div class=card><small>Total akun</small><h2>{{stats.users}}</h2></div><div class=card><small>Supplier aktif</small><h2>{{stats.suppliers}}</h2></div><div class=card><small>Buyer aktif</small><h2>{{stats.buyers}}</h2></div><div class=card><small>Listing menunggu</small><h2>{{stats.pending_listings}}</h2></div><div class=card><small>RFQ terbuka</small><h2>{{stats.open_rfqs}}</h2></div><div class=card><small>Order berjalan</small><h2>{{stats.active_orders}}</h2></div></div>{% endif %}
    {% if u.role=='supplier' %}<p>{% if can_manage_listing %}<a class=btn href=/listing/new>Tambah listing</a>{% endif %} {% if membership and membership.role in ['owner','company_admin','supplier_manager','finance'] %}<a class=btn href=/supplier/verification>Verifikasi perusahaan</a>{% endif %} {% if can_manage_finance %}<a class=btn href=/billing/invoices>Invoice perusahaan</a>{% endif %}</p><p class=muted>Status dokumen terakhir (pemeriksaan internal AlatHub): {{supplier_doc_status.status if supplier_doc_status else 'Belum dikirim'}}</p><p class=muted>Paket: {{supplier_plan.plan_code if supplier_plan else 'starter'}} · Listing: {{supplier_listing_count}} / {{'∞' if supplier_plan and supplier_plan.plan_code=='enterprise' else 50 if supplier_plan and supplier_plan.plan_code=='growth' else 10}}</p>{% elif u.role=='buyer' and can_create_rfq %}<p><a class=btn href=/rfq/new>Buat RFQ</a></p>{% endif %}
    {% if u.role in ['supplier','admin'] %}<h2>Listing</h2><table><tr><th>Nama</th><th>Jenis</th><th>Transaksi</th><th>Status</th><th>Aksi</th></tr>{% for x in listings %}<tr><td>{{x.title}}</td><td>{{x.kind}}</td><td>{{'Sewa' if x.deal_type=='rent' else 'Jual'}}</td><td>{{x.status}}{% if x.moderation_note %}<br><small>Catatan: {{x.moderation_note}}</small>{% endif %}</td><td>{% if u.role=='supplier' and can_manage_listing %}<a href=/listing/{{x.id}}/edit>Edit listing</a>{% elif u.role=='admin' and x.status=='pending' %}{% for a in ['approved','rejected'] %}<form method=post style=display:inline action=/admin/listing/{{x.id}}/{{a}}><input type=hidden name=_csrf value='{{csrf}}'>{% if a=='rejected' %}<input name=reason placeholder='Alasan penolakan (min. 10 karakter)' required minlength=10>{% endif %}<button>{{a}}</button></form>{% endfor %}{% elif u.role=='admin' and x.status=='approved' %}<form method=post action=/admin/listing/{{x.id}}/inactive><input type=hidden name=_csrf value='{{csrf}}'><input name=reason required minlength=10 maxlength=500 placeholder="Alasan penonaktifan min. 10 karakter"><button>Nonaktifkan</button></form>{% elif u.role=='admin' and x.status in ['inactive','rejected'] %}<form method=post action=/admin/listing/{{x.id}}/approved><input type=hidden name=_csrf value='{{csrf}}'><button>Aktifkan kembali</button></form>{% endif %}</td></tr>{% endfor %}</table>{% endif %}
    <h2>RFQ</h2><div class=grid>{% for r in rfqs %}<div class=card><b>{{r.title}}</b><p>{{r.category}} · {{r.quantity}} {{r.unit}} · {{r.location}} · {{'Sewa' if r.deal_type=='rent' else 'Jual'}}</p>{% for item in rfq_items_map[r.id] %}<p><b>{{item.name}}</b> · {{item.quantity}} {{item.unit}}<br><small>{{item.specification}}</small></p>{% endfor %}<small>Dibutuhkan: {{r.needed_by or 'Tanggal belum ditentukan'}} · {{r.status}}</small>{% if u.role=='supplier' and rfq_match_map.get(r.id) %}<p class=pill>Katalog cocok: {{rfq_match_map[r.id].matched_count}} / {{rfq_match_map[r.id].total_count}} item (indikatif)</p>{% endif %}{% if u.role=='supplier' and can_submit_quote %}<p><a class=btn href=/quote/{{r.id}}>Kirim penawaran</a></p>{% elif u.role=='buyer' and can_manage_rfq and r.status=='open' %}<form method=post action=/rfq/{{r.id}}/cancel><input type=hidden name=_csrf value='{{csrf}}'><button>Batalkan RFQ</button></form>{% endif %}</div>{% endfor %}</div>
    <h2>Penawaran</h2><table><tr><th>RFQ</th><th>Pemasok</th><th>Kontak</th><th>Harga</th><th>Basis harga</th><th>Lead time</th><th>Berlaku sampai (WIB)</th><th>Ketentuan komersial</th><th>Catatan</th><th>Riwayat revisi</th><th>Status / aksi</th></tr>{% for q in quotes %}<tr><td>{{q.title}}</td><td>{{q.supplier_company if q.supplier_company is defined else q.company if q.company is defined else u.company}}</td><td><span class=muted>Kontak pribadi tidak ditampilkan. Gunakan komunikasi dan dokumen transaksi di AlatHub.</span></td><td>Rp {{'{:,.0f}'.format(q.price)}}</td><td>{{q.price_unit}}</td><td>{{q.lead_time}}</td><td>{{q.valid_until}}</td><td><small>{% set breakdown=quote_terms[q.id].get('price_breakdown',{}) %}Dasar: Rp {{'{:,.0f}'.format(breakdown.get('base_amount',q.price))}}<br>Mobilisasi: Rp {{'{:,.0f}'.format(quote_terms[q.id].get('mobilization_cost',0))}} · Pengiriman: Rp {{'{:,.0f}'.format(quote_terms[q.id].get('shipping_cost',0))}}<br>Pajak: Rp {{'{:,.0f}'.format(quote_terms[q.id].get('tax_amount',0))}} · Diskon: Rp {{'{:,.0f}'.format(quote_terms[q.id].get('discount_amount',0))}}<br><b>Total: Rp {{'{:,.0f}'.format(quote_terms[q.id].get('total_amount',q.price))}}</b><br>{% for line in quote_terms[q.id].get('line_items',[]) %}{{line.name}}: {{line.quantity}} {{line.unit}} × Rp {{'{:,.0f}'.format(line.unit_price)}} = Rp {{'{:,.0f}'.format(line.line_total)}}{% if line.available_quantity is not none %} · stok {{line.available_quantity}}{% if line.stock_shortfall %} · kekurangan {{line.stock_shortfall}}{% endif %}{% endif %}<br>{% endfor %}Deposit terpisah: Rp {{'{:,.0f}'.format(quote_terms[q.id].get('deposit_amount',0))}}<br>Ketersediaan: {{quote_terms[q.id].get('stock_status','konfirmasi')}} · Stok: {{quote_terms[q.id].get('available_quantity',0)}} · Part no: {{quote_terms[q.id].get('part_number','-')}} · Kondisi: {{quote_terms[q.id].get('item_condition','-')}}<br>Operator: {{'Ya' if quote_terms[q.id].get('operator_included') else 'Tidak'}} · BBM: {{'Ya' if quote_terms[q.id].get('fuel_included') else 'Tidak'}}<br>Pengiriman: {{quote_terms[q.id].get('delivery_estimate','-')}}<br>Garansi: {{quote_terms[q.id].get('warranty_terms','-')}}<br>Retur: {{quote_terms[q.id].get('return_terms','-')}}<br>Pengecualian: {{quote_terms[q.id].get('exclusions','-')}}</small></td><td>{{q.notes}}</td><td>{% for rev in quote_revision_history if rev.quote_id==q.id %}{% set old_terms=revision_terms[rev.id] %}{% set old_breakdown=old_terms.get('price_breakdown',{}) %}<small>Versi lama #{{rev.revision_number}} · Total Rp {{'{:,.0f}'.format(rev.price)}} / {{rev.price_unit}} · {{rev.lead_time}} · {{rev.created_at[:16]}}<br>Dasar Rp {{'{:,.0f}'.format(old_breakdown.get('base_amount',rev.price))}} · Mobilisasi Rp {{'{:,.0f}'.format(old_terms.get('mobilization_cost',0))}} · Freight Rp {{'{:,.0f}'.format(old_terms.get('shipping_cost',0))}} · Pajak Rp {{'{:,.0f}'.format(old_terms.get('tax_amount',0))}} · Diskon Rp {{'{:,.0f}'.format(old_terms.get('discount_amount',0))}} · Deposit Rp {{'{:,.0f}'.format(old_terms.get('deposit_amount',0))}}<br>{% for line in old_terms.get('line_items',[]) %}{{line.name}}: {{line.quantity}} {{line.unit}} × Rp {{'{:,.0f}'.format(line.unit_price)}} = Rp {{'{:,.0f}'.format(line.line_total)}}{% if line.available_quantity is not none %} · stok {{line.available_quantity}}{% if line.stock_shortfall %} · kekurangan {{line.stock_shortfall}}{% endif %}{% endif %}<br>{% endfor %}Stok {{old_terms.get('available_quantity',0)}} · Part no {{old_terms.get('part_number','-')}}</small><br>{% else %}—{% endfor %}</td><td>{{q.status}} {% if u.role=='buyer' and can_accept_quote and q.status=='submitted' and q.rfq_status=='open' %}{% for d in ['accepted','rejected'] %}<form method=post style=display:inline action=/quote/{{q.id}}/decision/{{d}}><input type=hidden name=_csrf value='{{csrf}}'><button>{{d}}</button></form>{% endfor %}{% endif %}</td></tr>{% endfor %}</table>
    <h2>Order</h2><table><tr><th>RFQ</th><th>Status</th><th>Aksi</th></tr>{% for o in orders %}<tr><td>{{o.title}}<br><small>Kontak pribadi tetap terlindungi. Koordinasi transaksi dilakukan melalui kanal AlatHub. · {% for e in order_events if e.order_id==o.id %}{{e.to_status}} · {{e.created_at[:10]}}{% if not loop.last %} → {% endif %}{% endfor %}</small></td><td>{{o.status}}<br><small>Snapshot penawaran saat diterima: Rp {{'{:,.0f}'.format(order_snapshots[o.id].get('price',0))}} / {{order_snapshots[o.id].get('price_unit','-')}} · Lead time {{order_snapshots[o.id].get('lead_time','-')}}<br>Mobilisasi Rp {{'{:,.0f}'.format(order_snapshots[o.id].get('commercial_terms',{}).get('mobilization_cost',0))}} · Pengiriman Rp {{'{:,.0f}'.format(order_snapshots[o.id].get('commercial_terms',{}).get('shipping_cost',0))}}<br>Pajak Rp {{'{:,.0f}'.format(order_snapshots[o.id].get('commercial_terms',{}).get('tax_amount',0))}} · Diskon Rp {{'{:,.0f}'.format(order_snapshots[o.id].get('commercial_terms',{}).get('discount_amount',0))}} · Deposit Rp {{'{:,.0f}'.format(order_snapshots[o.id].get('commercial_terms',{}).get('deposit_amount',0))}}<br>{% for line in order_snapshots[o.id].get('commercial_terms',{}).get('line_items',[]) %}{{line.name}}: {{line.quantity}} {{line.unit}} × Rp {{'{:,.0f}'.format(line.unit_price)}} = Rp {{'{:,.0f}'.format(line.line_total)}}{% if line.available_quantity is not none %} · stok {{line.available_quantity}}{% if line.stock_shortfall %} · kekurangan {{line.stock_shortfall}}{% endif %}{% endif %}<br>{% endfor %}Ketersediaan {{order_snapshots[o.id].get('commercial_terms',{}).get('stock_status','-')}} · Stok {{order_snapshots[o.id].get('commercial_terms',{}).get('available_quantity',0)}} · Part no {{order_snapshots[o.id].get('commercial_terms',{}).get('part_number','-')}}<br>Operator {{'termasuk' if order_snapshots[o.id].get('commercial_terms',{}).get('operator_included') else 'tidak termasuk'}} · BBM {{'termasuk' if order_snapshots[o.id].get('commercial_terms',{}).get('fuel_included') else 'tidak termasuk'}}<br>Garansi: {{order_snapshots[o.id].get('commercial_terms',{}).get('warranty_terms','-')}} · Pengecualian: {{order_snapshots[o.id].get('commercial_terms',{}).get('exclusions','-')}}</small></td><td>
    {% if u.role in ['buyer','supplier'] %}<p><a class=btn href="/order/{{o.id}}/delivery">Pengiriman & penerimaan barang</a> <a class=btn href="/order/{{o.id}}/invoices">Invoice komersial</a> <a class=btn href="/order/{{o.id}}/warranty">Klaim garansi</a></p>{% endif %}
    {% if can_manage_dispute and o.status not in ['cancelled','declined'] %}<details><summary>Buka sengketa</summary><form method=post action=/order/{{o.id}}/dispute><input type=hidden name=_csrf value='{{csrf}}'><label>Kategori</label><select name=category required><option value=delivery>Pengiriman / mobilisasi</option><option value=quality>Kualitas barang / unit</option><option value=payment_terms>Ketentuan pembayaran</option><option value=cancellation>Pembatalan</option><option value=other>Lainnya</option></select><label>Uraian (30–3.000 karakter)</label><textarea name=description minlength=30 maxlength=3000 required></textarea><button>Kirim sengketa</button></form></details>{% endif %}
    {% if u.role=='supplier' and can_manage_order and o.status=='awaiting_supplier_confirmation' %}{% for a in ['confirm','decline'] %}<form method=post style=display:inline action=/order/{{o.id}}/transition/{{a}}><input type=hidden name=_csrf value='{{csrf}}'><button>{{a}}</button></form>{% endfor %}
    {% elif u.role=='supplier' and can_manage_order and o.status=='confirmed' %}<form method=post action=/order/{{o.id}}/transition/start><input type=hidden name=_csrf value='{{csrf}}'><button>Mulai pekerjaan</button></form>
    {% elif u.role=='supplier' and can_manage_order and o.status=='in_progress' %}<form method=post action=/order/{{o.id}}/transition/complete><input type=hidden name=_csrf value='{{csrf}}'><button>Selesaikan</button></form>
    {% elif u.role=='buyer' and can_manage_order and o.status in ['awaiting_supplier_confirmation','confirmed'] %}<form method=post action=/order/{{o.id}}/transition/cancel><input type=hidden name=_csrf value='{{csrf}}'><input name=reason required minlength=20 maxlength=500 placeholder="Alasan pembatalan (min. 20 karakter)"><button>Ajukan pembatalan</button></form>{% endif %}
    </td></tr>{% endfor %}</table>
    {% if can_manage_dispute %}<h2>Sengketa order</h2>{% for d in disputes %}<div class=card><b>Sengketa #{{d.id}} · Order #{{d.order_id}}</b><p>{{d.category}} · {{d.status}}</p><p>{{d.description}}</p>{% if d.resolution %}<p>Catatan admin: {{d.resolution}}</p>{% endif %}</div>{% else %}<p class=muted>Belum ada sengketa.</p>{% endfor %}{% endif %}
    {% if u.role=='admin' %}<h2 id=company-verification>Pemeriksaan dokumen perusahaan supplier</h2><p class=muted>Pemeriksaan ini adalah review internal AlatHub. Status disetujui tidak berarti legalitas telah diverifikasi ke instansi pemerintah.</p><table><tr><th>Perusahaan</th><th>Dokumen</th><th>File</th><th>Aksi</th></tr>{% for d in company_docs %}<tr><td>{{d.company}}<br><small>{{d.email}}</small></td><td>{{d.document_type|upper}}</td><td><a href="{{url_for('company_document_download',document_id=d.id)}}">{{d.original_filename}}</a></td><td><form method=post action=/admin/company-document/{{d.id}}/approved><input type=hidden name=_csrf value='{{csrf}}'><button>Setujui dokumen (review internal)</button></form><form method=post action=/admin/company-document/{{d.id}}/rejected><input type=hidden name=_csrf value='{{csrf}}'><input name=reason placeholder='Alasan penolakan min. 10 karakter' required minlength=10><button>Tolak</button></form></td></tr>{% else %}<tr><td colspan=4>Tidak ada dokumen menunggu pemeriksaan.</td></tr>{% endfor %}</table><h2>Pengguna</h2><table><tr><th>Perusahaan</th><th>Email</th><th>Role</th><th>Status</th><th>Aksi</th></tr>{% for x in users %}<tr><td>{{x.company}}</td><td>{{x.email}}</td><td>{{x.role}}</td><td>{{'Aktif' if x.active else 'Nonaktif'}}</td><td>{% if x.role=='supplier' %}<form method=post action=/admin/supplier-plan/{{x.id}}><input type=hidden name=_csrf value='{{csrf}}'><select name=plan_code><option value=starter {% if x.plan_code=='starter' %}selected{% endif %}>Starter (10 listing)</option><option value=growth {% if x.plan_code=='growth' %}selected{% endif %}>Growth (50 listing)</option><option value=enterprise {% if x.plan_code=='enterprise' %}selected{% endif %}>Enterprise (tanpa batas)</option></select><input name=note required minlength=10 maxlength=300 placeholder='Alasan perubahan paket (min. 10 karakter)'><button>Simpan paket</button></form>{% endif %}{% if x.role!='admin' %}<form method=post action=/admin/user/{{x.id}}/toggle><input type=hidden name=_csrf value='{{csrf}}'><input name=reason required minlength=10 maxlength=500 placeholder="Alasan perubahan status akun (min. 10 karakter)"><button>{{'Aktifkan kembali' if not x.active else 'Nonaktifkan akun'}}</button></form>{% endif %}</td></tr>{% endfor %}</table><h2>Riwayat perubahan status akun</h2><table><tr><th>Perusahaan</th><th>Perubahan</th><th>Alasan</th><th>Admin</th><th>Waktu (UTC)</th></tr>{% for e in account_status_events %}<tr><td>{{e.target_company or 'Akun dihapus'}}</td><td>{{'Dinonaktifkan' if e.action=='account_deactivated' else 'Diaktifkan kembali'}}</td><td>{{e.detail}}</td><td>{{e.actor_company or 'Admin'}}</td><td>{{e.created_at[:19]}}</td></tr>{% else %}<tr><td colspan=5>Belum ada perubahan status akun.</td></tr>{% endfor %}</table>{% endif %}"""
    return page("Dashboard",body,u=u,membership=membership,can_create_rfq=can_create_rfq,can_manage_rfq=can_manage_rfq,can_accept_quote=can_accept_quote,can_manage_listing=can_manage_listing,can_submit_quote=can_submit_quote,can_manage_order=can_manage_order,can_manage_dispute=can_manage_dispute,can_manage_finance=can_manage_finance,listings=listings,rfqs=rfqs,quotes=quotes,orders=orders,order_events=order_events,users=users,stats=stats,company_docs=company_docs,supplier_doc_status=supplier_doc_status,supplier_plan=supplier_plan,supplier_listing_count=supplier_listing_count,supplier_plans=supplier_plans,account_status_events=account_status_events,quote_revision_history=quote_revision_history,revision_terms=revision_terms,rfq_items_map=rfq_items_map,rfq_match_map=rfq_match_map)

@app.cli.command("audit-media")
@click.option("--delete-orphans",is_flag=True,
              help="Hapus file yatim yang terdeteksi. Tanpa opsi ini perintah hanya memeriksa.")
def audit_media(delete_orphans):
    """Audit listing images and private verification documents against database references."""
    init_db()
    root=os.path.realpath(app.config["UPLOAD_FOLDER"])
    private_root=os.path.realpath(os.path.join(root,"private","company-documents"))
    evidence_root=os.path.realpath(os.path.join(root,"private","transaction-evidence"))
    os.makedirs(root,exist_ok=True)
    listing_rows=db().execute(
        "SELECT image_filename FROM listings WHERE image_filename IS NOT NULL AND image_filename<>''"
    ).fetchall()
    document_rows=db().execute(
        "SELECT stored_filename FROM company_verification_documents"
    ).fetchall()
    evidence_rows=db().execute(
        "SELECT stored_filename FROM transaction_attachments"
    ).fetchall()
    listing_refs={row["image_filename"] for row in listing_rows
                  if row["image_filename"] and os.path.basename(row["image_filename"])==row["image_filename"]}
    document_refs={row["stored_filename"] for row in document_rows
                   if row["stored_filename"] and os.path.basename(row["stored_filename"])==row["stored_filename"]}
    evidence_refs={row["stored_filename"] for row in evidence_rows
                   if row["stored_filename"] and os.path.basename(row["stored_filename"])==row["stored_filename"]}
    missing_listing=sorted(name for name in listing_refs
                           if not os.path.isfile(os.path.join(root,name)))
    missing_documents=sorted(name for name in document_refs
                              if not os.path.isfile(os.path.join(private_root,name)))
    missing_evidence=sorted(name for name in evidence_refs
                             if not os.path.isfile(os.path.join(evidence_root,name)))
    def regular_files(folder):
        if not os.path.isdir(folder):
            return []
        found=[]
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_file(follow_symlinks=False):
                    found.append(entry)
        return found
    # Only consider filenames generated by the upload handlers. Never let
    # the cleanup option remove unrelated files placed in the upload root.
    orphan_listing=[entry for entry in regular_files(root)
                    if entry.name not in listing_refs and
                    re.fullmatch(r"[0-9a-f]{32}[.](?:jpg|jpeg|png|webp)",entry.name)]
    orphan_documents=[entry for entry in regular_files(private_root)
                      if entry.name not in document_refs and
                      re.fullmatch(r"[0-9a-f]{32}[.](?:pdf|jpg|jpeg|png)",entry.name)]
    orphan_evidence=[entry for entry in regular_files(evidence_root)
                     if entry.name not in evidence_refs and
                     re.fullmatch(r"[0-9a-f]{32}[.](?:jpg|png|webp)",entry.name)]
    click.echo("Listing image references: "+str(len(listing_refs)))
    click.echo("Private document references: "+str(len(document_refs)))
    click.echo("Missing listing images: "+str(len(missing_listing)))
    for name in missing_listing[:50]: click.echo("  missing listing: "+name)
    click.echo("Missing private documents: "+str(len(missing_documents)))
    for name in missing_documents[:50]: click.echo("  missing private: "+name)
    click.echo("Orphan listing files: "+str(len(orphan_listing)))
    click.echo("Orphan private files: "+str(len(orphan_documents)))
    click.echo("Transaction evidence references: "+str(len(evidence_refs)))
    click.echo("Missing transaction evidence files: "+str(len(missing_evidence)))
    for name in missing_evidence[:50]: click.echo("  missing evidence: "+name)
    click.echo("Orphan transaction evidence files: "+str(len(orphan_evidence)))
    if delete_orphans:
        deleted=0
        for folder,entries in ((root,orphan_listing),(private_root,orphan_documents),(evidence_root,orphan_evidence)):
            for entry in entries:
                # Re-check the directory entry and never follow/delete symlinks.
                try:
                    if entry.is_file(follow_symlinks=False):
                        os.unlink(entry.path)
                        deleted+=1
                except FileNotFoundError:
                    pass
        click.echo("Deleted orphan files: "+str(deleted))
    else:
        click.echo("Mode: dry-run; no files deleted. Use --delete-orphans only after reviewing this report.")

@app.cli.command("backup-db")
@click.option("--output", "output_path", type=click.Path(dir_okay=False), default=None,
              help="Lokasi file backup SQLite. Default: instance/backups dengan timestamp.")
def backup_db(output_path):
    """Create a consistent SQLite online backup without stopping the application."""
    import click
    if app.config.get("DATABASE_BACKEND", "sqlite")!="sqlite":
        raise click.ClickException("Perintah backup-db ini khusus SQLite. Backup PostgreSQL harus menggunakan pg_dump dan diuji terpisah.")
    init_db()
    source_path=app.config["DATABASE"]
    if source_path==":memory:":
        raise click.ClickException("Backup file tidak tersedia untuk database in-memory.")
    if not output_path:
        folder=os.path.join(os.path.dirname(os.path.abspath(source_path)),"backups")
        os.makedirs(folder,exist_ok=True)
        output_path=os.path.join(folder,"alathub-"+datetime.now(APP_TZ).strftime("%Y%m%d-%H%M%S")+".sqlite3")
    output_path=os.path.abspath(output_path)
    if os.path.abspath(source_path)==output_path:
        raise click.ClickException("Lokasi backup tidak boleh sama dengan database aktif.")
    if os.path.exists(output_path):
        raise click.ClickException("File tujuan sudah ada; gunakan nama file backup yang berbeda.")
    os.makedirs(os.path.dirname(output_path),exist_ok=True)
    target=None
    try:
        target=sqlite3.connect(output_path)
        db().backup(target)
        check=target.execute("PRAGMA integrity_check").fetchone()[0]
        if check!="ok":
            raise click.ClickException("Backup gagal melewati integrity_check.")
        foreign_key_issue=target.execute("PRAGMA foreign_key_check").fetchone()
        if foreign_key_issue:
            raise click.ClickException(
                "Backup memiliki pelanggaran foreign key pada tabel "+str(foreign_key_issue[0])+
                "; file backup dibatalkan."
            )
        target.close()
        target=None
        click.echo("Backup database berhasil: "+output_path)
    except Exception:
        if target: target.close()
        if os.path.exists(output_path): os.remove(output_path)
        raise

def _sha256_stream(stream):
    digest=hashlib.sha256()
    size=0
    while True:
        chunk=stream.read(1024*1024)
        if not chunk: break
        digest.update(chunk)
        size+=len(chunk)
    return digest.hexdigest(),size

@app.cli.command("backup-bundle")
@click.option("--output", "output_path", type=click.Path(dir_okay=False), default=None,
              help="Lokasi arsip backup database dan file upload.")
def backup_bundle(output_path):
    """Create a verified ZIP backup containing SQLite and all regular upload files."""
    if app.config.get("DATABASE_BACKEND","sqlite")!="sqlite":
        raise click.ClickException("Backup bundle otomatis saat ini hanya mendukung SQLite.")
    init_db()
    source_path=app.config["DATABASE"]
    if source_path==":memory:":
        raise click.ClickException("Backup bundle tidak mendukung database in-memory.")
    if not output_path:
        folder=os.path.join(os.path.dirname(os.path.abspath(source_path)),"backups")
        os.makedirs(folder,exist_ok=True)
        output_path=os.path.join(folder,"alathub-bundle-"+datetime.now(APP_TZ).strftime("%Y%m%d-%H%M%S")+".zip")
    output_path=os.path.abspath(output_path)
    configured_upload_root=os.path.abspath(app.config["UPLOAD_FOLDER"])
    if os.path.islink(configured_upload_root):
        raise click.ClickException("Direktori upload tidak boleh berupa symlink untuk backup bundle.")
    upload_root=os.path.realpath(configured_upload_root)
    if os.path.exists(output_path) or output_path==os.path.abspath(source_path):
        raise click.ClickException("File tujuan sudah ada atau menunjuk ke database aktif.")
    try:
        if os.path.commonpath((upload_root,output_path))==upload_root:
            raise click.ClickException("Simpan arsip di luar direktori upload agar arsip tidak ikut terarsip.")
    except ValueError:
        pass
    os.makedirs(upload_root,exist_ok=True)
    os.makedirs(os.path.dirname(output_path),exist_ok=True)
    temporary_output=output_path+".tmp"
    if os.path.exists(temporary_output):
        raise click.ClickException("File sementara backup sudah ada; periksa sebelum menghapusnya.")
    try:
        with tempfile.TemporaryDirectory(prefix="alathub-backup-") as work:
            database_copy=os.path.join(work,"alathub.sqlite3")
            target=sqlite3.connect(database_copy)
            try:
                db().backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                    raise click.ClickException("Snapshot database gagal integrity_check.")
                fk=target.execute("PRAGMA foreign_key_check").fetchone()
                if fk:
                    raise click.ClickException("Snapshot database memiliki foreign key rusak pada tabel "+str(fk[0])+".")
            finally:
                target.close()
            entries=[{"path":"database/alathub.sqlite3"}]
            with zipfile.ZipFile(temporary_output,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
                archive.write(database_copy,"database/alathub.sqlite3")
                for current,dirs,files in os.walk(upload_root,followlinks=False):
                    dirs[:]=[name for name in dirs if not os.path.islink(os.path.join(current,name))]
                    for filename in sorted(files):
                        full=os.path.join(current,filename)
                        if os.path.islink(full) or not os.path.isfile(full):
                            continue
                        relative=os.path.relpath(full,upload_root).replace(os.sep,"/")
                        archive_name="uploads/"+relative
                        archive.write(full,archive_name)
                        entries.append({"path":archive_name})

            # Read the completed archive to hash its exact stored bytes. ZIP files
            # cannot be read while the same ZipFile is still in write mode.
            with zipfile.ZipFile(temporary_output,"r") as archive:
                for record in entries:
                    with archive.open(record["path"]) as stream:
                        digest,size=_sha256_stream(stream)
                    record["sha256"]=digest
                    record["size"]=size

            manifest={"format":"alathub-backup-bundle","version":1,
                      "created_at":datetime.now(timezone.utc).isoformat(),
                      "database_backend":"sqlite","files":entries}
            with zipfile.ZipFile(temporary_output,"a",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
                archive.writestr("manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
        # Validate the completed temporary archive before publishing it atomically.
        _verify_bundle_file(temporary_output)
        os.replace(temporary_output,output_path)
        click.echo("Backup bundle berhasil dibuat: "+output_path)
        click.echo("Jumlah file termasuk database: "+str(len(entries)))
    except Exception:
        if os.path.exists(temporary_output):
            os.remove(temporary_output)
        raise

def _verify_bundle_file(bundle_path):
    """Verify archive paths, SHA-256 hashes, and embedded SQLite integrity."""
    bundle_path=os.path.abspath(bundle_path)
    try:
        with zipfile.ZipFile(bundle_path,"r") as archive:
            names=archive.namelist()
            if len(names)!=len(set(names)):
                raise click.ClickException("Arsip memiliki nama file duplikat.")
            if "manifest.json" not in names:
                raise click.ClickException("Manifest backup tidak ditemukan.")
            manifest_info=archive.getinfo("manifest.json")
            if stat.S_ISLNK((manifest_info.external_attr >> 16) & 0xffff) or manifest_info.is_dir():
                raise click.ClickException("Manifest tidak boleh berupa symlink atau direktori.")
            manifest=json.loads(archive.read("manifest.json"))
            if not isinstance(manifest,dict):
                raise click.ClickException("Manifest backup tidak valid.")
            if (manifest.get("format")!="alathub-backup-bundle" or
                manifest.get("version")!=1 or manifest.get("database_backend")!="sqlite"):
                raise click.ClickException("Format, versi, atau backend backup tidak didukung.")
            records=manifest.get("files")
            if not isinstance(records,list) or not records:
                raise click.ClickException("Daftar file manifest kosong atau tidak valid.")
            expected={"manifest.json"}
            database_member="database/alathub.sqlite3"
            for record in records:
                if not isinstance(record,dict):
                    raise click.ClickException("Entri manifest tidak valid.")
                name=record.get("path","")
                if not isinstance(name,str):
                    raise click.ClickException("Path file dalam manifest harus berupa teks.")
                parts=name.split("/")
                if (not name or name.startswith("/") or "\\" in name or
                    any(part in ("",".","..") for part in parts) or
                    (parts and parts[0].endswith(":")) or
                    (name!="database/alathub.sqlite3" and not name.startswith("uploads/")) or
                    name in expected or name not in names):
                    raise click.ClickException("Path file dalam manifest tidak aman, duplikat, atau tidak ditemukan.")
                info=archive.getinfo(name)
                if stat.S_ISLNK((info.external_attr >> 16) & 0xffff) or info.is_dir():
                    raise click.ClickException("Arsip tidak boleh memuat symlink atau direktori sebagai file.")
                if not isinstance(record.get("sha256"),str) or not isinstance(record.get("size"),int) or record["size"]<0:
                    raise click.ClickException("Checksum atau ukuran pada manifest tidak valid.")
                expected.add(name)
                with archive.open(name) as stream:
                    digest,size=_sha256_stream(stream)
                if digest!=record.get("sha256") or size!=record.get("size"):
                    raise click.ClickException("Checksum/ukuran tidak cocok: "+name)
            if set(names)!=expected:
                raise click.ClickException("Arsip memiliki file tambahan yang tidak tercantum di manifest.")
            if database_member not in expected:
                raise click.ClickException("Database dalam backup tidak ditemukan.")
            with tempfile.TemporaryDirectory(prefix="alathub-verify-") as work:
                db_path=os.path.join(work,"verify.sqlite3")
                with archive.open(database_member) as source,open(db_path,"wb") as target:
                    shutil.copyfileobj(source,target)
                check=sqlite3.connect("file:"+db_path+"?mode=ro",uri=True)
                try:
                    if check.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                        raise click.ClickException("Database di dalam bundle gagal integrity_check.")
                    fk=check.execute("PRAGMA foreign_key_check").fetchone()
                    if fk:
                        raise click.ClickException("Database di dalam bundle memiliki foreign key rusak.")
                    required={"users","listings","rfqs","quotes","orders","notifications","quote_revision_history"}
                    tables={row[0] for row in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if not required.issubset(tables):
                        raise click.ClickException("Database bundle bukan database AlatHub lengkap.")
                finally:
                    check.close()
        click.echo("Backup bundle VALID.")
        click.echo("File terverifikasi: "+str(len(records)))
        click.echo("Checksum SHA-256 dan integritas database: OK")
    except (zipfile.BadZipFile,json.JSONDecodeError,OSError,KeyError,TypeError,ValueError) as exc:
        raise click.ClickException("Backup bundle tidak valid atau rusak: "+str(exc))



@app.cli.command("prune-backups")
@click.option("--keep-days",type=int,default=30,show_default=True,
              help="Pertahankan semua backup dalam jumlah hari ini.")
@click.option("--keep-latest",type=int,default=7,show_default=True,
              help="Selalu pertahankan sejumlah backup terbaru.")
@click.option("--apply",is_flag=True,help="Hapus kandidat. Tanpa opsi ini hanya simulasi.")
def prune_backups(keep_days,keep_latest,apply):
    """Safely prune old AlatHub bundle archives; dry-run is the default."""
    if app.config.get("DATABASE_BACKEND","sqlite")!="sqlite":
        raise click.ClickException("Prune backup bundle otomatis saat ini hanya mendukung SQLite.")
    source_path=app.config["DATABASE"]
    if source_path==":memory:":
        raise click.ClickException("Prune backup tidak mendukung database in-memory.")
    if keep_days<0 or keep_latest<1:
        raise click.ClickException("--keep-days harus >= 0 dan --keep-latest harus >= 1.")
    backup_dir=os.path.join(os.path.dirname(os.path.abspath(source_path)),"backups")
    if os.path.islink(backup_dir):
        raise click.ClickException("Direktori backup tidak boleh berupa symlink.")
    if not os.path.isdir(backup_dir):
        click.echo("Direktori backup belum ada; tidak ada file untuk dibersihkan.")
        return
    candidates=[]
    for name in os.listdir(backup_dir):
        if not (name.startswith("alathub-bundle-") and name.endswith(".zip")):
            continue
        try:
            datetime.strptime(name,"alathub-bundle-%Y%m%d-%H%M%S.zip")
        except ValueError:
            continue
        path=os.path.join(backup_dir,name)
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        candidates.append((os.path.getmtime(path),name,path))
    candidates.sort(key=lambda item:item[0],reverse=True)
    cutoff=datetime.now(timezone.utc).timestamp()-keep_days*86400
    remove=[item for index,item in enumerate(candidates)
            if index>=keep_latest and item[0]<cutoff]
    if not remove:
        click.echo("Tidak ada backup lama yang memenuhi kebijakan penghapusan.")
        click.echo("Jumlah arsip yang dipertahankan: "+str(len(candidates)))
        return
    click.echo(("APPLY: " if apply else "DRY RUN: ")+str(len(remove))+" arsip menjadi kandidat penghapusan.")
    for _,name,path in remove:
        if apply:
            os.remove(path)
            click.echo("Dihapus: "+name)
        else:
            click.echo("Kandidat: "+name)
    click.echo("Jumlah arsip tersisa: "+str(len(candidates)-len(remove) if apply else len(candidates)))
    if not apply:
        click.echo("Belum ada file yang dihapus. Tambahkan --apply untuk menjalankan penghapusan.")

@app.cli.command("audit-backups")
def audit_backups():
    """Audit named backup bundles and verify their contents without modifying files."""
    if app.config.get("DATABASE_BACKEND","sqlite")!="sqlite":
        raise click.ClickException("Audit backup bundle saat ini hanya mendukung SQLite.")
    source_path=app.config["DATABASE"]
    if source_path==":memory:":
        raise click.ClickException("Audit backup tidak mendukung database in-memory.")
    backup_dir=os.path.join(os.path.dirname(os.path.abspath(source_path)),"backups")
    if os.path.islink(backup_dir):
        raise click.ClickException("Direktori backup tidak boleh berupa symlink.")
    if not os.path.isdir(backup_dir):
        click.echo("Direktori backup belum ada.")
        click.echo("Status: BELUM ADA BACKUP")
        return
    records=[]
    for name in sorted(os.listdir(backup_dir)):
        if not (name.startswith("alathub-bundle-") and name.endswith(".zip")):
            continue
        try:
            datetime.strptime(name,"alathub-bundle-%Y%m%d-%H%M%S.zip")
        except ValueError:
            continue
        path=os.path.join(backup_dir,name)
        if os.path.islink(path) or not os.path.isfile(path):
            click.echo("SKIP (bukan file reguler): "+name)
            continue
        records.append((name,path,os.path.getmtime(path),os.path.getsize(path)))
    if not records:
        click.echo("Tidak ada arsip dengan pola nama backup AlatHub yang dapat diaudit.")
        click.echo("Status: BELUM ADA BACKUP")
        return
    records.sort(key=lambda item:item[2],reverse=True)
    valid=0
    invalid=0
    now=datetime.now(timezone.utc).timestamp()
    for name,path,modified,size in records:
        age_days=max(0,int((now-modified)//86400))
        try:
            _verify_bundle_file(path)
            valid+=1
            click.echo("VALID | "+name+" | "+str(size)+" bytes | umur "+str(age_days)+" hari")
        except Exception as exc:
            invalid+=1
            click.echo("TIDAK VALID | "+name+" | "+str(size)+" bytes | "+str(exc))
    click.echo("Ringkasan audit: "+str(valid)+" valid, "+str(invalid)+" tidak valid.")
    click.echo("Backup terbaru: "+records[0][0])
    if invalid:
        raise click.ClickException("Audit menemukan arsip backup yang tidak valid. Jangan gunakan arsip tersebut untuk restore.")


@app.cli.command("verify-bundle")
@click.argument("bundle_path",type=click.Path(exists=True,dir_okay=False))
def verify_bundle(bundle_path):
    """Verify a backup bundle from the command line."""
    _verify_bundle_file(bundle_path)


@app.cli.command("restore-bundle")
@click.argument("bundle_path",type=click.Path(exists=True,dir_okay=False))
@click.option("--confirm",is_flag=True,help="Wajib untuk mengganti database dan seluruh file upload aktif.")
def restore_bundle(bundle_path,confirm):
    """Restore a verified SQLite + uploads bundle with retained rollback snapshots."""
    if not confirm:
        raise click.ClickException("Restore bundle akan mengganti database dan seluruh file upload aktif. Ulangi dengan --confirm setelah memeriksa arsip.")
    if app.config.get("DATABASE_BACKEND","sqlite")!="sqlite":
        raise click.ClickException("Restore bundle otomatis saat ini hanya mendukung SQLite.")
    init_db()
    configured_db=app.config["DATABASE"]
    if configured_db==":memory:":
        raise click.ClickException("Restore bundle tidak mendukung database in-memory.")
    active_db=os.path.abspath(configured_db)
    if os.path.islink(active_db):
        raise click.ClickException("File database aktif tidak boleh berupa symlink untuk restore bundle.")
    upload_root=os.path.abspath(app.config["UPLOAD_FOLDER"])
    if os.path.islink(upload_root):
        raise click.ClickException("Direktori upload aktif tidak boleh berupa symlink.")
    try:
        if os.path.commonpath((os.path.realpath(upload_root),os.path.realpath(active_db)))==os.path.realpath(upload_root):
            raise click.ClickException("Database aktif tidak boleh berada di dalam direktori upload.")
    except ValueError:
        pass
    bundle_path=os.path.abspath(bundle_path)
    if os.path.islink(bundle_path):
        raise click.ClickException("File bundle sumber tidak boleh berupa symlink.")
    try:
        if os.path.commonpath((os.path.realpath(upload_root),os.path.realpath(bundle_path)))==os.path.realpath(upload_root):
            raise click.ClickException("File bundle harus berada di luar direktori upload aktif.")
    except ValueError:
        pass
    _verify_bundle_file(bundle_path)
    parent=os.path.dirname(upload_root)
    os.makedirs(parent,exist_ok=True)
    work=tempfile.mkdtemp(prefix=".alathub-restore-stage-",dir=parent)
    staged_upload=os.path.join(work,"uploads")
    os.makedirs(staged_upload,exist_ok=True)
    timestamp=datetime.now(APP_TZ).strftime("%Y%m%d-%H%M%S")
    suffix=uuid.uuid4().hex[:8]
    snapshot_path=active_db+".pre-restore-bundle-"+timestamp+"-"+suffix+".sqlite3"
    upload_backup=upload_root+".pre-restore-bundle-"+timestamp+"-"+suffix
    active_conn=None
    snapshot_conn=None
    source_conn=None
    moved_old_upload=False
    installed_new_upload=False
    database_changed=False
    try:
        with zipfile.ZipFile(bundle_path,"r") as archive:
            for member in archive.namelist():
                if not member.startswith("uploads/"):
                    continue
                relative=member[len("uploads/"):]
                parts=relative.split("/")
                if (not relative or any(part in ("",".","..") for part in parts) or parts[0].endswith(":") or "\\" in relative):
                    raise click.ClickException("Path upload di dalam bundle tidak aman.")
                destination=os.path.join(staged_upload,*parts)
                os.makedirs(os.path.dirname(destination),exist_ok=True)
                with archive.open(member) as source,open(destination,"xb") as target:
                    shutil.copyfileobj(source,target)
        active_conn=db()
        snapshot_conn=sqlite3.connect(snapshot_path)
        active_conn.backup(snapshot_conn)
        snapshot_conn.close()
        snapshot_conn=None
        if os.path.lexists(upload_root):
            if os.path.islink(upload_root):
                raise click.ClickException("Direktori upload aktif tidak boleh berupa symlink.")
            os.replace(upload_root,upload_backup)
            moved_old_upload=True
        os.replace(staged_upload,upload_root)
        installed_new_upload=True
        restored_db_path=os.path.join(work,"restore.sqlite3")
        with zipfile.ZipFile(bundle_path,"r") as archive,archive.open("database/alathub.sqlite3") as source,open(restored_db_path,"wb") as target:
            shutil.copyfileobj(source,target)
        source_conn=sqlite3.connect("file:"+restored_db_path+"?mode=ro",uri=True)
        # Mark before backup: SQLite may fail after partially writing the destination.
        database_changed=True
        source_conn.backup(active_conn)
        active_conn.commit()
        if active_conn.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise click.ClickException("Database hasil restore gagal integrity_check.")
        if active_conn.execute("PRAGMA foreign_key_check").fetchone():
            raise click.ClickException("Database hasil restore memiliki pelanggaran foreign key.")
        click.echo("Restore bundle berhasil.")
        click.echo("Snapshot database sebelum restore: "+snapshot_path)
        click.echo("Folder upload sebelum restore: "+upload_backup if moved_old_upload else "Tidak ada folder upload lama yang perlu disimpan.")
    except Exception as exc:
        rollback_errors=[]
        if database_changed and active_conn is not None and os.path.exists(snapshot_path):
            try:
                active_conn.rollback()
                rollback_conn=sqlite3.connect("file:"+snapshot_path+"?mode=ro",uri=True)
                try:
                    rollback_conn.backup(active_conn)
                    active_conn.commit()
                finally:
                    rollback_conn.close()
            except Exception as rollback_exc:
                rollback_errors.append("pemulihan database: "+str(rollback_exc))
        try:
            if installed_new_upload and os.path.isdir(upload_root):
                shutil.rmtree(upload_root)
            if moved_old_upload and os.path.lexists(upload_backup):
                os.replace(upload_backup,upload_root)
        except Exception as rollback_exc:
            rollback_errors.append("pemulihan folder upload: "+str(rollback_exc))
        detail="Restore bundle gagal; data aktif dipulihkan sejauh memungkinkan. Detail: "+str(exc)
        if rollback_errors:
            detail+=". PERHATIAN: "+"; ".join(rollback_errors)
        raise click.ClickException(detail)
    finally:
        if source_conn is not None:
            source_conn.close()
        if snapshot_conn is not None:
            snapshot_conn.close()
        shutil.rmtree(work,ignore_errors=True)

@app.cli.command("restore-db")
@click.argument("source_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--confirm", is_flag=True, help="Wajib untuk mengonfirmasi penggantian database aktif.")
def restore_db(source_path,confirm):
    """Restore a SQLite backup; automatically snapshots the current database first."""
    import click
    if not confirm:
        raise click.ClickException("Restore membatalkan/mengganti data aktif. Ulangi dengan --confirm setelah memastikan file backup.")
    if app.config.get("DATABASE_BACKEND", "sqlite")!="sqlite":
        raise click.ClickException("Perintah restore-db ini khusus SQLite. Pemulihan PostgreSQL harus menggunakan prosedur pg_restore yang tervalidasi.")
    init_db()
    active_path=app.config["DATABASE"]
    if active_path==":memory:":
        raise click.ClickException("Restore file tidak didukung untuk database in-memory.")
    source_path=os.path.abspath(source_path)
    active_path=os.path.abspath(active_path)
    if source_path==active_path:
        raise click.ClickException("File sumber tidak boleh sama dengan database aktif.")
    source=None
    snapshot=None
    try:
        source=sqlite3.connect("file:"+source_path+"?mode=ro",uri=True)
        if source.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise click.ClickException("File sumber gagal integrity_check.")
        foreign_key_issue=source.execute("PRAGMA foreign_key_check").fetchone()
        if foreign_key_issue:
            raise click.ClickException(
                "File sumber memiliki pelanggaran foreign key pada tabel "+str(foreign_key_issue[0])+
                "; database aktif tidak diubah."
            )
        tables={row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={"users","listings","rfqs","quotes","orders","notifications"}
        if not required.issubset(tables):
            raise click.ClickException("File sumber bukan backup AlatHub yang lengkap.")
        snapshot_path=active_path+".pre-restore-"+datetime.now(APP_TZ).strftime("%Y%m%d-%H%M%S")+".sqlite3"
        snapshot=sqlite3.connect(snapshot_path)
        db().backup(snapshot)
        snapshot.close()
        snapshot=None
        source.backup(db())
        db().commit()
        if db().execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise click.ClickException("Database hasil restore gagal integrity_check. Backup sebelum restore: "+snapshot_path)
        click.echo("Restore berhasil. Snapshot sebelum restore: "+snapshot_path)
    except click.ClickException:
        raise
    except Exception as exc:
        raise click.ClickException("Restore gagal; periksa backup sebelum restore dan log. Detail: "+str(exc))
    finally:
        if source: source.close()
        if snapshot: snapshot.close()

@app.cli.command("create-admin")
def create_admin():
    import click
    init_db()
    email=click.prompt("Admin email").strip().lower()
    company=click.prompt("Nama perusahaan/admin")
    password=click.prompt("Password",hide_input=True,confirmation_prompt=True)
    if len(password)<14: raise click.ClickException("Password admin minimal 14 karakter.")
    try:
        db().execute("INSERT INTO users(email,password_hash,role,company,created_at) VALUES(?,?,?,?,?)",
                     (email,generate_password_hash(password),"admin",company,datetime.now(timezone.utc).isoformat()))
        db().commit(); click.echo("Admin berhasil dibuat.")
    except sqlite3.IntegrityError: raise click.ClickException("Email sudah terdaftar.")

@app.cli.command("seed-demo")
def seed_demo():
    init_db()
    if os.environ.get("FLASK_ENV")=="production" or os.environ.get("RENDER")=="true": raise SystemExit("Demo seed dinonaktifkan di production.")
    users=[("buyer@alathub.local","BuyerDemo123!","buyer","PT Kontraktor Demo"),("supplier@alathub.local","SupplierDemo123!","supplier","PT Demo Alat"),("admin@alathub.local","AdminDemo123!","admin","AlatHub Admin")]
    for email,pw,role,company in users:
        db().execute("INSERT OR IGNORE INTO users(email,password_hash,role,company,created_at) VALUES(?,?,?,?,?)",(email,generate_password_hash(pw),role,company,datetime.now(timezone.utc).isoformat()))
    db().commit()
    click_rows=db().execute("SELECT id FROM users WHERE email='supplier@alathub.local'").fetchone()
    if click_rows:
        db().execute("INSERT INTO listings(supplier_id,kind,deal_type,title,description,category,brand,model,location,price,price_unit,status,created_at) SELECT ?,?,'rent',?,?,?,?,?,?,?,?,'approved',? WHERE NOT EXISTS(SELECT 1 FROM listings)",(click_rows["id"],"equipment","Excavator 20 Ton","Unit siap kerja","Excavator","Komatsu","PC200","Bekasi, Jawa Barat",1250000,"per hari",datetime.now(timezone.utc).isoformat()))
        db().commit()

register_transaction_attachment_routes(
    app, db=db, current_user=current_user,
    company_membership_for_user=company_membership_for_user,
    same_company_member=same_company_member, company_permission=company_permission,
    contact_sharing_reason=contact_sharing_reason,
    record_contact_moderation=record_contact_moderation, audit=audit, page=page,
)
register_contact_appeal_routes(
    app, db=db, current_user=current_user, login_required=login_required,
    role_required=role_required, contact_sharing_reason=contact_sharing_reason,
    record_contact_moderation=record_contact_moderation, audit=audit,
    notify_user=notify_user, page=page,
)

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=os.environ.get("FLASK_DEBUG")=="1")
