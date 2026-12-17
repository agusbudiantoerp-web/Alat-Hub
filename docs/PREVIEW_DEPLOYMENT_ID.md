# AlatHub — Preview publik branch integrasi (tanpa menyentuh main)

Dokumen ini menyiapkan preview untuk branch `integration/alathub-v1`. Preview bukan production, bukan jalur promosi ke `main`, dan tidak boleh menerima transaksi riil.

## Isolasi yang diwajibkan

- Source hanya dari `integration/alathub-v1`; catat commit SHA yang diuji.
- Gunakan VPS/lingkungan preview tersendiri bila VPS production saat ini memakai port 80/443. Compose preview tidak menjalankan Caddy dan hanya bind web ke `127.0.0.1:18080`.
- Database, Redis, private upload volume, object-storage bucket, dan credential harus khusus preview. Database harus bernama `alathub_preview`.
- Gunakan domain/subdomain preview dan `PUBLIC_BASE_URL` HTTPS yang berbeda dari production.
- Gunakan Midtrans sandbox saja. Jangan menyalin data pelanggan atau transaksi production.
- Jangan membuka port PostgreSQL 5432, Redis 6379, atau ClamAV 3310 ke internet.
- Jangan jalankan worker background sebelum SMTP preview dan Midtrans sandbox dikonfigurasi. Worker tersedia melalui Compose profile `background`.

## Persiapan pada VPS preview

Jalankan dengan akun deployment non-root yang memiliki akses Docker:

```bash
git clone https://github.com/agusbudiantoerp-web/Alat-Hub.git
cd Alat-Hub
git fetch origin
git checkout integration/alathub-v1
git pull --ff-only origin integration/alathub-v1
git rev-parse HEAD
cp .env.preview.example .env.preview
chmod 600 .env.preview
```

Edit `.env.preview` dengan domain preview yang DNS-nya diarahkan ke VPS preview. Buat secret unik; jangan gunakan secret production. Gunakan password database dan Redis baru. URL-encode password database di `DATABASE_URL`. Buat bucket object storage privat khusus preview dan credential least-privilege. File `.env.preview` diabaikan Git dan tidak boleh di-commit.

Jalankan pemeriksaan:

```bash
sh scripts/preview_preflight.sh
```

Script menolak branch selain `integration/alathub-v1`, placeholder, dan database target selain `alathub_preview`. Preflight hanya memvalidasi konfigurasi; bukan bukti aplikasi lulus.

## Build dan start preview

```bash
docker compose -p alathub-preview --env-file .env.preview -f docker-compose.preview.yml up -d --build
docker compose -p alathub-preview --env-file .env.preview -f docker-compose.preview.yml ps
docker compose -p alathub-preview --env-file .env.preview -f docker-compose.preview.yml logs --tail=200 migrate web
```

Service `migrate` harus selesai dengan exit code 0 sebelum web berjalan. Periksa health:

```bash
curl --fail http://127.0.0.1:18080/health/live
curl --fail http://127.0.0.1:18080/health
```

## Publikasi HTTPS

Arahkan DNS subdomain preview ke VPS preview. Contoh konfigurasi Caddy sudah disediakan di `deploy/Caddyfile.preview.example`. Salin ke konfigurasi Caddy pada VPS preview, set `PREVIEW_DOMAIN` ke hostname sebenarnya, lalu validasi konfigurasi sebelum reload. Upstream harus tetap `127.0.0.1:18080`. Contoh isi:

```caddyfile
preview.your-domain.id {
    encode zstd gzip
    reverse_proxy 127.0.0.1:18080
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        X-Frame-Options "DENY"
        Referrer-Policy "strict-origin-when-cross-origin"
    }
}
```

Ganti hostname contoh dengan domain preview sebenarnya. Jika ingin memakai VPS production yang saat ini sudah menjalankan Caddy/port 80/443, jangan jalankan Caddy kedua dan jangan mengubah stack production secara langsung. Operator harus terlebih dahulu meninjau topologi reverse proxy dan menghubungkannya ke upstream preview secara aman; bila jaringan/proxy belum jelas, gunakan VPS preview terpisah.

## Smoke test publik

Setelah DNS dan TLS aktif:

```bash
python scripts/smoke_test.py https://preview.your-domain.id
```

Kelima endpoint harus lulus: `/health/live`, `/health`, `/`, `/login`, dan `/marketplace`. Lanjutkan dengan E2E buyer, supplier, admin, upload privat, notifikasi, dan Midtrans sandbox. Pastikan tidak ada email ke pelanggan nyata dan tidak ada transaksi live.

## Worker opsional

Setelah SMTP preview dan credential Midtrans sandbox dikonfigurasi, jalankan worker:

```bash
docker compose -p alathub-preview --env-file .env.preview -f docker-compose.preview.yml --profile background up -d mail-worker
```

Pastikan hanya satu scheduler aktif untuk environment preview. Jangan menyalin credential production.

## Pembaruan dan penghentian

Catat SHA yang sedang dipreview. Untuk update, fetch/pull hanya branch integrasi, lalu build ulang stack preview. Jangan checkout `main` dan jangan gunakan `docker-compose.hostinger.yml` untuk stack preview.

Menghentikan stack preview:

```bash
docker compose -p alathub-preview --env-file .env.preview -f docker-compose.preview.yml down
```

Perintah di atas mempertahankan volume preview. Penghapusan volume hanya boleh dilakukan setelah persetujuan eksplisit dan backup bila data preview perlu dipertahankan.

## Batas penerimaan

Preview publik hanya membuktikan bahwa versi dapat diakses dari internet. Preview tidak membuktikan production readiness. PR #48 tetap draft/unmerged sampai exact-head CI, migrasi PostgreSQL, pengujian lengkap, keamanan, backup/restore, dan E2E acceptance lulus. Branch `main` tidak diubah oleh prosedur ini.
