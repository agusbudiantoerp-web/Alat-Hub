"""Heuristic guard against exchanging contact details outside AlatHub."""
from __future__ import annotations
import html
import re
import unicodedata
from urllib.parse import unquote
from dataclasses import dataclass

MAX_SAFE_TEXT_LENGTH = 10_000

PATTERNS = (
    ("email", re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+(?![\w.-])")),
    ("phone", re.compile(r"(?<![A-Za-z0-9])(?:\+?\d[\d .()\-]{7,}\d)(?![A-Za-z0-9])")),
    ("external_url", re.compile(r"(?i)\b(?:(?:https?|hxxps?|ftp)\s*:\s*/\s*/|www\.)\S+")),
    ("external_domain", re.compile(r"(?i)(?<![@\w-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|net|org|id|co\.id|or\.id|ac\.id|go\.id|biz|info|me|io|app|site|xyz)(?![\w-])")),
    ("social_handle", re.compile(r"(?i)\b(?:wa|whatsapp|telegram|line|wechat|instagram|ig|facebook|fb)\s*(?:[:@.]\s*@?[\w.+-]{3,}|\s+@+[\w.+-]{3,})")),
    ("obfuscated_contact", re.compile(r"(?i)\b(?:wa\s*(?:me|dot)|(?:wa|t|telegram|whatsapp|line)\s+dot\s+(?:me|com)|at\s*gmail\s*dot\s*com|at\s*outlook\s*dot\s*com|[\w.+-]{1,64}\s+at\s+[\w-]+(?:\s+dot\s+[\w-]+)+)\b")),
)

@dataclass(frozen=True)
class ContactScan:
    blocked: bool
    categories: tuple[str, ...]
    masked_text: str


def _normalize_for_contact_scan(value: str | None) -> str:
    """Normalize common Unicode and bracketed-contact evasions before scanning."""
    normalized = unicodedata.normalize("NFKC", value or "")
    # Decode common presentation-layer evasions before applying contact rules.
    # A small fixed number of passes handles nested entities/percent escapes
    # without permitting unbounded decoding work on user-controlled input.
    for _ in range(2):
        decoded = html.unescape(unquote(normalized))
        if decoded == normalized:
            break
        normalized = decoded
    normalized = unicodedata.normalize("NFKC", normalized)
    normalized = "".join(
        char for char in normalized
        if unicodedata.category(char) != "Cf"
    )
    normalized = re.sub(r"(?i)\s*(?:\[|\(|\{)\s*at\s*(?:\]|\)|\})\s*", "@", normalized)
    normalized = re.sub(r"(?i)\s*(?:\[|\(|\{)\s*dot\s*(?:\]|\)|\})\s*", ".", normalized)
    return normalized


def scan_contact_text(value: str | None) -> ContactScan:
    original = value or ""
    normalized = _normalize_for_contact_scan(original)
    found = []
    masked = normalized
    for category, pattern in PATTERNS:
        if pattern.search(normalized):
            found.append(category)
            masked = pattern.sub("[kontak disembunyikan]", masked)
    return ContactScan(bool(found), tuple(dict.fromkeys(found)),
        "[kontak disembunyikan]" if found else original)


def require_platform_safe_text(value: str | None) -> str:
    """Reject contact exchange and oversized free-text payloads at every call site."""
    text = value or ""
    if len(text) > MAX_SAFE_TEXT_LENGTH:
        raise ValueError(
            f"Teks terlalu panjang (maksimal {MAX_SAFE_TEXT_LENGTH:,} karakter)."
        )
    result = scan_contact_text(text)
    if result.blocked:
        raise ValueError("Pesan memuat informasi kontak atau tautan eksternal. Gunakan kanal komunikasi AlatHub.")
    return text
