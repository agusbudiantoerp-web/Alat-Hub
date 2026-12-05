"""Defense-in-depth tests for transactional email contact screening."""
import app as app_module
from app import Company, EmailOutbox, User, create_app, db


def test_transactional_email_falls_back_when_message_contains_contact_details():
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    with application.app_context():
        db.create_all()
        company = Company(
            name="PT Email Privacy",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        member = User(
            email="email-privacy-supplier@company.test",
            role="supplier",
            company=company,
        )
        member.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member])
        db.session.commit()

        with application.test_request_context("/"):
            app_module.enqueue_company_email(
                company.id,
                "privacy-regression:1",
                "Pembaruan transaksi AlatHub",
                "Alasan admin: hubungi WA 0812-3456-7890 untuk tindak lanjut.",
                "/dashboard",
            )
        notice = EmailOutbox.query.filter_by(
            recipient_email=member.email,
            status="pending",
        ).one()
        assert "0812-3456-7890" not in notice.body
        assert notice.subject == "Pembaruan transaksi AlatHub"
        assert "Silakan masuk ke AlatHub" in notice.body
        db.session.remove()
        db.drop_all()
