"""Fair, auditable appeals for automated contact-moderation decisions."""
from datetime import datetime, timezone

from flask import abort, redirect, request, url_for, flash


CONTACT_APPEALS_SCHEMA = """
CREATE TABLE IF NOT EXISTS contact_moderation_appeals (
    id INTEGER PRIMARY KEY,
    moderation_event_id INTEGER NOT NULL REFERENCES contact_moderation_events(id),
    appellant_id INTEGER NOT NULL REFERENCES users(id),
    explanation TEXT NOT NULL CHECK(length(explanation) BETWEEN 30 AND 1500),
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','rejected')),
    reviewer_id INTEGER REFERENCES users(id),
    decision_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    UNIQUE(moderation_event_id,appellant_id)
);
CREATE INDEX IF NOT EXISTS idx_contact_moderation_appeals_status
    ON contact_moderation_appeals(status,created_at);
CREATE TABLE IF NOT EXISTS contact_moderation_appeal_events (
    id INTEGER PRIMARY KEY,
    appeal_id INTEGER NOT NULL REFERENCES contact_moderation_appeals(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    event_type TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contact_moderation_appeal_events
    ON contact_moderation_appeal_events(appeal_id,created_at);
CREATE TRIGGER IF NOT EXISTS contact_moderation_appeal_events_no_update
 BEFORE UPDATE ON contact_moderation_appeal_events
 BEGIN SELECT RAISE(ABORT, 'contact moderation appeal events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS contact_moderation_appeal_events_no_delete
 BEFORE DELETE ON contact_moderation_appeal_events
 BEGIN SELECT RAISE(ABORT, 'contact moderation appeal events are append-only'); END;
"""


def initialize_contact_appeals_schema(connection):
    connection.executescript(CONTACT_APPEALS_SCHEMA)


