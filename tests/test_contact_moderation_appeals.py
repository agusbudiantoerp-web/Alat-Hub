from datetime import datetime, timezone

import app as alathub
from app import app as flask_app, db
from werkzeug.security import generate_password_hash


def _csrf(client, path="/login"):
    client.get(path)
    with client.session_transaction() as session:
        return session["_csrf"]


def _register(client, email, company):
    return client.post("/register", data={
        "_csrf": _csrf(client, "/register"),
        "email": email,
        "company": company,
        "phone": "+6281234567890",
        "role": "buyer",
        "password": "StrongPass123!",
    }, follow_redirects=True)


def _login(client, email, password="StrongPass123!"):
    return client.post("/login", data={
        "_csrf": _csrf(client),
        "email": email,
        "password": password,
    }, follow_redirects=True)


def test_contact_moderation_appeal_and_admin_decision(tmp_path):
    old_config = dict(flask_app.config)
    database_path = str(tmp_path / "moderation_appeals.sqlite3")
    flask_app.config.update(
        TESTING=True,
        SECRET_KEY="moderation-appeal-test-secret",
        DATABASE_BACKEND="sqlite",
        DATABASE=database_path,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    alathub._initialized_databases.discard(database_path)
    try:
        buyer = flask_app.test_client()
        outsider = flask_app.test_client()
        admin = flask_app.test_client()
        _register(buyer, "appeal-user@example.com", "PT Appeal User")
        _register(outsider, "appeal-outsider@example.com", "PT Appeal Outsider")
        with flask_app.app_context():
            buyer_id = db().execute(
                "SELECT id FROM users WHERE email=?", ("appeal-user@example.com",)
            ).fetchone()["id"]
            now = datetime.now(timezone.utc).isoformat()
            event_id = db().execute(
                """INSERT INTO contact_moderation_events
                   (context_type,context_id,actor_id,reason_code,created_at)
                   VALUES('conversation',77,?,'phone_number',?)""",
                (buyer_id, now),
            ).lastrowid
            db().execute(
                """INSERT INTO users(email,password_hash,role,company,created_at)
                   VALUES(?,?,?,?,?)""",
                ("moderation-admin@example.com",
                 generate_password_hash("StrongAdminPass123!"),
                 "admin", "AlatHub Admin", now),
            )
            db().commit()

        _login(buyer, "appeal-user@example.com")
        appeal_path = "/moderation/appeals"
        response = buyer.post(appeal_path, data={
            "_csrf": _csrf(buyer, appeal_path),
            "event_id": str(event_id),
            "explanation": "Saya sedang menulis nomor komponen teknis, bukan nomor kontak pribadi. Mohon tinjau konteksnya.",
        }, follow_redirects=True)
        assert response.status_code == 200
        assert b"Banding terkirim" in response.data
        duplicate = buyer.post(appeal_path, data={
            "_csrf": _csrf(buyer, appeal_path),
            "event_id": str(event_id),
            "explanation": "Saya mengajukan penjelasan kedua untuk event yang sama dan meminta pemeriksaan ulang.",
        }, follow_redirects=True)
        assert duplicate.status_code == 200
        assert b"sudah pernah diajukan" in duplicate.data

        _login(outsider, "appeal-outsider@example.com")
        denied = outsider.post(appeal_path, data={
            "_csrf": _csrf(outsider, appeal_path),
            "event_id": str(event_id),
            "explanation": "Saya ingin mengajukan banding atas deteksi yang bukan berasal dari akun saya.",
        })
        assert denied.status_code == 404

        _login(admin, "moderation-admin@example.com", "StrongAdminPass123!")
        admin_path = "/admin/contact-moderation/appeals"
        queue = admin.get(admin_path)
        assert queue.status_code == 200
        assert b"Penjelasan pengguna" in queue.data
        decided = admin.post(admin_path, data={
            "_csrf": _csrf(admin, admin_path),
            "appeal_id": "1",
            "decision": "accepted",
            "decision_note": "Banding diterima sebagai kemungkinan false positive pada konteks teknis ini.",
        }, follow_redirects=True)
        assert decided.status_code == 200

        _login(buyer, "appeal-user@example.com")
        history = buyer.get(appeal_path)
        assert history.status_code == 200
        assert b"ACCEPTED" in history.data
        with flask_app.app_context():
            appeal = db().execute(
                "SELECT status,reviewer_id FROM contact_moderation_appeals"
            ).fetchone()
            events = db().execute(
                "SELECT COUNT(*) FROM contact_moderation_appeal_events"
            ).fetchone()[0]
            assert appeal["status"] == "accepted"
            assert appeal["reviewer_id"] is not None
            assert events == 2
    finally:
        flask_app.config.clear()
        flask_app.config.update(old_config)
        alathub._initialized_databases.discard(database_path)
