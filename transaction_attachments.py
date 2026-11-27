"""Private, transaction-scoped image evidence for AlatHub.

Only decoded and re-encoded raster images are accepted. Original bytes, EXIF
metadata, filenames and embedded active content are never served back.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import uuid
from datetime import datetime, timezone, timedelta

from flask import abort, redirect, request, send_file, url_for, flash
from PIL import Image, ImageOps, UnidentifiedImageError


TRANSACTION_ATTACHMENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS transaction_attachments (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    scope_type TEXT NOT NULL CHECK(scope_type IN ('delivery','warranty','invoice')),
    scope_id INTEGER NOT NULL,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    uploader_id INTEGER NOT NULL REFERENCES users(id),
    stored_filename TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL CHECK(mime_type IN ('image/jpeg','image/png','image/webp')),
    byte_size INTEGER NOT NULL CHECK(byte_size > 0 AND byte_size <= 5242880),
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transaction_attachments_scope
    ON transaction_attachments(order_id,scope_type,scope_id,created_at);
CREATE TRIGGER IF NOT EXISTS transaction_attachments_no_update
 BEFORE UPDATE ON transaction_attachments
 BEGIN SELECT RAISE(ABORT, 'transaction attachments are immutable'); END;
CREATE TRIGGER IF NOT EXISTS transaction_attachments_no_delete
 BEFORE DELETE ON transaction_attachments
 BEGIN SELECT RAISE(ABORT, 'transaction attachments are retained for audit'); END;
"""


def initialize_transaction_attachment_schema(connection):
    connection.executescript(TRANSACTION_ATTACHMENT_SCHEMA)


