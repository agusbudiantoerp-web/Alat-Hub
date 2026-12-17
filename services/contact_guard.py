"""Heuristic guard against exchanging contact details outside AlatHub."""
from __future__ import annotations
import html
import re
import unicodedata
from urllib.parse import unquote
from dataclasses import dataclass

MAX_SAFE_TEXT_LENGTH = 10_000

SPOKEN_DIGITS = {
    "nol": "0", "kosong": "0", "zero": "0",
    "satu": "1", "one": "1", "dua": "2", "two": "2",
    "tiga": "3", "three": "3", "empat": "4", "four": "4",
    "lima": "5", "five": "5", "enam": "6", "six": "6",
    "tujuh": "7", "seven": "7", "delapan": "8", "eight": "8",
    "sembilan": "9", "nine": "9",
}
SPOKEN_NUMBER_PATTERN = re.compile(
    r"(?i)\b(?:" + "|".join(SPOKEN_DIGITS) +
    r")(?:[\s,;:/-]+(?:" + "|".join(SPOKEN_DIGITS) + r")){7,15}\b"
)
# Recognize phone numbers that mix numeric groups and spoken digits, e.g.
# "0812 tiga empat lima enam tujuh delapan sembilan nol". Candidates are
# blocked only when they normalize to a plausible 8–15 digit phone number.
PHONE_TOKEN_PATTERN = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:\d{1,4}|" + "|".join(SPOKEN_DIGITS) +
    r")(?:[\s,;:/().-]+(?:\d{1,4}|" + "|".join(SPOKEN_DIGITS) +
    r")){1,15}(?![A-Za-z0-9])"
)

# Cover common country-code and newer generic TLDs, not only legacy .com/.net.
# Keep the list explicit: a generic two-or-more-letter suffix would mistake
# ordinary prose such as "PT. AlatHub" for an external domain.
DOMAIN_SUFFIX_PATTERN = (
    r"com|net|org|id|co\.id|or\.id|ac\.id|go\.id|biz|info|me|io|app|site|xyz|"
    r"de|uk|au|sg|cn|jp|in|my|th|ph|vn|kr|tw|hk|ca|us|fr|nl|es|it|ru|br|za|nz|"
    r"ch|se|no|fi|be|at|pl|cz|tr|sa|ae|qa|mx|ar|cl|co|tv|cc|ai|gg|"
    r"dev|tech|online|store|shop|cloud|website|agency|solutions|company|finance|"
    r"engineering|digital|network|systems|services|global|world|pro|name|mobi|"
    r"jobs|travel|museum|edu|gov|mil|int"
)
IDN_DOMAIN_CANDIDATE = re.compile(
    r"(?i)(?<![@\w-])(?:[\w-]{1,63}\.)+(?:" + DOMAIN_SUFFIX_PATTERN + r")"
    r"(?![\w-])"
)

PATTERNS = (
    ("email", re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+(?![\w.-])")),
    ("phone", re.compile(r"(?<![A-Za-z0-9])(?:\+?\d[\d .()/\-]{7,}\d)(?![A-Za-z0-9])")),
    ("external_url", re.compile(r"(?i)\b(?:(?:https?|hxxps?|ftp)\s*:\s*/\s*/|www\.)\S+")),
    ("external_domain", re.compile(
        r"(?i)(?<![@\w-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
        r"(?:" + DOMAIN_SUFFIX_PATTERN + r")(?![\w-])"
    )),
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
    for _ in range(3):
        decoded = html.unescape(unquote(normalized))
        if decoded == normalized:
            break
        normalized = decoded
    normalized = unicodedata.normalize("NFKC", normalized)
    normalized = "".join(
        char for char in normalized
        if unicodedata.category(char) != "Cf"
    )
    # Unicode full stops are valid IDN separators and must not bypass
    # domain detection (for example, alatberat。co。id).
    normalized = normalized.translate(str.maketrans({
        "。": ".", "．": ".", "｡": ".",
    }))
    # Treat common spoken separators between digits as formatting, not obfuscation.
    normalized = re.sub(
        r"(?i)(?<=\d)\s*(?:titik|dot|slash|garis\s+miring|strip|dash)\s*(?=\d)",
        " ", normalized,
    )
    def to_ascii_domain(match):
        candidate = match.group(0)
        try:
            return candidate.encode("idna").decode("ascii")
        except UnicodeError:
            return candidate
    normalized = IDN_DOMAIN_CANDIDATE.sub(to_ascii_domain, normalized)
    normalized = re.sub(r"(?i)\s*(?:\[|\(|\{)\s*at\s*(?:\]|\)|\})\s*", "@", normalized)
    normalized = re.sub(r"(?i)\s*(?:\[|\(|\{)\s*dot\s*(?:\]|\)|\})\s*", ".", normalized)
    return normalized


def scan_contact_text(value: str | None) -> ContactScan:
    original = value or ""
    normalized = _normalize_for_contact_scan(original)
    found = []
    masked = normalized
    # Detect phone numbers written in words or mixing numeric groups with
    # spoken digits. Require an Indonesian/international prefix and plausible
    # digit count to avoid blocking ordinary quantities in prose.
    for match in PHONE_TOKEN_PATTERN.finditer(normalized):
        tokens = re.findall(
            r"(?i)\d{1,4}|(?:" + "|".join(SPOKEN_DIGITS) + r")",
            match.group(),
        )
        digits = "".join(
            token if token.isdigit() else SPOKEN_DIGITS[token.casefold()]
            for token in tokens
        )
        if digits.startswith(("0", "62")) and 8 <= len(digits) <= 15:
            found.append("phone")
            masked = masked.replace(match.group(), "[kontak disembunyikan]")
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
