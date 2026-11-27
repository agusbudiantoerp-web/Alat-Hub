# AlatHub Implementation Roadmap

Status diperbarui berdasarkan source code di branch `development`. Checklist hanya menandai fungsi yang sudah ada pada source dan/atau diuji oleh GitHub Actions; belum berarti platform production-ready.

## Phase 0 — Source baseline and reproducibility
- [x] Import source aplikasi ke repository.
- [x] Exclude virtual environments, secrets, caches, dan database lokal.
- [x] Record Python/dependency versions.
- [x] Setup dan run instructions untuk Windows.
- [x] Automated tests dan GitHub Actions.

## Phase 1 — Security and authorization
- [x] Production secret wajib disediakan melalui environment.
- [x] CSRF protection untuk request POST.
- [x] Login throttling, password hashing, dan normalisasi IP dari satu reverse proxy.
- [x] Role checks dan ownership checks pada endpoint inti.
- [x] Public listing hanya menampilkan status approved dan supplier aktif.
- [x] Foto listing pending hanya dapat diakses pemilik dan admin.
- [x] Halaman detail listing pending tidak dibuka publik.
- [x] RFQ supplier visibility berdasarkan jenis dan kategori listing approved.
- [x] Secure session cookie flags dapat diaktifkan untuk HTTPS.
- [x] Validasi input numerik, tanggal quotation, dan field inti.
- [ ] Email verification, password reset, MFA, dan rate limit terdistribusi.

## Phase 2 — Data model and migrations
- [x] Fondasi normalisasi company terpisah dari user, company membership/invitation, dan audit organisasi (RC10); shared organization-scoped authorization remains pending.
- [x] Internal supplier company document review; external verification remains pending.
- [x] RFQ multi-line (maksimal 20 item) dan multi-item quotation; line items saat ini disimpan dalam payload RFQ, bukan tabel relasional terpisah.
- [x] Quotation per supplier/RFQ, revisi, dan expiry.
- [x] Orders dan order event history.
- [x] Additive SQLite schema migration untuk user, listing, dan RFQ.
- [x] Rebuild migration untuk mendukung beberapa order attempt per RFQ.
- [ ] Inventory balance, reservation ledger, dan event audit untuk stok; spesifikasi implementasi ada di `docs/STOCK_RESERVATION_IMPLEMENTATION_CONTRACT.md` (belum diterapkan).
- [x] Migration framework PostgreSQL versi/checksum dan compatibility/integration test modules tersedia; [ ] eksekusi CI live, route parity, dan acceptance PostgreSQL masih menunggu bukti.

## Phase 2A — Company account foundation (RC10 in progress)
- [x] Separate company, membership, invitation, and append-only organization audit tables.
- [x] Backfill legacy buyer/supplier accounts into isolated company records without merging by free-text company name.
- [x] Create company owner membership on new buyer/supplier registration.
- [x] Owner/company admin invitation creation with hashed seven-day tokens and email/account-type checks.
- [x] Invite acceptance and organization member list.
- [ ] Organization-scoped RFQ, quotation, order, dispute, invoice, listing, and document visibility.
- [ ] Full membership role permission matrix, invitation revocation, member suspension/removal, and owner transfer.
- [ ] Cross-company isolation acceptance on SQLite and PostgreSQL.
- [ ] Verified legal identity workflow and automated email for password recovery/transaction notifications; optional SMTP invitation delivery is implemented.

## Phase 3 — Marketplace
- [x] Listing alat berat dan spare part.
- [x] Supplier dapat mengedit listing; perubahan kembali ke status pending untuk moderasi.
- [x] Equipment transaction type: sale or rent; spare parts are sale-only.
- [x] Keyword search, filter jenis barang, filter jual/sewa, filter lokasi, filter rentang harga, sort harga, dan pagination.
- [x] Brand, model, kapasitas, tahun, kondisi, availability.
- [x] Part number, stok, dan garansi.
- [ ] Structured province/city master data dan service coverage.
- [ ] Equipment sale/rental terms, mobilization, and delivery details.
- [x] Listing image upload with format, size, and dimension validation; private pending-image access.
- [x] Company legal document upload with basic file validation and private owner/admin access.
- [x] Public visibility limited to approved listings.

