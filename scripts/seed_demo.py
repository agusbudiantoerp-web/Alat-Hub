"""Safely add clearly labelled AlatHub showcase data without touching user accounts.

Run from repository root after database migrations:
    python scripts/seed_demo.py
The command is idempotent and never deletes or edits existing user records.
"""
from decimal import Decimal
from pathlib import Path
import os
import sys

# Ensure the repository root is importable when this file is run directly.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import inspect

from app import create_app, db, Company, Listing, RFQ


def seed(application=None):
    # Showcase records are never allowed in production, even if the database
    # happens to contain a company with the same display name.
    if os.getenv("FLASK_ENV", "").strip().lower() == "production":
        raise RuntimeError("Seed data demo tidak boleh dijalankan pada environment production.")
    app = application or create_app()
    if app.config.get("FLASK_ENV") == "production":
        raise RuntimeError("Seed data demo tidak boleh dijalankan pada environment production.")
    with app.app_context():
        # Do not create or migrate schema implicitly: require the normal setup path.
        inspector = inspect(db.engine)
        required = {"company", "listing", "rfq"}
        existing = set(inspector.get_table_names())
        missing = required - existing
        if missing:
            raise RuntimeError(
                "Tabel database belum lengkap: " + ", ".join(sorted(missing))
                + ". Jalankan 'flask --app wsgi db upgrade' terlebih dahulu."
            )

        supplier = Company.query.filter_by(name="PT Demo Alat").first()
        if supplier is not None and supplier.legal_name != "PT Demo Alat (Data Contoh AlatHub)":
            raise RuntimeError(
                "Nama PT Demo Alat sudah digunakan perusahaan lain; data demo tidak ditambahkan "
                "agar tidak mengubah tenant pengguna."
            )
        if supplier is None:
            supplier = Company(
                name="PT Demo Alat",
                legal_name="PT Demo Alat (Data Contoh AlatHub)",
                province="Kalimantan Timur",
                city="Balikpapan",
                verification_status="verified",
            )
            db.session.add(supplier)
            db.session.flush()

        buyer = Company.query.filter_by(name="PT Kontraktor Demo").first()
        if buyer is not None and buyer.legal_name != "PT Kontraktor Demo (Data Contoh AlatHub)":
            raise RuntimeError(
                "Nama PT Kontraktor Demo sudah digunakan perusahaan lain; data demo tidak "
                "ditambahkan agar tidak mengubah tenant pengguna."
            )
        if buyer is None:
            buyer = Company(
                name="PT Kontraktor Demo",
                legal_name="PT Kontraktor Demo (Data Contoh AlatHub)",
                province="Kalimantan Timur",
                city="Samarinda",
                verification_status="verified",
            )
            db.session.add(buyer)
            db.session.flush()

        listings = [
            dict(listing_type="rental", title="[DEMO] Sewa Excavator 20 Ton",
                 category="Alat Berat", description="Contoh listing demo untuk sewa excavator kelas 20 ton. Harga dan ketersediaan perlu dikonfirmasi.",
                 brand="Komatsu", model="PC200", capacity="20 ton", condition="Bekas",
                 price_amount=Decimal("2500000"), price_unit="hari", stock_qty=2),
            dict(listing_type="truck", title="[DEMO] Sewa Dump Truck",
                 category="Dump Truck", description="Contoh listing demo dump truck untuk kebutuhan angkutan proyek. Harga dan ketersediaan perlu dikonfirmasi.",
                 brand="Hino", model="FM 260", capacity="10 roda", condition="Bekas",
                 price_amount=Decimal("1800000"), price_unit="hari", stock_qty=3),
            dict(listing_type="rental", title="[DEMO] Sewa Wheel Loader",
                 category="Alat Berat", description="Contoh listing demo wheel loader untuk pekerjaan loading dan stockpile.",
                 brand="Komatsu", model="WA200", capacity="2 m3", condition="Bekas",
                 price_amount=Decimal("2200000"), price_unit="hari", stock_qty=1),
            dict(listing_type="part", title="[DEMO] Hydraulic Filter Excavator",
                 category="Spare Part", description="Contoh produk filter hidrolik excavator. Spesifikasi dan kompatibilitas wajib dikonfirmasi sebelum pembelian.",
                 brand="Generic", model="Hydraulic Filter", capacity="Unit", condition="Baru",
                 price_amount=Decimal("450000"), price_unit="pcs", stock_qty=20),
            dict(listing_type="part", title="[DEMO] Track Roller Excavator",
                 category="Spare Part", description="Contoh produk track roller untuk excavator. Cocokkan part number dengan unit sebelum pemesanan.",
                 brand="Generic", model="Track Roller", capacity="Unit", condition="Baru",
                 price_amount=Decimal("1850000"), price_unit="pcs", stock_qty=8),
            dict(listing_type="part", title="[DEMO] Engine Oil Filter",
                 category="Spare Part", description="Contoh produk filter oli mesin alat berat. Pastikan part number sesuai unit.",
                 brand="Generic", model="Engine Oil Filter", capacity="Unit", condition="Baru",
                 price_amount=Decimal("175000"), price_unit="pcs", stock_qty=30),
        ]

        added = 0
        for item in listings:
            title = item["title"]
            listing = Listing.query.filter_by(company_id=supplier.id, title=title).first()
            if listing is None:
                listing = Listing(company_id=supplier.id, province=supplier.province,
                                  city=supplier.city, status="published", **item)
                db.session.add(listing)
                added += 1

        rfq_title = "[DEMO] Permintaan Sewa Excavator 20 Ton"
        if not RFQ.query.filter_by(buyer_company_id=buyer.id, title=rfq_title).first():
            db.session.add(RFQ(
                buyer_company_id=buyer.id,
                title=rfq_title,
                category="Alat Berat",
                description="Contoh RFQ untuk kebutuhan sewa excavator 20 ton. Data ini hanya simulasi dan bukan permintaan pengadaan nyata.",
                quantity=Decimal("1"),
                unit="unit",
                province=buyer.province,
                city=buyer.city,
                status="open",
            ))

        db.session.commit()
        total = Listing.query.filter_by(company_id=supplier.id).count()
        print("Data demo AlatHub berhasil dipastikan tersedia.")
        print(f"Listing contoh baru ditambahkan: {added}")
        print(f"Total listing pada PT Demo Alat: {total}")
        print("Akun pengguna yang sudah terdaftar tidak diubah atau dihapus.")
        print("Semua nama dan deskripsi [DEMO] adalah data simulasi.")


if __name__ == "__main__":
    seed()
