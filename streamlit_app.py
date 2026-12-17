"""AlatHub responsive marketplace preview for Streamlit Community Cloud."""
from __future__ import annotations

import html
import os
from decimal import Decimal

import streamlit as st

st.set_page_config(
    page_title="AlatHub | Marketplace Alat Berat",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Streamlit is only the presentation/development host. This branch remains isolated.
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Manrope:wght@400;500;600;700;800&display=swap');
:root { --ink:#152238; --muted:#718096; --orange:#ef7d22; --line:#e9edf2; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; color:var(--ink); }
.stApp { background:#f7f8fa; }
.block-container { max-width:1280px; padding:0 2.4rem 3rem; }
header[data-testid="stHeader"] { background:transparent; height:2.5rem; }
[data-testid="stSidebar"], [data-testid="collapsedControl"], #MainMenu, footer { display:none !important; }
div[data-testid="stVerticalBlock"] { gap: .8rem; }
.ah-nav { display:flex; align-items:center; justify-content:space-between; padding:20px 0 18px; border-bottom:1px solid #e8ebef; margin-bottom:22px; }
.ah-brand { font-family:Manrope,sans-serif; font-size:27px; font-weight:800; letter-spacing:-1.2px; color:#17263d; }
.ah-brand span { color:var(--orange); }
.ah-links { display:flex; gap:30px; align-items:center; color:#526176; font-size:13px; font-weight:700; }
.ah-links b { color:#17263d; }
.ah-actions { display:flex; gap:10px; align-items:center; font-size:13px; font-weight:700; }
.ah-login { color:#27364b; padding:10px 14px; }
.ah-join { background:#ef7d22; color:white; padding:11px 17px; border-radius:8px; }
.ah-hero { background:linear-gradient(112deg,#14243a 0%,#203b58 58%,#35536c 100%); border-radius:18px; padding:44px 48px; color:white; position:relative; overflow:hidden; margin:4px 0 22px; }
.ah-hero:after { content:' '; position:absolute; width:390px; height:390px; border:1px solid rgba(255,255,255,.12); border-radius:50%; right:-90px; top:-170px; box-shadow:0 0 0 45px rgba(255,255,255,.035),0 0 0 95px rgba(255,255,255,.025); }
.ah-kicker { font-size:11px; letter-spacing:2.4px; font-weight:800; color:#ffb36f; margin-bottom:15px; }
.ah-hero h1 { color:white; font-family:Manrope,sans-serif; font-size:clamp(30px,4vw,47px); line-height:1.13; letter-spacing:-1.5px; max-width:650px; margin:0 0 14px; font-weight:800; }
.ah-hero p { color:#d6e0e9; font-size:15px; line-height:1.7; max-width:570px; margin:0 0 24px; }
.ah-cta { display:inline-block; background:#f1842b; color:white !important; border-radius:8px; padding:13px 18px; font-weight:800; font-size:13px; margin-right:9px; }
.ah-cta.alt { background:rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.28); }
.ah-demo { display:inline-block; background:#fff4e9; color:#a9540e; font-size:10px; letter-spacing:1px; font-weight:800; border-radius:30px; padding:7px 11px; margin-bottom:14px; }
.ah-section-head { display:flex; justify-content:space-between; align-items:end; margin:30px 0 14px; }
.ah-eyebrow { color:#e77922; font-size:10px; letter-spacing:1.8px; font-weight:800; }
.ah-section-title { font-family:Manrope,sans-serif; font-size:24px; letter-spacing:-.7px; font-weight:800; margin-top:4px; color:#18283f; }
.ah-section-sub { color:#7b8797; font-size:12px; margin-top:4px; }
.ah-filter-title { font-size:13px; font-weight:800; color:#203149; margin:4px 0 2px; }
.ah-categories { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin:14px 0 26px; }
.ah-category { background:white; border:1px solid #edf0f3; border-radius:12px; padding:16px 17px; display:flex; gap:12px; align-items:center; }
.ah-cat-icon { width:42px; height:42px; border-radius:11px; background:#fff2e7; display:flex; align-items:center; justify-content:center; font-size:21px; }
.ah-cat-name { font-size:13px; font-weight:800; color:#24344b; }
.ah-cat-desc { font-size:10px; color:#8a95a4; margin-top:3px; }
.ah-card { background:white; border:1px solid #e9edf2; border-radius:13px; overflow:hidden; height:100%; box-shadow:0 3px 12px rgba(19,37,59,.035); }
.ah-photo { height:150px; background:linear-gradient(135deg,#d8e0e6,#9eabb6); position:relative; display:flex; align-items:center; justify-content:center; font-size:56px; }
.ah-photo.sale { background:linear-gradient(135deg,#e9e4dc,#b9c2c5); }
.ah-photo.rent { background:linear-gradient(135deg,#dce7e8,#a6b9bb); }
.ah-photo span { filter:drop-shadow(0 5px 5px rgba(0,0,0,.16)); }
.ah-tag { position:absolute; left:12px; top:12px; background:#fff; color:#29384c; padding:6px 9px; border-radius:5px; font-size:9px; font-weight:800; letter-spacing:.6px; }
.ah-card-body { padding:15px 15px 16px; }
.ah-card-title { color:#1c2c42; font-size:14px; line-height:1.35; font-weight:800; min-height:38px; }
.ah-specs { color:#7b8796; font-size:10px; margin:7px 0 11px; }
.ah-price { color:#e47720; font-size:16px; font-weight:800; }
.ah-price small { color:#8b96a4; font-size:10px; font-weight:500; }
.ah-card-foot { border-top:1px solid #eff1f4; margin-top:12px; padding-top:10px; display:flex; justify-content:space-between; gap:5px; color:#738093; font-size:10px; }
.ah-supplier { color:#41536b; font-weight:700; }
.ah-empty { background:white; border:1px dashed #d7dee6; padding:35px; text-align:center; color:#778496; border-radius:12px; }
.ah-bottom { margin-top:36px; border-radius:16px; padding:30px 34px; background:#fff1e5; display:flex; justify-content:space-between; align-items:center; gap:20px; }
.ah-bottom h3 { font-family:Manrope,sans-serif; font-size:21px; margin:0 0 5px; color:#1b2b40; }
.ah-bottom p { margin:0; color:#68788a; font-size:12px; }
.ah-footer { color:#8b96a4; font-size:10px; border-top:1px solid #e8ebef; padding:22px 0 0; margin-top:26px; display:flex; justify-content:space-between; }
div[data-testid="stSelectbox"] label, div[data-testid="stTextInput"] label { font-size:11px; font-weight:700; color:#5e6d80; }
div[data-testid="stSelectbox"] div[data-baseweb="select"] > div, div[data-testid="stTextInput"] input { border-radius:8px; border-color:#e3e8ee; background:white; min-height:42px; }
div[data-testid="stButton"] button { border-radius:8px; font-weight:700; }
@media(max-width:760px) {
 .block-container { padding:0 1rem 2rem; }
 .ah-nav { flex-wrap:wrap; gap:12px; }
 .ah-links { display:none; }
 .ah-hero { padding:30px 24px; }
 .ah-categories { grid-template-columns:repeat(2,1fr); }
 .ah-bottom { display:block; }
}
</style>
""", unsafe_allow_html=True)

def esc(value) -> str:
    return html.escape(str(value if value not in (None, "") else "—"))

def rupiah(value) -> str:
    if value is None:
        return "Hubungi supplier"
    try:
        return "Rp " + f"{Decimal(str(value)):,.0f}".replace(",", ".")
    except Exception:
        return esc(value)

def render_product_card(item: dict) -> None:
    business = item.get("business_type", "sale")
    label = "RENTAL / SEWA" if business == "rental" else "JUAL BELI"
    icon = item.get("icon", "🏗️")
    price = item.get("price", "Hubungi supplier")
    price_unit = str(item.get("price_unit") or "hari").strip()
    suffix = f" / {price_unit}" if business == "rental" and price_unit and f"/{price_unit}" not in str(price).replace(" ", "") else ""
    price_text = esc(str(price) + suffix)
    markup = f"""
    <div class="ah-card">
      <div class="ah-photo {'rent' if business == 'rental' else 'sale'}">
        <span>{icon}</span><div class="ah-tag">{label}</div>
      </div>
      <div class="ah-card-body">
        <div class="ah-card-title">{esc(item.get('title'))}</div>
        <div class="ah-specs">{esc(item.get('brand'))} · {esc(item.get('model'))} · Tahun {esc(item.get('year'))}</div>
        <div class="ah-price">{price_text}</div>
        <div class="ah-card-foot"><span>⌖ {esc(item.get('location'))}</span><span class="ah-supplier">{esc(item.get('supplier'))}</span></div>
      </div>
    </div>
    """
    st.markdown(markup, unsafe_allow_html=True)

def render_page(items: list[dict], total: int, verified: int, demo: bool) -> None:
    st.markdown("""
    <div class="ah-nav">
      <div class="ah-brand">Alat<span>Hub</span></div>
      <div class="ah-links"><b>Beranda</b><span>Alat Berat</span><span>Spare Part</span><span>Cara Kerja</span></div>
      <div class="ah-actions"><span class="ah-login">Masuk</span><span class="ah-join">Daftar Gratis ↗</span></div>
    </div>
    """, unsafe_allow_html=True)
    if demo:
        st.markdown('<div class="ah-demo">PREVIEW DEVELOPMENT · DATA DEMO</div>', unsafe_allow_html=True)
    st.markdown("""
    <div class="ah-hero">
      <div class="ah-kicker">PROCUREMENT, SIMPLIFIED</div>
      <h1>Temukan alat berat &amp; spare part. Lebih mudah, lebih terukur.</h1>
      <p>Platform pengadaan B2B untuk kebutuhan konstruksi dan pertambangan. Jelajahi unit, bandingkan penawaran, dan temukan mitra pengadaan dalam satu tempat.</p>
      <span class="ah-cta">Jelajahi Marketplace&nbsp; ↗</span>
      <span class="ah-cta alt">Daftar sebagai Supplier</span>
    </div>
    """, unsafe_allow_html=True)
    m1, m2, m3 = st.columns(3)
    m1.metric("Total listing", f"{total:,}")
    m2.metric("Supplier terverifikasi", f"{verified:,}")
    m3.metric("Hasil pencarian", f"{len(items):,}")
    st.markdown("""
    <div class="ah-section-head"><div><div class="ah-eyebrow">KATEGORI UTAMA</div>
    <div class="ah-section-title">Apa yang Anda butuhkan?</div>
    <div class="ah-section-sub">Temukan unit dan komponen untuk mendukung operasional proyek Anda.</div></div></div>
    <div class="ah-categories">
      <div class="ah-category"><div class="ah-cat-icon">🚜</div><div><div class="ah-cat-name">Excavator</div><div class="ah-cat-desc">Unit &amp; rental</div></div></div>
      <div class="ah-category"><div class="ah-cat-icon">🚛</div><div><div class="ah-cat-name">Dump Truck</div><div class="ah-cat-desc">Angkutan material</div></div></div>
      <div class="ah-category"><div class="ah-cat-icon">⚙️</div><div><div class="ah-cat-name">Spare Part</div><div class="ah-cat-desc">Komponen &amp; suku cadang</div></div></div>
      <div class="ah-category"><div class="ah-cat-icon">🏗️</div><div><div class="ah-cat-name">Alat Konstruksi</div><div class="ah-cat-desc">Peralatan proyek</div></div></div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown("""
    <div class="ah-section-head"><div><div class="ah-eyebrow">MARKETPLACE</div>
    <div class="ah-section-title">Temukan unit pilihan</div>
    <div class="ah-section-sub">Gunakan filter untuk menemukan penawaran yang sesuai kebutuhan.</div></div></div>
    """, unsafe_allow_html=True)
    f1, f2, f3, f4, f5 = st.columns([2.2, 1.2, 1.2, 1.3, 1.1])
    with f1:
        keyword = st.text_input("Cari unit / merek / model", placeholder="Contoh: Excavator Komatsu PC200", key="filter_keyword")
    with f2:
        kind = st.selectbox("Jenis bisnis", ["Semua", "Jual beli", "Rental"])
    with f3:
        categories = ["Semua"] + sorted({str(x.get("category") or "Lainnya") for x in items})
        category = st.selectbox("Jenis unit", categories)
    with f4:
        brands = ["Semua"] + sorted({str(x.get("brand") or "Lainnya") for x in items})
        brand = st.selectbox("Merek", brands)
    with f5:
        years = ["Semua"] + sorted({str(x.get("year")) for x in items if x.get("year")}, reverse=True)
        year = st.selectbox("Tahun", years)
    f6, f7, f8 = st.columns([1.3, 1.2, 3.3])
    with f6:
        locations = ["Semua"] + sorted({str(x.get("location") or x.get("province") or "Lainnya") for x in items})
        location = st.selectbox("Lokasi", locations)
    with f7:
        st.write("")
        st.write("")
        st.caption("Menampilkan penawaran")
    with f8:
        st.write("")
        st.write("")
        st.caption("Supplier terverifikasi · Informasi harga bersifat indikatif")
    selected = []
    for item in items:
        haystack = " ".join(str(item.get(k, "")) for k in ("title", "brand", "model", "category", "location", "supplier")).lower()
        if keyword and keyword.lower() not in haystack:
            continue
        if kind == "Jual beli" and item.get("business_type") == "rental":
            continue
        if kind == "Rental" and item.get("business_type") != "rental":
            continue
        if category != "Semua" and str(item.get("category") or "Lainnya") != category:
            continue
        if brand != "Semua" and str(item.get("brand") or "Lainnya") != brand:
            continue
        if year != "Semua" and str(item.get("year")) != year:
            continue
        if location != "Semua" and str(item.get("location") or item.get("province") or "Lainnya") != location:
            continue
        selected.append(item)
    st.markdown('<div class="ah-section-head"><div><div class="ah-eyebrow">PENAWARAN TERBARU</div><div class="ah-section-title">Listing pilihan</div></div></div>', unsafe_allow_html=True)
    if not selected:
        st.markdown('<div class="ah-empty">Belum ada listing yang sesuai dengan filter Anda.</div>', unsafe_allow_html=True)
    else:
        for start in range(0, len(selected), 3):
            cols = st.columns(3, gap="medium")
            for col, item in zip(cols, selected[start:start+3]):
                with col:
                    render_product_card(item)
    st.markdown("""
    <div class="ah-bottom"><div><h3>Perlu penawaran untuk kebutuhan proyek?</h3>
    <p>Jangkau supplier dan temukan solusi pengadaan untuk operasional Anda.</p></div>
    <span class="ah-cta">Jadi Supplier AlatHub&nbsp; ↗</span></div>
    <div class="ah-footer"><span>© 2026 AlatHub · B2B Procurement Marketplace</span><span>Alat Berat &nbsp;·&nbsp; Spare Part &nbsp;·&nbsp; Rental</span></div>
    """, unsafe_allow_html=True)
    if demo:
        st.caption("Catatan: ini adalah pratinjau pengembangan dengan data contoh. Registrasi, login, RFQ, dan transaksi belum aktif di versi ini.")

def read_secret(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name, default)
        return str(value) if value is not None else default
    except Exception:
        return default

for key in ("DATABASE_URL", "SECRET_KEY", "FLASK_ENV", "RATELIMIT_STORAGE_URI"):
    value = read_secret(key)
    if value:
        os.environ[key] = value

database_url = os.getenv("DATABASE_URL", "").strip()
secret_key = os.getenv("SECRET_KEY", "").strip()

if not database_url or not secret_key:
    demo_rows = [
        {"title":"Excavator Hydraulic 20 Ton","business_type":"rental","category":"Excavator","brand":"Komatsu","model":"PC200","year":2022,"location":"Balikpapan, Kalimantan Timur","province":"Kalimantan Timur","price":"Rp 3.500.000","supplier":"PT Demo Alat","icon":"🚜"},
        {"title":"Dump Truck 20 m³","business_type":"sale","category":"Dump Truck","brand":"Hino","model":"FM 260 JD","year":2021,"location":"Samarinda, Kalimantan Timur","province":"Kalimantan Timur","price":"Rp 850.000.000","supplier":"CV Contoh Tambang","icon":"🚛"},
        {"title":"Wheel Loader 3 m³","business_type":"rental","category":"Wheel Loader","brand":"Caterpillar","model":"950 GC","year":2023,"location":"Jakarta Utara, DKI Jakarta","province":"DKI Jakarta","price":"Rp 4.000.000","supplier":"PT Demo Konstruksi","icon":"🏗️"},
        {"title":"Motor Grader","business_type":"sale","category":"Motor Grader","brand":"XCMG","model":"GR180","year":2020,"location":"Banjarmasin, Kalimantan Selatan","province":"Kalimantan Selatan","price":"Rp 1.250.000.000","supplier":"PT Contoh Machinery","icon":"🚜"},
        {"title":"Genset 500 kVA","business_type":"rental","category":"Genset","brand":"Perkins","model":"500 kVA","year":2024,"location":"Bekasi, Jawa Barat","province":"Jawa Barat","price":"Rp 2.000.000","supplier":"CV Demo Energi","icon":"⚙️"},
        {"title":"Bulldozer D6","business_type":"sale","category":"Bulldozer","brand":"Caterpillar","model":"D6","year":2022,"location":"Balikpapan, Kalimantan Timur","province":"Kalimantan Timur","price":"Rp 2.100.000.000","supplier":"PT Demo Alat","icon":"🚜"},
    ]
    render_page(demo_rows, len(demo_rows), 4, True)
    st.stop()

try:
    from app import Company, Listing, create_app, db
    normalized_url = database_url.replace("postgres://", "postgresql+psycopg://", 1).replace("postgresql://", "postgresql+psycopg://", 1)
    flask_app = create_app({
        "TESTING": False,
        "SECRET_KEY": secret_key,
        "SQLALCHEMY_DATABASE_URI": normalized_url,
        "SESSION_COOKIE_SECURE": True,
    })
except Exception as exc:
    st.error("Aplikasi gagal terhubung ke database pengujian.")
    st.exception(exc)
    st.stop()

with flask_app.app_context():
    try:
        query = Listing.query.join(Company).filter(
            Listing.status == "published",
            Company.verification_status == "verified",
        )
        all_count = query.count()
        verified_count = db.session.query(Company.id).filter(Company.verification_status == "verified").count()
        rows = query.order_by(Listing.created_at.desc()).limit(300).all()
        items = []
        for row in rows:
            items.append({
                "title": row.title,
                "business_type": "rental" if row.business_type == "rental" or row.listing_type == "rental" else "sale",
                "category": row.category,
                "brand": row.brand,
                "model": row.model,
                "year": row.unit_year,
                "location": f"{row.city}, {row.province}",
                "province": row.province,
                "price": rupiah(row.price_amount),
                "price_unit": row.price_unit,
                "supplier": row.company.name,
                "icon": "🚜" if "excav" in str(row.category).lower() else "🚛" if "truck" in str(row.category).lower() else "🏗️",
            })
        render_page(items, all_count, verified_count, False)
    except Exception as exc:
        st.error("Database belum siap. Pastikan migrasi Alembic sudah diterapkan pada database pengujian.")
        st.exception(exc)
