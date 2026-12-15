"""Focused integration checks for Flask-Limiter enforcement."""

from app import create_app, db


def test_login_post_is_rate_limited_when_limiter_is_enabled():
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "rate-limit-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": True,
        "RATELIMIT_STORAGE_URI": "memory://",
    })

    with application.app_context():
        db.create_all()

    try:
        client = application.test_client()
        request_options = {"environ_overrides": {"REMOTE_ADDR": "198.51.100.77"}}

        for attempt in range(10):
            response = client.post(
                "/login",
                data={"email": "nobody@example.test", "password": "invalid-password"},
                **request_options,
            )
            assert response.status_code == 200, f"unexpected response on attempt {attempt + 1}"

        limited = client.post(
            "/login",
            data={"email": "nobody@example.test", "password": "invalid-password"},
            **request_options,
        )
        assert limited.status_code == 429
    finally:
        with application.app_context():
            db.session.remove()
            db.drop_all()
