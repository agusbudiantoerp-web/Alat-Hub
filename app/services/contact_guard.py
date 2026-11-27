"""Defense-in-depth contact exchange guard for AlatHub.

This module only detects and masks obvious contact details in user-generated text.
It is not a substitute for authorization, moderation, attachment scanning, or payment
and order controls. Never use it to make a legal or fraud determination.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

# Indonesian and international phone formats, including common separators.
PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\+?\d[\d .()\-]{7,}\d)(?![A-Za-z0-9])"
)
EMAIL_RE = re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+(?![\w.-])")
URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
SOCIAL_RE = re.compile(
    r"(?i)(?:\b(?:wa|whatsapp|telegram|line|wechat|instagram|ig|"
    r"facebook|fb)\s*[:@.]?\s*)(?:@?[\w.+-]{3,}|\+?\d[\d .()-]{7,})"
)
OBFUSCATED_RE = re.compile(
    r"(?i)\b(?:"
    r"wa\s*(?:me|dot)|"
    r"at\s*gmail\s*dot\s*com|"
    r"at\s*outlook\s*dot\s*com|"
    r"dot\s*(?:com|id|net)"
    r")\b"
)

@dataclass(frozen=True)
class ContactScan:
    blocked: bool
    categories: tuple[str, ...]
    masked_text: str


def scan_contact_text(value: str | None) -> ContactScan:
    """Detect and mask common off-platform contact details in plain text."""
    text = value or ""
    found: list[str] = []
    masked = text

    patterns: Iterable[tuple[str, re.Pattern[str]]] = (
        ("email", EMAIL_RE),
        ("phone", PHONE_RE),
        ("external_url", URL_RE),
        ("social_handle", SOCIAL_RE),
        ("obfuscated_contact", OBFUSCATED_RE),
    )
    for category, pattern in patterns:
        if pattern.search(masked):
            found.append(category)
            masked = pattern.sub("[kontak disembunyikan]", masked)

    # De-duplicate while retaining stable category order.
    categories = tuple(dict.fromkeys(found))
    return ContactScan(bool(categories), categories, masked)


def require_platform_safe_text(value: str | None) -> str:
    """Return safe text or raise ValueError when contact exchange is detected."""
    result = scan_contact_text(value)
    if result.blocked:
        raise ValueError(
            "Pesan memuat informasi kontak atau tautan eksternal. "
            "Gunakan kanal komunikasi dan proses transaksi AlatHub."
        )
    return value or ""
