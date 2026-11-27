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

## Release rule
Do not advertise AlatHub as production-ready or invite real transactions until CI is reproducibly green, critical workflows pass the consolidated acceptance suite, and the production blockers in `docs/ROADMAP.md` are closed or explicitly accepted with documented risk.


## Work package 5 — Item-level supplier match and stock
- [x] Supplier dashboard reports indicative item match count using part-number preference and generic listing fallback.
- [x] Multi-item quotation captures stock availability per requested line and records shortfall.
- [ ] Stock reservation and decrement are not implemented; stock is a supplier declaration snapshot.


## Work package 6 — Platform-mediated coordination and anti-bypass

- [x] Remove buyer/supplier phone fields from counterpart quotation/order dashboard queries; render a clear private-contact message instead.
- [x] Add regression assertions that accepted quotations and order transitions do not disclose counterpart phone numbers.
- [x] Align README and security notes with the implemented privacy behavior; add a draft platform-use clause against deliberate circumvention of fees that were transparently agreed.
- [x] Build an authenticated order-scoped message thread; buyer/supplier order parties and authorized admin can view it, with CSRF, append-only records, a 20-message/5-minute sender limit, and counterpart notifications.
- [x] Block phone-like numbers, email addresses, URLs, and common direct-contact / external-payment phrases in order messages. (No exception workflow yet; legitimate sensitive attachments should not be sent in chat.)
- [x] Add listing abuse reports, duplicate-pending suppression, admin review/action/dismissal, reporter notifications, audit events, and supplier notice when a listing is disabled. Evidence currently consists of the report text and listing/report records; dedicated attachment evidence storage and retention policy remain open.
- [ ] Execute the buyer/supplier order-messaging and reporting acceptance suites on a functioning CI runner. The latest GitHub Actions run failed before runner allocation (runner_id=0; no job steps), so this is an infrastructure/Actions execution failure, not evidence that pytest passed or failed.
- [x] Implement dedicated order-message abuse reporting and admin moderation: order-party-only reports of counterpart messages, duplicate-open suppression, admin-only queue, conditional reasoned decisions, reporter/admin notifications, audit events, SQLite schema and PostgreSQL migration 0005, health-table requirement, dashboard entry, and focused smoke regression coverage. Execution on a functioning CI runner remains pending.

Contact masking is implemented as a friction and privacy control, not a guarantee against external discovery or off-platform negotiation. The MVP still does not hold funds or process supplier-buyer payments.\n\nMessaging now provides a platform conversation surface for each order. It is not escrow or payment processing; the current detection is a friction layer and can have false positives/negatives. Listing reporting and admin moderation are implemented and covered by an existing smoke test. Dedicated message-level reporting/moderation and CI evidence remain open release work.\n

## 2026-11-27 — Message-report concurrency and regression hardening

- [x] Message abuse report creation now relies on the partial unique index with an atomic `INSERT ... ON CONFLICT ... DO NOTHING RETURNING`, preventing concurrent duplicate submissions from surfacing as an unhandled database exception.
- [x] The focused smoke fixture now matches the actual RFQ schema, creates the admin only once, verifies admin notification creation, and asserts that buyer/outsider accounts cannot access the admin moderation queue.
- [ ] Execute the regression suite. GitHub Actions run [45928758894](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45928758894) ended before allocating a runner (runner_id=0, no runner name, no steps); no pytest result exists.


## 2026-11-27 — Completed-order mutual reputation

- [x] Added one-time buyer/supplier ratings for completed orders only, with separate punctuality, quality, and communication scores (1–5).
- [x] Both parties may rate the other party; outsiders and repeat submissions are rejected. A database unique constraint enforces one rating per reviewer/order.
- [x] Optional review text is capped at 500 characters and screened for phone numbers, email, links, off-platform contact/payment terms, invisible formatting characters, and digit-obfuscation patterns.
- [x] Buyer and supplier dashboards show a reputation average and rating count; completed orders show the rating form only until the user has submitted their rating.
- [x] Added SQLite schema migration ledger version 18 and PostgreSQL migration 0006.
- [ ] Execute full SQLite and PostgreSQL regression suites. GitHub Actions has not yet produced a runner-backed test result for the current implementation.

- [x] Reputation is surfaced at decision points: buyers see a supplier's completed-order score beside quotations; suppliers see a buyer's score beside matching RFQs. No private phone/email data is exposed.


## 2026-11-27 — Order progress evidence and buyer sign-off

