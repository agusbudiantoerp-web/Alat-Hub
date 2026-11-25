# Panduan deployment

## Environment
Wajib set SECRET_KEY acak yang panjang. Untuk Render, gunakan environment variable secret yang di-generate platform. COOKIE_SECURE=1 pada HTTPS.

## Render
1. Hubungkan repository GitHub dan pilih branch development untuk staging.
2. Setelah URL service tersedia, set `PUBLIC_BASE_URL` ke domain HTTPS kanonis; sitemap dan robots akan memakai domain ini.
3. Gunakan render.yaml sebagai konfigurasi awal; health check menggunakan `/health` dan memeriksa koneksi database. Aplikasi mempercayai satu hop reverse proxy untuk IP client dan skema HTTPS.
4. Pastikan persistent disk terpasang di /var/data.
5. Build: pip install -r requirements.txt.
6. Start: gunicorn --bind 0.0.0.0:$PORT app:app.
7. Buat admin melalui shell: flask --app app create-admin.
8. Jangan jalankan seed-demo di production.

## Backup dan restore SQLite
- Buat backup online: `flask --app app backup-db` atau berikan `--output` ke lokasi yang aman.
- Restore hanya setelah memeriksa file backup: `flask --app app restore-db <file-backup> --confirm`.
- Restore memvalidasi integritas dan tabel inti, lalu membuat snapshot database aktif sebelum mengganti data.
- Backup eksternal/off-site dan jadwal otomatis belum dikonfigurasi. Simpan salinan terenkripsi di lokasi terpisah dan lakukan restore drill berkala.

## Lokal Windows
Jalankan run_windows.bat dari folder project. Database lokal dibuat pada instance/alathub.sqlite3. Jangan menghapus database jika berisi data yang ingin dipertahankan.

Catatan kapasitas: konfigurasi saat ini memakai SQLite pada persistent disk dan ditujukan untuk staging/pilot bertrafik rendah dengan satu instance aplikasi. Jangan menambah beberapa instance atau menganggapnya siap untuk skala nasional. Sebelum peluncuran nasional, migrasikan ke PostgreSQL, uji migrasi dan konkurensi, serta siapkan backup/restore.

Konfigurasi ini belum berarti deployment sudah dilakukan. Lakukan staging dan verifikasi HTTPS, persistent storage, serta admin bootstrap sebelum menerima pengguna nyata.
