# AlatHub

AlatHub is an Indonesia-focused B2B marketplace for heavy equipment, dump trucks,
equipment rental, and spare parts. Its commercial workflow is designed around company
verification, qualified RFQs, supplier quotations, and platform-recorded orders.

## Implemented application foundation

- Flask application factory and SQLAlchemy data models.
- Buyer and supplier registration, password hashing, login, logout, and role checks.
- Company verification status, admin verification workflow, audited company rejection and suspension/restoration, forced logout for rejected/suspended accounts, and guarded moderation state transitions.
- Listings remain private until an administrator approves them and the company is verified; suppliers can set optional indicative IDR pricing, price units, available stock/unit counts, pause published listings, and resubmit paused listings for admin review.
- Supplier listing photo gallery: up to five JPG/JPEG/PNG images per listing (5 MB each), signature-checked, malware-scanned, stored through the private S3-compatible/local storage adapter, and served only to the public for published listings from verified companies or to the owning supplier/admin. Marketplace cards show the uploaded gallery; suppliers manage photos from their dashboard.
- Public marketplace only displays approved listings from verified companies, with keyword/type/category/province filters and optional indicative pricing/stock display.
- Buyers can search published rental listings by keyword, province, date range (up to 90 days), and requested unit count at `/marketplace/rental-availability`. Suppliers can cancel a confirmed booking with a mandatory reason only before its start date and before handover; the buyer is notified and the released capacity becomes searchable again. Availability is calculated from peak overlapping confirmed bookings across every day in the requested period; pending requests do not reserve capacity, and supplier confirmation rechecks capacity under a listing row lock.
- Buyer RFQs support up to 10 separately described line items with independent quantities and units, optional target-needed dates, and category/province-based supplier matching; buyers can send audited, unique invitations to verified suppliers with a published matching-category listing and province coverage. Suppliers can decline unanswered invitations, buyers can withdraw unanswered invitations, and RFQ closure expires unanswered invitations; all responses are recorded in-platform. New RFQs also trigger in-app notifications for matching suppliers; buyers can close their own open RFQ, which stops further supplier quotations; buyer companies must be verified before publishing an RFQ, and supplier feeds only expose eligible RFQs from verified buyers. Company registration is restricted to canonical Indonesian province names.
- Supplier quotations capture a separate unit price for every requested RFQ line, plus total tax, delivery/mobilization, lead time, and validity date.
- Supplier spare-part inventory can be managed from `/supplier/inventory`: positive receipts and negative corrections are row-locked, validated against zero/maximum stock, recorded with before/delta/after quantities and reason in an append-only ledger, and mirrored to the platform audit log. The view flags stock at or below five units and is company-scoped. Quote revisions replace the full line-price set atomically. Supplier must explicitly record warranty / after-sales terms (or state that no warranty applies); accepted terms remain on the order record.
- Buyer can compare supplier quotations by itemized subtotal plus tax and delivery/mobilization, inspect each line's quantity, unit price, and line total, request a revision, decline, or accept; supplier revisions update the quotation revision counter and audit trail.
- Buyer quote acceptance creates an order record, immutable order-line snapshots, an itemized proforma invoice, a commission basis from the item subtotal, and an audit event.
- Buyer/supplier can open an order dispute inside AlatHub; admin can move it to review, resolve, or reject it with an audited resolution note.
- Buyer and supplier can continue negotiations in a participant-only order conversation; messages are contact-filtered, rate-limited, audited, and notify the counterparty.
- Buyers can start an RFQ directly from an equipment, dump-truck or spare-part marketplace listing; the form pre-fills the listing title, category and description for buyer review. Spare-part supplier quotations can be linked line-by-line to published supplier inventory. Accepting an awarded quote locks the relevant listing rows and reserves available stock atomically; order cancellation releases the reserved quantity, and buyer-confirmed completion finalizes it as consumed. Unpaid stock-linked orders expire after 24 hours; the Hostinger worker releases the stock automatically unless a payment has been submitted and is awaiting verification. Quotes not linked to a stock listing remain available for made-to-order/sourced parts. Stock is not reserved merely by submitting a quote.
- Order detail supports private order-document upload/download for buyer and supplier participants (PDF/JPG/PNG, 8 MB maximum, file-signature validation, contact-screened document type and original filename, random storage names, participant authorization, audit trail, and notification). The storage adapter supports a private S3-compatible bucket when `OBJECT_STORAGE_BUCKET`, `OBJECT_STORAGE_ACCESS_KEY`, and `OBJECT_STORAGE_SECRET_KEY` are configured (optional endpoint and region for S3-compatible providers). Objects are uploaded without public ACLs and are only served through participant-authorized application routes. Without those credentials, local private storage is used for development and is not durable on ephemeral hosting. Order document uploads are scanned with ClamAV before private storage. If SQL metadata/audit/notification commit fails after object storage succeeds, the upload transaction is rolled back and the just-written private object is deleted to avoid orphaned files. Production startup requires a reachable ClamAV daemon; scanner outages fail closed and reject uploads.
- Order detail displays the quotation cost breakdown, chronological order audit activity, and role-scoped supplier/buyer fulfillment milestones (mobilization, dispatch, arrival, work start, handover, receipt, and acceptance), with contact screening, notifications, and audit records.
- Order delivery workspace records supplier dispatch, carrier and internal tracking reference, estimated arrival, status transitions (prepared → in transit → delivered), and buyer goods-receipt outcome (accepted, partial, or rejected). Delivery events are append-only at the database level; buyer/supplier access is restricted to the two order companies, and operational notes are screened for external contact details.
- Supplier quotations require explicit warranty / after-sales terms (or an explicit no-warranty declaration). Eligible buyers can open post-acceptance warranty claims; suppliers can review and decide, and buyers confirm resolution. Claim status history is append-only and claim notes remain inside the authenticated order workspace.
- CSRF protection, login rate limits, secure cookie settings, and production SECRET_KEY enforcement.
- Heuristic contact-detail detection on company registration, listing, RFQ, quotation, order-note, and RFQ-message text fields; the shared text-validation helper rejects free-text payloads above 10,000 characters before pattern scanning.
- In-platform RFQ messaging with participant authorization, contact-detail blocking, and RFQ/company row-lock rechecks so suspended companies cannot send through an existing authenticated session.
- User-scoped in-app notifications for incoming quotations, quote decisions, accepted orders, messages, order status changes, disputes, and supplier invitations; notification content is screened centrally and destinations are restricted to internal application paths.
- Supplier-managed service-area provinces, normalized against Indonesia's 38 official province names, to match RFQs beyond the supplier's home province.
- Separate process-liveness (`/health/live`) and database-readiness (`/health`) endpoints, plus baseline HTTP security headers.
- Admin-only audit trail page with event-type filtering and a bounded latest-200 activity view, plus private CSV export filtered by event and UTC date range (maximum 10,000 rows), explicit truncation notice, UTF-8 BOM, no-store response, and spreadsheet formula-injection protection.
- Admin-only operational CSV export for orders, payments, supplier commissions, and disputes, with inclusive UTC date filters, private-route authorization, deterministic ordering, maximum 5,000 rows per record type, explicit truncation notice, UTF-8 BOM, and spreadsheet-formula injection protection. It excludes private message bodies and uploaded document contents.
- Admin-only operational pulse dashboard at `/admin/operations` showing verification/listing queues, open RFQs, active/completed orders, 30-day quote acceptance ratio, submitted payments, oldest open dispute age, deliveries in transit, deliveries awaiting buyer receipt, and active warranty claims.
- Admin dispute queue at `/admin/disputes` supports status and minimum-age filters, oldest-first ordering, 24/72-hour internal priority labels, bounded results, and existing audited resolution actions. The age thresholds are operational indicators, not contractual SLA.
- Admin moderation dashboard supports keyword search across company/listing/location, status filters, and bounded result sets to keep the review queue manageable.
- Admin can manage individual non-admin member accounts without suspending the entire verified company; every account status change is recorded in the audit trail.
- Render deployment blueprint, automated test workflow, and an unauthenticated post-deploy smoke-test script (`scripts/smoke_test.py`).

