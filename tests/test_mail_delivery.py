import pytest
from services import mail_delivery

class FakeSMTP:
    sent = []
    def __init__(self, *args, **kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def ehlo(self): pass
    def starttls(self, **kwargs): pass
    def login(self, username, password): pass
    def send_message(self, message): self.sent.append(message)

def test_returns_false_when_smtp_not_configured(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_FROM", raising=False)
    assert mail_delivery.send_company_invitation_email("member@example.com", "https://example.com/invite/token", "PT Demo", "staff") is False

def test_sends_tls_email_when_configured(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.com")
    monkeypatch.setattr(mail_delivery.smtplib, "SMTP", FakeSMTP)
    assert mail_delivery.send_company_invitation_email("member@example.com", "https://example.com/invite/token", "PT Demo", "procurement") is True
    assert FakeSMTP.sent[0]["To"] == "member@example.com"
    assert "https://example.com/invite/token" in FakeSMTP.sent[0].get_content()

def test_rejects_non_https_invitation_url(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.com")
    with pytest.raises(ValueError):
        mail_delivery.send_company_invitation_email("member@example.com", "http://example.com/invite/token", "PT Demo", "staff")

def test_smtp_failure_is_sanitized(monkeypatch):
    class BrokenSMTP(FakeSMTP):
        def __enter__(self): raise OSError("private server detail")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.com")
    monkeypatch.setattr(mail_delivery.smtplib, "SMTP", BrokenSMTP)
    with pytest.raises(mail_delivery.MailDeliveryError) as error:
        mail_delivery.send_company_invitation_email("member@example.com", "https://example.com/invite/token", "PT Demo", "staff")
    assert "private server detail" not in str(error.value)
