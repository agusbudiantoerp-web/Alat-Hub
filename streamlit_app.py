"""AlatHub responsive marketplace preview for Streamlit Community Cloud."""
from __future__ import annotations

import html
import os
import math
from decimal import Decimal

import streamlit as st

st.set_page_config(
    page_title="AlatHub | B2B Procurement & Business Marketplace",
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

/* Premium AlatHub marketplace refinement */
.stApp { background:linear-gradient(180deg,#f4f7fb 0%,#ffffff 58%,#f4f7fb 100%); }
.block-container { max-width:1360px; padding:0 2.2rem 3.5rem; }
div[data-testid="stButton"] button { min-height:42px; border:1px solid #dce4ee; background:#fff; color:#1b304b; transition:all .18s ease; box-shadow:0 2px 7px rgba(15,35,60,.04); }
div[data-testid="stButton"] button:hover { border-color:#ef7d22; color:#d96712; box-shadow:0 7px 18px rgba(25,45,70,.10); transform:translateY(-1px); }
div[data-testid="stButton"] button[kind="primary"] { background:linear-gradient(135deg,#f28a2e,#e96b12); color:white; border:0; }
.ah-brand { font-size:30px; letter-spacing:-1.4px; line-height:1.05; }
.ah-brand-tagline { color:#7b8797; font-size:9px; font-weight:700; letter-spacing:.45px; margin-top:4px; white-space:nowrap; }
.ah-hero { min-height:360px; display:grid; grid-template-columns: .95fr 1.05fr; align-items:center; gap:22px; padding:40px 42px; background:linear-gradient(112deg,#10243d 0%,#183956 62%,#24516a 100%); box-shadow:0 18px 44px rgba(17,39,65,.18); }
.ah-hero:after { right:-120px; top:-210px; }
.ah-hero h1 { font-size:clamp(30px,3.3vw,43px); }
.ah-hero p { font-size:14px; }
.ah-hero-visual { min-height:275px; position:relative; isolation:isolate; }
.ah-hero-visual:before { content:""; position:absolute; inset:18px 8px 12px 38px; border-radius:26px; background:linear-gradient(135deg,rgba(239,125,34,.38),rgba(255,255,255,.08)); transform:rotate(4deg); z-index:-1; }
.ah-hero-photo { position:absolute; overflow:hidden; border:5px solid rgba(255,255,255,.88); box-shadow:0 18px 35px rgba(0,0,0,.25); background:#dce5eb; }
.ah-hero-photo img { width:100%; height:100%; object-fit:cover; display:block; }
.ah-hero-photo.mine { width:72%; height:210px; left:0; top:0; border-radius:22px 22px 42px 22px; transform:rotate(-4deg); }
.ah-hero-photo.farm { width:66%; height:180px; right:0; bottom:0; border-radius:42px 18px 22px 22px; transform:rotate(5deg); }
.ah-hero-label { position:absolute; z-index:4; padding:8px 12px; border-radius:30px; background:#fff; color:#1a304a; font-size:10px; font-weight:800; box-shadow:0 5px 15px rgba(0,0,0,.12); }
.ah-hero-label.one { left:10px; bottom:16px; }
.ah-hero-label.two { right:12px; top:5px; }
.ah-section-head { margin:34px 0 17px; }
.ah-section-title { font-size:26px; }
.ah-card { border-radius:16px; box-shadow:0 7px 22px rgba(19,37,59,.06); transition:transform .18s ease,box-shadow .18s ease; }
.ah-card:hover { transform:translateY(-3px); box-shadow:0 14px 28px rgba(19,37,59,.11); }
.ah-photo { height:165px; }
.ah-card-body { padding:17px; }
.ah-bottom { background:linear-gradient(105deg,#fff0e2,#ffdfc2); border:1px solid #ffdfc2; }
.ah-footer { padding-top:24px; }
@media(max-width:760px) {
 .block-container { padding:0 1rem 2rem; }
 .ah-hero { display:block; padding:28px 22px; }
 .ah-hero-visual { min-height:210px; margin-top:20px; }
 .ah-hero-photo.mine { height:155px; }
 .ah-hero-photo.farm { height:140px; }
}

@media(max-width:760px) {
 .block-container { padding:0 1rem 2rem; }
 .ah-nav { flex-wrap:wrap; gap:12px; }
 .ah-links { display:none; }
 .ah-hero { padding:30px 24px; }
 .ah-categories { grid-template-columns:repeat(2,1fr); }
 .ah-bottom { display:block; }
}

.ah-page-banner{background:linear-gradient(110deg,#142941,#28536f);color:#fff;border-radius:16px;padding:25px 30px;margin:8px 0 22px;box-shadow:0 12px 30px rgba(18,42,68,.12)}
.ah-page-banner .eyebrow{color:#ffb779;font-size:10px;letter-spacing:2px;font-weight:800}
.ah-page-banner h2{color:#fff;font:800 27px Manrope,sans-serif;margin:6px 0;letter-spacing:-.7px}
.ah-page-banner p{color:#d9e4ed;font-size:13px;margin:0}
.ah-auth-grid{display:grid;grid-template-columns:.9fr 1.1fr;gap:22px;align-items:stretch;margin:10px 0 22px}
.ah-auth-promo{background:linear-gradient(145deg,#142941,#28536f);color:#fff;border-radius:18px;padding:32px;min-height:330px;display:flex;flex-direction:column;justify-content:space-between}
.ah-auth-promo .eyebrow{color:#ffb779;letter-spacing:2px;font-size:10px;font-weight:800}
.ah-auth-promo h2{color:white;font:800 29px/1.2 Manrope,sans-serif;letter-spacing:-.8px;margin:16px 0 12px}
.ah-auth-promo p{color:#d5e0e9;font-size:13px;line-height:1.7}
.ah-auth-points{color:#f4f7fa;font-size:12px;line-height:2.2}
.ah-form-panel{background:#fff;border:1px solid #e7edf3;border-radius:18px;padding:25px 28px;box-shadow:0 10px 30px rgba(20,42,66,.055)}
.ah-form-panel h3{font:800 22px Manrope,sans-serif;color:#192d45;margin:0 0 4px}
.ah-form-panel p{color:#77869a;font-size:12px;margin:0 0 16px}
.ah-dashboard-head{background:linear-gradient(110deg,#142941,#28536f);border-radius:17px;padding:25px 28px;color:#fff;margin:8px 0 18px}
.ah-dashboard-head h2{color:#fff;font:800 26px Manrope,sans-serif;margin:0 0 6px}
.ah-dashboard-head p{color:#d7e3ed;font-size:13px;margin:0}
div[data-testid="stMetric"]{background:#fff;border:1px solid #e8edf2;border-radius:13px;padding:16px 18px;box-shadow:0 5px 18px rgba(20,42,66,.045)}
div[data-testid="stMetricLabel"]{color:#718096;font-size:11px;font-weight:700}
div[data-testid="stMetricValue"]{color:#1c3049;font-family:Manrope,sans-serif;font-weight:800}
@media(max-width:760px){.ah-auth-grid{grid-template-columns:1fr}.ah-auth-promo{min-height:220px;padding:24px}.ah-form-panel{padding:20px}.ah-page-banner{padding:22px}}

</style>
""", unsafe_allow_html=True)


CITY_COORDS = {"Jakarta":(-6.2088,106.8456),"Jakarta Utara":(-6.1384,106.8636),"Bekasi":(-6.2383,106.9756),"Bogor":(-6.5971,106.8060),"Bandung":(-6.9175,107.6191),"Cirebon":(-6.7063,108.5570),"Semarang":(-6.9667,110.4167),"Solo":(-7.5755,110.8243),"Surabaya":(-7.2575,112.7521),"Malang":(-7.9666,112.6326),"Yogyakarta":(-7.7956,110.3695),"Serang":(-6.12,106.1503),"Lampung":(-5.3971,105.2668),"Palembang":(-2.9761,104.7754),"Pekanbaru":(0.5071,101.4478),"Medan":(3.5952,98.6722),"Pontianak":(-0.0263,109.3425),"Banjarmasin":(-3.3194,114.5908),"Balikpapan":(-1.2379,116.8529),"Samarinda":(-0.5022,117.1536),"Tenggarong":(-0.4267,116.9855),"Sangatta":(0.519,117.536),"Tarakan":(3.3,117.633),"Makassar":(-5.1477,119.4327),"Kendari":(-3.9985,122.512),"Palu":(-0.9,119.8707),"Morowali":(-2.3,121.9),"Gorontalo":(0.5435,123.0568),"Manado":(1.4748,124.8421),"Denpasar":(-8.6705,115.2126),"Mataram":(-8.5833,116.1167),"Kupang":(-10.1772,123.607),"Sragen":(-7.4264,111.022),"Karawang":(-6.3016,107.3079)}
CITY_OPTIONS = list(CITY_COORDS.keys())

def city_coordinates(location):
    text = str(location or "").lower()
    for city in sorted(CITY_COORDS, key=len, reverse=True):
        coords = CITY_COORDS[city]
        if city.lower() in text:
            return coords
    location_aliases = {
        "kutai kartanegara":"Tenggarong", "kabupaten kutai kartanegara":"Tenggarong",
        "lampung tengah":"Lampung", "indragiri hilir":"Pekanbaru",
        "kutai timur":"Sangatta", "kabupaten kutai timur":"Sangatta",
        "kota balikpapan":"Balikpapan", "kota samarinda":"Samarinda",
        "jakarta utara":"Jakarta Utara", "kota bekasi":"Bekasi",
    }
    for alias, city in location_aliases.items():
        if alias in text:
            return CITY_COORDS[city]
    fallbacks = {"kalimantan timur":"Samarinda","kalimantan selatan":"Banjarmasin","jawa barat":"Bandung","jawa tengah":"Semarang","jawa timur":"Surabaya","sulawesi tengah":"Palu","sulawesi selatan":"Makassar","dki jakarta":"Jakarta"}
    for province, city in fallbacks.items():
        if province in text:
            return CITY_COORDS[city]
    return None

def distance_km(origin, destination):
    if not origin or not destination:
        return None
    lat1, lon1 = origin
    lat2, lon2 = destination
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2-lat1), math.radians(lon2-lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 12742 * math.asin(math.sqrt(a))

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
    market_type = item.get("market_type", "equipment")
    label = "JASA" if market_type == "service" else "KOMODITAS" if market_type == "commodity" else "RENTAL / SEWA" if business == "rental" else "JUAL BELI"
    if item.get("demo_created"):
        label = "DEMO · " + label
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
        <div class="ah-specs">{esc(item.get('category'))} · {esc(item.get('brand'))} · {esc(item.get('model'))}{' · Tahun ' + esc(item.get('year')) if item.get('year') else ''}</div>
        <div class="ah-price">{price_text}</div>
        <div class="ah-card-foot"><span>⌖ {esc(item.get('location'))}</span><span class="ah-supplier">{esc(item.get('supplier'))}</span></div>
      </div>
    </div>
    """
    st.markdown(markup, unsafe_allow_html=True)

def seed_demo_accounts() -> dict:
    if "demo_accounts" not in st.session_state:
        st.session_state.demo_accounts = {
            "buyer@alathub.demo": {"password": "BuyerDemo123!", "name": "Demo Buyer", "role": "buyer", "company": "PT Pembeli Demo"},
            "supplier@alathub.demo": {"password": "SupplierDemo123!", "name": "Demo Supplier", "role": "supplier", "company": "PT Demo Alat"},
            "admin@alathub.demo": {"password": "AdminDemo123!", "name": "Demo Admin", "role": "admin", "company": "AlatHub"},
        }
    return st.session_state.demo_accounts


def go(page: str) -> None:
    st.session_state["page"] = page


def render_auth(page: str) -> None:
    is_login = page == "login"
    title = "Selamat datang kembali" if is_login else "Mulai bergabung dengan AlatHub"
    subtitle = "Masuk untuk mengelola kebutuhan pengadaan dan penawaran bisnis Anda." if is_login else "Buat akun pembeli atau supplier dan jelajahi peluang bisnis dalam satu platform."
    left, right = st.columns([0.92, 1.08], gap="large")
    with left:
        st.markdown('''<section class="ah-auth-promo"><div><div class="eyebrow">ALATHUB · B2B PROCUREMENT</div>
        <h2>Bangun koneksi bisnis. Sederhanakan pengadaan.</h2>
        <p>Marketplace untuk alat berat, spare part, rental, komoditas, dan jasa profesional di Indonesia.</p></div>
        <div class="ah-auth-points">✓ Jelajahi penawaran lintas kategori<br/>✓ Temukan supplier dan mitra proyek<br/>✓ Kelola permintaan penawaran dalam satu tempat</div></section>''', unsafe_allow_html=True)
    with right:
        st.markdown(f'<div class="ah-form-panel"><h3>{title}</h3><p>{subtitle}</p></div>', unsafe_allow_html=True)
        st.info("MODE SIMULASI DEMO — akun dan aktivitas hanya tersimpan sementara di sesi browser ini. Tidak ada transaksi atau pembayaran sungguhan.")
        if is_login:
            st.caption("Akun simulasi: buyer@alathub.demo / BuyerDemo123! · supplier@alathub.demo / SupplierDemo123! · admin@alathub.demo / AdminDemo123!")
            with st.form("demo_login_form"):
                email = st.text_input("Email", placeholder="nama@perusahaan.co.id")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Masuk ke AlatHub", type="primary", use_container_width=True)
            if submitted:
                account = seed_demo_accounts().get(email.strip().lower())
                if account and account["password"] == password:
                    st.session_state["demo_user"] = {k: account[k] for k in ("name", "role", "company")}
                    st.success(f"Berhasil masuk sebagai {account['role'].upper()} demo.")
                    st.session_state["page"] = "dashboard"
                    st.rerun()
                else: st.error("Email atau password simulasi tidak cocok. Gunakan akun demo atau daftar akun baru.")
            if st.button("Belum punya akun? Daftar gratis", use_container_width=True): go("register"); st.rerun()
        else:
            with st.form("demo_register_form"):
                name = st.text_input("Nama lengkap")
                company = st.text_input("Nama perusahaan")
                email = st.text_input("Email perusahaan")
                role = st.selectbox("Daftar sebagai", ["buyer", "supplier"], format_func=lambda x: "Pembeli" if x == "buyer" else "Supplier")
                password = st.text_input("Buat password", type="password")
                confirm = st.text_input("Ulangi password", type="password")
                submitted = st.form_submit_button("Buat akun demo", type="primary", use_container_width=True)
            if submitted:
                key = email.strip().lower()
                if not name.strip() or not company.strip() or "@" not in key: st.error("Nama, perusahaan, dan email yang valid wajib diisi.")
                elif len(password) < 8: st.error("Password simulasi minimal 8 karakter.")
                elif password != confirm: st.error("Konfirmasi password belum sama.")
                elif key in seed_demo_accounts(): st.error("Email sudah digunakan dalam sesi demo ini.")
                else:
                    seed_demo_accounts()[key] = {"password": password, "name": name.strip(), "role": role, "company": company.strip()}
                    st.session_state["demo_user"] = {"name": name.strip(), "role": role, "company": company.strip()}
                    st.session_state["page"] = "dashboard"
                    st.success("Pendaftaran simulasi berhasil. Selamat datang di AlatHub!")
                    st.rerun()
            if st.button("Sudah punya akun? Masuk", use_container_width=True): go("login"); st.rerun()

def render_supplier_listing() -> None:
    user = st.session_state.get("demo_user")
    if not user or user.get("role") != "supplier":
        st.warning("Fitur pasang penawaran simulasi tersedia setelah masuk sebagai Supplier.")
        if st.button("Masuk / Daftar Supplier"):
            go("login")
            st.rerun()
        return
    st.markdown('<div class="ah-page-banner"><div class="eyebrow">SUPPLIER WORKSPACE</div><h2>Pasang penawaran bisnis</h2><p>Lengkapi detail produk, komoditas, atau jasa agar calon pembeli memahami penawaran Anda.</p></div>', unsafe_allow_html=True)
    st.info("Listing yang dibuat di sini hanya contoh sesi demo dan tidak dipublikasikan ke marketplace nyata.")
    with st.form("demo_listing_form"):
        market = st.selectbox("Jenis penawaran", ["Alat berat / Spare part", "Komoditas", "Jasa"])
        title = st.text_input("Nama produk / jasa")
        category = st.text_input("Kategori", placeholder="Contoh: Excavator, Batu bara, Jasa hauling")
        business = st.selectbox("Model bisnis", ["Jual beli", "Rental / sewa", "Jasa"])
        brand = st.text_input("Merek / perusahaan (opsional)")
        model = st.text_input("Model / spesifikasi (opsional)")
        year = st.number_input("Tahun unit (isi 0 jika tidak relevan)", min_value=0, max_value=2100, value=0)
        location = st.text_input("Kota, Provinsi")
        price = st.text_input("Harga indikatif (contoh: Rp 250.000.000 / ton)")
        description = st.text_area("Deskripsi penawaran")
        submitted = st.form_submit_button("Simpan penawaran demo", type="primary")
    if submitted:
        if not title.strip() or not category.strip() or not location.strip():
            st.error("Nama penawaran, kategori, dan lokasi wajib diisi.")
        else:
            record = {"title": title.strip(), "business_type": "rental" if business == "Rental / sewa" else "sale",
                "market_type": "commodity" if market == "Komoditas" else "service" if market == "Jasa" else "equipment",
                "category": category.strip(), "brand": brand.strip() or user["company"], "model": model.strip(),
                "year": year or None, "location": location.strip(), "price": price.strip() or "Hubungi penyedia",
                "supplier": user["company"], "icon": "🧰" if market == "Alat berat / Spare part" else "🌾" if market == "Komoditas" else "🧑‍🔧",
                "description": description.strip(), "demo_created": True}
            st.session_state.setdefault("demo_listings", []).insert(0, record)
            st.success("Penawaran tersimpan pada sesi demo.")
            st.rerun()


PLANS = {'Free': 0, 'Pro': 399000, 'Business': 999000}

def init_business_state():
    defaults = {'demo_quotes': [], 'demo_orders': [], 'demo_memberships': {}, 'demo_revenue': [], 'demo_promotions': [], 'demo_next_id': 1}
    for key, value in defaults.items(): st.session_state.setdefault(key, value)

def next_demo_id(prefix):
    value = st.session_state['demo_next_id']; st.session_state['demo_next_id'] += 1
    return f'{prefix}-{value:04d}'

def render_membership():
    user = st.session_state.get('demo_user')
    if not user or user.get('role') != 'supplier': st.info('Membership berbayar tersedia untuk supplier.'); return
    st.markdown('<div class="ah-page-banner"><div class="eyebrow">SUPPLIER GROWTH</div><h2>Paket Membership Supplier</h2><p>Pilih paket sesuai kebutuhan bisnis.</p></div>', unsafe_allow_html=True)
    current = st.session_state['demo_memberships'].get(user['company'], 'Free')
    st.caption(f'Paket saat ini: {current}. Pembayaran hanya simulasi.')
    cols = st.columns(3)
    for col, name in zip(cols, PLANS):
        with col:
            st.subheader(name); st.metric('Biaya per bulan', rupiah(PLANS[name]))
            if st.button('Pilih ' + name, key='choose_plan_'+name, use_container_width=True):
                if name == 'Free': st.session_state['demo_memberships'][user['company']] = name; st.rerun()
                else: st.session_state['pending_plan'] = name; st.rerun()
    pending = st.session_state.get('pending_plan')
    if pending:
        st.warning(f'Konfirmasi simulasi {pending}: {rupiah(PLANS[pending])}/bulan')
        if st.button('Konfirmasi pembayaran simulasi', type='primary'):
            st.session_state['demo_memberships'][user['company']] = pending
            st.session_state['demo_revenue'].append({'jenis':'Membership '+pending,'perusahaan':user['company'],'nominal':PLANS[pending],'status':'Simulasi'})
            del st.session_state['pending_plan']; st.success('Membership aktif pada sesi demo, tanpa pembayaran nyata.'); st.rerun()

def render_transactions():
    user = st.session_state.get('demo_user')
    if not user: st.warning('Silakan login.'); return
    st.markdown('<div class="ah-page-banner"><div class="eyebrow">PROCUREMENT WORKSPACE</div><h2>RFQ, Quotation & Purchase Order</h2><p>Alur pengadaan tercatat dalam satu tempat.</p></div>', unsafe_allow_html=True)
    if user['role'] == 'supplier':
        for rfq in [r for r in st.session_state['demo_rfqs'] if r.get('supplier') == user['company']]:
            with st.expander(rfq['id']+' · '+rfq['listing']):
                st.write('Buyer: '+rfq['buyer']); st.write('Spesifikasi: '+rfq['specification'])
                with st.form('quote_'+rfq['id']):
                    price = st.number_input('Harga penawaran (Rp)', min_value=1.0, value=100000000.0, step=1000000.0)
                    spec = st.text_input('Spesifikasi dan kondisi', value=rfq['specification'])
                    availability = st.selectbox('Ketersediaan', ['Ready stock','Sesuai jadwal','Indent'])
                    lead = st.text_input('Lead time', '14 hari')
                    valid = st.date_input('Berlaku sampai')
                    sent = st.form_submit_button('Kirim quotation')
                if sent:
                    st.session_state['demo_quotes'].append({'id':next_demo_id('QT'),'rfq_id':rfq['id'],'supplier':user['company'],'price':price,'specification':spec,'availability':availability,'lead_time':lead,'valid_until':str(valid),'status':'Menunggu keputusan'})
                    rfq['status'] = 'Quotation diterima'; st.success('Quotation tersimpan.'); st.rerun()
    elif user['role'] == 'buyer':
        for rfq in [r for r in st.session_state['demo_rfqs'] if r.get('buyer') == user['company']]:
            with st.expander(rfq['id']+' · '+rfq['listing']+' · '+rfq['status']):
                offers = [q for q in st.session_state['demo_quotes'] if q['rfq_id'] == rfq['id']]
                if offers:
                    st.dataframe([{'Supplier':q['supplier'],'Harga':rupiah(q['price']),'Spesifikasi':q['specification'],'Ketersediaan':q['availability'],'Lead time':q['lead_time'],'Berlaku':q['valid_until']} for q in offers], use_container_width=True, hide_index=True)
                    for q in offers:
                        if q['status'] == 'Menunggu keputusan' and st.button('Pilih '+q['supplier']+' · '+rupiah(q['price']), key='accept_'+q['id']):
                            po = next_demo_id('PO'); amount = float(q['price'])
                            st.session_state['demo_orders'].append({'id':po,'rfq':rfq['id'],'buyer':user['company'],'supplier':q['supplier'],'listing':rfq['listing'],'amount':amount,'commission':round(amount*0.01),'status':'Menunggu konfirmasi supplier','payment':'Belum dibayar','delivery':'Belum dijadwalkan'})
                            q['status'] = 'Dipilih buyer'; rfq['status'] = 'PO dibuat'; st.success('PO '+po+' dibuat.'); st.rerun()
                else: st.caption('Menunggu quotation supplier.')
    st.markdown('### Purchase Order dan pemantauan')
    for order in [o for o in st.session_state['demo_orders'] if user['role']=='admin' or user['company'] in (o['buyer'],o['supplier'])]:
        with st.expander(order['id']+' · '+order['listing']+' · '+order['status']):
            st.write(f"Buyer: {order['buyer']} · Supplier: {order['supplier']}")
            st.write(f"Nilai PO: {rupiah(order['amount'])} · Komisi indikatif 1%: {rupiah(order['commission'])}")
            st.write('Pembayaran: '+order['payment']+' · Pengiriman: '+order['delivery'])
            if user['role'] == 'supplier':
                allowed = ['Menunggu konfirmasi supplier','Dikonfirmasi supplier']
                if order['payment'] == 'Diverifikasi (simulasi)': allowed += ['Dalam proses','Siap dikirim','Selesai']
                current = order['status'] if order['status'] in allowed else allowed[0]
                status = st.selectbox('Status order',allowed,index=allowed.index(current),key='status_'+order['id'])
                delivery = st.selectbox('Status pengiriman',['Belum dijadwalkan','Disiapkan','Dalam pengiriman','Terkirim'],key='delivery_'+order['id'])
                if st.button('Simpan status order',key='save_'+order['id']): order['status']=status; order['delivery']=delivery; st.rerun()
            elif user['role'] == 'buyer':
                proof = st.file_uploader('Bukti pembayaran demo (PDF/JPG/PNG)',type=['pdf','jpg','jpeg','png'],key='proof_'+order['id'])
                if proof and st.button('Kirim bukti pembayaran demo',key='send_proof_'+order['id']):
                    order['payment']='Menunggu verifikasi admin'; order['payment_doc']=proof.name
                    st.success('Nama dokumen dicatat di sesi demo. Tidak ada file yang dikirim ke server transaksi.'); st.rerun()
                if order['delivery'] == 'Terkirim' and st.button('Konfirmasi penerimaan demo',key='received_'+order['id']):
                    order['status']='Selesai'; st.success('Order ditandai selesai pada simulasi.'); st.rerun()
            elif user['role'] == 'admin':
                payment = st.selectbox('Status pembayaran',['Belum dibayar','Menunggu verifikasi admin','Diverifikasi (simulasi)','Ditolak (simulasi)'],index=['Belum dibayar','Menunggu verifikasi admin','Diverifikasi (simulasi)','Ditolak (simulasi)'].index(order['payment']),key='admin_payment_'+order['id'])
                delivery = st.selectbox('Status pengiriman',['Belum dijadwalkan','Disiapkan','Dalam pengiriman','Terkirim'],index=['Belum dijadwalkan','Disiapkan','Dalam pengiriman','Terkirim'].index(order['delivery']),key='admin_delivery_'+order['id'])
                if st.button('Simpan verifikasi dan tracking demo',key='admin_save_'+order['id']): order['payment']=payment; order['delivery']=delivery; st.success('Status pembayaran dan pengiriman diperbarui pada simulasi.'); st.rerun()

def render_featured_listing():
    user = st.session_state.get('demo_user')
    if not user or user.get('role') != 'supplier': st.warning('Fitur promosi khusus supplier.'); return
    st.markdown('<div class="ah-page-banner"><div class="eyebrow">PROMOTION CENTER</div><h2>Featured Listing</h2><p>Tingkatkan visibilitas listing kepada calon buyer.</p></div>', unsafe_allow_html=True)
    own = [x for x in st.session_state['demo_listings'] if x.get('supplier') == user['company']]
    if not own: st.info('Buat listing terlebih dahulu melalui menu Pasang Penawaran.'); return
    labels = {x['title']+' · '+x['location']:x for x in own}
    selected = st.selectbox('Pilih listing',list(labels))
    duration = st.selectbox('Durasi promosi',['7 hari','30 hari'])
    fee = 75000 if duration == '7 hari' else 199000
    st.metric('Biaya promosi simulasi',rupiah(fee))
    if st.button('Aktifkan Featured Listing',type='primary'):
        item = labels[selected]; ref = next_demo_id('FEAT')
        st.session_state['demo_promotions'].append({'ref':ref,'listing':item['title'],'company':user['company'],'duration':duration,'amount':fee})
        st.session_state['demo_revenue'].append({'jenis':'Featured listing','perusahaan':user['company'],'nominal':fee,'status':'Simulasi','referensi':ref})
        st.success('Promosi tercatat pada sesi demo. Tidak ada pembayaran nyata.'); st.rerun()
    for p in st.session_state['demo_promotions']:
        if p['company'] == user['company']: st.write('⭐ '+p['listing']+' · '+p['duration']+' · '+rupiah(p['amount']))
def render_admin_revenue():
    st.markdown('<div class="ah-page-banner"><div class="eyebrow">ADMIN CONTROL</div><h2>Admin Revenue Dashboard</h2><p>Pendapatan membership, promosi, dan komisi transaksi.</p></div>', unsafe_allow_html=True)
    sub = sum(x['nominal'] for x in st.session_state['demo_revenue'])
    feat = sum(x['nominal'] for x in st.session_state['demo_revenue'] if x['jenis'].startswith('Featured'))
    comm = sum(o['commission'] for o in st.session_state['demo_orders'])
    a,b,c,d = st.columns(4); a.metric('Membership',rupiah(sub-feat)); b.metric('Featured',rupiah(feat)); c.metric('Komisi indikatif',rupiah(comm)); d.metric('Total simulasi',rupiah(sub+comm))
    st.caption('Angka simulasi sesi, bukan penerimaan kas aktual.')
    if st.session_state['demo_revenue']: st.dataframe(st.session_state['demo_revenue'],use_container_width=True,hide_index=True)
    if st.session_state['demo_orders']: st.dataframe(st.session_state['demo_orders'],use_container_width=True,hide_index=True)

def render_page(items: list[dict], total: int, verified: int, demo: bool) -> None:
    seed_demo_accounts()
    st.session_state.setdefault("page", "home")
    st.session_state.setdefault("demo_listings", [])
    st.session_state.setdefault("demo_rfqs", [])
    st.session_state.setdefault("demo_user", None)
    init_business_state()
    all_items = list(items) + list(st.session_state["demo_listings"])
    user = st.session_state.get("demo_user")

    nav1, nav2, nav3, nav4, nav5, nav6, nav7, nav8 = st.columns([1.45, 1.0, 1.0, 1.15, 1.2, 0.9, 0.85, 0.85])
    with nav1:
        st.markdown('<div style="padding-top:4px"><div class="ah-brand">Alat<span>Hub</span></div><div class="ah-brand-tagline">B2B PROCUREMENT & BUSINESS MARKETPLACE</div></div>', unsafe_allow_html=True)
    for col, label, page in [
        (nav2, "Alat & Parts", "equipment"), (nav3, "Spare Part", "parts"),
        (nav4, "Rental & Armada", "rental"), (nav5, "Komoditas", "commodities"),
        (nav6, "Jasa Bisnis", "services"), (nav7, "Masuk" if not user else "Akun", "login" if not user else "dashboard"),
        (nav8, "Daftar", "register"),
    ]:
        with col:
            if st.button(label if page != "dashboard" else "Akun", key="nav_"+page, use_container_width=True):
                go(page)
                st.rerun()
    st.divider()
    if demo:
        st.markdown('<div class="ah-demo">PREVIEW DEVELOPMENT · MODE SIMULASI · DATA CONTOH</div>', unsafe_allow_html=True)

    page = st.session_state.get("page", "home")
    if page != "home":
        if st.button("← Kembali ke Halaman Depan", key="back_to_home", use_container_width=False):
            go("home")
            st.rerun()
        st.markdown("")
    if page in ("login", "register"):
        render_auth(page)
        return
    if page == "dashboard":
        if not user:
            st.warning("Silakan masuk terlebih dahulu.")
            if st.button("Menuju login"):
                go("login"); st.rerun()
            return
        st.markdown(f'<div class="ah-dashboard-head"><div class="ah-nav-caption" style="color:#ffb779">MY ALATHUB</div><h2>Dashboard {esc(user["role"].title())}</h2><p>{esc(user["name"])} · {esc(user["company"])} · Akun simulasi demo</p></div>', unsafe_allow_html=True)
        st.info("Anda sedang menggunakan workspace simulasi. Aktivitas tidak dikirim ke supplier dan tidak membuat transaksi sungguhan.")
        st.write("Di simulasi ini Anda dapat mencoba alur dasar marketplace tanpa menghubungi supplier atau melakukan pembayaran nyata.")
        d1, d2, d3 = st.columns(3)
        d1.metric("Penawaran demo Anda", len([x for x in st.session_state["demo_listings"] if x.get("supplier") == user["company"]]))
        d2.metric("Peran akun", user["role"].upper())
        d3.metric("Permintaan penawaran", len(st.session_state["demo_rfqs"]))
        if user["role"] == "supplier":
            if st.button("Membership & Billing"): go("membership"); st.rerun()
            if st.button("Promosikan Listing"): go("featured"); st.rerun()
            if st.button("RFQ & Quotation Masuk", type="primary"): go("transactions"); st.rerun()
        elif user["role"] == "buyer":
            if st.button("RFQ, Quotation & Purchase Order", type="primary"): go("transactions"); st.rerun()
        elif user["role"] == "admin":
            if st.button("Admin Revenue Dashboard", type="primary"): go("admin_revenue"); st.rerun()
            if st.button("Lihat seluruh transaksi"): go("transactions"); st.rerun()
        if user["role"] == "buyer":
            st.markdown("**Permintaan penawaran demo Anda**")
            if st.session_state["demo_rfqs"]:
                for request_item in st.session_state["demo_rfqs"]:
                    st.write(f"• {request_item['listing']} — {request_item['supplier']} ({request_item['status']})")
            else:
                st.caption("Belum ada permintaan penawaran.")
        if user["role"] == "supplier":
            if st.button("Pasang penawaran baru", type="primary"):
                go("supplier"); st.rerun()
        else:
            if st.button("Jelajahi marketplace"):
                go("home"); st.rerun()
        if st.button("Keluar"):
            st.session_state["demo_user"] = None
            go("home")
            st.rerun()
        return
    if page == "supplier":
        render_supplier_listing()
        return
    if page == "membership": render_membership(); return
    if page == "featured": render_featured_listing(); return
    if page == "transactions": render_transactions(); return
    if page == "admin_revenue":
        if user and user.get("role") == "admin": render_admin_revenue()
        else: st.error("Khusus admin demo.")
        return

    market_items = all_items
    page_title = "Marketplace Alat Berat & Spare Part"
    page_desc = "Temukan unit, dump truck, spare part, dan kebutuhan proyek."
    if page == "rental":
        market_items = [x for x in all_items if x.get("business_type") == "rental"]
        page_title, page_desc = "Rental Alat Berat & Armada", "Sewa excavator, dump truck, wheel loader, genset, dan armada proyek."
    elif page == "parts":
        market_items = [x for x in all_items if x.get("market_type", "equipment") == "equipment" and ("part" in str(x.get("category", "")).lower() or "spare" in str(x.get("title", "")).lower())]
        page_title, page_desc = "Spare Part & Komponen", "Temukan suku cadang, filter, hydraulic, undercarriage, engine parts, dan komponen alat berat."
    elif page == "commodities":
        market_items = [x for x in all_items if x.get("market_type") == "commodity"]
        page_title, page_desc = "Jual Beli Komoditas", "Hubungkan pembeli dan pemasok komoditas pertambangan, material, dan hasil pertanian."
    elif page == "services":
        market_items = [x for x in all_items if x.get("market_type") == "service"]
        page_title, page_desc = "Jasa Profesional & Operasional", "Temukan konsultan, kontraktor, penyedia hauling, dan jasa ekspedisi."
    elif page == "equipment":
        market_items = [x for x in all_items if x.get("market_type", "equipment") == "equipment"]
        page_title, page_desc = "Jual Beli Alat Berat & Spare Part", "Cari unit dan komponen dari supplier."
    else:
        st.markdown("""
        <div class="ah-hero">
          <div class="ah-hero-copy">
            <div class="ah-kicker">B2B PROCUREMENT & BUSINESS MARKETPLACE</div>
            <h1>Satu platform untuk seluruh kebutuhan bisnis Anda.</h1>
            <p>Temukan alat berat dan spare part, rental armada, komoditas pertambangan dan pertanian, serta jasa profesional dalam satu ekosistem pengadaan di Indonesia.</p>
          </div>
          <div class="ah-hero-visual">
            <div class="ah-hero-photo mine"><img src="https://elpilon2024.s3.us-west-2.amazonaws.com/2025/07/PIB-del-Cesar-entre-campo-y-la-mineria-de-carbon.jpg" alt="Alat berat bekerja di area tambang batu bara"/></div>
            <div class="ah-hero-photo farm"><img src="https://2.bp.blogspot.com/-olf8TXQR0gI/WB9Pusa_wiI/AAAAAAAAAbY/KXtVP7M31kIKstXdS7TorPxJziuWJpPDgCEw/s1600/likas-na-yaman-ng-pilipinas-12-638.jpg" alt="Hamparan padi dan tanaman jagung"/></div>
            <span class="ah-hero-label one">EXCAVATOR · BATU BARA</span>
            <span class="ah-hero-label two">PADI · JAGUNG</span>
          </div>
        </div>
        """, unsafe_allow_html=True)
        hero_cta1, hero_cta2, hero_spacer = st.columns([1.35, 1.35, 5.3])
        with hero_cta1:
            if st.button("Jelajahi Marketplace →", key="hero_explore_marketplace", type="primary", use_container_width=True):
                go("equipment")
                st.rerun()
        with hero_cta2:
            if st.button("Solusi untuk Bisnis", key="hero_business_solutions", use_container_width=True):
                go("register")
                st.rerun()
        quick = st.columns(4)
        for col, label, icon, target in [
            (quick[0], "Equipment & Spare Parts", "🚜", "equipment"),
            (quick[1], "Rental & Fleet", "🚛", "rental"),
            (quick[2], "Komoditas & Agrikultur", "🌾", "commodities"),
            (quick[3], "Jasa Profesional", "🧑‍🔧", "services"),
        ]:
            with col:
                if st.button(f"{icon}  {label}", use_container_width=True):
                    go(target); st.rerun()
        st.markdown('<div class="ah-section-title">Empat pilar kebutuhan bisnis dalam satu marketplace</div>', unsafe_allow_html=True)
        st.caption("Cari produk, armada, komoditas, atau mitra jasa dari berbagai wilayah Indonesia.")
        page_title = "Penawaran terbaru"
        market_items = all_items

    st.markdown(f'<div class="ah-page-banner"><div class="eyebrow">ALATHUB MARKETPLACE</div><h2>{esc(page_title)}</h2><p>{esc(page_desc)}</p></div>', unsafe_allow_html=True)
    if page in ("commodities", "services"):
        f1, f2, f3 = st.columns([2, 1.5, 1.5])
        with f1:
            keyword = st.text_input("Cari produk / jasa", key="market_keyword_"+page)
        with f2:
            categories = ["Semua"] + sorted({str(x.get("category") or "Lainnya") for x in market_items})
            category = st.selectbox("Kategori", categories, key="category_"+page)
        with f3:
            location = st.text_input("Filter lokasi supplier", key="location_"+page)
        near1, near2, near3 = st.columns([1.3, 1.4, 1.3])
        with near1:
            near_enabled = st.checkbox("Urutkan supplier terdekat", key="near_enabled_"+page)
        with near2:
            buyer_city = st.selectbox("Lokasi buyer", CITY_OPTIONS, key="buyer_city_"+page, disabled=not near_enabled)
        with near3:
            radius = st.selectbox("Radius pencarian", [25, 50, 100, 250, 500, 1000], index=3, format_func=lambda x: f"{x} km", key="radius_"+page, disabled=not near_enabled)
        selected = [x for x in market_items if (not keyword or keyword.lower() in " ".join(str(x.get(k,"")) for k in ("title","category","brand","description","supplier")).lower()) and (category == "Semua" or x.get("category") == category) and (not location or location.lower() in str(x.get("location","")).lower())]
        if near_enabled:
            origin = CITY_COORDS[buyer_city]
            selected = [
                {**item, "distance_km": distance_km(origin, city_coordinates(item.get("location", "")))}
                for item in selected
            ]
            selected = [x for x in selected if x["distance_km"] is not None and x["distance_km"] <= radius]
            selected.sort(key=lambda x: x["distance_km"])
    else:
        f1, f2, f3, f4, f5 = st.columns([2.1, 1.2, 1.3, 1.2, 1.0])
        with f1:
            keyword = st.text_input("Cari unit / merek / model", placeholder="Contoh: Excavator Komatsu PC200", key="filter_keyword_"+page)
        with f2:
            kind = st.selectbox("Jenis bisnis", ["Semua", "Jual beli", "Rental"], key="kind_"+page)
        with f3:
            categories = ["Semua"] + sorted({str(x.get("category") or "Lainnya") for x in market_items})
            category = st.selectbox("Jenis unit", categories, key="category_"+page)
        with f4:
            brands = ["Semua"] + sorted({str(x.get("brand") or "Lainnya") for x in market_items})
            brand = st.selectbox("Merek", brands, key="brand_"+page)
        with f5:
            years = ["Semua"] + sorted({str(x.get("year")) for x in market_items if x.get("year")}, reverse=True)
            year = st.selectbox("Tahun", years, key="year_"+page)
        location = st.text_input("Filter lokasi supplier", key="location_"+page)
        near1, near2, near3 = st.columns([1.3, 1.4, 1.3])
        with near1:
            near_enabled = st.checkbox("Urutkan supplier terdekat", key="near_enabled_"+page)
        with near2:
            buyer_city = st.selectbox("Lokasi buyer", CITY_OPTIONS, key="buyer_city_"+page, disabled=not near_enabled)
        with near3:
            radius = st.selectbox("Radius pencarian", [25, 50, 100, 250, 500, 1000], index=3, format_func=lambda x: f"{x} km", key="radius_"+page, disabled=not near_enabled)
        selected = []
        for item in market_items:
            haystack = " ".join(str(item.get(k, "")) for k in ("title", "brand", "model", "category", "location", "supplier")).lower()
            if keyword and keyword.lower() not in haystack: continue
            if kind == "Jual beli" and item.get("business_type") == "rental": continue
            if kind == "Rental" and item.get("business_type") != "rental": continue
            if category != "Semua" and str(item.get("category") or "Lainnya") != category: continue
            if brand != "Semua" and str(item.get("brand") or "Lainnya") != brand: continue
            if year != "Semua" and str(item.get("year")) != year: continue
            if location and location.lower() not in str(item.get("location", "")).lower(): continue
            selected.append(item)
        if near_enabled:
            origin = CITY_COORDS[buyer_city]
            selected = [
                {**item, "distance_km": distance_km(origin, city_coordinates(item.get("location", "")))}
                for item in selected
            ]
            selected = [x for x in selected if x["distance_km"] is not None and x["distance_km"] <= radius]
            selected.sort(key=lambda x: x["distance_km"])
    st.caption(f"{len(selected)} penawaran ditemukan · Data simulasi ditandai DEMO." + (" · Diurutkan berdasarkan jarak garis lurus dari lokasi buyer." if near_enabled else ""))
    if not selected:
        st.markdown('<div class="ah-empty">Belum ada penawaran pada kategori ini. Supplier dapat menambahkan listing melalui akun demo.</div>', unsafe_allow_html=True)
    else:
        for start in range(0, len(selected), 3):
            cols = st.columns(3, gap="medium")
            for col, item in zip(cols, selected[start:start+3]):
                with col:
                    render_product_card(item)
                    if item.get("distance_km") is not None:
                        st.caption(f"📍 Perkiraan jarak: {item['distance_km']:.1f} km dari lokasi buyer")
                    if st.button("Minta penawaran", key="rfq_"+page+"_"+str(start)+"_"+str(item.get("title")), use_container_width=True):
                        if not st.session_state.get("demo_user"):
                            st.session_state["page"] = "login"
                            st.info("Masuk sebagai pembeli untuk menyimpan permintaan penawaran demo.")
                            st.rerun()
                        elif st.session_state["demo_user"].get("role") != "buyer":
                            st.warning("Gunakan akun Pembeli untuk membuat permintaan penawaran.")
                        else:
                            rfq_id = next_demo_id("RFQ"); buyer_company = st.session_state["demo_user"]["company"]; st.session_state["demo_rfqs"].append({"id":rfq_id,"listing":item.get("title"),"supplier":item.get("supplier"),"buyer":buyer_company,"specification":item.get("description") or item.get("model") or item.get("category") or "Sesuai listing","status":"Menunggu quotation"})
                            st.success("RFQ "+rfq_id+" berhasil dicatat. Buka dashboard untuk melihat quotation.")
                    if item.get("demo_created"):
                        st.caption("DEMO · Listing sesi ini")
    st.markdown('<div class="ah-bottom"><div><h3>Jual produk, komoditas, atau tawarkan jasa Anda</h3><p>Bergabung sebagai supplier atau penyedia jasa di AlatHub.</p></div></div>', unsafe_allow_html=True)
    if st.button("Daftar / Masuk sebagai Supplier", type="primary"):
        go("register"); st.rerun()
    st.markdown('<div class="ah-footer"><span>© 2026 AlatHub · B2B Procurement & Business Marketplace</span><span>Equipment & Parts · Rental & Fleet · Commodities · Business Services</span></div>', unsafe_allow_html=True)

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
        {"title":"Hydraulic Filter Excavator","business_type":"sale","market_type":"equipment","demo_created":True,"category":"Spare Part","brand":"Komatsu","model":"PC200 Hydraulic Filter","year":2024,"location":"Jakarta Utara, DKI Jakarta","province":"DKI Jakarta","price":"Rp 450.000","supplier":"PT Demo Parts","icon":"⚙️"},
        {"title":"Undercarriage Track Shoe","business_type":"sale","market_type":"equipment","category":"Spare Part","brand":"Caterpillar","model":"D6 Track Shoe","year":2023,"location":"Balikpapan, Kalimantan Timur","province":"Kalimantan Timur","price":"Rp 8.500.000","supplier":"CV Part Tambang","icon":"⚙️"},
    ]
    demo_rows.extend([
        {"title":"Batu Bara GAR 4.200","business_type":"sale","market_type":"commodity","demo_created":True,"category":"Batu Bara","brand":"Tambang Demo","model":"GAR 4.200","year":None,"location":"Samarinda, Kalimantan Timur","price":"Hubungi pemasok","supplier":"PT Komoditas Demo","icon":"⛏️"},
        {"title":"Bijih Nikel","business_type":"sale","market_type":"commodity","category":"Nikel","brand":"Mineral Demo","model":"Ore / saprolite","year":None,"location":"Morowali, Sulawesi Tengah","price":"Harga sesuai kadar dan hasil assay","supplier":"CV Mineral Nusantara","icon":"🪨"},
        {"title":"Tanah Urug Pilihan","business_type":"sale","market_type":"commodity","category":"Material Konstruksi","brand":"Quarry Demo","model":"Per rit / m³","year":None,"location":"Bekasi, Jawa Barat","price":"Hubungi pemasok","supplier":"PT Material Demo","icon":"🟫"},
        {"title":"Pasir Sungai","business_type":"sale","market_type":"commodity","category":"Pasir","brand":"Agregat Demo","model":"Pasir sungai","year":None,"location":"Banjarmasin, Kalimantan Selatan","price":"Hubungi pemasok","supplier":"CV Pasir Sejahtera","icon":"🏖️"},
        {"title":"Pasir Gunung","business_type":"sale","market_type":"commodity","category":"Pasir","brand":"Agregat Demo","model":"Pasir gunung","year":None,"location":"Bogor, Jawa Barat","price":"Hubungi pemasok","supplier":"PT Agregat Demo","icon":"🏖️"},
        {"title":"Tebu","business_type":"sale","market_type":"commodity","category":"Hasil Pertanian","brand":"Agri Demo","model":"Tebu tebang","year":None,"location":"Lampung Tengah, Lampung","price":"Hubungi pemasok","supplier":"Koperasi Tani Demo","icon":"🌾"},
        {"title":"Padi / Gabah","business_type":"sale","market_type":"commodity","category":"Hasil Pertanian","brand":"Agri Demo","model":"Gabah kering panen","year":None,"location":"Sragen, Jawa Tengah","price":"Hubungi pemasok","supplier":"UD Pangan Demo","icon":"🌾"},
        {"title":"Beras Premium","business_type":"sale","market_type":"commodity","category":"Hasil Pertanian","brand":"Agri Demo","model":"Beras premium","year":None,"location":"Karawang, Jawa Barat","price":"Hubungi pemasok","supplier":"CV Pangan Demo","icon":"🍚"},
        {"title":"Jagung Pipilan","business_type":"sale","market_type":"commodity","category":"Hasil Pertanian","brand":"Agri Demo","model":"Jagung pipilan kering","year":None,"location":"Gorontalo, Gorontalo","price":"Hubungi pemasok","supplier":"PT Jagung Demo","icon":"🌽"},
        {"title":"Kelapa","business_type":"sale","market_type":"commodity","category":"Hasil Pertanian","brand":"Agri Demo","model":"Kelapa butir / kopra","year":None,"location":"Indragiri Hilir, Riau","price":"Hubungi pemasok","supplier":"Koperasi Kelapa Demo","icon":"🥥"},
        {"title":"Konsultan Survey & Pemetaan","business_type":"sale","market_type":"service","demo_created":True,"category":"Konsultan Survey","brand":"Engineering Demo","model":"Topografi / drone / geoteknik","year":None,"location":"Nasional","price":"Berdasarkan ruang lingkup","supplier":"PT Survey Konsultan Demo","icon":"🧭"},
        {"title":"Konsultan Design & Perhitungan","business_type":"sale","market_type":"service","category":"Konsultan Desain & Engineering","brand":"Engineering Demo","model":"DED / struktur / estimasi","year":None,"location":"Jakarta, DKI Jakarta","price":"Berdasarkan proyek","supplier":"CV Design Engineering Demo","icon":"📐"},
        {"title":"Jasa Pembangunan Konstruksi","business_type":"sale","market_type":"service","category":"Jasa Konstruksi","brand":"Kontraktor Demo","model":"Civil / infrastruktur / plant","year":None,"location":"Balikpapan, Kalimantan Timur","price":"Berdasarkan BOQ","supplier":"PT Konstruksi Demo","icon":"🏗️"},
        {"title":"Jasa Hauling Batubara","business_type":"sale","market_type":"service","category":"Hauling & Transportasi","brand":"Logistik Demo","model":"Hauling / dump truck","year":None,"location":"Kutai Kartanegara, Kalimantan Timur","price":"Berdasarkan jarak dan tonase","supplier":"PT Hauling Demo","icon":"🚛"},
        {"title":"Jasa Ekspedisi & Pengiriman","business_type":"sale","market_type":"service","category":"Ekspedisi & Logistik","brand":"Logistik Demo","model":"Darat / laut / project cargo","year":None,"location":"Nasional","price":"Berdasarkan rute dan muatan","supplier":"CV Ekspedisi Demo","icon":"🚚"},
    ])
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
        items.extend([
            {"title":"Batu Bara GAR 4.200","business_type":"sale","market_type":"commodity","category":"Batu Bara","brand":"Pemasok Demo","model":"GAR 4.200","location":"Samarinda, Kalimantan Timur","price":"Hubungi pemasok","supplier":"PT Komoditas Demo","icon":"⛏️"},
            {"title":"Bijih Nikel","business_type":"sale","market_type":"commodity","category":"Nikel","brand":"Pemasok Demo","model":"Ore / saprolite","location":"Morowali, Sulawesi Tengah","price":"Hubungi pemasok","supplier":"CV Mineral Nusantara","icon":"🪨"},
            {"title":"Tanah Urug","business_type":"sale","market_type":"commodity","category":"Material Konstruksi","brand":"Pemasok Demo","model":"Per rit / m³","location":"Bekasi, Jawa Barat","price":"Hubungi pemasok","supplier":"PT Material Demo","icon":"🟫"},
            {"title":"Pasir Sungai & Pasir Gunung","business_type":"sale","market_type":"commodity","category":"Pasir","brand":"Pemasok Demo","model":"Agregat konstruksi","location":"Kalimantan / Jawa","price":"Hubungi pemasok","supplier":"CV Pasir Demo","icon":"🏖️"},
            {"title":"Tebu, Padi, Gabah, Beras, Jagung & Kelapa","business_type":"sale","market_type":"commodity","category":"Hasil Pertanian","brand":"Pemasok Demo","model":"Hasil pertanian","location":"Berbagai wilayah Indonesia","price":"Hubungi pemasok","supplier":"Koperasi Tani Demo","icon":"🌾"},
            {"title":"Konsultan Survey & Pemetaan","business_type":"sale","market_type":"service","category":"Konsultan Survey","brand":"Penyedia Jasa Demo","model":"Topografi / drone / geoteknik","location":"Nasional","price":"Berdasarkan ruang lingkup","supplier":"PT Survey Demo","icon":"🧭"},
            {"title":"Konsultan Design & Perhitungan","business_type":"sale","market_type":"service","category":"Konsultan Desain & Engineering","brand":"Penyedia Jasa Demo","model":"DED / struktur / estimasi","location":"Nasional","price":"Berdasarkan proyek","supplier":"CV Engineering Demo","icon":"📐"},
            {"title":"Jasa Pembangunan","business_type":"sale","market_type":"service","category":"Jasa Konstruksi","brand":"Kontraktor Demo","model":"Civil / infrastruktur / plant","location":"Nasional","price":"Berdasarkan BOQ","supplier":"PT Konstruksi Demo","icon":"🏗️"},
            {"title":"Jasa Hauling & Ekspedisi","business_type":"sale","market_type":"service","category":"Hauling & Ekspedisi","brand":"Penyedia Logistik Demo","model":"Angkutan material / project cargo","location":"Nasional","price":"Berdasarkan rute dan tonase","supplier":"PT Logistik Demo","icon":"🚛"},
        ])
        render_page(items, all_count, verified_count, False)
    except Exception as exc:
        st.error("Database belum siap. Pastikan migrasi Alembic sudah diterapkan pada database pengujian.")
        st.exception(exc)
