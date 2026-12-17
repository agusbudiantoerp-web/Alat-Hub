"""Smoke test for AlatHub's interactive, database-free Streamlit preview."""
from pathlib import Path

from streamlit.testing.v1 import AppTest


def click_label(app, label: str):
    matches = [button for button in app.button if button.label == label]
    assert matches, f"Navigation button not found: {label}"
    matches[0].click()
    return app.run(timeout=30)


def page_contains(app, phrase: str) -> bool:
    return any(phrase in element.value for element in app.markdown)


def main() -> None:
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run(timeout=30)
    assert not app.exception, [element.message for element in app.exception]
    assert page_contains(app, "Satu platform untuk seluruh kebutuhan bisnis Anda.")
    click_label(app, "Spare Part")
    assert page_contains(app, "Spare Part &amp; Komponen"), "Spare-part page did not open"
    click_label(app, "Rental & Armada")
    assert page_contains(app, "Rental Alat Berat"), "Rental page did not open"
    click_label(app, "Komoditas")
    assert page_contains(app, "Jual Beli Komoditas"), "Commodity page did not open"
    click_label(app, "Jasa Bisnis")
    assert page_contains(app, "Jasa Profesional &amp; Operasional"), "Professional services page did not open"
    click_label(app, "Masuk")
    assert page_contains(app, "Selamat datang kembali"), "Login page did not open"
    click_label(app, "Daftar")
    assert page_contains(app, "Mulai bergabung dengan AlatHub"), "Registration page did not open"
    print("AlatHub interactive demo navigation smoke test: PASS")


if __name__ == "__main__":
    main()