## Phase 4 — RFQ and quotation engine
- [x] Buyer creates RFQ with kind, transaction type, category, quantity, location, needed date, and specification.
- [x] Buyer can cancel an open RFQ it owns.
- [ ] RFQ multi-line items and attachment upload.
- [x] Supplier matching by approved listing kind, transaction type, and category.
- [x] One quotation per supplier/RFQ with controlled revision and conditional updates against concurrent acceptance/revision.
- [x] Immutable, separately retrievable history for every pre-acceptance quotation revision; dashboard access is scoped to buyer, supplier, and admin, with append-only database protection.
- [x] Explicit IDR price, price unit, lead time, and expiry date.
- [x] Mandatory explicit delivery/mobilization, warranty, return, and exclusion terms in each supplier quotation.
- [x] Quotation commercial breakdown for base amount, mobilization, freight, tax, discount, deposit (separate), and server-calculated total; spare-part availability, quantity, part number, and condition are captured.
- [ ] Validasi perlakuan pajak terhadap ketentuan Indonesia (multi-line RFQ/quotation sudah didukung; validasi pajak dan review legal masih terbuka).
- [x] Buyer can compare submitted quotations in dashboard.
- [x] Buyer can accept or reject quotations.
- [x] Expired quotations cannot be accepted.
- [x] Important RFQ/quotation actions recorded in audit log.
- [x] In-app notifications for RFQ, quotation, order, and listing moderation events.
- [ ] Email/WhatsApp notifications.

## Phase 5 — Order workflow
- [x] Create order from accepted quotation.
- [x] Supplier confirms or declines order.
- [ ] Reservasi stok atomik saat buyer accept quotation, release saat decline/cancel yang memenuhi syarat, consume saat fulfillment; belum tersedia.
- [x] Supplier can start and complete work.
- [x] Supplier decline reopens RFQ so buyer can choose an alternative quotation.
- [x] Buyer can cancel before work starts.
- [x] Order status history.
- [x] Buyer and supplier order views in dashboard.
- [x] Buyer/supplier dispute opening, duplicate-active-dispute prevention, admin investigation/resolution/rejection, notifications, and audit trail.
- [x] No escrow or custody of customer funds in MVP.

## Phase 6 — Admin Control Center
- [x] Listing approval and rejection with mandatory reason for rejection.
- [x] User activation/deactivation.
- [x] Admin can review users, listings, RFQs, quotations, and orders.
- [x] Important administrative actions recorded in audit log.
- [x] Admin dashboard operational summary metrics.
- [x] Supplier company document upload, private access control, and admin review queue.
- [x] Listing reports from buyers, duplicate-pending prevention, admin review/action/dismissal, listing deactivation on action, notifications, and audit trail.
- [x] Account activation/deactivation requires a reason, uses a conditional update against concurrent admin actions, and records audit/notification history.
- [ ] Moderation analytics and a formal account-suspension escalation policy.

## Phase 7 — Commercial model and analytics
- [x] Manual supplier plan assignment and listing caps (Starter 10, Growth 50, Enterprise unlimited); changes require an audit reason and apply immediately to new listing creation; existing listings are preserved; no billing.
- [x] Internal commission policy, accepted-order snapshot, completion accrual, admin review, and draft commission invoice workflow (not live collection; see `docs/COMMERCIAL_MODEL.md`).
- [ ] Verification service workflow and external registry checks.
- [x] Internal supplier invoice issue workflow, manual payment ledger, full reversal history, and receivables summary (not payment-provider settlement or tax invoice).
- [ ] Platform activity and conversion analytics.

## Phase 8 — Production readiness
- [x] Render deployment configuration and persistent disk declaration.
- [x] Production environment variables and secret generation declaration.
- [x] Opt-in PostgreSQL runtime adapter and versioned schema migrations are present on `development` (SQLite remains default).
- [ ] Complete SQLite/PostgreSQL route parity, CI execution, migration rehearsal, concurrency tests, and production cutover approval.
- [x] SQLite online backup command, guarded restore, integrity checks, and pre-restore snapshot.
- [ ] Scheduled off-site backup, retention policy, encryption/key management, and restore drills.
- [ ] Structured logging, monitoring, and alerting.
- [x] Draft privacy notice, terms, and FAQ pages.
- [ ] Legal review, final supplier/buyer policies, and support contact.
- [x] Responsive layout and keyboard focus styling.
- [x] Basic SEO metadata, robots.txt, and sitemap of approved listings.
- [ ] Full accessibility and responsive UI review.
- [ ] Security, load, regression, and full end-to-end acceptance tests.
- [ ] Staging deployment, deployment runbook, and rollback plan.

