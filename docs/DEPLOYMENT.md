# Panduan deployment

## Environment
Wajib set SECRET_KEY acak yang panjang. Untuk Render, gunakan environment variable secret yang di-generate platform. COOKIE_SECURE=1 pada HTTPS.

## Render
1. Hubungkan repository GitHub dan pilih branch development untuk staging.
2. Setelah URL service tersedia, set `PUBLIC_BASE_URL` ke domain HTTPS kanonis; sitemap dan robots akan memakai domain ini.
3. Gunakan `render.yaml` sebagai konfigurasi awal; health check menggunakan `/health`, memeriksa koneksi database, keberadaan tabel inti, dan integritas foreign key SQLite. Aplikasi mempercayai satu hop reverse proxy untuk IP client dan skema HTTPS. Konfigurasi default tetap SQLite.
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

Catatan kapasitas: konfigurasi default SQLite pada persistent disk ditujukan untuk staging/pilot bertrafik rendah dengan satu instance aplikasi. Branch `development` memiliki jalur PostgreSQL opt-in melalui `DATABASE_BACKEND=postgresql`, `DATABASE_URL`, dan `DATABASE_SCHEMA`; jalur ini belum lulus acceptance penuh. Jangan aktifkan di production atau menambah beberapa instance sebelum route parity, CI, migrasi data, konkurensi, file storage bersama, backup/restore, dan rollback diuji.

Konfigurasi ini belum berarti deployment sudah dilakukan. Lakukan staging dan verifikasi HTTPS, persistent storage, serta admin bootstrap sebelum menerima pengguna nyata.

## Pemeriksaan integritas file upload

Setelah deployment atau pemulihan backup, jalankan pemeriksaan media:

```bash
flask --app app audit-media
```

Perintah ini membandingkan referensi gambar listing dan dokumen verifikasi privat di database dengan file pada persistent upload volume. Mode default adalah dry-run: hanya melaporkan file yang hilang atau yatim dan tidak menghapus apa pun. Opsi penghapusan hanya mempertimbangkan nama UUID dengan ekstensi upload yang dikenali; file lain di direktori upload dibiarkan. Setelah hasil ditinjau dan backup tersedia, file yatim dapat dihapus secara eksplisit:

```bash
flask --app app audit-media --delete-orphans
```

Jalankan hanya pada satu instance/maintenance window agar hasil pemeriksaan tidak berlomba dengan upload atau penghapusan listing yang sedang berlangsung. Perintah ini tidak menggantikan backup file upload; backup database saja tidak mencakup gambar maupun dokumen.


## Backup bundle database + upload

Untuk membuat satu arsip yang mencakup database SQLite dan file upload:

```bash
flask --app app backup-bundle
```

Arsip berisi snapshot database konsisten, semua file reguler dalam direktori upload (termasuk dokumen privat), serta manifest SHA-256. Symlink tidak diikuti. Simpan arsip di lokasi eksternal terenkripsi dan batasi akses karena arsip memuat dokumen sensitif.

Verifikasi arsip sebelum dipindahkan atau dipakai untuk pemulihan:

```bash
flask --app app verify-bundle <file-arsip.zip>
```

Verifikasi memeriksa daftar anggota arsip, path traversal, checksum setiap file, integritas SQLite, foreign key, dan tabel inti.

Untuk memulihkan database dan seluruh upload sekaligus, gunakan perintah berikut hanya dalam maintenance window (hentikan sementara akses tulis aplikasi):

```bash
flask --app app restore-bundle <file-arsip.zip> --confirm
```

Perintah akan memverifikasi seluruh arsip terlebih dahulu, membuat snapshot database dan menyimpan folder upload lama sebagai cadangan di samping lokasi aktif, lalu mengganti keduanya. Cadangan sebelum restore tidak dihapus otomatis. Pastikan ruang disk cukup untuk arsip, staging, dan salinan sebelum restore. Fitur restore bundle saat ini hanya mendukung SQLite; PostgreSQL tetap memerlukan prosedur `pg_dump`/`pg_restore` terpisah. Arsip memuat dokumen perusahaan privat sehingga harus disimpan terenkripsi dan dengan akses terbatas.


## Retensi backup bundle

Hasil perintah `backup-bundle` disimpan pada direktori `backups` di samping database. Perintah ini belum dijadwalkan otomatis; jadwal harus dikonfigurasi terpisah pada sistem operasi atau platform hosting. Untuk memeriksa integritas arsip yang tersimpan, jalankan:

