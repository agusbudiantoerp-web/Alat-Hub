# AlatHub GitHub Pages frontend

Frontend statis AlatHub yang dipublikasikan melalui GitHub Pages. Folder ini terpisah dari Flask backend dan Streamlit preview.

## Halaman dan integrasi

- Beranda dan katalog marketplace untuk alat berat, spare part, rental, komoditas, jasa bisnis, dan produk digital.
- Pencarian, filter kategori, merek/model, lokasi, dan detail listing.
- Autentikasi Buyer/Supplier melalui Supabase Auth.
- Profil perusahaan dan dashboard pengguna yang mengambil data dari Supabase.
- Supplier: unggah dokumen verifikasi, kelola listing, foto, dan produk digital.
- Buyer: buat RFQ dan melihat penawaran Supplier.
- Supplier: melihat RFQ terbuka dan mengirim penawaran.
- Penerimaan penawaran melalui RPC database yang memvalidasi kepemilikan Buyer dan status RFQ.
- Portal Admin terpisah di `frontend/admin/` untuk verifikasi Supplier, moderasi produk digital, dan audit.

## Konfigurasi

File `assets/supabase-config.js` memuat URL proyek dan publishable/anon key yang memang boleh digunakan di browser. Jangan pernah menaruh Supabase secret/service-role key, Midtrans server key, atau kredensial privat di frontend.

Edge Functions pembayaran digital berada di `supabase/functions/`. Pembayaran produk digital menggunakan Midtrans; alur RFQ/penawaran belum menjadi alur pembayaran Midtrans. Status pembayaran hanya boleh dianggap lunas setelah webhook terverifikasi.

## Pengujian dan batasan deployment

- Workflow `.github/workflows/github-pages.yml` membangun dan menerbitkan folder frontend.
- Build/deploy yang sukses hanya membuktikan aset statis berhasil dipublikasikan; bukan bukti seluruh alur Buyer–Supplier, Admin, atau pembayaran telah lulus E2E.
- Dashboard memuat data dari Supabase setelah pengguna login. Pengujian end-to-end dan pemeriksaan RLS tetap wajib sebelum rilis.
- GitHub Pages hanya meng-host HTML/CSS/JavaScript statis. Flask backend, database, worker, dan layanan privat harus berjalan pada infrastruktur terpisah.
- Jangan gunakan URL GitHub Pages ini untuk pendaftaran akun bisnis sungguhan atau pembayaran produksi. Pindahkan ke hosting HTTPS yang sesuai sebelum uji penerimaan dengan pengguna nyata.
- Jangan mengaktifkan pembayaran produksi sebelum merchant onboarding, kredensial produksi, webhook, rekonsiliasi, dan penerimaan UAT selesai.

## Deploy ke GitHub Pages

1. Buka repository **Settings → Pages**.
2. Pada **Build and deployment → Source**, pilih **GitHub Actions**.
3. Pastikan workflow **AlatHub GitHub Pages** aktif.
4. Push perubahan pada folder `frontend/` ke branch pengembangan atau jalankan workflow secara manual.
5. Setelah deployment sukses, alamat project site:
   `https://agusbudiantoerp-web.github.io/Alat-Hub/`