## Release gate
AlatHub belum production-ready. Jangan buka untuk transaksi riil sampai seluruh kontrol keamanan, migrasi dan backup database, dokumen kebijakan, deployment staging, serta satu putaran acceptance test menyeluruh dinyatakan lulus.

## Current engineering note — 2026-11-25

- A source inspection found two literal `\\n` sequences embedded before Python assertions in `tests/test_smoke.py`; these have been replaced with actual line breaks in commit `2fafe6a02951ca4ac99b1928d81ef67e9fea9a34`.
- The GitHub Actions run for that commit still failed before any job step started (`runner_id=0`, `steps=[]`). This is not evidence that pytest passed or failed; runner allocation/execution is currently the blocker to reproducible CI evidence.
- SQLite remains the default runtime; an opt-in PostgreSQL runtime and importer are now present on `development`, but full acceptance and production cutover remain blocked.
- External object storage, malware scanning, external supplier verification, production monitoring, legal review, and staging validation remain release blockers.


## PostgreSQL runtime adapter

The source-level compatibility inventory and gated implementation sequence are documented in [docs/POSTGRESQL_RUNTIME_ADAPTER.md](POSTGRESQL_RUNTIME_ADAPTER.md). The inventory now describes an opt-in Flask PostgreSQL runtime on `development`. This is not production approval; all acceptance gates below remain mandatory.


- [x] Isolated database connection primitive and SQLite transaction contract tests added; PostgreSQL server integration and Flask runtime wiring remain pending.


- [x] Isolated qmark-to-psycopg placeholder translator with quote/comment regression cases; PostgreSQL JSON operators and runtime integration remain unsupported.


- [x] Isolated query result facade and generated ID contract added, with SQLite tests and PostgreSQL SQL-generation fake-cursor coverage; live PostgreSQL integration remains pending.


- [x] Versioned PostgreSQL migration ledger and initial business schema are implemented.
- [x] PostgreSQL integration tests, including schema creation and importer handoff, are configured in CI.
- [x] Opt-in Flask runtime wiring and fail-closed backend selection are implemented on `development`.
- [ ] Confirm successful CI execution; latest inspected jobs fail before runner steps and provide no pytest evidence.
- [ ] Complete full route-level SQL parity, concurrency, backup/restore, and staging acceptance before any PostgreSQL production cutover.


## Quotation history status — 2026-11-26

Pre-acceptance revisions archive the prior quote values before the current quote row is updated. Each archived revision has a per-quote revision number and immutable append-only protection. The dashboard exposes only revisions belonging to the current buyer's RFQs or supplier's own quotations, while admin can review all revisions. Regression coverage exists; successful execution remains pending due to the GitHub Actions runner provisioning blocker.


## Multi-item RFQ and quotation — development update (2026-11-26)
- [x] Buyer can describe up to 20 items in one RFQ using item name, specification, quantity, and unit; legacy single-item RFQs remain readable.
- [x] Supplier can submit a unit price for each requested item; line subtotals and base amount are calculated server-side and retained in commercial terms, revision history, and accepted-order snapshot.
- [ ] Mixed-category RFQs, independent supplier matching per line, stock reservation/decrement, and multi-vendor split awards remain future work.


## Supplier matching dan stok per item — update 2026-11-26
- [x] Dashboard supplier menunjukkan indikasi pencocokan katalog per item; part number tepat diprioritaskan, listing generik menjadi fallback.
- [x] RFQ multi-item meminta deklarasi jumlah stok per baris dan menyimpan potensi kekurangan dalam rincian quotation.
- [ ] Reservasi/pengurangan stok, inventory ledger, mixed-category RFQ, dan split award belum tersedia.


### RC11 — Percakapan transaksi internal
Fondasi thread RFQ/order dan moderasi kontak awal telah ditambahkan pada branch `codex/company-accounts-foundation`. Lihat [ANTI_DISINTERMEDIATION_POLICY.md](ANTI_DISINTERMEDIATION_POLICY.md) untuk batasan yang belum terselesaikan. Ini belum menjadi fitur anti-bypass yang lengkap dan belum melewati acceptance test.


### RC12 — Koordinasi inspeksi lokasi
Pengajuan jadwal inspeksi/kunjungan kini tersedia pada thread RFQ/order dan dicatat dengan event log. Ini menjaga transparansi pertemuan fisik tanpa melarangnya. Workflow konfirmasi, reschedule, check-in, peserta, dan laporan hasil inspeksi masih menjadi pekerjaan lanjutan.


