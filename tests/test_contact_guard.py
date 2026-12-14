import pytest

from services.contact_guard import require_platform_safe_text, scan_contact_text


def test_plain_business_message_is_allowed():
    message = "Mohon kirimkan penawaran sewa excavator 20 ton untuk proyek bulan depan."
    result = scan_contact_text(message)
    assert result.blocked is False
    assert result.masked_text == message


@pytest.mark.parametrize(
    "message,category",
    [
        ("Hubungi saya di procurement@example.co.id", "email"),
        ("WA 0812-3456-7890 untuk detail", "phone"),
        ("WA 0812/3456/7890 untuk detail", "phone"),
        ("Nomor 0812 titik 3456 titik 7890", "phone"),
        ("Nomor 0812 slash 3456 slash 7890", "phone"),
        ("Lihat katalog https://example.com/catalog", "external_url"),
        ("Lihat katalog hxxps://example.com/catalog", "external_url"),
        ("Gunakan ftp://example.com/file", "external_url"),
        ("Alamat: https : //example.com/catalog", "external_url"),
        ("Katalog tersedia di alatberat.co.id", "external_domain"),
        ("Gunakan tautan s.id/alat-hub", "external_domain"),
        ("Telegram @supplier_heavy", "social_handle"),
        ("email saya at gmail dot com", "obfuscated_contact"),
    ],
)
def test_contact_details_are_detected_and_masked(message, category):
    result = scan_contact_text(message)
    assert result.blocked is True
    assert category in result.categories
    assert "[kontak disembunyikan]" in result.masked_text


@pytest.mark.parametrize("message", [
    "WA untuk konfirmasi jadwal mobilisasi.",
    "Instagram kami sedang menyiapkan katalog unit.",
    "Mohon kirimkan revisi quotation melalui menu AlatHub.",
])
def test_platform_names_in_normal_business_sentences_are_allowed(message):
    result = scan_contact_text(message)
    assert result.blocked is False
    assert result.masked_text == message


def test_explicit_social_handle_is_blocked():
    result = scan_contact_text("Hubungi Instagram: @supplier_heavy")
    assert result.blocked is True
    assert "social_handle" in result.categories


def test_require_platform_safe_text_rejects_contact_exchange():
    with pytest.raises(ValueError, match="kontak"):
        require_platform_safe_text("WA 081234567890")


def test_require_platform_safe_text_accepts_normal_message():
    assert require_platform_safe_text("Mohon revisi harga per hari.") == "Mohon revisi harga per hari."


@pytest.mark.parametrize(
    "message,category",
    [
        ("Email procurement [at] example [dot] co [dot] id", "email"),
        ("Hubungi ０８１２-３４５６-７８９０", "phone"),
        ("WA 08\u200b12-3456-7890", "phone"),
        ("procurement at example dot co dot id", "obfuscated_contact"),
        ("Kirim pesan ke wa dot me slash 6281234567890", "obfuscated_contact"),
        ("Kontak via telegram dot me slash supplier alat", "obfuscated_contact"),
        ("Buka t dot me slash supplier", "obfuscated_contact"),
        ("Alamat: user＠example.co.id", "email"),
        ("Nomor ０８１２-３４５６-７８９０", "phone"),
        ("Nomor saya: nol delapan satu dua tiga empat lima enam tujuh delapan sembilan", "phone"),
        ("Kontak: enam dua delapan satu dua tiga empat lima enam tujuh delapan sembilan", "phone"),
        ("Nomor 0812 tiga empat lima enam tujuh delapan sembilan nol", "phone"),
        ("Kontak 62 delapan satu dua tiga empat lima enam tujuh delapan sembilan", "phone"),
    ],
)
def test_contact_guard_normalizes_common_evasion_formats(message, category):
    result = scan_contact_text(message)
    assert result.blocked is True
    assert category in result.categories
    assert "[kontak disembunyikan]" in result.masked_text