def register_contact_appeal_routes(
    app, *, db, current_user, login_required, role_required,
    contact_sharing_reason, record_contact_moderation, audit, notify_user, page,
):
    @app.route("/moderation/appeals", methods=["GET", "POST"])
    @login_required
    def contact_moderation_appeals():
        actor = current_user()
        if request.method == "POST":
            event_id = request.form.get("event_id", type=int)
            explanation = (request.form.get("explanation") or "").strip()
            event = db().execute(
                "SELECT * FROM contact_moderation_events WHERE id=? AND actor_id=?",
                (event_id, actor["id"]),
            ).fetchone() if event_id else None
            if not event:
                abort(404)
            if len(explanation) < 30 or len(explanation) > 1500:
                flash("Penjelasan banding harus 30–1.500 karakter.")
                return redirect(url_for("contact_moderation_appeals"))
            blocked = contact_sharing_reason(explanation)
            if blocked:
                flash("Banding tidak boleh memuat nomor kontak, email, atau tautan eksternal.")
                return redirect(url_for("contact_moderation_appeals"))
            existing = db().execute(
                "SELECT id FROM contact_moderation_appeals WHERE moderation_event_id=?",
                (event_id,),
            ).fetchone()
            if existing:
                flash("Banding untuk peristiwa ini sudah pernah diajukan.")
                return redirect(url_for("contact_moderation_appeals"))
            now = datetime.now(timezone.utc).isoformat()
            cursor = db().execute(
                """INSERT INTO contact_moderation_appeals
                   (moderation_event_id,appellant_id,explanation,status,created_at)
                   VALUES(?,?,?,'pending',?)
                   ON CONFLICT(moderation_event_id,appellant_id) DO NOTHING""",
                (event_id, actor["id"], explanation, now),
            )
            if cursor.rowcount != 1:
                db().rollback()
                flash("Banding untuk peristiwa ini sudah pernah diajukan.")
                return redirect(url_for("contact_moderation_appeals"))
            appeal_id = cursor.lastrowid
            db().execute(
                """INSERT INTO contact_moderation_appeal_events
                   (appeal_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'appeal_submitted',NULL,'pending',?,?)""",
                (appeal_id, actor["id"], explanation, now),
            )
            audit("contact_moderation_appeal_submitted", "contact_moderation_appeal", appeal_id)
            db().commit()
            flash("Banding terkirim. Tim AlatHub akan meninjau metadata moderasi dan penjelasan Anda.")
            return redirect(url_for("contact_moderation_appeals"))

        events = db().execute(
            """SELECT e.*,a.id AS appeal_id,a.status AS appeal_status,
                      a.decision_note,a.created_at AS appeal_created_at
               FROM contact_moderation_events e
               LEFT JOIN contact_moderation_appeals a ON a.moderation_event_id=e.id
               WHERE e.actor_id=? ORDER BY e.id DESC LIMIT 200""",
            (actor["id"],),
        ).fetchall()
        return page(
            "Banding moderasi",
            """<div class=card><h1>Banding moderasi kontak</h1>
            <p>Jika sistem salah menandai input Anda, ajukan banding dengan menjelaskan konteksnya. Konten yang diblokir memang tidak disimpan; tim hanya dapat meninjau kategori deteksi, konteks, waktu, dan penjelasan banding. Jangan menyalin kembali nomor telepon, email, QR kontak, atau tautan eksternal.</p>
            {% for e in events %}<div class=card><b>Peristiwa #{{e.id}} · {{e.reason_code}}</b>
              <p>{{e.context_type}} · {{e.created_at[:16]}}</p>
              {% if e.appeal_id %}<p>Status banding: <b>{{e.appeal_status|upper}}</b></p>
                {% if e.decision_note %}<p>Catatan admin: {{e.decision_note}}</p>{% endif %}
              {% else %}<form method=post><input type=hidden name=_csrf value="{{csrf}}">
                <input type=hidden name=event_id value="{{e.id}}">
                <label>Alasan banding (30–1.500 karakter)</label>
                <textarea name=explanation minlength=30 maxlength=1500 required></textarea>
                <button>Ajukan banding</button></form>{% endif %}
            </div>{% else %}<p>Belum ada peristiwa moderasi pada akun ini.</p>{% endfor %}
            </div>""",
            events=events,
        )

    @app.route("/admin/contact-moderation/appeals", methods=["GET", "POST"])
    @role_required("admin")
    def admin_contact_moderation_appeals():
        actor = current_user()
        if request.method == "POST":
            appeal_id = request.form.get("appeal_id", type=int)
            decision = request.form.get("decision", "")
            note = (request.form.get("decision_note") or "").strip()
            if decision not in ("accepted", "rejected") or not appeal_id:
                abort(400)
            if len(note) < 20 or len(note) > 1500:
                flash("Catatan keputusan minimal 20 karakter.")
                return redirect(url_for("admin_contact_moderation_appeals"))
            blocked = contact_sharing_reason(note)
            if blocked:
                flash("Catatan keputusan tidak boleh memuat informasi kontak.")
                return redirect(url_for("admin_contact_moderation_appeals"))
            appeal = db().execute(
                "SELECT * FROM contact_moderation_appeals WHERE id=?",
                (appeal_id,),
            ).fetchone()
            if not appeal:
                abort(404)
            if appeal["status"] != "pending":
                abort(409)
            now = datetime.now(timezone.utc).isoformat()
            changed = db().execute(
                """UPDATE contact_moderation_appeals
                   SET status=?,reviewer_id=?,decision_note=?,reviewed_at=?
                   WHERE id=? AND status='pending'""",
                (decision, actor["id"], note, now, appeal_id),
            )
            if changed.rowcount != 1:
                db().rollback()
                abort(409)
            db().execute(
                """INSERT INTO contact_moderation_appeal_events
                   (appeal_id,actor_id,event_type,from_status,to_status,note,created_at)
                   VALUES(?,?,'admin_decision','pending',?,?,?)""",
                (appeal_id, actor["id"], decision, note, now),
            )
            notify_user(
                appeal["appellant_id"],
                "Hasil banding moderasi",
                "Banding moderasi Anda telah ditinjau: " + decision + ".",
                "/moderation/appeals",
            )
            audit("contact_moderation_appeal_" + decision, "contact_moderation_appeal", appeal_id, note)
            db().commit()
            flash("Keputusan banding dicatat dan pengguna telah diberi notifikasi.")
            return redirect(url_for("admin_contact_moderation_appeals"))

        rows = db().execute(
            """SELECT a.*,u.email,u.company,e.context_type,e.context_id,e.reason_code,e.created_at AS blocked_at
               FROM contact_moderation_appeals a
               JOIN users u ON u.id=a.appellant_id
               JOIN contact_moderation_events e ON e.id=a.moderation_event_id
               ORDER BY CASE a.status WHEN 'pending' THEN 0 ELSE 1 END,a.id DESC LIMIT 500"""
        ).fetchall()
        return page(
            "Banding moderasi kontak",
            """<h1>Banding moderasi kontak</h1>
            <p>Peninjauan bersifat case-by-case. Input asli yang diblokir tidak tersedia dan tidak boleh direkonstruksi; keputusan hanya berlaku pada banding ini, bukan whitelist otomatis untuk input berikutnya.</p>
            {% for a in rows %}<div class=card><b>Banding #{{a.id}} · {{a.status|upper}}</b>
              <p>{{a.company}} · {{a.email}} · Peristiwa #{{a.moderation_event_id}} · {{a.reason_code}} · {{a.context_type}} #{{a.context_id or '—'}}</p>
              <p>Penjelasan pengguna: {{a.explanation}}</p>
              {% if a.decision_note %}<p>Keputusan: {{a.decision_note}}</p>{% endif %}
              {% if a.status=='pending' %}<form method=post><input type=hidden name=_csrf value="{{csrf}}">
                <input type=hidden name=appeal_id value="{{a.id}}">
                <label>Catatan keputusan (min. 20 karakter)</label><textarea name=decision_note minlength=20 maxlength=1500 required></textarea>
                <button name=decision value=accepted>Terima banding</button>
                <button name=decision value=rejected>Tolak banding</button></form>{% endif %}
            </div>{% else %}<p>Belum ada banding.</p>{% endfor %}""",
            rows=rows,
        )