### RC13 — Workspace organisasi dan RBAC
Dashboard dan operasi utama kini menggunakan keanggotaan organisasi aktif, bukan hanya ID pemilik akun. Role permission diterapkan di server; owner/admin dapat mengelola role, menangguhkan anggota, mencabut undangan, dan melihat audit organisasi. Supplier company dibatasi satu quotation per RFQ. Ini masih tahap fondasi yang harus melewati audit route dan acceptance test sebelum produksi.


Owner transfer and invitation token rotation have also been implemented with audit events. Optional SMTP invitation delivery is available; multi-company switching, delivery retry queues, email for other notification types, and permanent member removal remain future work.


### RC14 — Delivery tracking dan goods receipt
Workflow pengiriman supplier dan penerimaan buyer telah ditambahkan ke halaman order. Event pengiriman dicatat secara append-only; order tidak dapat diselesaikan sebelum penerimaan buyer dicatat untuk seluruh pengiriman aktif. Integrasi ekspedisi, BAST/attachment, dan rekonsiliasi kuantitas per item masih menjadi pekerjaan lanjutan.


### RC15 — Warranty claims
Buyer dapat membuka klaim garansi pada order yang telah selesai jika quotation yang diterima mencatat garansi. Supplier dapat meninjau, menyetujui, menolak, dan menandai klaim selesai. Akses dan audit event dibatasi per organisasi. Bukti foto/video, SLA, retur/RMA, dan mediasi admin masih menjadi pekerjaan berikutnya.


### RC16 — Invoice komersial supplier
Supplier dapat menerbitkan invoice order dengan validasi nilai terhadap PO; buyer dapat mengakui atau menyengketakan; supplier dapat membatalkan invoice yang belum diakui. Riwayat perubahan invoice append-only. Pembayaran belum diproses dan integrasi payment provider/settlement masih pekerjaan berikutnya.


### RC17 — Contact moderation lintas alur
Filter awal kontak pribadi/tautan eksternal diperluas ke listing, RFQ, quotation, pesan, kunjungan, pengiriman, sengketa, garansi, dan catatan invoice. Sistem belum melakukan OCR atau pemeriksaan file; pola regex dapat luput atau salah menandai konten teknis.


Moderation block events juga dicatat sebagai metadata tanpa menyimpan isi yang ditolak, agar pola dan false positive dapat diaudit.


Invoice disputed kini dapat dimediasi admin menjadi acknowledged atau void dengan catatan dan notifikasi kedua perusahaan.


### RC18 — Payment provider integration (external dependency)
Live payment integration remains blocked until the AlatHub legal entity activates a marketplace-capable provider account, supplier KYC, split rules, webhook configuration, and credentials. See [PAYMENT_PROVIDER_READINESS.md](PAYMENT_PROVIDER_READINESS.md). AlatHub must not hold funds informally or mark invoices paid based on browser redirects.


### RC19 — Private transaction evidence
Workspace bukti privat ditambahkan untuk pengiriman, klaim garansi, dan invoice. Foto JPG/PNG/WEBP diproses ulang untuk membuang metadata EXIF/GPS, diberi nama acak, di-hash, dan diakses hanya oleh anggota aktif kedua organisasi pada order terkait atau admin. PDF/Office dan OCR belum tersedia; shared object storage, retention, dan backup terenkripsi masih menjadi release blocker.

### RC20 — Moderation appeals
Pengguna dapat mengajukan banding atas event filter kontak miliknya; admin dapat meninjau dan memberi keputusan dengan alasan. Riwayat keputusan append-only dan notifikasi dikirim ke pengguna. Input asli yang diblokir tidak disimpan dan banding tidak membuat whitelist global. SLA dan operasi human review masih perlu ditetapkan.


### RC21 — Company invitation email delivery
Undangan organisasi dapat dikirim melalui SMTP STARTTLS atau SSL yang dikonfigurasi pada environment secrets. Pengiriman hanya dilakukan ke tautan HTTPS; bila SMTP tidak tersedia/gagal, tautan satu kali tetap ditampilkan agar dapat dibagikan privat. SMTP secret dan token mentah tidak disimpan di repository. Delivery queue/retry, password recovery email, dan email transaksi masih menjadi pekerjaan lanjutan.


### RC22 — PostgreSQL importer schema parity
Importer and regression coverage are aligned to the current 43-table application schema and all 23 SQLite append-only triggers. The PostgreSQL target includes 43 application tables plus the migration ledger; migration history is seeded through version 25. This is source-level implementation only until the live PostgreSQL integration test and full acceptance suite execute successfully.
