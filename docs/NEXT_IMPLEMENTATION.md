# AlatHub — Next Implementation Work Package

Dokumen ini adalah urutan implementasi berikutnya pada branch `development`. Item yang ditulis sebagai target belum dianggap selesai hanya karena tercantum di sini.

## Work package 1 — CI and reproducible test execution
- Resolve GitHub Actions failure before interpreting pytest as pass/fail.
- Inspect the failed check annotation and runner allocation details; the latest retry completed in about two seconds with no job steps and no runner ID.
- Confirm the workflow actually starts Python, installs requirements, and runs pytest.
- Keep the JUnit artifact required (do not silently ignore a missing report after a runner has started).
- Once CI executes, fix all failures in one consolidated pass and retain the final report.

## Work package 2 — Commercial trust workflow
- [x] Supplier document statuses and UI copy explicitly describe internal AlatHub review; no public external-verification badge is issued. Government registry checks and formal verification levels remain future work.
- [x] Admin review queue for supplier documents and listing reports records decision reasons, reviewer, timestamps, and notifications.
- [x] Complaint/report handling, reasoned listing/account moderation, conditional updates against stale admin actions, and audit history are implemented. Formal moderation escalation thresholds and analytics remain open.
- [x] Manual supplier plan entitlements are defined: immediate effect for new listing creation, existing listings are preserved on downgrade, and plan changes require an audit reason. Recurring billing and future-dated plan changes remain out of scope.

## Work package 3 — Transaction clarity
- [x] Require explicit delivery/mobilization, warranty, return/hand-back, and exclusion terms in supplier quotations; retain the accepted commercial snapshot. Unit rate, rental period, operator/fuel, and deposit still require product-level review.
- [x] For spare parts, quotation captures part number, condition, available quantity/status, warranty/return terms, shipping, and delivery estimate.
- [x] Quotation price breakdown captures base amount, mobilization, freight, tax, discount, deposit (separate), and calculated total; breakdown is retained in revision history and accepted-order snapshot.
- [x] Accepted commercial snapshot is retained and supplier revisions are blocked after buyer acceptance.
- [x] Preserve every pre-acceptance quotation revision as a separately retrievable immutable revision record; revisions are shown to the relevant buyer, supplier, and admin, and history rows are append-only.
- [x] Buyer/supplier dispute and cancellation pathways exist without holding funds or promising escrow.

- [x] Support up to 20 same-category RFQ line items and supplier unit-price-per-item quotation; line totals are calculated server-side. Mixed-category matching and split awards remain out of scope.

## Work package 4 — Production data and operations
- Plan and implement PostgreSQL-compatible migrations before multi-instance deployment.
- [x] Add JSON request access logs with an allow-list of non-sensitive fields and generated correlation IDs. Centralized retention/alerting remain open; `/health` now verifies connectivity, required tables, and SQLite foreign-key integrity.
- Specify backup retention, off-site encrypted copies, and a tested restore procedure.
- Define data retention/deletion rules for identity and company documents; add malware scanning before public launch.
- Complete staging, security review, load test, accessibility review, and rollback instructions.

## Work package 6 — Company accounts and multi-user procurement (RC10)
- [x] Separate company and membership schema with legacy-account backfill.
- [x] Create isolated company account on new registration; do not merge by free-text name.
- [x] Owner/company-admin invitation links with hashed tokens, seven-day expiry, matching email and account type.
- [x] Organization page, member list, invitation audit trail.
- [ ] Convert RFQ, quote, order, dispute, invoice, listing, and private-document ownership from user-only to company scope.
- [ ] Apply a server-side permission matrix to every organization mutation and read path.
- [ ] Add invitation revoke/resend, member suspension/removal, and owner transfer.
- [ ] Run cross-company data-isolation and concurrent invitation tests on SQLite and PostgreSQL.
- [ ] Integrate outbound email and invitation delivery status.

## Release rule
Do not advertise AlatHub as production-ready or invite real transactions until CI is reproducibly green, critical workflows pass the consolidated acceptance suite, and the production blockers in `docs/ROADMAP.md` are closed or explicitly accepted with documented risk.


## Work package 5 — Item-level supplier match and stock
- [x] Supplier dashboard reports indicative item match count using part-number preference and generic listing fallback.
- [x] Multi-item quotation captures stock availability per requested line and records shortfall.
- [ ] Stock reservation and decrement are not implemented; stock is a supplier declaration snapshot.