## Local setup

Python 3.11+ is recommended.

Development installs use `requirements-dev.txt` (which includes the production requirements plus pytest). The production Docker image installs only `requirements.txt`.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements-dev.txt
```

Set environment variables before starting:

```bash
# Windows PowerShell
$env:SECRET_KEY = "use-a-long-random-secret"
$env:DATABASE_URL = "sqlite:///alathub.db"
$env:FLASK_ENV = "development"
```

Initialize a **new local development database** and create the first administrator:

```bash
flask --app wsgi init-db
flask --app wsgi create-admin
flask --app wsgi run
```

For an **existing database**, take and verify a restorable backup first, then apply the version-controlled Alembic migrations:

```bash
flask --app wsgi db upgrade
```

Do not use `init-db` as an upgrade mechanism: it creates missing tables but does not apply column changes, data migrations, indexes, or constraints. Do not run `db downgrade` or destructive schema commands against production without a reviewed recovery plan. The Hostinger deployment entrypoint applies migrations before starting Gunicorn; confirm the migration job and database backup before any production rollout.

Open http://127.0.0.1:5000.

The create-admin command prompts interactively for the company details and a password.
There are no built-in administrator credentials or production demo accounts.

## Hostinger VPS deployment scaffold

A Docker-based staging scaffold is available for Hostinger VPS (not ordinary shared hosting):
- `Dockerfile` and `docker-compose.hostinger.yml` run the Flask/Gunicorn web service with private PostgreSQL, Redis, and ClamAV services.
- `deploy/Caddyfile` provides the HTTPS reverse proxy configuration.
- `.env.hostinger.example` is a template only; copy it to `.env` on the VPS and replace all placeholders. Never commit secrets.
- `deploy/HOSTINGER_VPS_DEPLOYMENT_ID.md` contains the staging-first deployment and data-preservation procedure.
- `scripts/hostinger_preflight.sh` checks local compose syntax and required environment keys; it does not validate live credentials or production readiness.

The scaffold requires a private HTTPS S3-compatible bucket. Midtrans Snap checkout and signed webhook reconciliation are integrated, but online payment must remain disabled until merchant credentials, dashboard notification URL, and sandbox acceptance are complete. Manual bank-transfer verification remains available. Escrow, automated refunds, and supplier payouts are not provided. Transactional email notices use a durable database outbox; the `mail-worker` service processes them every minute when SMTP is configured. Do not deploy against an existing database until its schema is backed up and migration compatibility reviewed.

## Render deployment

The repository includes `render.yaml` for a Render web service and PostgreSQL
instance. Review the plan and expected monthly cost before provisioning. Render
generates the production SECRET_KEY. The start command runs Alembic migrations
before starting Gunicorn.

Before the first production deploy, configure `PUBLIC_BASE_URL` as the canonical HTTPS origin, `RATELIMIT_STORAGE_URI` (shared Redis, preferably `rediss://`), `OBJECT_STORAGE_BUCKET`, `OBJECT_STORAGE_ACCESS_KEY`, `OBJECT_STORAGE_SECRET_KEY`, and `CLAMAV_HOST` for a reachable ClamAV daemon. For online payments, configure `MIDTRANS_SERVER_KEY` and `MIDTRANS_MODE` only after merchant onboarding, then validate the exact `/payments/midtrans/notification` URL in the Midtrans dashboard and complete sandbox acceptance. The object-storage endpoint and region are optional. `CLAMAV_PORT` defaults to 3310 and `CLAMAV_TIMEOUT` to 8 seconds. The application deliberately refuses to start in production unless a managed PostgreSQL database, shared Redis, private object storage, and ClamAV are configured. SQLite is development-only; a custom object-storage endpoint must use HTTPS. In-memory rate limits are inconsistent across workers, local uploads can disappear on ephemeral hosting, and unscanned evidence is unsafe. Never use a public bucket for order evidence.

