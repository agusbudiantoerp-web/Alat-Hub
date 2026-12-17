"""Compatibility facade for AlatHub's canonical contact-exchange guard.

Keep legacy imports under app.services on the same normalization, evasion
handling, and length limits used by the application. The implementation lives
in services.contact_guard; do not maintain a second set of patterns.
"""
from services.contact_guard import (
    MAX_SAFE_TEXT_LENGTH,
    ContactScan,
    require_platform_safe_text,
    scan_contact_text,
)

__all__ = [
    "MAX_SAFE_TEXT_LENGTH",
    "ContactScan",
    "require_platform_safe_text",
    "scan_contact_text",
]
