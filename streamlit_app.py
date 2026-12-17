"""AlatHub Streamlit development console.

Read-only interface over the existing Flask/SQLAlchemy application. Business
workflows remain in Flask until dedicated, tested service/API adapters exist.
"""
from __future__ import annotations

import os
from decimal import Decimal

import pandas as pd
import streamlit as st
from sqlalchemy import or_

st.set_page_config(
    page_title="AlatHub Development",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("AlatHub")
st.caption("Development & testing environment — not for production use")
st.info(
    "Konsol Streamlit ini bersifat baca-saja dan menggunakan model data Flask "
    "AlatHub. Registrasi, login, RFQ, transaksi, dan administrasi belum "
    "diaktifkan di antarmuka ini. Jangan gunakan untuk transaksi atau data "
    "pelanggan sungguhan."
)

def read_secret(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name, default)
        return str(value) if value is not None else default
    except Exception:
        return default

# Credentials are supplied in Streamlit Cloud settings, never committed.
for key in ("DATABASE_URL", "SECRET_KEY", "FLASK_ENV", "RATELIMIT_STORAGE_URI"):
    value = read_secret(key)
    if value:
        os.environ[key] = value

database_url = os.getenv("DATABASE_URL", "").strip()
secret_key = os.getenv("SECRET_KEY", "").strip()
if not database_url or not secret_key:
    st.warning("Konfigurasi database belum tersedia.")
    st.markdown(
        """
Tambahkan nilai berikut di **App settings → Secrets**, menggunakan database
khusus pengujian:

```toml
DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DBNAME"
SECRET_KEY = "GANTI_DENGAN_RANDOM_SECRET_PANJANG"
FLASK_ENV = "development"
```

Jangan memakai database produksi atau menyimpan kredensial di GitHub.
        """
    )
    st.stop()

try:
    from app import Company, Listing, create_app, db

    normalized_database_url = database_url.replace(
        "postgres://", "postgresql+psycopg://", 1
    ).replace("postgresql://", "postgresql+psycopg://", 1)
    flask_app = create_app({
        "TESTING": False,
        "SECRET_KEY": secret_key,
        "SQLALCHEMY_DATABASE_URI": normalized_database_url,
        "SESSION_COOKIE_SECURE": True,
    })
except Exception as exc:
    st.error("Aplikasi Flask AlatHub gagal diinisialisasi.")
    st.exception(exc)
    st.stop()

with flask_app.app_context():
    try:
        # Schema is never created/altered here. Apply reviewed Alembic
        # migrations to the dedicated test database before connecting.
        total = Listing.query.count()
        published_query = (
            Listing.query.join(Company)
            .filter(
                Listing.status == "published",
                Company.verification_status == "verified",
            )
        )
        published_count = published_query.count()

        st.sidebar.header("Filter marketplace")
        keyword = st.sidebar.text_input("Kata kunci")
        business_type = st.sidebar.selectbox(
            "Jenis bisnis", ["Semua", "Jual beli", "Rental / sewa"]
        )

        def distinct_values(column):
            values = (
                db.session.query(column)
                .filter(column.isnot(None))
                .distinct()
                .order_by(column)
                .all()
            )
            return [value[0] for value in values if value[0] not in (None, "")]

        category_options = ["Semua", *distinct_values(Listing.category)]
        category = st.sidebar.selectbox("Jenis unit", category_options)
        brand_options = ["Semua", *distinct_values(Listing.brand)]
        brand = st.sidebar.selectbox("Merek", brand_options)
        province_options = ["Semua", *distinct_values(Listing.province)]
        province = st.sidebar.selectbox("Provinsi", province_options)
        year_values = sorted(distinct_values(Listing.unit_year), reverse=True)
        year_options = ["Semua", *[str(value) for value in year_values]]
        year = st.sidebar.selectbox("Tahun unit", year_options)

        query = published_query
        if keyword.strip():
            term = f"%{keyword.strip()}%"
            query = query.filter(or_(
                Listing.title.ilike(term),
                Listing.description.ilike(term),
                Listing.model.ilike(term),
            ))
        if business_type == "Jual beli":
            query = query.filter(Listing.business_type == "sale")
        elif business_type == "Rental / sewa":
            query = query.filter(Listing.business_type == "rental")
        if category != "Semua":
            query = query.filter(Listing.category == category)
        if brand != "Semua":
            query = query.filter(Listing.brand == brand)
        if province != "Semua":
            query = query.filter(Listing.province == province)
        if year != "Semua":
            query = query.filter(Listing.unit_year == int(year))

        listings = query.order_by(Listing.created_at.desc()).limit(300).all()
        a, b, c = st.columns(3)
        a.metric("Seluruh listing", f"{total:,}")
        b.metric("Listing publik terverifikasi", f"{published_count:,}")
        c.metric("Hasil filter", f"{len(listings):,}")

        st.subheader("Marketplace AlatHub")
        if not listings:
            st.info(
                "Belum ada listing publik yang cocok. Listing perusahaan "
                "yang belum diverifikasi tidak ditampilkan."
            )
        else:
            rows = []
            for item in listings:
                amount = item.price_amount
                price = (
                    f"Rp {Decimal(amount):,.0f}".replace(",", ".")
                    if amount is not None
                    else "Hubungi supplier / RFQ"
                )
                rows.append({
                    "Nama unit": item.title,
                    "Jenis bisnis": "Rental" if item.business_type == "rental" else "Jual beli",
                    "Jenis unit": item.category,
                    "Merek": item.brand or "—",
                    "Model": item.model or "—",
                    "Tahun": item.unit_year or "—",
                    "Lokasi": f"{item.city}, {item.province}",
                    "Harga indikatif": price,
                    "Supplier": item.company.name,
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        st.caption(
            "Data dibaca dari database pengujian AlatHub. Antarmuka ini tidak "
            "mengubah listing, akun, pesanan, atau pembayaran."
        )
    except Exception as exc:
        st.error(
            "Database belum siap atau migrasi belum diterapkan. Pastikan "
            "DATABASE_URL menunjuk ke database pengujian yang sudah menjalankan "
            "seluruh migrasi Alembic."
        )
        st.exception(exc)