**Important:** Alembic migrations, database backup/restore, object retention,
monitoring, incident response, and rollback procedures still need to be verified
for the actual hosting account before public launch. The included baseline migration
creates missing tables but does not retrofit columns into an existing database;
review any pre-existing database schema before applying it.

## Anti-circumvention and privacy

AlatHub is designed to reduce off-platform leakage by keeping RFQs, supplier discovery,
quotations, revisions, acceptance, and order history inside the platform. Contact
details are not intentionally exposed in public listing pages or supplier RFQ feeds.
The current text detector is heuristic: it detects email addresses, phone numbers, social handles, full external URLs, and standalone external domains (including common Indonesian domains and short-link domains). It can still miss obfuscated or image-based contact details and may produce false positives. Current checks cover registration, listing,
RFQ, quotation, order-note, and RFQ-message fields. Internal RFQ messages are limited
to the buyer and eligible/awarded suppliers, with server-side contact screening.
PDF/JPG/PNG order attachments are scanned by ClamAV before storage; OCR and image-based contact moderation are not implemented, and any new free-text fields still need separate scanning and authorization. In-app notifications are currently database-backed and
shown in the web UI; transactional email notices are durably queued and delivered by the separate `mail-worker` when SMTP is configured. SMS and push delivery are not configured. Suppliers can manage additional provinces they actually serve; service-area input is normalized to the 38 official province names and unknown names are rejected. RFQ matching remains category- and verification-gated. The health endpoint
checks database connectivity, and baseline browser security headers are enabled.

Supplier RFQ visibility is matched by listing category and province, with supplier
service-area coverage. Buyers can send explicit invitations only to verified,
eligible suppliers; invitations, declines, buyer withdrawals, and closure of
unanswered invitations are recorded in-platform and in the audit trail. Direct
contact disclosure is intentionally not exposed after award; parties continue
to communicate through the order workspace.

## Current limitations — not yet production-ready

