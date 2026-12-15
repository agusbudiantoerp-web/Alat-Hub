"""Defense-in-depth tests for transactional email contact screening."""
import pytest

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



def test_transactional_email_rejects_contact_details_in_internal_target_path():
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
            name="PT Email Link Privacy",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        member = User(
            email="link-privacy-supplier@company.test",
            role="supplier",
            company=company,
        )
        admin = User(email="link-privacy-admin@company.test", role="admin", company=company)
        member.set_password("correct-horse-battery-staple")
        admin.set_password("correct-horse-battery-staple")
        db.session.add_all([company, member, admin])
        db.session.commit()

        with application.test_request_context("/"):
            with pytest.raises(ValueError, match="informasi kontak"):
                app_module.enqueue_company_email(
                    company.id,
                    "privacy-link-regression:1",
                    "Pembaruan transaksi AlatHub",
                    "Ada pembaruan transaksi.",
                    "/dashboard?ref=0812-3456-7890",
                )
            with pytest.raises(ValueError, match="informasi kontak"):
                app_module.enqueue_admin_email(
                    "privacy-admin-link-regression:1",
                    "Pembaruan operasional AlatHub",
                    "Ada pembaruan operasional.",
                    "/admin/reports?email=buyer@example.com",
                )

        assert EmailOutbox.query.count() == 0
        db.session.remove()
        db.drop_all()


def test_admin_transactional_email_queues_safe_internal_target():
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })
    with application.app_context():
        db.create_all()
        admin_company = Company(
            name="PT Email Ops Admin",
            province="DKI Jakarta",
            city="Jakarta",
            verification_status="verified",
        )
        admin = User(
            email="ops-admin@company.test",
            role="admin",
            company=admin_company,
            company_member_active=True,
        )
        admin.set_password("correct-horse-battery-staple")
        db.session.add_all([admin_company, admin])
        db.session.commit()

        with application.test_request_context("/"):
            app_module.enqueue_admin_email(
                "admin-safe-link-regression:1",
                "Pembaruan operasional AlatHub",
                "Ada pembaruan operasional.",
                "/admin/reports",
            )

        notice = EmailOutbox.query.filter_by(
            recipient_email=admin.email,
            status="pending",
        ).one()
        assert "Buka AlatHub:" in notice.body
        assert "/admin/reports" in notice.body
        assert notice.subject == "Pembaruan operasional AlatHub"
        db.session.remove()
        db.drop_all()