## RC11 — percakapan transaksi internal (fondasi selesai di branch)
- [x] Thread pesan per RFQ dan order dengan otorisasi pasangan buyer-supplier.
- [x] Filter awal nomor telepon, email, akun sosial, dan tautan eksternal.
- [x] Pesan yang diblokir tidak disimpan; hanya metadata alasan moderasi dicatat.
- [x] Uji regresi ditambahkan untuk akses thread, penolakan kontak, dan perlindungan part number.
- [ ] Belum diuji end-to-end; pengujian tetap ditahan sampai fase penerimaan menyeluruh.
- [ ] Belum real-time, belum ada attachment scanning, human review/appeal, site-visit log, dan company-wide access.


### RC12 — pencatatan inspeksi/kunjungan lokasi
- [x] Pengajuan jadwal dari thread RFQ/order dengan lokasi, tanggal/waktu WIB, dan agenda.
- [x] Notifikasi in-app kepada mitra transaksi.
- [x] Tabel jadwal dan append-only event log untuk riwayat pengajuan.
- [x] Regression test ditambahkan.
- [ ] Belum ada konfirmasi, reschedule, pembatalan, check-in, daftar peserta, lampiran berita acara, dan laporan hasil inspeksi.
- [ ] Belum diuji sampai fase acceptance menyeluruh.


## RC13 — organization workspace and role permissions
- [x] Company member scoped IDs and active membership checks.
- [x] Buyer/supplier dashboard transaction visibility by company.
- [x] Role permission map and server-side checks on key RFQ/listing/quote/order/dispute/invoice/document paths.
- [x] Member role change, suspension/reactivation, invitation revocation, and organization audit view.
- [x] Company-wide conversation and site-visit access with role-limited write actions.
- [x] Transaction notifications to active company members.
- [x] Unique supplier-company quote claim per RFQ, with SQLite and PostgreSQL migration.
- [x] Regression tests added for company data visibility, suspension, role lifecycle, conversation access, and one-quote-per-company.
- [ ] Complete route-by-route authorization review and final test run.
- [x] Owner transfer and secure invitation token rotation/resend.
- [ ] Multi-company switching, member removal, and broader finance permissions. Optional SMTP invitation delivery is implemented; retry queues and other transactional emails remain future work.


## RC14 — delivery tracking dan goods receipt
- [x] Supplier membuat record pengiriman per order.
- [x] Status prepared → in_transit → delivered dengan event log append-only.
- [x] Buyer mencatat hasil goods receipt accepted/partial/rejected.
- [x] Penolakan menutup pengiriman sebagai cancelled dan memungkinkan pengiriman pengganti.
- [x] Penyelesaian order diblokir sampai seluruh pengiriman aktif memiliki goods receipt.
- [x] Regression test ditambahkan untuk lifecycle pengiriman hingga penyelesaian order.
- [ ] Belum diuji; masih menunggu acceptance menyeluruh.
- [ ] Integrasi carrier API, bukti foto/BAST, quantity reconciliation per line item, dan klaim kerusakan masih perlu dibangun.


## RC15 — warranty claims
- [x] Buyer dapat membuka klaim setelah order completed dan quotation mencatat garansi yang berlaku.
- [x] Supplier dapat meninjau, menyetujui, menolak, dan menandai klaim selesai.
- [x] Akses dibatasi pada anggota aktif organisasi buyer/supplier; role checks diterapkan.
- [x] Riwayat status/catatan bersifat append-only.
- [x] Regression test ditambahkan untuk lifecycle dan isolasi perusahaan.
- [ ] Belum diuji; menunggu acceptance menyeluruh.
- [ ] Bukti foto/video, SLA klaim, retur/RMA, pengiriman pengganti, dan mediasi admin masih perlu dikembangkan.


## RC16 — commercial invoice lifecycle
- [x] Supplier menerbitkan invoice untuk order dengan nomor, subtotal, pajak, total, dan jatuh tempo.
- [x] Total invoice dibatasi oleh sisa nilai quotation/PO yang diterima.
- [x] Nomor invoice unik pada tingkat organisasi supplier.
- [x] Buyer dapat mengakui atau menyengketakan invoice.
- [x] Supplier dapat membatalkan invoice issued/disputed dengan alasan dan audit.
- [x] Event invoice append-only; regression test ditambahkan.
- [ ] Belum diuji; menunggu acceptance menyeluruh.
- [ ] Payment provider, settlement, refund, tax invoice, dan rekonsiliasi bank masih belum terintegrasi.