- Midtrans Snap checkout and signed webhook reconciliation are implemented; a payment is marked verified only after canonical provider status is checked. Checkout now also rejects CR/LF characters in the customer email before contacting Midtrans; the regression test is covered by the passing CI run #1375. The gateway remains disabled until merchant credentials and sandbox/live acceptance are configured. Manual bank-transfer verification remains available. Escrow, automated refunds, supplier payouts, and automated commission settlement are not implemented. Admin can record refunds only after the bank transfer has actually occurred; the app does not transfer or independently verify refund funds. Supplier commission statements are printable from the authenticated order/commission route. Rental supplier confirmation calculates peak concurrent occupancy across inclusive booking dates, consistent with marketplace availability; CI #1375 passed the full SQLite and PostgreSQL workflow suites on Python 3.11 and 3.12.
- Order lifecycle supports supplier confirmation, in-progress, buyer completion, and limited pre-progress cancellation. Supplier work start and buyer completion are blocked until an admin verifies a buyer payment matching the proforma total. In-platform dispute intake/admin resolution, buyer-supplier order chat with contact filtering, fulfillment milestones, private order documents, proforma invoices, and manual payment verification are implemented; SLA handling and richer status history views remain incomplete.
- Transactional email delivery is implemented through a durable outbox and the `process-mail-outbox` worker, but real delivery requires SMTP credentials and the Hostinger `mail-worker` service. SMS and push are not implemented. Multi-line RFQs, supplier per-line quotations, itemized comparison, order snapshots, and invoice line details are implemented in the application code; Alembic migrations 0009 and 0010 backfill existing single-line records and add normalized refund-reference uniqueness. Migration 0010 intentionally stops if legacy case/whitespace-equivalent refund references must first be reconciled. Private order attachments are supported through local development storage or configured S3-compatible private object storage.
- Admin company rejection/suspension/restoration and listing rejection with mandatory audited reasons are implemented. Company-level suspension deactivates company users; active sessions are forced to log out. Admin can also suspend/restore an individual non-admin member of a verified company with an audited reason; the affected session is forced to log out on its next request. Company restoration preserves any explicit individual suspension recorded before the company-level suspension. Administrator accounts are protected from this ordinary moderation route. Complaint SLA management remains incomplete. The audit interface currently shows the latest 200 events with event-type filtering; date-range CSV export is available with a 10,000-row cap and explicit truncation notice, while deeper interactive search remains incomplete.
- Flask-Migrate/Alembic and a fresh-database baseline are included. CI #1375 passed fresh PostgreSQL migrations, schema/constraint validation, and the full workflow suite on Python 3.11 and 3.12. Existing production database schemas still require an explicit audit and reviewed column-level migrations; live staging acceptance and backup/restore verification remain outstanding.
- ClamAV malware scanning is implemented for uploaded PDF/JPG/PNG order documents and is mandatory in production; OCR/QR/image contact moderation is not implemented. Production still requires a reachable ClamAV service, private bucket credentials, privacy/retention policy, backup, and restore verification.
- Privacy policy, terms, supplier/buyer agreements, and operational support procedures
  must be reviewed before public launch.

## Tests

Local regression suite:

```bash
pip install -r requirements-dev.txt
pytest -q
```

GitHub Actions is configured to run fresh PostgreSQL 16 migrations twice, validate the migrated schema and constraints, compile Python sources, then run the full pytest suite against both SQLite and PostgreSQL 16 on Python 3.11 and 3.12. PostgreSQL is the required production database; SQLite is only the fast regression baseline.

**Verification status (2 December 2026):** application workflow [`#1375`](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46841484365), source commit `2c16463aaddb509f140ba8a8cd72795616389ac9`, passed fresh PostgreSQL migrations, schema/constraint validation, compile checks, and SQLite/PostgreSQL workflow tests on Python 3.11 and 3.12. The latest `main` commit [`253bd16`](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/253bd163726e1c927a2cc7d4ced92c34928750a9) also passed workflow [`#1379`](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46843653032) on both matrix jobs. This is automated CI evidence, not production deployment or external security certification.

## Security

Never commit `.env`, secrets, database files, private customer data, uploaded
documents, or virtual environments. Report security issues privately to the repository
owner.


### Invoice dan pembayaran (tahap awal)

- Saat buyer menerima penawaran, AlatHub membuat **proforma invoice** bernomor unik yang menyimpan snapshot buyer, supplier, kuantitas, harga, pajak, mobilisasi/pengiriman, dan total. Dokumen dapat dibuka dari halaman order dan dicetak/disimpan sebagai PDF melalui browser.
- Buyer wajib mengunggah dokumen privat bertipe persis `Bukti transfer`, lalu mengirim referensi transfer bank dari halaman order. Konfirmasi berstatus `submitted` dan tidak dianggap lunas.
- Admin memeriksa mutasi bank dan membuka bukti transfer privat langsung dari antrean **Verifikasi pembayaran** (`/admin/payments`), lalu menetapkan `verified` atau `rejected`. Aplikasi menolak verifikasi bila nominal tidak sama dengan total proforma atau sudah ada pembayaran terverifikasi. Keputusan dicatat dalam audit trail dan diberitahukan kepada kedua perusahaan.
- Bukti transfer dapat dilampirkan melalui unggahan dokumen privat pada order.
- **Batasan penting:** pembayaran transfer manual harus diverifikasi admin melalui mutasi bank. Midtrans Snap tersedia sebagai integrasi kode, tetapi belum aktif sebelum kredensial merchant dan uji sandbox selesai. AlatHub tidak menyediakan escrow, rekening penampung, refund otomatis, atau payout supplier. Proforma invoice bukan faktur pajak dan bukan bukti pembayaran.


