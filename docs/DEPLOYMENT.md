# Panduan deployment

## Environment
Wajib set SECRET_KEY acak yang panjang. Untuk Render, gunakan environment variable secret yang di-generate platform. COOKIE_SECURE=1 pada HTTPS.

## Render
1. Hubungkan repository GitHub dan pilih branch development untuk staging.
2. Gunakan render.yaml sebagai konfigurasi awal; health check menggunakan `/health` dan memeriksa koneksi database. Aplikasi mempercayai satu hop reverse proxy untuk IP client dan skema HTTPS.
3. Pastikan persistent disk terpasang di /var/data.
4. Build: pip install -r requirements.txt.
5. Start: gunicorn --bind 0.0.0.0:$PORT app:app.
6. Buat admin melalui shell: flask --app app create-admin.
7. Jangan jalankan seed-demo di production.

## Lokal Windows
Jalankan run_windows.bat dari folder project. Database lokal dibuat pada instance/alathub.sqlite3. Jangan menghapus database jika berisi data yang ingin dipertahankan.

Catatan kapasitas: konfigurasi saat ini memakai SQLite pada persistent disk dan ditujukan untuk staging/pilot bertrafik rendah dengan satu instance aplikasi. Jangan menambah beberapa instance atau menganggapnya siap untuk skala nasional. Sebelum peluncuran nasional, migrasikan ke PostgreSQL, uji migrasi dan konkurensi, serta siapkan backup/restore.

Konfigurasi ini belum berarti deployment sudah dilakukan. Lakukan staging dan verifikasi HTTPS, persistent storage, serta admin bootstrap sebelum menerima pengguna nyata.