## RC17 — contact moderation across commercial workflows
- [x] Pemeriksaan kontak pada listing, RFQ, quotation, pesan, jadwal kunjungan, pengiriman, sengketa, klaim garansi, dan catatan invoice.
- [x] Konten yang ditolak tidak disimpan; pesan moderasi hanya menyebut kategori umum.
- [ ] OCR dan pemindaian file/attachment belum ada.
- [ ] Deteksi obfuscation multi-lingual, human review, appeal, dan moderation dashboard masih perlu dikembangkan.
- [ ] False positive/negative harus dievaluasi dalam acceptance test.


### RC17.1 — audit metadata moderasi
- [x] Tabel contact_moderation_events dan migrasi SQLite/PostgreSQL.
- [x] Konteks, actor, dan reason code dicatat; teks kontak yang ditolak tidak disimpan.
- [x] Regression test memverifikasi event metadata pada percakapan.


### RC16.1 — admin mediation for invoice disputes
- [x] Admin dapat meninjau invoice disputed dan memutuskan acknowledged atau void dengan alasan.
- [x] Keputusan dicatat dalam event log invoice append-only.
- [x] Kedua organisasi menerima notifikasi.


## RC18 — payment provider readiness (blocked by external onboarding)
- [x] Payment architecture and control requirements documented.
- [x] Candidate provider model: marketplace sub-accounts, split rules, verified server-side webhook.
- [ ] Activate AlatHub master merchant account and marketplace/platform product.
- [ ] Complete supplier sub-account KYC and configure split rule.
- [ ] Obtain sandbox/live credentials and webhook token through secure secret storage.
- [ ] Implement provider adapter, idempotent webhooks, refunds, payout/split reconciliation after account onboarding.


## RC19 — private transaction evidence and photo handling
- [x] Private evidence workspace linked to each order, with records scoped to delivery, warranty claim, or commercial invoice.
- [x] Upload authorization checks active buyer/supplier organization membership and the relevant company permission.
- [x] Only JPG/PNG/WEBP raster images are accepted; image decoding and re-encoding strips EXIF/GPS and embedded metadata.
- [x] Random private storage names, SHA-256 and byte-size metadata, immutable attachment rows, private/no-store downloads, and cross-company access regression coverage.
- [x] Evidence workspace linked from delivery, warranty, and invoice workspaces; admin has read-only evidence access.
- [ ] No OCR: visible contact details, QR codes, or links embedded in image pixels cannot yet be detected. User warnings are present; OCR moderation remains future work.
- [ ] Shared object storage, malware scanning of broader file types, retention/deletion governance, off-site encrypted backup, and production storage review remain open.
- [ ] Quantity-per-line BAST reconciliation, participant signatures, and carrier integrations remain future work.
- [ ] Regression tests added but not run; defer the full acceptance suite to the agreed consolidated test phase.


## RC20 — moderation appeal and human review
- [x] Users can view their own contact-filter event metadata and submit one appeal per event.
- [x] Appeals retain explanation and context metadata only; the rejected original content remains unavailable and is never reconstructed.
- [x] Admin can accept/reject pending appeals with a reason; conditional updates prevent duplicate decisions.
- [x] Appeal event history is append-only and the appellant receives an in-app notification.
- [x] An accepted appeal is case-specific and does not create a bypass allow-list.
- [ ] Moderation rules, SLA, reviewer staffing, and escalation thresholds need operational definition.
- [ ] Regression tests added but not run; include false-positive, duplicate, cross-user, and concurrent-decision cases in the consolidated acceptance run.


## RC21 — company invitation email delivery
- [x] Optional SMTP sender for company invitation and resend flows.
- [x] STARTTLS/SSL only; recipient/sender address and header-injection validation.
- [x] No SMTP secret or raw token stored in repository; token remains hashed in database and delivered once.
- [x] Fallback retains one-time manual link display when SMTP is not configured or delivery fails.
- [x] Regression tests added for missing configuration, secure STARTTLS delivery, and header injection.
- [ ] Configure and verify a real provider mailbox in deployment secret storage; sandbox delivery test remains external.
- [ ] Automated delivery status/retry queue and email delivery for password recovery and transaction notifications remain future work.


## RC22 — PostgreSQL importer parity for current schema
- [x] Importer allowlist expanded to all 43 current application tables in foreign-key dependency order.
- [x] All 23 SQLite append-only triggers are explicitly recreated on PostgreSQL; missing or unexpected triggers fail closed.
- [x] PostgreSQL schema parity tests aggregate the initial schema and migrations 0003–0013, including transaction attachments and moderation appeals.
- [x] Live importer integration test updated for module schemas, 44 target tables including migration ledger, and 23 user-defined triggers.
- [ ] Live PostgreSQL integration test and full suite still require a functioning GitHub Actions runner; no passing result is claimed.
