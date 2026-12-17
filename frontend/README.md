# AlatHub GitHub Pages frontend

Frontend website statis AlatHub. Folder ini sengaja dipisahkan dari Flask backend dan Streamlit preview agar tidak menimpa aplikasi yang sudah ada.

## Halaman yang tersedia

- Beranda
- Marketplace alat berat
- Spare part
- Rental & armada
- Komoditas
- Jasa bisnis
- Login dan registrasi (UI preview)
- Dashboard buyer/supplier (UI preview)

Navigasi halaman menggunakan URL hash, sehingga kompatibel dengan GitHub Pages pada project repository.

## Deploy ke GitHub Pages

1. Buka repository **Settings → Pages**.
2. Pada **Build and deployment → Source**, pilih **GitHub Actions**.
3. Pastikan workflow **AlatHub GitHub Pages** aktif.
4. Push perubahan pada folder `frontend/` di branch `streamlit-dev`, atau jalankan workflow secara manual.
5. Setelah deployment sukses, alamat project site umumnya:
   `https://agusbudiantoerp-web.github.io/Alat-Hub/`

Workflow berada di `.github/workflows/github-pages.yml` dan hanya menerbitkan isi folder `frontend/`.

## Status integrasi

Saat ini frontend berisi data demonstrasi dan interaksi pencarian/filter di sisi browser. Login, registrasi, dashboard, RFQ, quotation, PO, pembayaran, dan pengiriman belum terhubung ke API backend. Jangan gunakan form preview untuk transaksi nyata.

Integrasi API berikutnya harus menggunakan URL backend HTTPS yang dikonfigurasi secara eksplisit, CORS allowlist untuk domain GitHub Pages, autentikasi aman, dan tidak menyimpan secret backend di JavaScript frontend.

## Batasan GitHub Pages

GitHub Pages hanya meng-host file statis (HTML/CSS/JavaScript). Flask dan PostgreSQL tetap berjalan sebagai layanan backend terpisah. Semua kode tetap berada dalam repository Alat-Hub; repository website lama tidak diperlukan atau diubah.