### Penyimpanan dokumen privat

Atur environment variable berikut pada hosting untuk menggunakan bucket S3-compatible privat:
- `OBJECT_STORAGE_BUCKET`
- `OBJECT_STORAGE_ACCESS_KEY`
- `OBJECT_STORAGE_SECRET_KEY`
- `OBJECT_STORAGE_ENDPOINT_URL` (opsional untuk provider selain AWS)
- `OBJECT_STORAGE_REGION` (default `us-east-1`)

Bucket harus privat, tanpa public access. AlatHub tidak membuat URL publik atau presigned URL untuk dokumen order; unduhan melewati route aplikasi dengan pemeriksaan keanggotaan order. Jika hanya sebagian credential diisi, adapter menolak operasi penyimpanan. Jika seluruh credential kosong, aplikasi memakai direktori lokal yang hanya cocok untuk development/persistent volume, bukan disk ephemeral.


### Komisi platform AlatHub

- Admin dapat menetapkan tarif komisi supplier dari menu **Komisi AlatHub** (0–20%, maksimal dua desimal).
- Ketika order baru dibuat, AlatHub menyimpan snapshot tarif, nilai dasar (subtotal seluruh item penawaran), dan nominal komisi dalam ledger unik per order. Perubahan tarif tidak mengubah order yang sudah terbentuk.
- Komisi berubah menjadi **due** ketika buyer menyelesaikan order. Admin dapat mencatat penerimaan transfer supplier dengan referensi transaksi (setelah mencocokkan mutasi bank), atau membebaskan komisi dengan alasan wajib. Semua perubahan masuk audit trail.
- Tarif awal default 0% kecuali admin mengaturnya. Pencatatan status **paid** adalah catatan verifikasi manual admin, bukan konfirmasi otomatis dari bank. Komisi tidak otomatis dipotong dari pembayaran buyer atau dibayarkan oleh supplier. Penagihan, invoice komisi, rekonsiliasi, dan settlement otomatis masih memerlukan proses serta integrasi pembayaran yang sah.


## Dashboard kinerja supplier

Supplier yang login dapat melihat ringkasan berbasis catatan AlatHub pada `/supplier/performance`: penawaran yang dibuat dan diterima/ditolak, rasio penerimaan, order selesai/aktif, serta sengketa pada order perusahaannya. Dashboard hanya menampilkan data milik perusahaan yang sedang login. Metrik ini bukan rating eksternal, bukan jaminan mutu, dan perlu dibaca dengan mempertimbangkan jumlah transaksi.


## Profil supplier publik

Marketplace menautkan listing ke profil perusahaan supplier yang telah terverifikasi. Profil menampilkan lokasi perusahaan, area layanan, listing publik aktif, dan jumlah order selesai yang tercatat di AlatHub. Kontak langsung tidak ditampilkan; buyer diarahkan untuk memulai RFQ dan komunikasi di platform. Profil supplier yang belum terverifikasi tidak dapat diakses publik.


### Buyer quote comparison
The buyer RFQ detail page lists each requested item and presents supplier offers side by side, including verification status, itemized subtotal, tax, delivery/mobilization, estimated total, lead time, validity, and quote status. Each supplier offer exposes its per-item quantity, unit price, and line total. Supplier profile links provide company trust information without publishing direct phone or email details. Buyers should continue clarification and negotiation through AlatHub's in-platform messaging.


### Penawaran kedaluwarsa
Penawaran yang melewati tanggal berlaku ditandai sebagai **Kedaluwarsa** dan tidak dapat diterima, ditolak, atau diminta revisi dari sisi buyer. Pemeriksaan masa berlaku diterapkan di tampilan dan endpoint server; supplier perlu mengirim penawaran baru agar buyer dapat mengambil keputusan.


### Pembaruan penawaran supplier yang kedaluwarsa

Jika penawaran supplier melewati tanggal berlaku sementara RFQ masih terbuka, supplier yang sama dapat memperbarui harga, pajak, biaya mobilisasi, lead time, dan masa berlaku melalui AlatHub tanpa menunggu buyer meminta revisi. Pembaruan menaikkan nomor revisi dan tercatat sebagai audit event tersendiri. Penawaran kedaluwarsa sebelumnya tetap tidak dapat diterima atau diputuskan buyer; buyer hanya dapat mengambil keputusan setelah penawaran baru dikirim.


