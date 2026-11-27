"""Heuristic guard against exchanging contact details outside AlatHub."""
from __future__ import annotations
import re
from dataclasses import dataclass

PATTERNS = (
    ("email", re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+(?![\w.-])")),
    ("phone", re.compile(r"(?<![A-Za-z0-9])(?:\+?\d[\d .()\-]{7,}\d)(?![A-Za-z0-9])")),
    ("external_url", re.compile(r"(?i)\b(?:https?://|www\.)\S+")),
    ("social_handle", re.compile(r"(?i)\b(?:wa|whatsapp|telegram|line|wechat|instagram|ig|facebook|fb)\s*[:@.]?\s*(?:@?[\w.+-]{3,}|\+?\d[\d .()-]{7,})")),
    ("obfuscated_contact", re.compile(r"(?i)\b(?:wa\s*(?:me|dot)|at\s*gmail\s*dot\s*com|at\s*outlook\s*dot\s*com)\b")),
)

@dataclass(frozen=True)
class ContactScan:
    blocked: bool
    categories: tuple[str, ...]
    masked_text: str


def scan_contact_text(value: str | None) -> ContactScan:
    masked = value or ""
    found = []
    for category, pattern in PATTERNS:
        if pattern.search(masked):
            found.append(category)
            masked = pattern.sub("[kontak disembunyikan]", masked)
    return ContactScan(bool(found), tuple(dict.fromkeys(found)), masked)


def require_platform_safe_text(value: str | None) -> str:
    result = scan_contact_text(value)
    if result.blocked:
        raise ValueError("Pesan memuat informasi kontak atau tautan eksternal. Gunakan kanal komunikasi AlatHub.")
    return value or ""