def test_free_text_limit_is_enforced_before_contact_scan():
    from services.contact_guard import MAX_SAFE_TEXT_LENGTH

    with pytest.raises(ValueError, match="terlalu panjang"):
        require_platform_safe_text("x" * (MAX_SAFE_TEXT_LENGTH + 1))


def test_free_text_at_limit_is_allowed():
    from services.contact_guard import MAX_SAFE_TEXT_LENGTH

    value = "x" * MAX_SAFE_TEXT_LENGTH
    assert require_platform_safe_text(value) == value



@pytest.mark.parametrize(
    "message,category",
    [
        ("Email: procurement%40example.com", "email"),
        ("Kontak: 0812&#45;3456&#45;7890", "phone"),
        ("Katalog: https&#58;&#47;&#47;example.com/unit", "external_url"),
        ("Email: procurement%20at%20example%20dot%20com", "obfuscated_contact"),
        ("Link: https%253A%252F%252Fexample.com", "external_url"),
        ("Nested link: https%25253A%25252F%25252Fexample.com", "external_url"),
    ],
)
def test_contact_guard_detects_percent_encoded_and_html_encoded_content(message, category):
    result = scan_contact_text(message)
    assert result.blocked is True
    assert category in result.categories
    assert "[kontak disembunyikan]" in result.masked_text


def test_contact_guard_keeps_ordinary_percent_and_html_text():
    message = "Diskon 10% untuk unit &amp; attachment dokumen penawaran."
    result = scan_contact_text(message)
    assert result.blocked is False
    assert result.masked_text == message


@pytest.mark.parametrize("message", [
    "Katalog tersedia di café.com",
    "Lihat unit di 例え.com",
    "Katalog tersedia di alatberat。co。id",
    "Katalog tersedia di alatberat．co．id",
    "Katalog tersedia di alatberat｡co｡id",
])
def test_contact_guard_detects_internationalized_domains_and_unicode_dots(message):
    result = scan_contact_text(message)
    assert result.blocked is True
    assert "external_domain" in result.categories
    assert "[kontak disembunyikan]" in result.masked_text


@pytest.mark.parametrize("message", [
    "Vendor site: supplier.example.de",
    "Catalog: alatberat.example.uk",
    "Listing: heavy-equipment.example.online",
    "International supplier: café.example.de",
])
def test_contact_guard_detects_common_country_and_modern_generic_tlds(message):
    result = scan_contact_text(message)
    assert result.blocked is True
    assert "external_domain" in result.categories
    assert "[kontak disembunyikan]" in result.masked_text


def test_contact_guard_does_not_block_company_abbreviations_as_domains():
    message = "PT. AlatHub mengirimkan quotation melalui dashboard."
    result = scan_contact_text(message)
    assert result.blocked is False
    assert result.masked_text == message

def _load_legacy_contact_guard():
    # app.py is a module, not a Python package; load this compatibility module
    # by its repository path instead of importing the invalid app.services name.
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "app" / "services" / "contact_guard.py"
    spec = importlib.util.spec_from_file_location("legacy_contact_guard", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_legacy_contact_guard_uses_canonical_normalization():
    from services.contact_guard import MAX_SAFE_TEXT_LENGTH

    legacy = _load_legacy_contact_guard()
    assert legacy.MAX_SAFE_TEXT_LENGTH == MAX_SAFE_TEXT_LENGTH
    evasive_message = "Email procurement [at] example [dot] co [dot] id"
    assert legacy.scan_contact_text(evasive_message).blocked is True
    with pytest.raises(ValueError, match="kontak"):
        legacy.require_platform_safe_text(evasive_message)

    unicode_domain = "Katalog tersedia di alatberat｡co｡id"
    assert legacy.scan_contact_text(unicode_domain).blocked is True
    with pytest.raises(ValueError, match="kontak"):
        legacy.require_platform_safe_text(unicode_domain)


def test_legacy_contact_guard_enforces_canonical_text_limit():
    legacy = _load_legacy_contact_guard()
    with pytest.raises(ValueError, match="terlalu panjang"):
        legacy.require_platform_safe_text("x" * (legacy.MAX_SAFE_TEXT_LENGTH + 1))