Setiap sengketa aktif kini memiliki ruang diskusi tercatat untuk buyer, supplier, dan admin. Pesan disimpan dengan identitas penulis, dibatasi ke pihak pada order terkait atau admin, memicu notifikasi ke pihak lain dan admin, serta masuk audit log. Diskusi otomatis ditutup setelah sengketa berstatus resolved atau rejected; percakapan tidak menggantikan bukti formal, pemeriksaan, atau keputusan penyelesaian/refund.

### Penyelesaian order saat sengketa

Order tidak dapat ditandai selesai selama masih memiliki sengketa berstatus **open** atau **under_review**, termasuk melalui tindakan admin. Tim AlatHub harus lebih dahulu mencatat hasil penanganan sengketa sebagai **resolved** atau **rejected** dengan catatan penyelesaian. Setelah itu, pihak yang berwenang dapat melanjutkan penyelesaian order sesuai aturan pembayaran dan serah terima yang berlaku.


## Referensi pembayaran anti-duplikasi
- Referensi transfer dinormalisasi spasi dan huruf besar/kecil, lalu diperiksa terhadap seluruh pengajuan pembayaran AlatHub sebelum diterima.
- Admin juga memeriksa ulang referensi saat verifikasi agar referensi bank yang sama tidak dapat disahkan untuk dua order berbeda.
- Pemeriksaan ini membantu mencegah penggunaan ulang bukti referensi, tetapi verifikasi akhir tetap harus mencocokkan mutasi rekening bank dan identitas penerima di luar aplikasi.


## Gerbang pembayaran tidak dapat dilewati admin
- Semua transisi ke tahap pelaksanaan dan penyelesaian order wajib memiliki pembayaran berstatus `verified`.
- Hak admin untuk mengelola status order tidak menggantikan pemeriksaan pembayaran. Admin tetap harus memverifikasi pembayaran melalui antrean pembayaran terlebih dahulu.
- Pembatalan dan penyelesaian sengketa tetap mengikuti aturan status order tersendiri.


### Pengamanan pembatalan order ketika ada pembayaran

- Buyer, supplier, maupun admin tidak dapat membatalkan order selama pengajuan pembayaran masih berstatus `submitted` atau pembayaran sudah berstatus `verified`.
- Pembayaran yang masih menunggu pemeriksaan harus lebih dahulu ditolak admin sebelum order dapat dibatalkan.
- Pembayaran yang sudah diverifikasi tidak dapat dianggap selesai hanya dengan mengubah status order menjadi cancelled. Kasus tersebut harus ditangani melalui sengketa dan proses penyelesaian/refund yang tercatat.
- Aturan diterapkan di endpoint server, bukan hanya dengan menyembunyikan tombol. Refund otomatis belum tersedia dan tidak boleh diasumsikan telah terjadi.


### Pencatatan refund manual

- Admin dapat mencatat pengembalian dana yang **sudah benar-benar ditransfer** untuk pembayaran berstatus verified, termasuk refund sebagian.
- Setiap catatan memuat nominal, referensi transfer refund unik, alasan/catatan, admin pencatat, waktu, audit trail, dan notifikasi kepada kedua perusahaan.
- Total refund kumulatif tidak boleh melebihi nominal pembayaran terverifikasi. Referensi refund yang telah dipakai tidak dapat digunakan ulang.
- Catatan ini bukan instruksi transfer, bukan payment gateway, dan bukan konfirmasi otomatis dari bank. Admin wajib mencocokkan mutasi bank sebelum mencatat refund.
- Riwayat pembayaran asli tetap berstatus verified agar jejak penerimaan dana tidak dihapus; refund dicatat sebagai entitas terpisah.


- Jika refund telah mulai dicatat, order tidak dapat dilanjutkan ke pelaksanaan/penyelesaian sampai admin menyelesaikan penanganan kasus.
- Order dengan pembayaran terverifikasi baru dapat dibatalkan setelah total refund yang tercatat untuk setiap pembayaran terverifikasi mencapai penuh nominal pembayaran. Pembayaran awal tetap tersimpan sebagai verified dan seluruh refund tampil pada detail order.


### Penguncian milestone saat refund

Jika admin mulai mencatat refund pada pembayaran order, endpoint server menolak milestone pelaksanaan/serah terima baru. Form milestone juga disembunyikan pada detail order. Para pihak tetap dapat melihat riwayat, mengirim bukti/dokumen yang diperlukan, berkomunikasi, dan mengajukan sengketa melalui AlatHub untuk penyelesaian kasus. Penguncian ini tidak menggantikan pemeriksaan mutasi bank.


### Malware scanning order documents

