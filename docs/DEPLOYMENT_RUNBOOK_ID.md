# AlatHub — Runbook Deployment Staging dan Production

Dokumen ini mencakup dua opsi deployment: **Hostinger VPS dengan Docker Compose** (jalur target proyek saat ini) dan Render Blueprint sebagai alternatif. File blueprint/Compose hanya mendeskripsikan konfigurasi; keberadaan file di GitHub bukan bukti deployment atau acceptance berhasil. Ikuti bagian Hostinger untuk VPS dan checklist go-live sebelum menerima transaksi publik.

## Jalur target: Hostinger VPS (Docker Compose)

### Prasyarat server
- VPS Ubuntu LTS dengan Docker Engine dan Docker Compose plugin yang didukung.
- DNS A record domain utama mengarah ke IPv4 VPS; jika AAAA tidak disiapkan, jangan publikasikan record IPv6 yang tidak berfungsi.
- Firewall hanya membuka SSH yang dibatasi, TCP 80, dan TCP 443 (UDP 443 opsional untuk HTTP/3). Jangan membuka PostgreSQL 5432, Redis 6379, atau ClamAV 3310 ke internet.
- Compose menempatkan ClamAV pada jaringan backend privat dan jaringan egress khusus agar `freshclam` dapat memperbarui signature. Tidak ada port ClamAV yang dipublikasikan ke host; jangan menambahkan `ports:` untuk service tersebut. Migrasi database dijalankan oleh service one-shot `migrate` yang menunggu PostgreSQL sehat dan harus selesai sukses sebelum service `web` dimulai. Web entrypoint tidak menjalankan migrasi; pola ini mencegah beberapa replica web menjalankan Alembic secara bersamaan. Jangan menjalankan `flask db upgrade` manual bersamaan dengan deployment Compose.
- Siapkan bucket S3-compatible privat, credential least-privilege, SMTP, dan kredensial Midtrans sandbox. Jangan menaruh secret di command history atau Git.

### Persiapan dan deployment pertama
Jalankan dari shell VPS menggunakan akun deployment non-root yang memiliki akses Docker:

```bash
git clone https://github.com/agusbudiantoerp-web/Alat-Hub.git
cd Alat-Hub
cp .env.hostinger.example .env
chmod 600 .env
```

Edit `.env` di server. Ganti seluruh placeholder, gunakan password database yang URL-encoded di `DATABASE_URL`, dan buat `REDIS_PASSWORD` hanya dari karakter URL-safe (huruf, angka, garis bawah, tanda hubung), misalnya `openssl rand -hex 32`. Compose memasukkan password Redis langsung ke URL koneksi; karakter seperti `@`, `:`, `/`, atau `#` dapat merusak URL. Script preflight akan menolak password Redis di luar himpunan karakter tersebut. Isi domain dan email ACME yang benar, bucket/credential privat, endpoint HTTPS provider, SMTP, dan Midtrans sandbox. Pastikan `PUBLIC_BASE_URL` sama dengan origin HTTPS domain publik. Jangan mengaktifkan Midtrans production sebelum sandbox acceptance.

Validasi interpolasi Compose tanpa menampilkan konfigurasi rahasia:

```bash
docker compose --env-file .env -f docker-compose.hostinger.yml config --quiet
```

Sebelum deployment pertama, pastikan DNS telah mengarah ke VPS dan port 80/443 dapat dijangkau dari internet. Lalu jalankan:

```bash
docker compose --env-file .env -f docker-compose.hostinger.yml up -d --build
docker compose --env-file .env -f docker-compose.hostinger.yml ps
docker compose --env-file .env -f docker-compose.hostinger.yml logs --tail=200 web caddy
```

Service one-shot `migrate` menjalankan `flask --app wsgi db upgrade` setelah PostgreSQL sehat; service `web` dan `mail-worker` menunggu migrasi selesai sukses. `deploy/entrypoint.sh` hanya memulai Gunicorn dan tidak menjalankan migrasi. Jangan menjalankan migrasi manual bersamaan dengan startup Compose. Untuk database baru, setelah web sehat, buat admin pertama secara interaktif:

```bash
docker compose --env-file .env -f docker-compose.hostinger.yml exec web flask --app wsgi create-admin
```

Jangan membuat akun demo/default admin pada production. Pastikan email reset/invitation menggunakan `PUBLIC_BASE_URL` HTTPS resmi.

### Smoke test, pembaruan, dan operasi
Dari mesin operator, jalankan smoke test pada domain publik:

```bash
python scripts/smoke_test.py https://domain-anda.id
```

Untuk pembaruan, pilih dan catat commit SHA yang telah melewati CI dan staging. Pada VPS:

```bash
git fetch origin
git checkout main
git pull --ff-only origin main
docker compose --env-file .env -f docker-compose.hostinger.yml up -d --build
docker compose --env-file .env -f docker-compose.hostinger.yml ps
```

