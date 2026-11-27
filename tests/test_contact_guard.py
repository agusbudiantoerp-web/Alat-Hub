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
        ("Lihat katalog https://example.com/catalog", "external_url"),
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
    ],
)
def test_contact_guard_normalizes_common_evasion_formats(message, category):
    result = scan_contact_text(message)
    assert result.blocked is True
    assert category in result.categories
    assert "[kontak disembunyikan]" in result.masked_text