Set `CLAMAV_HOST` to a reachable Clamd daemon (INSTREAM protocol); `CLAMAV_PORT` defaults to 3310 and `CLAMAV_TIMEOUT` to 8 seconds. The application scans the uploaded bytes before writing them to private object storage. A malware detection rejects the upload; an unavailable or invalid scanner response returns a service error and does not save the file. Production startup is blocked until `CLAMAV_HOST` is configured. OCR, QR extraction, and contact-detail detection inside images/PDFs remain outside this release.


### Ketepatan penyaringan kontak
Penyaringan akun media sosial memerlukan pola handle yang eksplisit (misalnya `Instagram: @namaakun` atau `Telegram @namaakun`), bukan sekadar penyebutan nama layanan dalam kalimat operasional. Nomor telepon, alamat email, URL, dan domain eksternal tetap diperiksa secara terpisah. Test regresi mencakup kalimat bisnis normal agar komunikasi pengadaan tidak terhambat oleh false positive. Detektor tetap heuristik dan tidak menjamin seluruh variasi kontak dapat ditemukan.


### Runbook deployment staging dan production

Panduan operasional berbahasa Indonesia untuk menyiapkan PostgreSQL, Redis, private object storage, ClamAV, menjalankan migrasi, melakukan acceptance test, dan menetapkan keputusan go/no-go tersedia di [`docs/DEPLOYMENT_RUNBOOK_ID.md`](docs/DEPLOYMENT_RUNBOOK_ID.md). Blueprint Render bukan bukti bahwa infrastruktur sudah diprovisikan atau aplikasi sudah berhasil di-deploy.

Register review keamanan sumber, cakupan isolasi tenant, kontrol ekspor, dan blocker go-live yang belum diverifikasi tersedia di [`docs/SECURITY_REVIEW.md`](docs/SECURITY_REVIEW.md). Review tersebut secara eksplisit bukan hasil penetration test atau bukti CI lulus.


## Multi-user tim perusahaan

AlatHub mendukung beberapa akun dalam satu perusahaan. Jabatan internal perusahaan dipisahkan dari peran bisnis platform (buyer/supplier/admin), sehingga penambahan anggota tidak mengubah tipe akun perusahaan.

- **Owner/Admin**: dapat mengelola undangan tim, menonaktifkan/mengaktifkan kembali akses anggota non-owner, dan proses operasional perusahaan sesuai role bisnis buyer/supplier. Owner dapat menonaktifkan Admin; Admin tidak dapat menonaktifkan Owner atau Admin lain.
- **Procurement**: dapat mengelola listing, RFQ, undangan supplier, penawaran, pesan RFQ/order, keputusan pengadaan, status order, dokumen, milestone, sengketa, dan klaim buyer.
- **Finance**: dapat mengajukan pembayaran, mengunggah dokumen, dan mengajukan sengketa (termasuk kendala pembayaran); tidak dapat membuat RFQ atau mengirim pesan RFQ/order.
- **Staff**: dapat membantu fulfillment, status pengiriman/penerimaan, milestone, pesan order, dokumen, dan respons klaim garansi supplier; tidak dapat mengelola anggota, membuat RFQ/listing/penawaran, membatalkan order, mengonfirmasi order selesai, atau mengonfirmasi penyelesaian klaim buyer.

Owner/Admin mengelola undangan dan status akses anggota melalui **Dashboard → Tim perusahaan**. Offboarding perusahaan terpisah dari suspensi akun oleh administrator AlatHub; anggota yang dinonaktifkan tidak dapat login kembali sampai akses perusahaan diaktifkan. Undangan berlaku 3 hari, menggunakan token acak yang hanya disimpan dalam bentuk hash, dan dapat dibatalkan sebelum diterima. Anggota menetapkan password sendiri saat menerima tautan. Pembuatan, penerimaan, dan pembatalan undangan dicatat pada audit trail. Jika SMTP dikonfigurasi, undangan dikirim melalui email; jika tidak, tautan undangan ditampilkan kepada pengundang untuk dibagikan secara privat. Email transaksi lain disimpan dalam antrean dan diproses oleh worker.

Status keanggotaan perusahaan memiliki flag terpisah dari suspensi administrator AlatHub; anggota yang dinonaktifkan owner/admin langsung ditolak pada request berikutnya dan tidak menerima notifikasi perusahaan. Semua perubahan akses diaudit. Pemeriksaan jabatan internal ditegakkan pada jalur utama pesan RFQ/order, klaim garansi, status order, dokumen, milestone, sengketa, dan fulfillment. Konfirmasi final order selesai serta konfirmasi penyelesaian klaim buyer dibatasi ke Owner/Admin/Procurement; Staff hanya membantu pencatatan operasional dan respons supplier. Akses baca detail transaksi tetap dibatasi pada perusahaan peserta. Audit endpoint menyeluruh, negative tests lintas perusahaan untuk setiap objek, dan verifikasi role matrix pada PostgreSQL tetap menjadi release gate; fitur ini belum menjadi sertifikasi keamanan.


