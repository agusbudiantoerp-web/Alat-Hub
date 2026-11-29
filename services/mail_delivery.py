"""Optional SMTP delivery for AlatHub transactional invitations."""
from __future__ import annotations
import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlparse

class MailDeliveryError(RuntimeError):
    """Raised when configured SMTP delivery fails."""

def smtp_is_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_FROM", "").strip())


def _configured_sender() -> str:
    """Return a safe configured From header or fail with a sanitized error."""
    sender = os.getenv("SMTP_FROM", "").strip()
    if not sender or len(sender) > 255 or "\r" in sender or "\n" in sender:
        raise MailDeliveryError("Konfigurasi alamat pengirim email tidak valid.")
    return sender

def send_company_invitation_email(recipient: str, invitation_url: str, company_name: str, company_role: str) -> bool:
    """Send an invitation email; return False when SMTP is not configured."""
    if not smtp_is_configured():
        return False
    parsed = urlparse(invitation_url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("Invitation URL must be an absolute HTTPS URL.")
    if any("\r" in value or "\n" in value for value in (recipient, company_name, company_role)):
        raise ValueError("Email fields contain invalid line breaks.")
    host = os.environ["SMTP_HOST"].strip()
    sender = _configured_sender()
    port = int(os.getenv("SMTP_PORT", "587"))
    if not 1 <= port <= 65535:
        raise ValueError("SMTP_PORT must be between 1 and 65535.")
    username = os.getenv("SMTP_USERNAME", "")
    password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = os.getenv("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes"}
    message = EmailMessage()
    message["Subject"] = f"Undangan bergabung dengan {company_name} di AlatHub"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        f"Anda diundang bergabung dengan {company_name} sebagai {company_role}.\n\n"
        f"Terima undangan melalui tautan aman berikut (berlaku terbatas):\n{invitation_url}\n\n"
        "Jika Anda tidak mengharapkan undangan ini, abaikan email ini."
    )
    try:
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context()) as smtp:
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=10) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        raise MailDeliveryError("SMTP invitation delivery failed.") from exc
    return True


def send_transactional_email(recipient: str, subject: str, body: str) -> bool:
    """Send a queued transactional email; return False when SMTP is not configured."""
    if not smtp_is_configured():
        return False
    if any("\r" in value or "\n" in value for value in (recipient, subject)):
        raise MailDeliveryError("Transactional email headers contain invalid line breaks.")
    if len(recipient) > 255 or len(subject) > 200 or len(body) > 5000:
        raise MailDeliveryError("Transactional email exceeds configured field limits.")
    host = os.environ["SMTP_HOST"].strip()
    sender = os.environ["SMTP_FROM"].strip()
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        if not 1 <= port <= 65535:
            raise ValueError("SMTP_PORT must be between 1 and 65535.")
        username = os.getenv("SMTP_USERNAME", "")
        password = os.getenv("SMTP_PASSWORD", "")
        use_ssl = os.getenv("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes"}
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = sender
        message["To"] = recipient
        message.set_content(body)
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context()) as smtp:
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=10) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        raise MailDeliveryError("Transactional SMTP delivery failed.") from exc
    return True
