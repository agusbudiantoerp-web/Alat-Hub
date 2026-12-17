"""Smoke test for the database-free AlatHub Streamlit preview."""
from streamlit.testing.v1 import AppTest


def main() -> None:
    app = AppTest.from_file("streamlit_app.py").run(timeout=30)
    assert not app.exception, [element.message for element in app.exception]
    assert len(app.selectbox) == 5, f"Expected 5 marketplace filters, got {len(app.selectbox)}"
    assert len(app.text_input) >= 1, "Marketplace keyword search is missing"
    assert len(app.metric) == 3, f"Expected 3 summary metrics, got {len(app.metric)}"
    print("AlatHub Streamlit preview smoke test: PASS")


if __name__ == "__main__":
    main()