Jangan melakukan pull/deploy commit yang belum lolos quality gate. Pantau `docker compose ... logs` untuk web, Caddy, dan mail-worker; pastikan healthcheck web sehat dan URL publik menggunakan HTTPS. Worker mail dan reservasi stok berjalan di service `mail-worker` pada jaringan backend privat. Worker menunggu migrasi selesai serta PostgreSQL dan Redis sehat, tetapi tidak bergantung pada web process dan tidak terhubung ke jaringan edge publik. Worker berada pada backend privat serta jaringan egress terbatas untuk koneksi keluar ke SMTP dan API Midtrans; jangan menambahkan port masuk atau menghubungkannya ke jaringan edge. Kegagalan web tidak menghentikan job background. SMTP yang belum dikonfigurasi berarti email tetap tidak terkirim dan harus dipantau sebagai antrean tertunda.

Backup database harian harus dienkripsi dan dikirim langsung ke mesin/lokasi backup **di luar VPS**. Jangan menganggap file yang hanya berada di folder VPS sebagai backup yang memadai. Contoh berikut dijalankan dari mesin backup/operator (bukan dari VPS); siapkan SSH key terbatas, instal `age`, dan verifikasi recipient public key terlebih dahulu:

```bash
# Bash pada mesin backup; AGE_RECIPIENT adalah age public recipient yang telah diverifikasi.
set -euo pipefail
umask 077
: "${AGE_RECIPIENT:?Set AGE_RECIPIENT ke age public recipient yang telah diverifikasi}"
: "${REMOTE_APP_DIR:=/opt/alathub}"
BACKUP_FILE="alathub-$(date +%F-%H%M%S).sql.age"
BACKUP_TMP="${BACKUP_FILE}.partial"
trap 'rm -f "$BACKUP_TMP"' EXIT
ssh -o BatchMode=yes DEPLOY_USER@IP_VPS "cd '$REMOTE_APP_DIR' && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T postgres sh -c 'pg_dump -U \"\$POSTGRES_USER\" \"\$POSTGRES_DB\"'" \
  | age -r "$AGE_RECIPIENT" > "$BACKUP_TMP"
test -s "$BACKUP_TMP"
mv -- "$BACKUP_TMP" "$BACKUP_FILE"
trap - EXIT
echo "Encrypted backup created: $BACKUP_FILE"
```

Simpan file terenkripsi pada media/lokasi terpisah dengan retensi dan akses terbatas. Jangan menaruh private identity age di VPS. Pastikan job backup terjadwal, memeriksa exit code pipeline, memantau kegagalan, dan menguji dekripsi serta restore secara berkala.

**Restore drill PostgreSQL — hanya ke database uji terpisah, bukan database production:**

```bash
BACKUP_FILE="alathub-YYYY-MM-DD-HHMMSS.sql.age"
RESTORE_DB="alathub_restore_drill_$(date +%Y%m%d%H%M%S)"
: "${AGE_IDENTITY_FILE:?Set AGE_IDENTITY_FILE to the protected age private identity file}"
: "${REMOTE_APP_DIR:=/opt/alathub}"
set -euo pipefail
umask 077
test -s "$BACKUP_FILE"
# Perintah dijalankan dari mesin operator; plaintext SQL hanya mengalir melalui pipe ke VPS.
ssh -o BatchMode=yes DEPLOY_USER@IP_VPS "cd '$REMOTE_APP_DIR' && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T postgres sh -c 'createdb -U \"\$POSTGRES_USER\" \"\$1\"' sh '$RESTORE_DB'"
age -d -i "$AGE_IDENTITY_FILE" "$BACKUP_FILE" \
  | ssh -o BatchMode=yes DEPLOY_USER@IP_VPS "cd '$REMOTE_APP_DIR' && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d \"\$1\"' sh '$RESTORE_DB'"
ssh -o BatchMode=yes DEPLOY_USER@IP_VPS "cd '$REMOTE_APP_DIR' && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d \"\$1\" -c \"SELECT version_num FROM alembic_version;\"' sh '$RESTORE_DB'"
```

Ganti `DEPLOY_USER`, `IP_VPS`, `AGE_RECIPIENT`, dan `AGE_IDENTITY_FILE` dengan nilai operasional yang benar; jangan menaruh private identity atau password di Git. Pastikan database uji tersebut terisolasi dan tidak digunakan aplikasi; jangan mengubah `DATABASE_URL` production atau mengarahkan service web ke database hasil drill. Setelah pemeriksaan, hapus hanya database drill yang namanya diawali `alathub_restore_drill_` melalui prosedur operator yang disetujui. Untuk memulihkan production, hentikan aplikasi, ambil backup baru, dan ikuti prosedur recovery yang ditinjau operator; jangan menjalankan perintah restore di atas ke database aktif.

