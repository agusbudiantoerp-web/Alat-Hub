"""Minimal provider-neutral SMTP delivery for one-time company invitations."""
import os
import smtplib
import ssl
import re
from email.message import EmailMessage
from email.utils import parseaddr


def send_company_invitation(*, recipient, company_name, role, invitation_url, expires_at):
    """Send an invitation only when secure SMTP settings are fully configured.

    Returns (sent, status). Never logs credentials, recipient, or the token URL.
    """
    host = (os.environ.get("SMTP_HOST") or "").strip()
    username = (os.environ.get("SMTP_USERNAME") or "").strip()
    password = os.environ.get("SMTP_PASSWORD") or ""
    sender = (os.environ.get("SMTP_FROM") or "").strip()
    security = (os.environ.get("SMTP_SECURITY") or "starttls").strip().lower()
    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
    except (TypeError, ValueError):
        return False, "invalid_configuration"
    if not all((host, username, password, sender)) or security not in ("starttls", "ssl"):
        return False, "not_configured"
    if not (invitation_url or "").startswith("https://"):
        return False, "insecure_invitation_url"
    if not (1 <= port <= 65535) or any(ch.isspace() for ch in host):
        return False, "invalid_configuration"
    sender_address = parseaddr(sender)[1]
    recipient_address = parseaddr(recipient)[1]
    email_pattern = re.compile(r"^[^@\s]+@[^\s@]+\.[^\s@]+$")
    if (not email_pattern.fullmatch(sender_address) or
            not email_pattern.fullmatch(recipient_address) or
            any(ch in sender + recipient for ch in "\r\n")):
        return False, "invalid_address"
    safe_company = " ".join((company_name or "AlatHub").split())[:120]
    safe_role = " ".join((role or "anggota").split())[:80]

    message = EmailMessage()
    message["Subject"] = "Undangan bergabung ke organisasi " + safe_company
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        "Anda diundang bergabung ke organisasi " + safe_company + " di AlatHub.\n\n"
        "Peran: " + safe_role + "\n"
        "Tautan aktivasi (berlaku sampai " + expires_at + " UTC):\n"
        + invitation_url + "\n\n"
        "Tautan ini bersifat pribadi dan hanya dapat digunakan satu kali. "
        "Jika Anda tidak mengenal pengundang, abaikan email ini.\n"
    )
    try:
        context = ssl.create_default_context()
        if security == "ssl":
            with smtplib.SMTP_SSL(host, port, timeout=12, context=context) as client:
                client.login(username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=12) as client:
                client.ehlo()
                client.starttls(context=context)
                client.ehlo()
                client.login(username, password)
                client.send_message(message)
        return True, "sent"
    except (OSError, smtplib.SMTPException, ssl.SSLError, ValueError, TypeError):
        return False, "delivery_failed"