- [x] Supplier can submit order-scoped progress records for mobilization, dispatch, arrival, inspection, and handover after supplier confirmation.
- [x] Each record stores a bounded narrative and optional document reference code; direct URLs/contact details are not accepted as evidence links.
- [x] Buyer can accept or reject each evidence record once. Rejection requires an explanation and automatically opens a delivery dispute, notifying admins.
- [x] Evidence and acknowledgements are append-only in SQLite and PostgreSQL; outsiders cannot submit or acknowledge evidence.
- [x] PostgreSQL migration 0007 and application migration ledger version 19 are registered. SQLite-to-PostgreSQL importer now includes all 28 schema tables and carries the milestone append-only guards.
- [ ] Run the milestone, migration, and full acceptance tests on an allocated GitHub Actions runner.


## 2026-11-27 — Private evidence file uploads

- [x] Supplier can attach PDF/JPG/PNG evidence to an order milestone (1 byte–5 MiB) after order confirmation.
- [x] Uploads are stored under a private storage directory with UUID filenames; original filenames are metadata only. File signature/image decoding is checked before persistence.
- [x] Downloads require login and order-party membership (or admin role), use attachment disposition, and send private/no-store, nosniff, sandbox headers.
- [x] Attachment metadata is append-only in SQLite and PostgreSQL; failed database writes remove the just-written file.
- [x] PostgreSQL migration 0008 is registered as app migration version 20; SQLite-to-PostgreSQL importer includes all 29 tables and 15 append-only guards.
- [ ] Configure durable private object storage for production deployment. Local filesystem uploads are not guaranteed to survive ephemeral hosting restarts/redeployments.
- [ ] Execute upload/download authorization and full test suite on a GitHub Actions runner.


## 2026-11-27 — Private evidence object storage

- [x] Tambahkan adapter penyimpanan bukti privat: filesystem lokal untuk pengembangan dan backend S3-compatible untuk hosting multi-instance/ephemeral.
- [x] Integrasikan upload, rollback cleanup, dan download order evidence melalui adapter; tidak membuat public URL/presigned URL.
- [x] Tambahkan validasi key UUID, MIME allowlist, cache-control privat, server-side encryption request, dan pemeriksaan ukuran saat unduh.
- [x] Tambahkan dependency boto3, contoh environment, regression tests untuk backend lokal/validasi key, dan panduan deployment.
- [x] Tambahkan skrip migrasi bukti lama dari disk lokal ke bucket dengan verifikasi SHA-256; file sumber tidak dihapus.
- [ ] Konfigurasikan bucket privat, kredensial least-privilege, backup/lifecycle, dan jalankan migrasi pada staging.
- [ ] Jalankan acceptance tests setelah GitHub Actions runner tersedia; run terakhir gagal sebelum step/job runner dimulai (steps kosong).
- Catatan: bucket dan kredensial belum dikonfigurasi oleh proyek; fitur S3 baru siap dikonfigurasi, bukan berarti objek sudah dipindahkan atau deployment sudah aktif.


## 2026-11-27 — Supplier NIB verification enforcement

- [x] Reuse the existing private company-document review workflow; no duplicate verification table was introduced.
- [x] Treat an admin-approved NIB as the operational supplier-verification prerequisite.
- [x] Hide listings from public marketplace, home page, sitemap, listing detail, and public media until the supplier has an approved NIB; owners/admin retain authorized preview.
- [x] Do not publish pending listings from unverified suppliers; admin moderation checks NIB approval.
- [x] Exclude unverified suppliers from RFQ inbox and RFQ notifications; quote route independently rejects unverified suppliers.
- [x] Show supplier NIB verification status in the admin user table and supplier dashboard.
- [x] Route company verification documents through the same private local/S3 storage adapter as order evidence, under a separate object prefix.
- [x] Extend the SHA-256 migration utility to include both company documents and order milestone evidence.
- [x] Add regression coverage for verification gating and isolated object-storage namespaces.
- [ ] Execute full SQLite/PostgreSQL acceptance suite when GitHub Actions runner can start.
- [ ] Configure private object bucket and migrate all existing private files before production cutover.

Definition: “Verified” here means internal AlatHub document review of the submitted NIB only. It is not a government registry lookup, legal opinion, or certification of company legitimacy.


- [x] Extend the same internal NIB review workflow to buyer companies through `/company/verification`; buyer verification is voluntary at onboarding.
- [x] Surface buyer NIB review status in supplier RFQ cards; notify admins when either a buyer or supplier submits a document.
- [x] Latest NIB submission controls verification state: a newer pending/rejected NIB supersedes an older approval until the latest document is approved.


- [x] Recheck supplier's latest approved NIB when buyer accepts a quotation, so a newly pending/rejected NIB cannot be bypassed through an older quote.
- [x] Show supplier's current NIB review status beside quotations; existing orders remain accessible as historical contractual records if a supplier's later NIB review changes.