def _normalize_image(raw: bytes):
    if not raw or len(raw) > 5 * 1024 * 1024:
        raise ValueError("Ukuran bukti maksimal 5 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError("Bukti hanya menerima JPG, PNG, atau WEBP.")
            if source.width < 1 or source.height < 1 or source.width * source.height > 20_000_000:
                raise ValueError("Resolusi gambar tidak valid atau terlalu besar.")
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            source = ImageOps.exif_transpose(source)
            source.load()
            if source.mode not in ("RGB", "RGBA"):
                source = source.convert("RGBA" if "transparency" in source.info else "RGB")
            # Rebuild pixels in a fresh image to discard EXIF, GPS, comments,
            # embedded thumbnails, ICC profiles and other user-supplied metadata.
            clean = Image.new(source.mode, source.size)
            clean.paste(source)
            output = io.BytesIO()
            if source.mode == "RGBA":
                clean.save(output, format="PNG", optimize=True)
                extension, mime = ".png", "image/png"
            elif source.format == "WEBP":
                clean.save(output, format="WEBP", quality=86, method=6)
                extension, mime = ".webp", "image/webp"
            else:
                clean.save(output, format="JPEG", quality=88, optimize=True)
                extension, mime = ".jpg", "image/jpeg"
            data = output.getvalue()
            if not data or len(data) > 5 * 1024 * 1024:
                raise ValueError("Hasil pemrosesan gambar melebihi batas 5 MB.")
            return data, extension, mime
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("File gambar tidak valid atau tidak dapat diproses.") from exc


def register_transaction_attachment_routes(
    app, *, db, current_user, company_membership_for_user,
    same_company_member, company_permission, contact_sharing_reason,
    record_contact_moderation, audit, page,
):
    """Register the private evidence workspace and download endpoint."""

    def load_order_access(order_id):
        order = db().execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        actor = current_user()
        if not order or not actor:
            abort(404)
        buyer_side = same_company_member(order["buyer_id"], actor["id"])
        supplier_side = same_company_member(order["supplier_id"], actor["id"])
        if actor["role"] == "admin":
            buyer_side = supplier_side = True
        if not (buyer_side or supplier_side):
            abort(404)
        return order, buyer_side, supplier_side, actor

    def scope_access(order, scope_type, scope_id, buyer_side, supplier_side):
        table = {
            "delivery": ("order_deliveries", "manage_delivery", "receive_goods"),
            "warranty": ("warranty_claims", "manage_warranty", "open_warranty"),
            "invoice": ("order_commercial_invoices", "issue_invoice", "acknowledge_invoice"),
        }.get(scope_type)
        if not table:
            abort(400)
        table_name, supplier_action, buyer_action = table
        row = db().execute(
            f"SELECT id FROM {table_name} WHERE id=? AND order_id=?",
            (scope_id, order["id"]),
        ).fetchone()
        if not row:
            abort(404)
        if supplier_side and company_permission(supplier_action, "supplier"):
            return True
        if buyer_side and company_permission(buyer_action, "buyer"):
            return True
        return False

    @app.route("/order/<int:order_id>/evidence", methods=["GET", "POST"])
    def transaction_evidence_workspace(order_id):
        actor = current_user()
        if not actor:
            return redirect(url_for("login"))
        order, buyer_side, supplier_side, actor = load_order_access(order_id)
        membership = company_membership_for_user()
        if not membership and actor["role"] != "admin":
            abort(403)

        deliveries = db().execute(
            "SELECT id,status AS label FROM order_deliveries WHERE order_id=? ORDER BY id DESC",
            (order_id,),
        ).fetchall()
        claims = db().execute(
            "SELECT id,status AS label FROM warranty_claims WHERE order_id=? ORDER BY id DESC",
            (order_id,),
        ).fetchall()
        invoices = db().execute(
            "SELECT id,status AS label FROM order_commercial_invoices WHERE order_id=? ORDER BY id DESC",
            (order_id,),
        ).fetchall()

        if request.method == "POST":
            scope_type = (request.form.get("scope_type") or "").strip()
            try:
                scope_id = int(request.form.get("scope_id", ""))
            except (TypeError, ValueError):
                abort(400)
            if not scope_access(order, scope_type, scope_id, buyer_side, supplier_side):
                abort(403)
            upload = request.files.get("evidence")
            if not upload or not upload.filename:
                flash("Pilih foto bukti terlebih dahulu.")
                return redirect(request.url)
            original = os.path.basename(upload.filename).strip()
            original = re.sub(r"[\x00-\x1f\x7f]", "", original)[:120] or "evidence"
            blocked_reason = contact_sharing_reason(original)
            if blocked_reason:
                record_contact_moderation("transaction_attachment_filename", scope_id, blocked_reason)
                flash("Nama file tidak boleh memuat nomor kontak, email, atau tautan eksternal.")
                return redirect(request.url)
            raw = upload.stream.read(5 * 1024 * 1024 + 1)
            if len(raw) > 5 * 1024 * 1024:
                flash("Ukuran foto bukti maksimal 5 MB.")
                return redirect(request.url)
            try:
                clean, extension, mime = _normalize_image(raw)
            except ValueError as exc:
                flash(str(exc))
                return redirect(request.url)

            now_dt = datetime.now(timezone.utc)
            cutoff = (now_dt - timedelta(hours=24)).isoformat()
            order_count = db().execute(
                "SELECT COUNT(*) FROM transaction_attachments WHERE order_id=?", (order_id,)
            ).fetchone()[0]
            uploader_count = db().execute(
                "SELECT COUNT(*) FROM transaction_attachments WHERE uploader_id=? AND created_at>=?",
                (actor["id"], cutoff),
            ).fetchone()[0]
            if order_count >= 30 or uploader_count >= 15:
                flash("Batas bukti tercapai: maksimal 30 foto per order dan 15 foto per anggota dalam 24 jam.")
                return redirect(request.url)

            root = os.path.abspath(app.config["UPLOAD_FOLDER"])
            if os.path.islink(root):
                abort(500)
            private_dir = os.path.join(root, "private", "transaction-evidence")
            os.makedirs(private_dir, mode=0o700, exist_ok=True)
            real_dir = os.path.realpath(private_dir)
            if os.path.commonpath((os.path.realpath(root), real_dir)) != os.path.realpath(root):
                abort(500)
            try:
                os.chmod(real_dir, 0o700)
            except OSError:
                # Windows ACLs are managed by the host; deployment must still
                # restrict the private upload volume to the application identity.
                pass
            stored = uuid.uuid4().hex + extension
            target = os.path.join(real_dir, stored)
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(clean)
            now = now_dt.isoformat()
            try:
                cursor = db().execute(
                    """INSERT INTO transaction_attachments
                       (order_id,scope_type,scope_id,company_id,uploader_id,stored_filename,
                        original_filename,mime_type,byte_size,sha256,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (order_id, scope_type, scope_id, membership["company_id"], actor["id"],
                     stored, original, mime, len(clean), hashlib.sha256(clean).hexdigest(), now),
                )
                audit("transaction_evidence_uploaded", "transaction_attachment", cursor.lastrowid,
                      scope_type + ":" + str(scope_id))
                db().commit()
            except Exception:
                db().rollback()
                try:
                    os.remove(target)
                except FileNotFoundError:
                    pass
                raise
            flash("Foto bukti berhasil disimpan secara privat pada transaksi AlatHub.")
            return redirect(request.url)

        attachments = db().execute(
            """SELECT a.*,u.company AS uploader_company
               FROM transaction_attachments a JOIN users u ON u.id=a.uploader_id
               WHERE a.order_id=? ORDER BY a.id DESC""",
            (order_id,),
        ).fetchall()
        return page(
            "Dokumen dan bukti transaksi",
            """<div class=card><h1>Dokumen &amp; bukti transaksi</h1>
            <p>Order #{{order.id}}. Bukti hanya dapat dilihat anggota aktif dari dua organisasi yang terlibat dan admin AlatHub. File foto diproses ulang untuk menghapus metadata perangkat/lokasi. Jangan unggah foto yang menampilkan nomor telepon, email, QR kontak, atau tautan pribadi.</p>
            {% if can_upload %}<form method=post enctype=multipart/form-data>
            <input type=hidden name=_csrf value="{{csrf}}">
            <label>Jenis bukti</label><select name=scope_type required>
              <option value=delivery>Pengiriman / serah terima</option>
              <option value=warranty>Klaim garansi</option>
              <option value=invoice>Invoice komersial</option>
            </select>
            <label>Record terkait</label><select name=scope_id required>
              {% for x in deliveries %}<option value="{{x.id}}">Pengiriman #{{x.id}} — {{x.label}}</option>{% endfor %}
              {% for x in claims %}<option value="{{x.id}}">Klaim garansi #{{x.id}} — {{x.label}}</option>{% endfor %}
              {% for x in invoices %}<option value="{{x.id}}">Invoice #{{x.id}} — {{x.label}}</option>{% endfor %}
            </select>
            <label>Foto bukti (JPG/PNG/WEBP, maks. 5 MB)</label>
            <input type=file name=evidence accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp" required>
            <button>Simpan bukti privat</button></form>{% endif %}
            <h2>Riwayat lampiran</h2>
            {% for a in attachments %}<div class=card><b>{{a.scope_type|upper}} #{{a.scope_id}}</b>
              <p>{{a.original_filename}} · {{a.byte_size}} byte · {{a.created_at[:16]}} · {{a.uploader_company}}</p>
              <a href="{{url_for('transaction_evidence_download',attachment_id=a.id)}}">Lihat / unduh bukti</a>
            </div>{% else %}<p>Belum ada bukti transaksi.</p>{% endfor %}
            <p><a href="{{url_for('order_delivery_workspace',order_id=order.id)}}">Kembali ke pengiriman</a> · <a href="{{url_for('dashboard')}}">Dashboard</a></p></div>""",
            order=order, deliveries=deliveries, claims=claims, invoices=invoices, attachments=attachments,
            can_upload=bool(membership),
        )

    @app.get("/transaction-evidence/<int:attachment_id>")
    def transaction_evidence_download(attachment_id):
        actor = current_user()
        if not actor:
            return redirect(url_for("login"))
        attachment = db().execute(
            "SELECT * FROM transaction_attachments WHERE id=?", (attachment_id,)
        ).fetchone()
        if not attachment:
            abort(404)
        order, buyer_side, supplier_side, _ = load_order_access(attachment["order_id"])
        if actor["role"] != "admin" and not (buyer_side or supplier_side):
            abort(404)
        stored = attachment["stored_filename"] or ""
        match = re.fullmatch(r"([0-9a-f]{32})([.](?:jpg|png|webp))", stored)
        if not match:
            abort(404)
        root = os.path.realpath(os.path.join(app.config["UPLOAD_FOLDER"], "private", "transaction-evidence"))
        path = os.path.realpath(os.path.join(root, stored))
        if os.path.commonpath((root, path)) != root or not os.path.isfile(path):
            abort(404)
        expected = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[match.group(2)]
        if expected != attachment["mime_type"]:
            abort(404)
        response = send_file(
            path, mimetype=expected, as_attachment=True,
            download_name="alathub-evidence-" + str(attachment_id) + match.group(2),
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "sandbox"
        return response