## Current CI runner status — 4 December 2026

Latest documentation-branch verification before this README refresh: [PR #10 CI run #47004614067](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47004614067) passed on Python 3.11 and 3.12, including Hostinger Compose validation, fresh PostgreSQL migrations and schema checks, Python/deployment compilation, and SQLite/PostgreSQL workflow tests. The feature branches are separately tracked: [PR #6 CI #47223935007](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47223935007) and [PR #9 CI #47220452076](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47220452076) passed their exact tested heads on Python 3.11 and 3.12. A green CI run verifies the tested commit only; it does not establish that the pull request has been reviewed or merged, nor that staging or production has been deployed. Treat each subsequent run's recorded result as authoritative.

### Alur verifikasi perusahaan

- Semua pendaftaran mandiri melalui halaman **Daftar perusahaan** menetapkan `verification_status=pending` secara eksplisit, baik untuk akun buyer maupun supplier. Status tidak bergantung pada default model database.
- Supplier baru harus menunggu keputusan admin di **Admin Control Center → Antrean verifikasi perusahaan** (`/admin/verifications`). Listing supplier tidak dapat dipublikasikan sebelum perusahaan berstatus `verified`.
- Perusahaan yang dibuat bersamaan dengan bootstrap akun administrator melalui perintah `create-admin` berstatus `verified` secara sengaja agar akun operasional admin dapat digunakan. Perusahaan admin tersebut bukan pengajuan supplier dan tidak perlu di-approve melalui antrean supplier.
- Jangan mengubah status perusahaan lama secara massal. Jika perusahaan yang sudah ada perlu diperiksa ulang, admin harus melakukan review terpisah berdasarkan dokumen dan identitas perusahaan.


### Revisi informasi pengiriman

Supplier dapat memperbarui ekspedisi, referensi surat jalan, dan estimasi tiba selama barang belum ditandai tiba. Setiap revisi wajib disertai alasan, tercatat pada riwayat dan audit, serta memberi notifikasi kepada buyer. Setelah barang tiba atau penerimaan dicatat, data pengiriman dikunci.


### Bukti pengiriman dan penerimaan

Pada halaman Pengiriman & Penerimaan, supplier dapat mengunggah bukti surat jalan/dispatch dan barang tiba; buyer dapat mengunggah bukti pemeriksaan setelah goods receipt dicatat. Format JPG/JPEG, PNG, dan PDF dibatasi 10 MB, dipindai malware, disimpan privat, serta hanya dapat diunduh anggota perusahaan pada order tersebut atau admin. Production wajib menggunakan private object storage dan ClamAV.


## Account recovery

The login page links to email-based password recovery. Reset links are random, stored as hashes, expire after 30 minutes, and can be used once; new requests invalidate previous links. Password reset revokes older login sessions using an account session version. Recovery email requires SMTP configuration and the transactional outbox worker. This feature remains subject to CI and staging acceptance before production use.


## Current integration status — 4 December 2026

The following work is available for review but has **not** been merged into `main`:

- **RFQ site visits:** [PR #6](https://github.com/agusbudiantoerp-web/Alat-Hub/pull/6), migration `0032_rfq_site_visits`, head `53c49b15a249bd76f91e0a3571daea8a11e67fb1`. Exact-head GitHub Actions run [47223935007](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47223935007) passed on Python 3.11 and 3.12, including fresh PostgreSQL migrations/schema checks and SQLite/PostgreSQL workflow tests. The latest test-only addition confirms a conflicting second supplier response returns HTTP 409 without changing the first accepted decision. Independent review and repository-owner integration decision remain pending.
- **Completed-order reviews and moderation:** [PR #9](https://github.com/agusbudiantoerp-web/Alat-Hub/pull/9), migration `0033_order_reviews`, head `5ef255443c1f665afb6c5a877135d2cf282d75ca`. It depends on PR #6 and remains a draft stacked on that branch. Exact-head run [47220452076](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47220452076) passed on Python 3.11 and 3.12. After PR #6 is integrated, PR #9 must be retargeted to `main` and its full CI rerun.
- **Documentation reconciliation:** [PR #10](https://github.com/agusbudiantoerp-web/Alat-Hub/pull/10) changes this README only. Its previous exact-head run [47004614067](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47004614067) passed on Python 3.11 and 3.12; this README refresh requires a new exact-head run.
- No production deployment is implied by passing CI. Public launch remains **NO-GO** until the staging, infrastructure, payment, backup/restore, security, legal, and operational acceptance checklist in [Issue #4](https://github.com/agusbudiantoerp-web/Alat-Hub/issues/4) is completed.

The integration order is intentional: complete independent review and owner integration of PR #6, retarget and retest PR #9, then continue the next feature slice from the verified mainline. Do not merge stacked migrations out of order.