```bash
flask --app app audit-backups
```

Audit hanya membaca file: memeriksa arsip yang mengikuti pola nama AlatHub, manifest, checksum, dan integritas database SQLite. Arsip yang rusak dilaporkan dan membuat perintah berakhir dengan status gagal; file tidak dihapus atau diubah.

Untuk meninjau arsip yang sudah melewati masa retensi, jalankan simulasi terlebih dahulu:

```bash
flask --app app prune-backups --keep-days 30 --keep-latest 7
```

Perintah di atas hanya menampilkan kandidat dan tidak menghapus file. Setelah daftar diperiksa dan salinan eksternal terverifikasi, jalankan dengan `--apply` untuk menghapus arsip yang lebih tua dari 30 hari, dengan tetap mempertahankan minimal 7 arsip terbaru. File dengan nama lain, symlink, dan file sementara tidak disentuh. Retensi lokal bukan pengganti backup eksternal terenkripsi.

## Structured access logs

The application emits one JSON access event per handled request to standard output. Fields are limited to UTC timestamp, severity, logger, event name, generated request ID, HTTP method, Flask endpoint, status code, and duration in milliseconds. The request ID is returned in the `X-Request-ID` response header. Do not add request bodies, query strings, authentication headers, IP addresses, or user contact data to this logger. Configure platform-level log retention and access controls separately.

## Private evidence object storage

Dokumen bukti progres order disimpan melalui backend privat. Default `PRIVATE_STORAGE_BACKEND=local` menggunakan direktori `UPLOAD_FOLDER/private/order-evidence` untuk pengembangan lokal. Untuk hosting multi-instance atau filesystem ephemeral, gunakan bucket S3-compatible (misalnya AWS S3, Cloudflare R2, atau MinIO) dan atur:

- `PRIVATE_STORAGE_BACKEND=s3`
- `PRIVATE_STORAGE_BUCKET` (wajib)
- `PRIVATE_STORAGE_REGION` (default `auto`)
- `PRIVATE_STORAGE_ENDPOINT` (opsional; isi endpoint provider S3-compatible)
- `PRIVATE_STORAGE_ACCESS_KEY` dan `PRIVATE_STORAGE_SECRET_KEY`
- `PRIVATE_STORAGE_SESSION_TOKEN` (opsional)

Bucket wajib private: jangan aktifkan public access, website hosting, atau public ACL. Aplikasi tidak membuat URL publik maupun presigned URL; unduhan selalu melewati route AlatHub yang memeriksa keanggotaan order. Gunakan kredensial berhak minimum untuk GetObject, PutObject, dan DeleteObject hanya pada prefix `private/order-evidence/*`. Server-side encryption AES-256 diminta saat upload. Atur lifecycle/backup bucket dan retensi sesuai kebijakan perusahaan. Jangan menyimpan credential di GitHub atau file .env yang di-commit.

Untuk memindahkan bukti yang sudah tersimpan di disk lokal ke bucket privat sebelum mengubah konfigurasi aplikasi ke S3, jalankan dari root repository dengan kredensial S3 dan `PRIVATE_STORAGE_BACKEND=s3`:

```bash
python scripts/migrate_private_evidence_to_s3.py
```

Skrip membaca metadata order, mengunggah objek dengan nama UUID yang sama, lalu mengunduh ulang dan membandingkan SHA-256. File sumber lokal tidak dihapus. Perbaiki setiap baris FAILED dan jalankan ulang sampai seluruh objek berstatus VERIFIED sebelum memindahkan aplikasi ke hosting yang hanya memakai bucket. Jalankan dalam maintenance window agar tidak ada upload baru saat migrasi.


### Company verification documents

NIB, NPWP, akta, and supporting documents are stored through the same private storage adapter as order evidence, using the isolated `private/company-documents/*` object prefix. Downloads remain behind an authenticated owner/admin route; no public or presigned URL is created. The S3 IAM policy must grant least-privilege access to both `private/order-evidence/*` and `private/company-documents/*`.

The migration script `scripts/migrate_private_evidence_to_s3.py` now migrates both document tables, downloads each object back for SHA-256 verification, and retains local source files. Do not switch the app to S3 until every existing file in both namespaces has a VERIFIED result.