Atur backup/versioning dan kebijakan retensi bucket private object storage pada provider secara terpisah, lalu uji pemulihan objek ke bucket terisolasi dan cocokkan metadata dokumen yang diperlukan. File SQL di VPS yang sama bukan backup memadai jika VPS hilang. Jangan menjalankan `docker compose down -v` pada production karena dapat menghapus volume database dan data lokal.

## 1. Lingkungan yang wajib disiapkan

Tabel berikut mencakup dua jalur deployment. Untuk target proyek saat ini (Hostinger VPS), PostgreSQL 16, Redis, dan ClamAV dijalankan sebagai service Compose pada jaringan privat; PostgreSQL menggunakan named volume persisten. Untuk alternatif Render, gunakan PostgreSQL terkelola dan Redis bersama. Jangan mencampur konfigurasi dua jalur tanpa meninjau ulang konektivitas, TLS, backup, dan startup.

| Komponen | Kebutuhan | Kriteria penerimaan |
|---|---|---|
| Web service | Hostinger: Docker Compose + Caddy; Render: Web Service + HTTPS + Gunicorn | `/health` (database readiness) dan `/health/live` (process liveness) merespons sehat dan aplikasi dapat login |
| Database | Hostinger: PostgreSQL 16 Compose service + persistent volume; Render: PostgreSQL terkelola | Tidak terekspos ke internet; migrasi berhasil; backup terenkripsi disimpan di luar VPS/akun failure domain dan restore drill berhasil |
| Rate limit | Hostinger: Redis Compose service pada backend privat; Render: Redis bersama, gunakan TLS bila tersedia | `RATELIMIT_STORAGE_URI` terhubung dan counter konsisten lintas worker |
| Bukti transaksi | Bucket S3-compatible privat | Tidak ada public access; upload dan download hanya melalui route aplikasi yang mengotorisasi peserta order; versioning/retention dan pemulihan objek diuji |
| Malware scanning | ClamAV daemon yang dapat dijangkau web service | Berkas bersih diterima; berkas uji EICAR ditolak; gangguan scanner menolak upload |
| Secrets | Secret manager / environment hosting | Tidak ada secret di Git, image, log, atau dokumen publik |

Jangan mengganti Redis dengan `memory://`, bucket privat dengan disk ephemeral, atau ClamAV dengan scanner development untuk production. Startup guard aplikasi memang dirancang menolak konfigurasi production yang tidak memenuhi persyaratan ini.

## 2. Konfigurasi environment

Isi melalui dashboard hosting atau secret manager, bukan melalui commit Git:

- `FLASK_ENV=production`
- Aplikasi production mempercayai tepat satu reverse proxy untuk `X-Forwarded-For` dan `X-Forwarded-Proto`. Pastikan hosting menimpa/membersihkan header forwarded dari klien dan meneruskan skema HTTPS; jangan menambah jumlah proxy tepercaya tanpa memetakan rantai proxy aktual.
- `SECRET_KEY`: nilai acak kuat, unik untuk aplikasi production, dan disimpan sebagai secret. Pada Render, masukkan nilai yang **sama persis** pada service web dan background worker (jangan generate dua nilai terpisah); keduanya menjalankan aplikasi Flask yang sama dan harus berbagi kunci aplikasi.
- `DATABASE_URL`: connection string PostgreSQL dari provider; gunakan koneksi privat/TLS sesuai fasilitas provider.
- `RATELIMIT_STORAGE_URI`: URL Redis yang dapat dijangkau service (contoh skema TLS: `rediss://...`).
- `OBJECT_STORAGE_BUCKET`, `OBJECT_STORAGE_ACCESS_KEY`, `OBJECT_STORAGE_SECRET_KEY`: bucket dan credential khusus aplikasi dengan hak minimum.
- `OBJECT_STORAGE_ENDPOINT_URL`: opsional untuk AWS S3/default endpoint; isi hanya jika provider S3-compatible memerlukannya. Jika diisi, wajib HTTPS.
- `OBJECT_STORAGE_REGION`: region bucket; default aplikasi `us-east-1` jika tidak diisi.
- `CLAMAV_HOST`: hostname internal/private ClamAV.
- `PUBLIC_BASE_URL`: origin HTTPS resmi tanpa path, misalnya `https://marketplace.domain-anda.id`; wajib untuk production dan dipakai sebagai origin tautan email.
- `MIDTRANS_SERVER_KEY` dan `MIDTRANS_MODE`: opsional sampai merchant disetujui. Mulai dari `sandbox`; daftarkan `https://domain-anda.id/payments/midtrans/notification` pada dashboard Midtrans dan uji notifikasi settlement, gagal, duplikat, nominal salah, dan signature salah. Jangan mengaktifkan production sebelum uji sandbox dan rekonsiliasi selesai.
- `CLAMAV_PORT=3310` dan `CLAMAV_TIMEOUT=8` kecuali infrastruktur memerlukan nilai lain.
- Pengiriman email undangan/transaksi memerlukan SMTP aktif untuk go-live V1. Isi `SMTP_HOST`, `SMTP_FROM`, dan `SMTP_PORT` (default `587`, STARTTLS); preflight Hostinger menolak konfigurasi kosong. Aplikasi tetap dapat berjalan di development tanpa SMTP, tetapi antrean email tidak akan terkirim. Set `PUBLIC_BASE_URL` ke origin HTTPS resmi AlatHub; production menolak startup bila nilai ini tidak valid.
- Jika provider memakai implicit TLS, set `SMTP_USE_SSL=true` dan port yang diberikan provider (umumnya `465`). Jika autentikasi diperlukan, set `SMTP_USERNAME` dan `SMTP_PASSWORD` sebagai secrets.
- Jika SMTP tidak dikonfigurasi di lingkungan non-production, undangan tetap dibuat dan aplikasi menampilkan tautan privat untuk dibagikan manual; email transaksi tetap berada di antrean. Jangan menganggap kondisi ini memenuhi acceptance production. Worker `mail-worker` menjalankan `scripts/mail_worker.sh` dan memproses `expire-part-stock-reservations --limit 100` lalu `process-mail-outbox --limit 50` setiap 60 detik. Worker hanya memperbarui heartbeat setelah satu siklus job berhasil; Docker healthcheck menandai container `unhealthy` bila heartbeat tidak diperbarui selama tiga menit. Kegagalan job dicatat ke log dan heartbeat sengaja dibiarkan kedaluwarsa agar masalah terlihat, sementara loop tetap mencoba kembali pada siklus berikutnya. Pantau `docker compose ... ps mail-worker`, status health container, dan log worker; status container `running` saja bukan bukti job sehat. Reservasi stok spare part berakhir setelah 24 jam bila belum ada pengajuan pembayaran; pembayaran berstatus submitted/verified melindungi order dari auto-cancel. SMTP failure dicoba ulang dengan backoff hingga delapan kali; pesan yang gagal permanen masuk status `dead` untuk pemeriksaan admin/operasional.

