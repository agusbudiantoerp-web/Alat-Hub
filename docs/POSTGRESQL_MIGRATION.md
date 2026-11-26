# SQLite ke PostgreSQL: prosedur migrasi AlatHub

## Status dukungan

Aplikasi Flask saat ini masih menggunakan modul sqlite3, placeholder SQL '?', dan operasi PRAGMA. Menambahkan alat migrasi tidak berarti runtime Flask sudah mendukung PostgreSQL. Jangan mengubah DATABASE_PATH menjadi URL PostgreSQL dan jangan melakukan cutover sebelum adapter/runtime PostgreSQL selesai dikembangkan dan diuji.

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
- Menyalin struktur tabel dan indeks biasa, serta membuat ulang tujuh guard append-only yang dikenal untuk billing events, payment reversals, commission accruals, dan link invoice komisi. Trigger SQLite lain yang mungkin ditambahkan kemudian tidak otomatis disalin; tinjau setiap trigger baru dan port secara eksplisit. Utilitas ini tidak mengubah aplikasi Flask menjadi PostgreSQL-native.
- Perubahan schema di masa depan harus diselaraskan dengan daftar tabel dan diuji sebelum dipakai untuk migrasi produksi.

## Cakupan migrasi yang diperbarui — 2026-11-26

Utilitas migrasi saat ini menggunakan allowlist eksplisit 22 tabel yang diselaraskan dengan `app.SCHEMA`, termasuk billing invoice/events, manual payments, reversals, commission policies, order commission snapshots, commission accruals, dan link draft invoice. Utilitas menolak sumber dengan tabel yang hilang maupun tabel tambahan yang belum ditinjau; perbarui allowlist dan urutan dependensi sebelum migrasi ketika schema berubah.

Penting: utilitas ini menyalin tabel, data, dan indeks biasa, serta membuat ulang tujuh guard append-only yang saat ini dikenal. Ia tidak menyalin trigger SQLite secara generik, view, atau perilaku runtime. Constraint/check/FK yang ada pada CREATE TABLE dipertahankan sejauh konversi DDL mendukungnya; konversi otomatis bukan bukti kompatibilitas penuh. PostgreSQL runtime adapter, versioned migrations, parity tests, concurrency tests, dan rehearsal tetap wajib sebelum cutover. Jangan menjalankan migrasi produksi berdasarkan keberhasilan dry-run saja.
