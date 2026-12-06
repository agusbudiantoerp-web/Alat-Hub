# Contact Guard Integration Note

The legacy compatibility import at `app/services/contact_guard.py` now delegates to `services.contact_guard`.

The canonical service owns:
- Unicode NFKC normalization and removal of invisible formatting characters.
- Limited HTML-entity and percent-decoding normalization.
- Detection of email addresses, phone numbers, external URLs/domains, social handles, and common obfuscation patterns.
- IDN-to-ASCII normalization for internationalized domain labels and mapping of Unicode full-stop variants before external-domain detection.
- A maximum free-text length of 10,000 characters.

The legacy facade intentionally exports the same public symbols so older call sites cannot silently use a weaker duplicate implementation.

Upload filenames for listing photos, rental evidence, delivery evidence, and order documents are also normalized to a basename, contact-screened, and limited to 255 characters before storage.

The regression tests verify that the legacy facade shares the canonical normalization behavior and length limit. The guard remains heuristic text moderation; it does not provide OCR, QR decoding, or image-based moderation. Suppliers must not upload contact QR codes, business cards, or external contact details in listing photos; these require operational moderation because the text guard cannot inspect image pixels.