Jangan menempelkan nilai credential ke issue, chat, screenshot, atau file konfigurasi yang masuk Git. Rotasi secret jika pernah terekspos.

## 3. Urutan rilis yang aman

1. Pilih commit SHA yang telah ditinjau dan catat sebagai kandidat rilis.
2. **Bukti CI terbaru:** run [#1375](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46841484365) pada commit `2c16463aaddb509f140ba8a8cd72795616389ac9` telah sukses di Python 3.11 dan 3.12, termasuk tes SQLite, integrasi PostgreSQL 16, serta pemeriksaan migration/schema. Verifikasi run CI untuk commit kandidat rilis yang tepat; run [#1376](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46842895602) untuk pembaruan dokumentasi sedang berjalan saat catatan ini ditulis. Run yang masih queued/in progress, tanpa runner, steps, atau log bukan bukti pengujian sukses.
3. Siapkan staging dengan konfigurasi setara production dan database kosong/terisolasi.
4. Audit skema database staging. Baseline migration yang ada membuat tabel yang belum tersedia; jangan menganggapnya otomatis menambahkan kolom ke database lama.
5. Jalankan `flask --app wsgi db upgrade` pada staging dan periksa revision Alembic.
6. Buat administrator pertama melalui perintah interaktif `flask --app wsgi create-admin`. Jangan membuat akun admin default atau demo di production.
7. Jalankan smoke test pada bagian 4 dan uji backup/restore ke database terpisah.
8. Setelah persetujuan owner dan operator, deploy commit SHA yang sama ke production.
9. Jalankan smoke test read/write terbatas, periksa health, error log, antrean pembayaran/sengketa, dan kemampuan unduh dokumen.
10. Catat waktu, commit SHA, migration revision, hasil pemeriksaan, dan keputusan go/no-go.

Blueprint Render memisahkan migrasi ke `preDeployCommand` (dijalankan setelah build dan sebelum start/rollout) dan `startCommand` hanya menjalankan Gunicorn pada `0.0.0.0:$PORT`. Field `preDeployCommand` memerlukan paid web service; blueprint saat ini memakai plan `starter`. Blueprint juga menyediakan background worker `alathub-background-worker` yang menjalankan `scripts/mail_worker.sh` secara terpisah dari web. Worker ini diperlukan untuk memproses transactional email outbox, melepas reservasi stok yang kedaluwarsa, dan merekonsiliasi transaksi Midtrans yang webhook-nya terlambat/hilang. Pastikan environment worker dan web sama-sama diisi dengan `PUBLIC_BASE_URL`, SMTP, Redis, object storage, dan ClamAV; isi `MIDTRANS_SERVER_KEY` dan `MIDTRANS_MODE` pada keduanya hanya setelah kredensial merchant tersedia. **Render blueprint tidak membuat service ClamAV**: `CLAMAV_HOST` dan `CLAMAV_PORT` harus menunjuk ke daemon ClamAV eksternal yang benar-benar reachable dari web dan worker (jangan gunakan `localhost` kecuali daemon berjalan dalam container/process yang sama). Uji konektivitas TCP dan protokol INSTREAM pada staging sebelum deploy; tanpa endpoint scanner yang aktif, startup production akan ditolak atau upload akan gagal tertutup. Gunakan Redis bersama yang sama agar rate limit konsisten. Jangan menjalankan worker kedua melalui cron sekaligus, karena itu menggandakan scheduler. Untuk database yang sudah berisi data, lakukan backup dan schema review sebelum migrasi; jangan menguji migrasi pertama kali di production.

**Batas rollback migrasi:** rollback image aplikasi tidak otomatis membatalkan perubahan skema database. Jangan menjalankan `flask db downgrade` secara spontan sebagai prosedur rollback. Sebelum migrasi, simpan backup off-VPS dan catat revision Alembic. Setelah migrasi, rollback aplikasi hanya boleh dilakukan bila versi aplikasi sebelumnya kompatibel dengan skema baru (uji pada staging). Jika tidak kompatibel atau data/skema perlu dipulihkan, hentikan write aplikasi dan lakukan restore terkontrol ke database terpisah terlebih dahulu; validasi data, revision, dan objek privat sebelum mengalihkan koneksi. Jangan menimpa database aktif tanpa persetujuan operator dan rencana pemulihan yang sudah diuji.

## Health checks untuk hosting dan reverse proxy

- `GET /health/live`: liveness process WSGI; selalu ringan dan tidak memeriksa database. Gunakan untuk mendeteksi process yang macet/mati.
- `GET /health`: readiness; menjalankan `SELECT 1` ke database dan mengembalikan HTTP 503 jika database tidak tersedia. Respons tidak memuat detail koneksi atau exception.
- Atur health-check hosting ke `/health/live` untuk liveness dan `/health` untuk readiness. Jangan menganggap HTTP 200 liveness sebagai bukti database, Redis, object storage, atau ClamAV sehat.
- Readiness saat ini hanya memvalidasi database. Pemeriksaan Redis, object storage, dan ClamAV tetap menjadi bagian smoke test staging/monitoring operator; jangan menambahkan operasi upload atau scan ke endpoint health publik.

## Smoke test pasca-deploy

Repository menyediakan pemeriksaan HTTP tanpa autentikasi yang dapat dijalankan dari mesin operator setelah deployment:

```bash
python scripts/smoke_test.py https://domain-marketplace-anda
```

Untuk local development saja:

```bash
python scripts/smoke_test.py http://127.0.0.1:5000 --allow-http
```

Script memeriksa liveness, database readiness, beranda, login, marketplace, dan dua security header dasar. Script tidak membuat akun atau transaksi, tidak menguji Redis/object storage/ClamAV, dan bukan pengganti acceptance test staging maupun uji otorisasi.

## 4. Staging acceptance test

Gunakan dua perusahaan berbeda (buyer dan supplier), satu admin, dan data sintetis. Jangan memakai data pelanggan nyata.

### Identitas dan moderasi
- Registrasi buyer dan supplier, login/logout, reset/rotasi credential sesuai prosedur operator.
- Akun belum diverifikasi tidak dapat menerbitkan RFQ atau listing publik.
- Admin memverifikasi perusahaan dan listing; listing baru tampil setelah disetujui.
- Uji user suspended/rejected dan pastikan sesi/aksi berikutnya ditolak.

### Sourcing dan order
- Buyer membuat RFQ; hanya supplier terverifikasi dengan kategori dan cakupan wilayah yang cocok dapat melihatnya.
- Supplier mengirim quotation lengkap; buyer membandingkan, meminta revisi, menolak atau menerima.
- Uji quotation kedaluwarsa, RFQ ditutup, dua supplier bersaing, dan percobaan menerima dua quotation.
- Pastikan hanya satu order terbentuk dan semua perubahan status tercatat.
- Uji perubahan compliance buyer/supplier tepat sebelum publikasi RFQ dan pengiriman undangan; aksi harus menolak perusahaan yang sudah suspended/rejected, bukan memakai status ORM yang stale.
- Uji lock order RFQ → Company → Quote/Invitation pada PostgreSQL untuk menghindari award, penutupan RFQ, revisi quote, dan respons undangan yang saling menyalip.
- Uji lock order Order → Delivery/Receipt/WarrantyClaim pada PostgreSQL. Jalankan fulfillment dan klaim garansi bersamaan dengan cancel/complete, payment review, serta refund; verifikasi tidak ada penerimaan ganda atau perubahan pada order yang sudah terminal.

### Anti-bypass dan komunikasi
- Uji supplier suspended: pembuatan listing baru dan resubmit listing paused harus ditolak; admin tidak boleh memublikasikan listing perusahaan yang sudah suspended.
- Uji email, nomor telepon, URL, handle sosial, variasi Unicode/zero-width, serta pola obfuscation pada setiap field teks yang menerima input pengguna.
- Uji pesan buyer ke supplier yang kalah setelah RFQ awarded; endpoint harus menolak akses.
- Pastikan halaman publik, profil supplier, notifikasi, CSV, invoice, dan metadata tidak membocorkan kontak privat.
- Uji file gambar/PDF dengan nomor, QR, dan kontak yang disisipkan. Catat bahwa OCR/QR/image moderation belum tersedia; jangan menganggap tes teks mencakup konten gambar.
- Pastikan buyer/supplier tetap mempunyai jalur dukungan dan sengketa di dalam platform.

### Pembayaran dan bukti
- Buyer dapat menggunakan Midtrans Snap jika merchant dan konfigurasi checkout telah diaktifkan, atau memilih transfer bank manual.
- Untuk transfer manual, buyer mengunggah bukti secara privat dan mengajukan referensi pembayaran; status submitted tidak boleh dianggap lunas.
- Admin memeriksa mutasi bank secara independen sebelum memverifikasi transfer manual.
- Untuk Midtrans, uji sandbox: signature salah, nominal/currency/order ID tidak cocok, status provider gagal/expired/settlement, webhook duplikat, timeout checkout dan retry idempotent. Redirect browser bukan bukti pembayaran.
- Uji nominal kurang/lebih, pembayaran duplikat, bukti tidak valid, dan akses lintas perusahaan.
- Pastikan dokumen tidak dapat diakses tanpa sesi peserta order; bucket tidak boleh menghasilkan URL publik.
- Uji akses dokumen dengan ID dokumen dari order lain pada URL order yang sah; respons harus 404 dan tidak membaca object storage.
- Kirim dua request invoice pertama secara bersamaan pada PostgreSQL; pastikan parent Order lock membuat invoice dan snapshot OrderItem hanya terbentuk sekali, tanpa IntegrityError atau duplikasi.
- Uji file bersih, file EICAR dalam lingkungan terkendali, file signature palsu, ukuran di atas batas, dan scanner tidak tersedia.
- Midtrans Snap bukan escrow. Refund dicatat setelah proses pengembalian dana dilakukan melalui prosedur provider/bank yang disetujui; AlatHub tidak memegang dana atau melakukan payout supplier otomatis.

### Operasional dan pemulihan
- Uji dispatch, tracking internal, penerimaan barang parsial/ditolak, sengketa, klaim garansi, refund manual, dan ledger komisi.
- Pastikan tindakan admin mempunyai alasan dan audit event.
- Uji ekspor CSV, filter tanggal, dan proteksi formula spreadsheet.
- Pulihkan backup PostgreSQL ke lingkungan terpisah; cocokkan jumlah order, invoice, pembayaran, audit, serta objek dokumen yang relevan.
- Uji alert dan prosedur rollback tanpa menghapus bukti transaksi.

## 5. Batasan produk yang harus dikomunikasikan

- Source menyediakan Midtrans Snap checkout dan transfer bank manual. Keduanya belum boleh dipakai untuk transaksi live sebelum merchant onboarding, credential production, webhook, sandbox acceptance, dan rekonsiliasi operasional disetujui.
- Verifikasi transfer bank manual dan pencatatan refund/komisi tetap memerlukan tindakan admin. Catatan refund bukan instruksi transfer uang; dana dikembalikan melalui bank/provider di luar AlatHub.
- AlatHub bukan escrow, tidak menyimpan dana pelanggan, dan belum menyediakan automatic supplier payout.
- Filter kontak berbasis teks bersifat heuristik. OCR, QR extraction, dan moderasi kontak di dalam gambar/dokumen belum tersedia.
- Email undangan dan email transaksi dikirim melalui SMTP; konfigurasi SMTP wajib untuk go-live V1 dan harus diuji pada staging. Outbox email transaksional disimpan di database, diproses oleh worker terpisah, memakai idempotency key dan retry backoff. SMS dan push belum tersedia; notifikasi dalam aplikasi berbasis database.
- CI, PostgreSQL integration test, E2E, backup/restore, dan deployment harus dibuktikan pada environment nyata; keberadaan file workflow atau blueprint bukan bukti kelulusan.
- Dokumen legal, privasi, retensi, syarat buyer/supplier, mekanisme komisi, dukungan, dan eskalasi sengketa harus disetujui sebelum menerima transaksi publik.

## 6. Kriteria keputusan go-live

**NO-GO** jika salah satu kondisi berikut terjadi:
- CI belum selesai sukses pada runner aktif.
- Migrasi atau restore belum diuji pada staging.
- Redis, private object storage, atau ClamAV tidak tersedia/teruji.
- Pengujian otorisasi lintas perusahaan, dokumen privat, pembayaran, atau alur order gagal.
- Backup, monitoring, incident response, legal terms, atau support owner belum ditetapkan.

**GO** hanya setelah semua release blocker di `docs/PRODUCTION_GO_LIVE_CHECKLIST.md` ditutup, hasil staging ditandatangani owner/operator, dan commit SHA rilis tercatat.

## RFQ, award, dan undangan tim — acceptance tambahan

- Award dan keputusan quote mengunci RFQ lalu membaca ulang Company buyer; award juga membaca ulang Company supplier sebelum membuat Order. Perusahaan buyer yang suspended/rejected tidak dapat memproses keputusan atau memenangkan quote.
- Pembuatan undangan anggota mengunci Company sebelum memeriksa status dan duplikasi email. Konflik unique index ditangani sebagai pesan yang dapat dipulihkan, bukan error server.
- Pada PostgreSQL staging, verifikasi race suspend buyer vs award/decision, suspend supplier vs quote submit/decline, dan dua undangan anggota dengan email yang sama. SQLite tidak membuktikan perilaku row-level lock.

- Mutasi RFQ lain mengikuti lock order RFQ -> Company -> Invitation: buyer close/withdraw mengunci Company buyer; supplier decline mengunci Company supplier. Uji race suspend/reject terhadap masing-masing aksi pada PostgreSQL sebelum go-live.

## Settlement komisi dan isolasi tenant — acceptance tambahan

- Settlement komisi (mark-paid/waive) mengunci Order lebih dahulu, lalu CommissionLedger, sama seperti lifecycle order. Uji request bersamaan dengan completion/cancellation pada PostgreSQL.
- Statement komisi hanya dapat dibaca supplier yang tercatat pada ledger dan hanya jika supplier pada ledger, order, serta quote konsisten. Data legacy/corrupt yang tidak konsisten harus menghasilkan 404/409 tanpa membuka nama buyer atau detail komersial.
- Verifikasi referensi pembayaran komisi, alasan waive, dan audit event tercatat tepat satu kali; settlement komisi tetap dicatat admin setelah pembayaran supplier dilakukan di luar AlatHub, bukan transfer otomatis.


## Diagnostik CI GitHub Actions — 28 November 2026

- Workflow menjalankan migration dua kali, pemeriksaan schema PostgreSQL, compileall, lalu suite pytest pada SQLite dan PostgreSQL 16 untuk Python 3.11 dan 3.12.
- Run terbaru yang diperiksa: `46117364899`, source HEAD `88e8b6cd929190761abe9711aac2110c75113374`. Kedua job berakhir failure tanpa step summary atau URL log (`steps: null`, `logs_url: null`).
- Kondisi tersebut belum menunjukkan bahwa perintah migration, compileall, atau pytest sempat berjalan. Jangan menandai tes lulus/gagal berdasarkan status workflow saja.
- Tindakan operasional: periksa kuota dan kebijakan GitHub Actions, ketersediaan hosted runner, billing/plan, serta status layanan GitHub Actions pada repository/organisasi. Setelah runner tersedia, jalankan ulang commit yang sama dan simpan hasil migration, schema check, SQLite pytest, dan PostgreSQL pytest.


## Admin member status mutation lock order

Perubahan status akun anggota platform oleh administrator menggunakan urutan lock Company -> User, konsisten dengan suspend/restore perusahaan yang mengunci Company sebelum memperbarui baris User. Route membaca ulang kedua baris setelah lock, menolak perubahan jika perusahaan bukan verified, lalu menulis audit event dalam transaksi yang sama. Jalankan regression `test_admin_member_status_change_rejects_suspended_company_even_if_member_session_is_active` dan concurrency test pada PostgreSQL sebelum rilis.


## Pesan RFQ dan perubahan compliance perusahaan

POST pesan RFQ mengunci dan membaca ulang RFQ terlebih dahulu, lalu mengunci Company pengirim. Status verified, status award, listing published yang sesuai kategori, cakupan provinsi, dan hak partisipasi dihitung ulang setelah lock. Perusahaan yang disuspensi setelah login tidak boleh mengirim pesan RFQ. Pada PostgreSQL staging, jalankan regression `test_suspended_rfq_message_sender_is_rejected_after_compliance_lock` serta uji race suspend vs POST; pastikan tidak ada RFQMessage, audit event, atau notifikasi yang tersimpan untuk request yang ditolak.


### Pembaruan protokol pemindai dokumen — 28 November 2026

- ClamAV INSTREAM adapter sekarang membaca jawaban NUL-terminated dengan batas 4 KiB; tidak lagi menunggu newline/EOF.
- Regression fixtures mencakup clean, malware FOUND, response invalid, terminator hilang, dan framing payload per-chunk 64 KiB dengan panjang network-byte-order.
- Commit implementation: `4dab22698c238c995f7e2a0863824f2e632d3a07`, delimiter correction: `00f0f8b80b13ac9ba147d2577f1cd2c0b3932ab7`; wire regression test: `a7b04fc0585ebc749b5515a65a98a3a907da260c`, NUL fixture correction: `c05c693eaac1a9d86d7c3940926274cbcbc9b5cd`.
- Kode dan tes telah terintegrasi; hasil eksekusi belum tersedia karena Actions job runner tidak dialokasikan.

## Operasional terjadwal — reservasi stok dan email

**Jalur Hostinger Docker Compose utama:** service `mail-worker` pada `docker-compose.hostinger.yml` sudah menjalankan kedua CLI job secara berulang setiap 60 detik. Job tersebut mengembalikan stok dan membatalkan reservasi spare part yang kedaluwarsa (tanpa melepas order dengan pembayaran submitted/verified), lalu memproses transactional email outbox jika SMTP dikonfigurasi. Pantau log service ini:

```bash
docker compose --env-file .env -f docker-compose.hostinger.yml logs --since=1h mail-worker
docker compose --env-file .env -f docker-compose.hostinger.yml ps mail-worker
```

**Jangan memasang cron Hostinger untuk CLI job yang sama ketika service `mail-worker` aktif.** Pilih tepat satu scheduler untuk setiap job agar tidak ada pemrosesan ganda yang tidak diperlukan.

Cron hanya merupakan alternatif untuk deployment yang secara eksplisit menonaktifkan service `mail-worker`. Jika memilih alternatif tersebut, aktifkan satu jadwal per job dan jangan menjalankan Compose worker bersamaan:

```cron
*/5 * * * * cd /opt/alathub && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T web flask --app wsgi expire-part-stock-reservations --limit 100
* * * * * cd /opt/alathub && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T web flask --app wsgi process-mail-outbox --limit 50
```

Uji pemrosesan dan observabilitas pada staging sebelum memilih salah satu mekanisme. SMTP yang belum dikonfigurasi membuat email tetap tertunda di outbox; pastikan operator memantau log dan antrean, bukan menganggap email terkirim.


## Semantik pengiriman email transaksional

Worker outbox memakai row-level lock PostgreSQL untuk mencegah dua worker normal mengirim baris antrean yang sama secara bersamaan. Tetap gunakan PostgreSQL untuk produksi; jangan menjalankan beberapa worker terhadap SQLite dengan asumsi locking setara. Pengiriman SMTP bersifat **at-least-once**, bukan exactly-once: jika SMTP telah menerima email tetapi proses mati sebelum status `sent` tersimpan ke database, siklus berikutnya dapat mengirim ulang email tersebut. Pantau email duplikat dan kegagalan worker; jangan menjanjikan exactly-once. Jika kebutuhan bisnis mensyaratkan deduplikasi lintas crash, gunakan provider email API yang mendukung idempotency key dan uji perilakunya.

Acceptance staging sebelum cron diaktifkan:
- Jalankan dua proses worker bersamaan terhadap satu baris due pada PostgreSQL; pastikan row lock membuat hanya satu worker normal yang mengirim.
- Simulasikan SMTP menerima pesan lalu proses worker berhenti sebelum commit; dokumentasikan bahwa pengiriman ulang dapat terjadi dan pastikan template/email tetap aman bila diterima dua kali.
- Uji retry/backoff sampai dead-letter dan admin manual retry; pastikan audit event tercatat.
- Pastikan SMTP tidak dikonfigurasi tidak mengubah status atau attempt counter.


## Pemulihan password dan pembatalan sesi lama

Versi aplikasi setelah migration 0026_password_reset_tokens menyediakan pemulihan password melalui email. Permintaan menggunakan respons generik (tidak membocorkan apakah email terdaftar), dibatasi 3 permintaan per jam per alamat sumber, dan mengirim tautan melalui transactional outbox. Token acak hanya disimpan sebagai SHA-256 hash, berlaku 30 menit, hanya dapat digunakan sekali, dan permintaan baru mencabut token sebelumnya. Setelah password diganti, auth_version dinaikkan sehingga sesi browser lama ditolak saat request berikutnya.

Sebelum mengaktifkan fitur di produksi:
- Jalankan backup database, lalu migration 0026_password_reset_tokens melalui prosedur deployment yang direview.
- Konfigurasikan SMTP TLS dan sender resmi; pastikan `mail-worker` Compose aktif untuk memproses outbox. Jika deployment secara eksplisit menonaktifkan worker tersebut, gunakan satu cron `process-mail-outbox` sebagai alternatif (jangan aktifkan keduanya). Uji email diterima, tautan mengarah ke domain HTTPS resmi, dan token expired/reuse ditolak.
- Uji respons request untuk email terdaftar dan tidak terdaftar tidak membocorkan status akun.
- Uji reset password mencabut sesi browser lain, password lama tidak dapat digunakan, dan password baru dapat digunakan.
- Pastikan email reset tidak menampilkan token di Admin Control Center; halaman antrean hanya menampilkan metadata email.
