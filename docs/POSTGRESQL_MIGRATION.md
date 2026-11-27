# SQLite ke PostgreSQL: prosedur migrasi AlatHub

## Status dukungan

Branch development kini memiliki adapter runtime PostgreSQL opt-in melalui DATABASE_BACKEND=postgresql, DATABASE_URL, dan DATABASE_SCHEMA. SQLite tetap default. Adapter dan importer belum lulus acceptance menyeluruh; jangan melakukan cutover produksi atau mengubah DATABASE_PATH menjadi URL PostgreSQL.

## Persiapan

1. Hentikan perubahan data pada aplikasi sumber selama jendela migrasi.
2. Buat backup SQLite dengan `flask --app app backup-db`.
3. Jalankan `flask --app app db-status` dan pastikan integrity serta foreign-key check bersih.
4. Siapkan PostgreSQL baru dengan database/schema khusus yang masih kosong.
5. Simpan URL koneksi PostgreSQL sebagai secret environment; jangan commit URL/password ke GitHub.
6. Install `pip install -r requirements-postgres.txt`.

## Dry run (default, tidak menulis ke target)

```bash
python scripts/migrate_sqlite_to_postgres.py --source instance/alathub.sqlite3 --target-url "postgresql://USER:PASSWORD@HOST:5432/DB"
```

Periksa daftar jumlah baris. Target harus berupa schema kosong ketika migrasi sungguhan dijalankan.

## Eksekusi migrasi

```bash
python scripts/migrate_sqlite_to_postgres.py --source instance/alathub.sqlite3 --target-url "postgresql://USER:PASSWORD@HOST:5432/DB" --apply
```

Migrasi memakai satu transaksi PostgreSQL; kegagalan sebelum commit akan membatalkan perubahan. Utilitas memeriksa integritas sumber, urutan relasi, dan kesamaan jumlah baris sebelum commit. Jalankan hanya sekali pada target kosong.

## Setelah migrasi

- Bandingkan jumlah baris semua tabel dan lakukan pemeriksaan relasi di PostgreSQL.
- Verifikasi akun, listing, RFQ, quotation, order, laporan, sengketa, notifikasi, dan audit log.
- Verifikasi file upload secara terpisah; file gambar/dokumen tidak berada di SQLite dan tidak disalin oleh utilitas ini.
- Lakukan acceptance test aplikasi terhadap runtime PostgreSQL yang sudah kompatibel.
- Pertahankan database SQLite dan backup aslinya dalam mode read-only sampai hasil rekonsiliasi disetujui.
- Siapkan prosedur rollback: arahkan kembali ke instance SQLite yang dipertahankan, hanya setelah memastikan tidak ada transaksi baru yang hilang.

## Batasan utilitas saat ini

- Tidak memigrasikan file upload.
- Mengharuskan semua tabel yang dikenal tersedia pada sumber.
- Menolak target schema yang sudah berisi tabel.
- Menyalin struktur tabel dan indeks biasa, serta membuat ulang 23 guard append-only untuk audit organisasi, kunjungan, pengiriman, invoice, garansi, quotation revision, pembayaran, bukti transaksi, dan banding moderasi. Trigger SQLite lain yang ditambahkan kemudian tetap harus dipetakan secara eksplisit. Utilitas ini tidak mengubah aplikasi Flask menjadi PostgreSQL-native.
- Perubahan schema di masa depan harus diselaraskan dengan daftar tabel dan diuji sebelum dipakai untuk migrasi produksi.

## Cakupan migrasi yang diperbarui — 2026-11-26

Utilitas migrasi saat ini menggunakan allowlist eksplisit 43 tabel yang diselaraskan dengan schema aplikasi dan modul bukti/banding, termasuk billing invoice/events, manual payments, reversals, commission policies, order commission snapshots, commission accruals, dan link draft invoice. Utilitas menolak sumber dengan tabel yang hilang maupun tabel tambahan yang belum ditinjau; perbarui allowlist dan urutan dependensi sebelum migrasi ketika schema berubah.

Penting: utilitas ini menyalin tabel, data, dan indeks biasa, serta membuat ulang 23 guard append-only yang saat ini dikenal. Ia tidak menyalin trigger SQLite secara generik, view, atau perilaku runtime. Constraint/check/FK yang ada pada CREATE TABLE dipertahankan sejauh konversi DDL mendukungnya; konversi otomatis bukan bukti kompatibilitas penuh. PostgreSQL runtime adapter, versioned migrations, parity tests, concurrency tests, dan rehearsal tetap wajib sebelum cutover. Jangan menjalankan migrasi produksi berdasarkan keberhasilan dry-run saja.


## Update cakupan — RC19/RC20
Importer kini mencakup 43 tabel dalam urutan foreign-key yang ditinjau, termasuk companies/memberships, percakapan, kunjungan, delivery/goods receipt, warranty, commercial invoice, transaction attachments, dan moderation appeals. PostgreSQL migrations 0012 dan 0013 menambahkan schema bukti transaksi privat serta banding moderasi. Guard importer diselaraskan dengan seluruh 23 trigger SQLite append-only. Regression dan live integration tests diperbarui; belum ada hasil test yang dapat dinyatakan lulus sampai runner CI benar-benar mengeksekusi job.
