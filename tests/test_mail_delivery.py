import mail_delivery


def test_invitation_email_requires_secure_smtp_configuration(monkeypatch):
    for key in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM"):
        monkeypatch.delenv(key, raising=False)
    sent, status = mail_delivery.send_company_invitation(
        recipient="member@example.com",
        company_name="PT AlatHub",
        role="supplier manager",
        invitation_url="https://example.com/company/invitations/one-time-token",
        expires_at="2026-12-01T00:00:00",
    )
    assert sent is False
    assert status == "not_configured"


def test_invitation_email_uses_starttls_and_sends_one_time_link(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_SECURITY", "starttls")
    monkeypatch.setenv("SMTP_USERNAME", "mailer")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("SMTP_FROM", "AlatHub <noreply@example.com>")
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            calls.append(("ehlo",))

        def starttls(self, context):
            calls.append(("starttls", context is not None))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message):
            calls.append(("send", message["To"], message["Subject"], message.get_content()))

    monkeypatch.setattr(mail_delivery.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail_delivery.ssl, "create_default_context", lambda: object())
    sent, status = mail_delivery.send_company_invitation(
        recipient="member@example.com",
        company_name="PT AlatHub",
        role="supplier manager",
        invitation_url="https://example.com/company/invitations/one-time-token",
        expires_at="2026-12-01T00:00:00",
    )
    assert sent is True
    assert status == "sent"
    assert ("starttls", True) in calls
    assert any(call[0] == "send" and "one-time-token" in call[3] for call in calls)


def test_invitation_email_rejects_header_injection(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_SECURITY", "starttls")
    monkeypatch.setenv("SMTP_USERNAME", "mailer")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.com")
    sent, status = mail_delivery.send_company_invitation(
        recipient="member@example.com\r\nBcc: attacker@example.com",
        company_name="PT AlatHub",
        role="viewer",
        invitation_url="https://example.com/invite/token",
        expires_at="2026-12-01",
    )
    assert sent is False
    assert status == "invalid_address"
