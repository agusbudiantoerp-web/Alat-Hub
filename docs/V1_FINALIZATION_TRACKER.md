# AlatHub V1 — Finalization Tracker (29 November 2026)

This tracker is the release control document for the owner's requested GitHub-first finalization. It records source-level findings and release blockers; it is not a claim that the application has passed end-to-end testing.

## Verified from the current main branch

- Flask application, SQLAlchemy models, application factory, WSGI entry point, role checks, CSRF, rate limiting, production configuration guards.
- Company registration/verification and admin moderation; the current self-service registration explicitly creates companies as `pending`. Admin bootstrap is a separate verified admin-organization flow.
- Marketplace listings, private listing photo storage, supplier service areas, buyer RFQs, RFQ invitations, itemized supplier quotations, quote revisions and acceptance, order snapshots and proforma invoices.
- In-platform RFQ/order messaging, notifications, order documents, delivery/receipt workflow, disputes, warranty claims, commission ledger and manual payment review/refund records.
- Tests exist under `tests/`, including a large workflow suite, service tests, PostgreSQL schema check and smoke test. CI is configured for SQLite regression and PostgreSQL 16.
- Existing deployment configuration and docs target Render; they are not yet a verified Hostinger release package.

## Important current limitations (do not advertise as completed)

1. **Midtrans Snap checkout and signed webhook reconciliation are now integrated in source (migration 0015).** Buyer checkout creates a provider transaction; the webhook verifies SHA512 signature, fetches canonical provider status, checks order/payment identity, amount and IDR currency, records idempotent events, and only confirms `settlement` or accepted `capture`. This does not create escrow or automatic supplier payouts/refunds. Provider credentials, merchant approval, sandbox/live acceptance and operational webhook setup remain outstanding.
2. **Rental booking is now implemented as a date-range request/confirmation workflow** (migration 0013): buyers request dates and unit counts, suppliers confirm/reject, overlapping confirmed bookings consume listing capacity, and buyers can cancel before the start date. A full visual calendar, rental-specific contract pricing (operator/BBM/overtime/mobilization), and signed handover/return documents remain outstanding.
3. **Email delivery is limited/configurable** (company invitations); complete transactional email templates and deliverability for every lifecycle event are not confirmed.
4. **Hostinger production deployment is not yet prepared or tested.** The current app is Flask and requires a Linux VPS environment for Python; production also requires PostgreSQL, shared Redis, private S3-compatible storage, reachable ClamAV, HTTPS, backup/restore, monitoring and secrets.
5. **End-to-end and PostgreSQL concurrency acceptance has not passed.** The latest GitHub Actions run at audit time completed as failure before allocating a runner (runner_id=0, no steps). This is infrastructure/runner evidence, not a pytest result. No test pass may be claimed until a runner actually executes the jobs.
6. The repository's go-live checklist currently declares NO-GO until CI, schema/migrations, security, infrastructure and operational readiness are verified.

## V1 completion workstream

### A. Business workflow completeness
- [ ] Trace every buyer, supplier, company-member and admin journey against the current routes and templates.
- [x] Implement initial rental date-range requests, supplier confirmation/rejection, capacity conflict checks, cancellation, completion state, notifications and audit trail (migration 0013; tests added; execution pending).
- [x] Add supplier monthly rental calendar with confirmed-booking capacity by day (implementation committed; test execution pending).
- [x] Add daily/weekly/monthly price periods (migration 0022) and buyer-facing rental availability search by date, province, and required unit quantity; regression coverage is committed, execution pending.
- [x] Capture daily rate, mobilization/demobilization, overtime rate, operator/BBM inclusion and contract terms at supplier confirmation (migration 0014).
- [x] Add supplier handover and return notes/timestamps and expose contract/handover details to the buyer (migration 0014; workflow test added; execution pending).
- [ ] Verify sale/spare-parts order lifecycle, stock reservation/decrement rules and fulfillment exceptions.
- [ ] Confirm RFQ/quote/order statuses, expiry, revisions, duplicate submissions, idempotency and audit history across all roles.
- [ ] Confirm no account, company, listing, RFQ, order or private file is exposed cross-tenant.

### B. Payments and money movement
- [ ] Select a licensed/appropriate Indonesian payment provider and obtain merchant onboarding/API credentials outside Git.
- [x] Implement Midtrans Snap checkout, signed webhook verification, canonical status reconciliation, idempotent event ledger and payment audit (migration 0015; tests pending).
- [ ] Complete provider sandbox acceptance, expiry/retry and refund reconciliation tests; configure production credentials only after merchant approval.
- [ ] Confirm provider-supported refund and settlement model. Do not call the product escrow unless the legal/provider structure actually supports escrow.
- [ ] Keep manual transfer mode clearly labelled as manual until gateway integration is configured and verified.

### C. Product and UX
- [ ] Inspect every route on desktop and mobile; check empty, loading, validation, success and failure states.
- [ ] Finish transactional notification/email coverage and user-facing support/FAQ/policies.
- [ ] Validate search/filter, company profile, photo gallery, pricing and availability are coherent for rental, truck, equipment sale and spare parts.
- [ ] Add production domain, SEO metadata, sitemap/robots and accessible responsive layouts where missing.

### D. Engineering, security and operations
- [ ] Run compile, all pytest suites, PostgreSQL 16 tests and migration upgrade on clean staging (schema gate currently expects revision 0024_rental_evidence).
- [ ] Fix and rerun GitHub Actions only after runner allocation is available; inspect logs and preserve the true result.
- [ ] Add/complete browser E2E acceptance covering buyer → supplier → admin → order → payment → fulfillment → dispute/refund/warranty.
- [ ] Complete route-by-route authorization/CSRF/input/upload/tenant-isolation review and dependency scan.
- [ ] Verify backups and restore drill, private object retention, Redis/ClamAV availability, monitoring, alerting, incident and rollback runbooks.
- [ ] Preserve existing production/local user data; migrations must be reviewed and backed up before execution.

### E. Hostinger deployment target
- [ ] Target **Hostinger VPS**, not standard shared hosting, for this Flask/Python application.
- [ ] Build and review Docker Compose or an equivalent reproducible VPS deployment for web, PostgreSQL, Redis and ClamAV; use private object storage or a durable secured volume with a documented backup strategy.
- [ ] Configure domain/DNS, HTTPS reverse proxy, firewall, non-root application process, secrets, health checks and persistent database/file storage.
- [ ] Deploy first to staging; run smoke and authenticated acceptance tests; capture commit SHA and migration revision.
- [ ] Production deployment only after owner/operator approval and every go-live blocker is closed.

## Release gates

AlatHub V1 is **not declared production-ready** until:
- [ ] all intended V1 features are implemented and source-reviewed;
- [ ] test runner has executed the suite and all required checks are green;
- [ ] PostgreSQL and browser E2E acceptance is green;
- [ ] payment mode and commercial/legal terms are explicit;
- [ ] Hostinger staging, backup/restore, security and smoke checks are verified;
- [ ] release commit and rollback plan are recorded.

This tracker should be updated in GitHub as work is completed. A checked box requires evidence (commit, test output, configuration validation or operator sign-off), not merely the presence of a route or documentation.

## Work completed in the GitHub-first finalization pass (29 November 2026)

A Hostinger VPS deployment scaffold has now been committed to `main`:
- `Dockerfile` (Python 3.12 slim, Gunicorn, non-root application user)
- `docker-compose.hostinger.yml` (web, PostgreSQL 16, Redis 7, ClamAV and Caddy; database/cache/scanner are not published on host ports)
- `deploy/Caddyfile` (HTTPS reverse proxy and baseline response headers)
- `deploy/entrypoint.sh` (Alembic upgrade before Gunicorn)
- `.env.hostinger.example` (template with placeholders only)
- `deploy/HOSTINGER_VPS_DEPLOYMENT_ID.md` (staging-first operator instructions)
- `scripts/hostinger_preflight.sh` (configuration/syntax preflight)
- README links to the deployment scaffold.

Relevant commits: `24e66e7`, `a15b770`, `e0ca5b3`, `7bb5b2e`, `89ee2b3`, `95706cd`, `80b523b`, `b780224` (plus associated configuration commits).

**Validation state:** files are present on GitHub, but Compose/Caddy has not been run against an actual Hostinger VPS and no deployment has been performed. Operator must configure DNS, secrets and private S3-compatible storage. The scaffold does not transfer an existing SQLite/local database into production; any data migration requires a separate backup, schema review and controlled migration plan. CI runner allocation and all release acceptance tests remain blockers.


## Additional GitHub-first engineering work (29 November 2026)

- Added `services/payment_gateway.py` as a standalone Midtrans Snap adapter: whole-IDR validation, HTTPS provider endpoints, server-key Basic auth, deterministic idempotency key, strict redirect-host validation and SHA-512 notification signature verification.
- Added `tests/test_payment_gateway.py` for amount validation, checkout request shape/auth/idempotency, redirect rejection and signature tampering.
- Added optional Midtrans sandbox environment placeholders to `.env.hostinger.example`; no credentials or secrets were committed.
- **Payment integration update:** the earlier standalone-adapter limitation is superseded. Midtrans checkout, durable webhook event ledger, canonical provider-status reconciliation, idempotency and automatic paid/failed state transitions are now integrated in source (migration 0015). Production activation remains blocked on merchant credentials, sandbox acceptance, webhook configuration and merchant approval; no escrow or automatic supplier payouts are provided. Provider credentials and merchant onboarding are external prerequisites.
- GitHub Actions was triggered for adapter commits (runs `46231398197` and `46231396102`); observed failure/cancellation before useful test evidence. Treat the suite as unexecuted until logs show actual runner steps.

### CI retry observation (29 November 2026)

The failed workflow run `46232472868` was retried once (attempt 2). Both matrix jobs again terminated before runner allocation (`runner_id=0`, zero steps). This is a GitHub Actions runner/service allocation failure, not an executed Python, migration, or pytest failure. The repository therefore still has no passing CI evidence for this revision. Do not mark test gates complete; rerun after GitHub-hosted runner allocation is healthy or execute the same documented commands on a controlled CI runner.


## Rental booking implementation update (29 November 2026)

Committed to `main`:
- `RentalBooking` model and Alembic migration `0013_rental_bookings`.
- Buyer rental request form in the marketplace with start/end dates, unit quantity and project notes.
- Buyer page to track/cancel requests and supplier page to confirm, reject or complete rentals.
- Supplier confirmation serializes on the listing row and checks the sum of overlapping confirmed units against listing capacity before reserving units. Pending requests do not reserve capacity.
- Role/tenant checks, bounded inputs, audit events and in-platform notifications.
- Workflow tests for valid requests, overlap/capacity rejection, invalid dates and role boundaries.
- PostgreSQL schema acceptance now requires migration 0013 and the rental booking date index.

Commits: `75acbfe` (model/routes/forms), `52264ad` (migration), `0afbfd6` (workflow tests), `dbe1035` (navigation), `01e3d02` (PostgreSQL schema gate).

**Validation boundary:** these changes are committed but have not yet passed CI or browser acceptance. PostgreSQL row-lock behavior must be verified in the CI/staging database before production use. The implementation is a booking-request and capacity-reservation foundation, not yet a complete rental contract/calendar system.

### CI status after rental workflow commits (29 November 2026)

Workflow runs for the rental model/routes/migration/tests (including run `46235345250`, attempt 2) again failed before runner allocation: both Python matrix jobs report `runner_id=0` and zero steps. No compile, pytest, or PostgreSQL migration command was executed by GitHub Actions. The latest rental code and schema gate remain committed but unvalidated by CI; do not interpret these run conclusions as code-test failures or passes.


## Rental contract and handover extension (29 November 2026)

Committed to `main`:
- Migration `0014_rental_contract_handover` adds rental price/fee snapshots, operator and fuel inclusion flags, overtime rate, contract terms, handover timestamp/notes and return timestamp/notes. Existing booking rows are preserved with safe defaults.
- Supplier confirmation now requires a positive daily rate and contract terms; optional mobilization, demobilization and overtime values are validated as non-negative bounded IDR amounts.
- Supplier can record handover only on/after the booking start date. Completion requires a recorded handover, the rental end date to have arrived, and mandatory return-condition notes.
- Buyer rental detail page shows agreed contract terms, estimated base rental charge (daily rate × units × inclusive rental days), fees and handover/return records.
- Workflow test extended to assert commercial terms, overlapping-capacity protection, handover and return lifecycle.
- PostgreSQL schema gate now expects migration 0014 and the new contract/handover columns.

Commits: `0c1325e` (model/routes/forms), `7a9a9cd` (migration), `b4309f2` (workflow test), `e05de26` (PostgreSQL schema gate), `5084f21` (buyer contract view).

**Limitations:** the displayed base charge excludes taxes, deposits, overtime hours actually consumed and any other negotiated charge; it is not a final invoice. The handover/return records are currently text-and-timestamp audit records, not signed documents or photo evidence. Calendar visualization and daily/weekly/monthly rate periods remain open. CI has not yet executed these changes.


### Supplier rental calendar extension (29 November 2026)

- Added `/supplier/rentals/calendar` with month navigation and per-listing daily booked/available unit counts.
- The calendar uses only confirmed bookings; unconfirmed requests do not reduce available capacity. The page is supplier-role protected and scoped to the signed-in supplier company.
- Added a workflow assertion for the calendar's displayed capacity.
- Commits: `c1a01b3` (calendar route and navigation), `e889aec` (calendar capacity test).

Buyer-facing availability search and daily/weekly/monthly rate periods are now implemented (migrations 0013/0022); CI/browser execution remains pending.

### CI retry after rental contract and calendar changes (29 November 2026)

The latest relevant workflow (`46235673551`, attempt 2) again failed before runner allocation. Both Python jobs have `runner_id=0` and zero steps. Therefore the new migration 0014, contract/handover routes, calendar route and tests remain unexecuted by CI. No code-test failure or pass can be inferred from this infrastructure outcome. Keep release status NO-GO until the workflow can allocate runners and all test commands complete.


## Midtrans payment integration update (29 November 2026)

Committed to `main`:
- Buyer order detail now offers a separate Midtrans Snap checkout route; manual bank-transfer submission remains unchanged.
- Checkout persists a pending payment attempt and provider transaction reference before redirecting to the provider. Browser return is never treated as payment confirmation.
- Public webhook endpoint `POST /payments/midtrans/notification` is CSRF-exempt only for the provider callback, rate-limited, SHA512-signature verified, and reconciles each notification against Midtrans' canonical status API.
- Provider order/payment IDs, amount and IDR currency are checked. Only `settlement` or `capture` with `fraud_status=accept` marks a payment verified.
- `payment_gateway_event` stores hashed event keys and processing results for idempotency without retaining raw payment/card payloads.
- Migration `0015_midtrans_payment_lifecycle` preserves all existing payment rows and adds nullable provider metadata.

Activation requirements: set `MIDTRANS_SERVER_KEY` and `MIDTRANS_MODE`, configure the exact webhook URL in the Midtrans dashboard, complete sandbox checkout/notification tests, then obtain merchant approval before switching to production. The current integration does not provide escrow, automatic refunds, or supplier payouts. No credentials are stored in Git.


## CI runner allocation status (29 November 2026)

The Midtrans integration commit `342b47a3939304d92dd7dc8287a765c10d6a1195` triggered workflow run `46236686951`. Both Python jobs terminated before runner allocation (`runner_id=0`, zero steps). A retry was requested, but until GitHub assigns a runner there is no executed pytest or migration result. Treat this as an infrastructure blocker, not a code test pass or a code test failure.


## Transactional email outbox (29 November 2026)

Committed to `main`:
- Migration `0016_transactional_email_outbox` adds a durable queue with unique idempotency keys, attempt counters, due timestamps, sent/dead states and operational error notes. It does not alter existing accounts or company data.
- Order creation, order messages, order status changes, manual payment submission, and Midtrans paid/failed events enqueue transactional notices to the relevant company members; manual payment alerts also go to platform administrators.
- Delivery runs separately through `flask --app wsgi process-mail-outbox --limit 50`. The worker leaves queued records untouched when SMTP is not configured and retries SMTP failures with exponential backoff up to eight attempts.
- SMTP delivery uses STARTTLS by default or explicit SMTP SSL, and no SMTP credentials are stored in Git.
- Workflow tests cover idempotent enqueue, successful worker delivery and preservation of pending messages when SMTP is not configured.

Production operations: configure SMTP credentials in the deployment secret store and schedule the worker (for example every minute) only after SMTP acceptance. The web request never waits on SMTP delivery. CI and real SMTP delivery remain unvalidated until runners and deployment credentials are available.


## CI runner allocation update after email outbox commit (29 November 2026)

Migration 0016 and its acceptance checks are committed. The latest workflow must execute on a real GitHub-hosted runner before this release gate can be considered passed. The SMTP worker is intentionally opt-in: absent SMTP settings leave the queue pending and do not lose transactional messages.


## Transactional email operations completion update (29 November 2026)

Additional operational work committed:
- Hostinger Compose runs an isolated `mail-worker` every 60 seconds, with SMTP variables escaped for container-time evaluation and outbound network access. It stays quiet while SMTP is not configured.
- Production startup and preflight require the canonical HTTPS `PUBLIC_BASE_URL`, preventing transaction links from being built from an untrusted request Host header.
- Admin control center links to `/admin/email-outbox`, where administrators can inspect delivery status/recipient/attempt counts without exposing message bodies, and manually retry dead-letter records with an audit entry.
- README and Indonesian deployment runbook distinguish implemented Midtrans/outbox code from services that still require merchant/SMTP credentials and acceptance.
- Workflow coverage includes idempotent enqueue, worker delivery, SMTP-disabled queue preservation, and dead-letter inspection/retry.

Current release status remains **NO-GO** until CI runners allocate successfully, all tests and migration checks execute, staging acceptance is completed, and production secrets/infrastructure are configured. No Hostinger VPS has been provisioned or deployed from these repository changes.


## Spare-part inventory lifecycle (29 November 2026)

Committed to `main`:
- Migration `0017_spare_part_inventory_reservations` adds an optional listing reference to each supplier quote line and a reservation ledger. Existing quotes and listings remain intact.
- Supplier quote form can associate each spare-part quote line with one of its own published spare-part listings. The association is optional for made-to-order or externally sourced goods.
- Buyer award locks selected listing rows in stable ID order, aggregates quantities when multiple quote lines use the same listing, validates company/category/type/status and live stock, and decrements available stock in the same transaction as order creation.
- Cancellation returns reserved stock exactly once and records a release event. Buyer-confirmed completion marks reservations consumed; stock is not restored.
- Order workspace shows the linked listing, quantity and reservation state.
- Workflow tests cover award reservation, cancellation release, insufficient-stock rejection, and consumption after a paid order is completed. PostgreSQL schema acceptance now expects migration 0017 and the inventory ledger/indexes.

This inventory reservation is for stock-linked spare-part quote lines only. Equipment/rental capacity continues to use the separate rental booking workflow. CI still must execute all migration and test suites before release.


## Marketplace-to-RFQ conversion (29 November 2026)

- Buyer marketplace cards for equipment, dump trucks and spare parts now include a direct **Minta penawaran** action.
- The buyer RFQ form validates the selected listing is still published and belongs to a verified supplier, then pre-fills title, category, item description and general specification. Buyer reviews/edits the quantity and final text before submitting.
- Rental listings retain their separate date-based booking flow; this RFQ shortcut is not shown for rentals.
- Added workflow coverage for spare-part marketplace CTA and prefilled RFQ content.

The RFQ remains buyer-authored and supplier eligibility/category/province checks still apply. No direct checkout or automatic charge is triggered by this shortcut.


## Latest GitHub Actions status (29 November 2026)

Workflow run [46237855037](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46237855037), commit `e69a325a387f6a4ccc6933b5b53bcfefbdf2dd33`, was retried (attempt 2). Python 3.11 and Python 3.12 jobs again ended with `runner_id=0` and zero steps. No code compilation, migration, schema check, or pytest command was executed. This remains a GitHub-hosted runner allocation/service issue; it is not evidence that the new spare-part, email, or Midtrans tests passed or failed.


## Spare-part reservation expiry (29 November 2026)

- Migration `0018_spare_part_reservation_expiry` adds a nullable expiry timestamp, preserving all existing reservation rows.
- New stock-linked awarded orders reserve inventory for 24 hours. If the order remains in `created` or `supplier_confirmed` and has no submitted/verified payment, the Hostinger worker automatically cancels it, restores the stock once, writes an audit event, and notifies both companies in-app and by email outbox.
- A submitted manual/Midtrans payment or verified payment prevents automatic cancellation while payment review/reconciliation is active. If a submitted payment is rejected later, the next worker cycle can release the expired reservation.
- Workflow tests cover automatic release and protection of orders with pending payment. PostgreSQL schema gate now expects migration 0018 and the expiry index.


## CI after reservation-expiry implementation (29 November 2026)

The workflow for the revision containing migration 0018 and the automatic stock-expiry worker was run as [46238049508](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46238049508). Its retry attempt 2 again ended before runner allocation for both Python versions (`runner_id=0`, zero steps). Therefore migration 0018, the stock expiry tests, and the full regression suite remain unexecuted by GitHub Actions. Keep release status NO-GO until an actual runner executes all jobs successfully.


## Supplier spare-part inventory control (29 November 2026)

Committed to `main`:
- Migration `0019_inventory_adjustment_ledger` creates an append-only stock-adjustment record with before/delta/after quantities, supplier company, actor, reason and timestamp. Existing listing stock is not rewritten by the migration.
- Supplier workspace now has `/supplier/inventory`, showing each company's own spare-part stock, low-stock indication (5 units or fewer), and the latest 50 adjustment records.
- Authorized supplier owner/admin/procurement members can post positive stock receipts or negative corrections. The listing row is locked before validation and update; negative final stock, zero changes, oversized deltas, invalid reasons, unverified suppliers and cross-company listing IDs are rejected.
- Every accepted adjustment writes the inventory ledger and platform audit event in the same database transaction.
- Workflow tests cover successful receipt, negative-stock rejection and cross-tenant denial. PostgreSQL schema gate now requires migration 0019 and its indexes.

Validation remains pending: GitHub Actions must execute the new tests and migration gate on a real runner. Inventory adjustment does not bypass order reservations; suppliers should reconcile physical stock and open reservations before recording a correction. Release status remains NO-GO until CI and staging acceptance pass.


## CI observation for inventory ledger revision (29 November 2026)

Workflow run [46238997666](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46238997666) for the revision adding migration 0019 ended in failure with both matrix jobs reporting zero executed steps. The failed jobs were re-queued once; this is not a passing test result. The supplier inventory workflow tests and PostgreSQL migration gate remain unexecuted until GitHub allocates runners and reports actual steps.


## Buyer rental availability search (29 November 2026)

- Added `/marketplace/rental-availability` with keyword, province, date-range (maximum 90 days), and requested-unit filters.
- Availability is the minimum units available throughout the requested period, calculated by finding the peak daily overlap of confirmed bookings. Pending requests are not counted as reservations, consistent with supplier booking workflow.
- Results show available capacity and prevent a buyer from submitting a request from the search result when the requested quantity is not available. Supplier confirmation remains the authoritative capacity check and locks the listing row before confirming.
- Added workflow tests for peak confirmed occupancy, pending-request exclusion, and invalid/excessive date ranges.

Validation remains pending until CI executes the full test suite on allocated runners; no release or production readiness is implied by code commits alone.


## CI status for buyer rental availability work (29 November 2026)

Workflow run [46239542305](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46239542305) for this revision again ended before any job step executed: both Python matrix jobs have no recorded steps. The rental availability workflow tests and complete regression suite therefore remain unexecuted. Treat this as runner allocation/infrastructure failure, not a successful test result or a code-level test failure.


## Supplier-initiated rental cancellation (29 November 2026)

- Supplier Owner/Admin/Procurement can cancel a confirmed rental booking only before the start date and before unit handover.
- A cancellation reason is mandatory, stored in the supplier note, included in the buyer notification, and captured in an audit event.
- The action uses the same listing-first and booking-second row-lock order as the rental decision workflow; cancelled bookings no longer count against date availability.
- The supplier rental workspace only displays the cancellation form while the booking is eligible. Existing buyer cancellation behavior is unchanged.
- Added regression tests for successful cancellation, buyer notification/audit record, and rejection after handover.

Validation is pending execution on a real CI runner and PostgreSQL staging; no release-readiness claim is made.

## Dispute discussion workflow (29 November 2026)

- Added the dispute_message table through migration 0020_dispute_messages, preserving all existing disputes and order data.
- Buyer/supplier participants and AlatHub admins can post messages to an active dispute. Non-admin users must belong to the buyer or supplier company on the parent order and hold an allowed company role.
- Message creation locks the parent order before the dispute row, rejects closed disputes, validates non-empty platform-safe text (maximum 3,000 characters), writes an audit event, and notifies the other company plus admins.
- Buyer/supplier dispute view now renders the complete discussion thread; admin dispute queue renders messages and provides an admin reply action.
- Added workflow coverage for buyer/supplier/admin discussion, audit entries, and rejection of messages after resolution. PostgreSQL schema acceptance now requires the new table and indexes.
- Existing disputes are retained with an empty discussion history; no backfill or destructive data migration is needed.

Validation remains pending actual CI runner execution and PostgreSQL staging. The new workflow is not yet certified for production.
CI retry for dispute discussion revision

- Latest workflow run `46240995364` initially completed before job steps were recorded (both Python jobs had `steps: null`). Failed jobs were explicitly re-queued for retry at 2026-11-29 08:06 UTC.
- The retry also completed immediately with failure and no recorded job steps (`steps: null` for both Python matrix jobs). This confirms the runner allocation/infrastructure issue remains; no migration or workflow test code was executed, so test status remains unverified.

## Revisi data pengiriman (29 November 2026)

- Supplier Owner/Admin/Procurement/Staff dapat memperbarui ekspedisi, nomor surat jalan/referensi, dan estimasi tiba selama pengiriman masih disiapkan atau dalam perjalanan.
- Perubahan wajib memiliki alasan; data kontak eksternal ditolak. Setelah barang ditandai tiba atau buyer mencatat penerimaan, detail pengiriman dikunci.
- Perubahan menggunakan penguncian parent order lalu delivery, menulis event append-only dan audit log, serta mengirim notifikasi buyer.
- Halaman pengiriman menyediakan form revisi hanya pada status yang memenuhi syarat. Regression test menutup perubahan sah, penolakan referensi kontak, event/audit, dan alur penerimaan yang telah ada.
- Migrasi tidak diperlukan karena menggunakan tabel event dan audit yang sudah tersedia. Validasi tetap menunggu runner CI yang benar-benar mengeksekusi suite dan PostgreSQL staging.


## Bukti pengiriman dan penerimaan privat (29 November 2026)

- Supplier dapat mengunggah bukti dispatch dan barang tiba; buyer dapat mengunggah bukti penerimaan setelah mencatat hasil goods receipt.
- Mendukung JPG/JPEG, PNG, dan PDF dengan batas 10 MB, pemeriksaan signature file, serta ClamAV fail-closed pada production.
- File disimpan melalui private storage S3-compatible atau direktori lokal development; tidak ada public object URL.
- Unduhan hanya untuk anggota perusahaan buyer/supplier pada order terkait atau admin, memakai attachment disposition, nosniff, CSP sandbox, dan no-store.
- Setiap unggahan tercatat sebagai event append-only, audit log, dan notifikasi ke perusahaan lawan transaksi.
- Migration 0021 menambahkan metadata bukti dan constraints tanpa mengubah order atau file lama. Validasi otomatis menunggu CI runner yang menjalankan langkah test dan PostgreSQL schema.


## Periode tarif rental harian, mingguan, dan bulanan (29 November 2026)

- Supplier kini dapat menawarkan tarif harian, mingguan (7 hari), atau bulanan (30 hari) pada saat mengonfirmasi permintaan rental.
- Periode parsial dibulatkan ke atas; estimasi buyer menampilkan durasi aktual, jumlah periode tagih, tarif dasar, mobilisasi, dan demobilisasi. Booking lama tetap kompatibel dengan default harian.
- Notifikasi konfirmasi dan halaman supplier/buyer menampilkan unit periode tarif yang sama. Migration 0022 menambahkan kolom dengan default daily dan check constraint; booking lama tetap memakai tarif harian.
- Regression test mengubah skenario enam hari menjadi tarif mingguan dan memeriksa estimasi satu periode untuk dua unit. Validasi penuh tetap menunggu CI runner dan PostgreSQL staging yang benar-benar mengeksekusi test.


## Alasan pembatalan rental oleh buyer (29 November 2026)

- Buyer Owner/Admin/Procurement wajib mengisi alasan sebelum membatalkan permintaan atau booking rental yang belum dimulai.
- Alasan disimpan pada booking, dicatat dalam audit event, dikirim ke supplier melalui notifikasi, dan terlihat pada workspace kedua pihak. Permintaan pembatalan tanpa alasan ditolak.
- Migration 0023 menambah kolom nullable secara backward-compatible melalui default string kosong; booking lama dan data existing tetap dipertahankan.
- Regression test mencakup validasi alasan wajib, status cancelled, audit, notifikasi supplier, dan tampilan alasan pada workspace supplier. Validasi penuh tetap menunggu runner CI dan PostgreSQL staging yang benar-benar menjalankan suite.


## Bukti serah-terima, kondisi, dan pengembalian rental (29 November 2026)

- Supplier dapat melampirkan bukti privat setelah mencatat serah-terima dan bukti kondisi saat pengembalian; buyer dapat mengunggah bukti kondisi unit selama masa sewa.
- Unggahan mendukung JPG/JPEG, PNG, dan PDF hingga 10 MB, pemeriksaan signature file, serta pemindaian malware fail-closed sesuai konfigurasi lingkungan.
- File disimpan pada private storage tanpa URL publik. Hanya anggota perusahaan buyer/supplier pada booking terkait dan admin yang dapat mengunduhnya.
- Setiap unggahan menulis audit log dan notifikasi ke perusahaan lawan transaksi. Bukti ditampilkan pada kedua workspace rental.
- Migration 0024 menambahkan metadata bukti rental dan constraints tanpa mengubah booking atau data existing. Regression test mencakup file palsu, unggahan sah, unduhan privat, audit, notifikasi, dan penolakan outsider.
- Acceptance penuh tetap menunggu CI runner yang menjalankan seluruh langkah dan PostgreSQL staging; belum ada klaim kelulusan produksi.


## CI runner retry setelah bukti rental (29 November 2026)

- Commit terbaru saat audit: `45d8a8d4c03de630116dfdb2704286d08688bf4e`.
- Workflow run `46248449566` telah dicoba ulang melalui GitHub Actions; kedua job Python 3.11 dan 3.12 kembali selesai dengan failure sebelum langkah pertama dicatat (`steps: null`).
- Tidak ada bukti bahwa compile, pytest, atau migrasi benar-benar dijalankan. Status pengujian tetap **UNVERIFIED**, bukan PASS dan bukan kegagalan test aplikasi.
- Rental evidence migration 0024 dan seluruh perubahan terkait telah masuk ke `main`; perlu validasi ulang saat runner tersedia dan pada PostgreSQL staging.


## Halaman detail listing publik dan penguatan akses bukti rental (29 November 2026)

- Setiap listing marketplace kini memiliki URL detail permanen yang dapat dibagikan, dengan deskripsi, kategori, merek/model, lokasi, kondisi, stok, harga indikatif, foto privat, profil supplier, dan CTA sesuai tipe listing.
- Detail hanya menampilkan listing berstatus published milik perusahaan terverifikasi. Buyer terverifikasi dapat langsung menuju RFQ atau mengajukan rental dari halaman detail; pengunjung anonim diarahkan untuk masuk.
- Regression test mencakup detail listing yang sah, CTA buyer, dan penolakan listing dari perusahaan pending.
- Penguatan keamanan bukti rental: tenant diverifikasi sebelum row lock untuk menghindari cross-tenant lock contention; unduhan dibatasi eksplisit ke role buyer/supplier perusahaan yang bertransaksi atau admin platform.
- Regression test bukti rental kini juga mencakup unggahan bukti pengembalian setelah booking selesai.
- Validasi test masih menunggu CI runner menjalankan job dan hasil PostgreSQL; tidak ada klaim test lulus.


## SEO publik, robots, dan sitemap (29 November 2026)

- Halaman publik kini menyertakan meta description, Open Graph dasar, canonical URL berbasis `PUBLIC_BASE_URL`, dan arahan robots. Halaman akun/transaksi nonpublik menggunakan `noindex,nofollow`.
- `/robots.txt` membatasi crawling pada rute admin, dashboard, pesanan, pembayaran, rental privat, dan workspace perusahaan.
- `/sitemap.xml` memuat beranda, marketplace, pencarian ketersediaan rental, serta maksimal 5.000 detail listing yang published dari perusahaan verified. Listing pending/unpublished tidak masuk sitemap.
- Regression test memeriksa canonical host, robots rules, metadata, dan eksklusi listing perusahaan pending.
- SEO metadata belum menggantikan kebutuhan domain produksi, Google Search Console, konten unik, performa web, dan audit aksesibilitas saat staging.


## CI status setelah SEO dan halaman detail listing (29 November 2026)

- HEAD release work: `f50e213e422d13989587358d395e8ffc281339de`.
- Workflow run `46249072185` untuk HEAD tersebut gagal sebelum runner menjalankan job; kedua matrix job Python 3.11/3.12 memiliki `steps: null`.
- Failed jobs telah diminta untuk dijalankan ulang. Hasil retry harus diperiksa kembali; status aplikasi dan migration test tetap **UNVERIFIED** hingga ada step log nyata.


## Payment security follow-up — 29 November 2026

The earlier Midtrans integration summary above has been further hardened and the current source now includes:

- Manual bank-transfer review requires a private `Bukti transfer` document uploaded by the buyer company to the same order. The server enforces this independently of the admin UI.
- Midtrans checkout persists the payment attempt and deterministic provider order ID before network I/O. Retry reuses the same payment ID/idempotency key after timeout. A nullable provider ID is used before assignment to avoid collision on the unique provider-order index; legacy `pending` attempts are repaired on retry.
- Webhook processing requires SHA-512 signature verification, canonical status API lookup, exact order/amount match, IDR currency, matching status code and mandatory matching transaction status; supplied fraud status must match too.
- Snap redirect URL must use the exact host for the configured sandbox/production environment, HTTPS, standard port, no userinfo/fragment, and provider response must be a JSON object with a non-empty token. Status lookup must return the requested provider order ID.
- Regression tests cover missing manual proof, provider timeout retry reuse, stale/mismatched webhook status, invalid environment/port/userinfo/fragment redirects, and malformed provider JSON.

Key implementation/test commits: `4f3b9db`, `02d71c6`, `5cb06a2`, `51ee45e`, `6d7f676`, `169afce`, `c541c96`, `728c5d8`, `83bc431`.

**Validation:** these tests are committed but have not executed because GitHub Actions still fails before runner allocation. Latest checked workflow run is [46253128634](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46253128634), with both matrix jobs returning no steps/logs. The runner blocker is tracked in [issue #3](https://github.com/agusbudiantoerp-web/Alat-Hub/issues/3). Do not mark payment acceptance or production readiness complete.

Current source HEAD at this tracker update: `9ebca9d3f3c515d1687cd27682dbca33cf3ccc16`.


## Hostinger preflight consistency update — 29 November 2026

- The Hostinger preflight previously required `OBJECT_STORAGE_ENDPOINT_URL` and `OBJECT_STORAGE_REGION`, although the application and deployment docs support the standard AWS S3 endpoint and default region without those values.
- Preflight now requires the bucket and least-privilege access credentials, treats custom endpoint/region as optional, and rejects a supplied custom endpoint unless it uses HTTPS.
- Hostinger deployment notes now reflect current Midtrans source integration and the external merchant/sandbox activation prerequisites.
- Commits: `a69890d` (preflight optional endpoint/region), `1be7e84` (HTTPS validation), `2960fb1` (Hostinger notes), `ecf7fcb` (Indonesian runbook).
- Workflow run [46253301754](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46253301754) on HEAD `1be7e84d3598f52ddcc2e65c3cb0542f019003c9` again failed before runner steps/logs. No shell, migration, or pytest validation was produced.

The Hostinger VPS scaffold is still not deployed. The preflight checks configuration and Compose syntax only; it cannot verify S3 credentials, DNS/TLS, Midtrans merchant status, migrations, backup/restore, or staging acceptance.


### Final payment adapter review — 29 November 2026

- Re-read the committed adapter and regression suite after the provider hardening changes.
- Corrected a case-sensitive assertion in the malformed-provider-response test so it matches the actual user-facing exception text.
- Source/test commit: `e0b1732c21c43dd4c3833e4503a01043c032a6ec`.
- Workflow [46253359964](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46253359964) on this exact HEAD again failed before any step/log evidence for both Python versions. This does not show the test failed; it shows test execution remains unverified.

### SMTP configuration header safety — 29 November 2026

- Both invitation email and queued transactional email now validate the configured `SMTP_FROM` header before constructing or sending a message.
- Rejects blank, oversized, CR, or LF sender values with a sanitized application error; protects against configuration-driven header injection in addition to user-supplied field validation.
- Regression tests added for both email paths using actual CR/LF characters.
- Commits: `8a576b62cbd35a023e5008a24b0b6889fa75bd12`, `6c42bab7d9ffbca50249dcff71e6c18e7b3968c3`, `b3e7514310179602329df4576b8aed6cc8f4cb0b`.
- Local test execution remains unavailable in this session; CI runner allocation must be resolved before results can be reported.


### Re-run of latest CI attempt — 29 November 2026

- Manually re-ran failed jobs in workflow [46254228924](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46254228924), attempt 2, on tracker HEAD `a43325f553d728549aa7d5cf24d825f1d75ccfba`.
- Both Python 3.11 and 3.12 jobs again ended as failures with `steps=null` and `logs_url=null`; GitHub supplied no runner step or test output.
- This remains an infrastructure/runner evidence gap, not a reported pytest assertion failure. The test suite and PostgreSQL migration remain unverified until a runner produces logs.


## Security follow-up — local private-file symlink defense (29 November 2026)

- Local private storage now rejects a configured storage directory that is itself a symbolic link or is not a directory, and resets directory permissions to owner-only.
- Read and delete operations reject symbolic-link objects; this prevents a private-file key from being used to read or unlink a target outside the private storage directory.
- Regression tests cover a symlinked storage directory and a symlinked object during read/delete.
- Commits: `bca1a7e` (implementation), `320dbfb` (regression tests).
- Latest workflow run checked after the previous tracker update: `46254589150`, commit `39d574d`. Both Python 3.11 and 3.12 jobs report failure with `steps=null` and no runner logs. This still does not represent a test assertion or migration failure; runner execution remains unverified.
- Test execution for this new regression remains pending until CI runner allocation or a local/staging run is available.


### Follow-up hardening of local storage I/O (29 November 2026)

- Linux production path now anchors private file create/read/delete operations to an opened directory descriptor and uses `O_NOFOLLOW` / no-follow metadata checks for the final directory and object, reducing symbolic-link check/use races.
- Added a Windows development fallback because the local project is developed on Windows and Windows does not support the same `dir_fd` operations. The Windows fallback retains path and symlink checks; the stronger descriptor-based protection is for the Linux VPS target.
- Commit sequence: `78a2e98`, `3ace8ec`, `2e4e664`.
- CI remains unavailable for execution: latest observed runs for these commits completed as failure before runner steps/logs. No tests are represented as passed.


### SMTP sender validation consistency — 29 November 2026

- Re-audit found the transactional outbox sender path still read `SMTP_FROM` directly, despite invitation email using the shared sender validator. This could bypass the CR/LF and length checks or surface a generic header exception.
- Transactional email now calls `_configured_sender()` as well; regression coverage uses CRLF injection for the outbox path.
- Commits: `22e6f2ec209a626f496565ed0e967f415ccf29f8` (implementation), `65fcce07870c543dea5a3e9483060bfd49c4eec1` (test).
- This is a source-level correction; CI runner/test execution remains unverified until GitHub provides runner steps and logs.


### Email outbox concurrent idempotency — 29 November 2026

- Both company and administrator email enqueue paths now share `_enqueue_email_once`.
- The helper checks the idempotency key and inserts within a database savepoint. If a concurrent transaction wins the unique-key race, only the savepoint is rolled back; the surrounding order/notification transaction remains usable.
- Added a regression test simulating the existence-check race and asserting the caller can still commit its unrelated audit record.
- Commits: `fc456b0` (implementation), `faa08c7` (regression test).
- Runtime verification remains pending; GitHub Actions runner availability is being monitored.


### Private commercial read access follow-up — 29 November 2026

- Closed an authorization gap on RFQ conversation GET: active company membership is now checked before any private negotiation messages or eligible-supplier context is returned.
- Supplier commission invoice access now rejects inactive company members while preserving administrator access and supplier-company scoping.
- Added a regression assertion that revoking membership after login blocks RFQ message history.
- Commits: `aabff3a` (application authorization), `1417289` (regression test). Tests have not yet executed; GitHub Actions runner evidence remains the release blocker.


### Tenant dashboard and team access follow-up — 29 November 2026

- Applied the active-membership check centrally in `role_required`, covering role-scoped supplier/buyer workspaces such as rental and listing views. Dashboard and company-team routes now check membership explicitly as well.
- Added a regression test for a logged-in buyer whose membership is deactivated before requesting dashboard and team pages.
- Commits: `647ed6d` (authorization), `39c384e` (regression test). CI still has no runner step/log evidence; tests remain unverified.


### Suspended-member test validity correction — 29 November 2026

- The multi-endpoint private order/evidence regression now establishes a valid authenticated session first, asserts login success, then disables company membership and tests the protected reads. This avoids a false-positive/false-negative caused by the login endpoint already rejecting inactive accounts.
- Commit: `f0caf17`. The test has not been executed yet because Actions still returns failures with no runner steps/logs.


### Delivery evidence and notification access follow-up — 29 November 2026

- Added active-membership enforcement to delivery-evidence upload before file processing. A stale authenticated session cannot add delivery proof after its company membership is revoked.
- Added the same guard to notification listing and read-state endpoints, while preserving logout access.
- Extended tests for delivery upload (403), notification listing (403), and mark-all-read (403) after membership revocation.
- Commits: `4449c13` (application), `afc28c3` (tests). Runtime verification is still blocked by GitHub Actions runs that terminate without step/log data.

### Financial lifecycle audit and Hostinger scheduled jobs — 29 November 2026

- Reviewed payment, refund, commission, order lifecycle, spare-part reservation and expiry-worker source paths plus existing regression coverage.
- Confirmed source-level safeguards: one active submitted/verified payment per order; invoice-amount checks; private buyer transfer proof for manual verification; canonical Midtrans status reconciliation; bounded/unique refund records; full-refund requirement before cancelling an order with verified funds; partial-refund execution freeze; inventory reservation release on cancellation and consumption on completion.
- Confirmed the 24-hour stock expiry CLI deliberately skips orders with submitted or verified payments. Added explicit Hostinger cron instructions for this job (every five minutes) and transactional email outbox processing (every minute) to `deploy/HOSTINGER_VPS_DEPLOYMENT_ID.md` and `docs/DEPLOYMENT_RUNBOOK_ID.md`.
- No automatic refund transfer, escrow, or supplier payout exists. Commission treatment after refunds remains an unresolved business-policy decision; no automatic waiver/proration was introduced.
- Documentation commits: `83b1e8b` (Hostinger scheduled jobs), `1a6e8e5` (Indonesian runbook), `b3fcad3` (release readiness).

### GitHub Actions retry observation — 29 November 2026

- Re-ran failed jobs for workflow run `46264087943` on source HEAD `7ca3943be381f9349b10c686ecdb030014e0e042` (attempt 2).
- Python 3.11 and Python 3.12 jobs again completed as failures with `steps: null` and `logs_url: null`. No migration, compile, SQLite, or PostgreSQL test step was executed or reported.
- This is still a runner-allocation/evidence blocker, not a known failing test assertion. Do not mark tests as passed; keep production NO-GO pending real CI execution and staging acceptance.

### Private listing-photo stale-session authorization — 29 November 2026

- Audit found private photos for unpublished/paused listings could still be read by a deactivated supplier member whose login session remained active. Public photos for published listings at verified companies remain public by design.
- Hardened `GET /listing-photos/<photo_id>`: private owner access now requires supplier role, matching company and active membership; admin access remains separate.
- Added regression tests for membership revocation after login and preservation of anonymous access to public listing photos.
- Commits: `d417ae2` (application), `d733cd3` (tests), `349b37c` (release readiness). Runtime execution remains pending CI runner allocation.

### Latest CI retry after private-photo fix — 29 November 2026

- Latest source HEAD at the time of inspection: `4b6104127b6351cb4a68916d78c26db97156532e`. Workflow run `46265529989` completed with both Python matrix jobs failing before step creation (`steps: null`, `logs_url: null`). Failed jobs were re-run once (attempt 2) to distinguish a transient allocation issue; no passing test evidence is available yet.
- Production remains NO-GO. Continue application source review, but do not close the test gate until the runner actually executes migrations, compile checks, SQLite tests, and PostgreSQL tests.


### Company administrator privilege boundary — 29 November 2026

- Closed a privilege-escalation path in company invitations: company admins may invite operational roles (procurement, finance, staff), but only the company owner may grant another company-admin role.
- The invitation form now hides the Admin option from company admins, and the POST route independently enforces the owner-only rule (UI restrictions are not treated as authorization).
- Added regression coverage that creates an owner, invites/accepts a company admin, then verifies the admin receives HTTP 403 and cannot create a peer-admin invitation.
- Source and regression test have been committed. Test execution remains unverified until GitHub Actions runs actual steps.


### Legacy invitation privilege revalidation — 29 November 2026

- Hardened invitation acceptance as well as invitation creation: a pending Admin invitation created by a company Admin under older rules is now revoked at acceptance and cannot create a privileged account. Only an Owner-originated Admin invitation remains acceptable.
- Added a regression test that seeds a legacy pending invitation from an Admin, attempts acceptance, and asserts HTTP 404, revoked status, no user creation, and an audit event.
- Runtime execution remains pending because GitHub Actions runner jobs have been failing before any steps are initialized.


### Rental capacity and lifecycle audit — 30 November 2026

- Re-inspected rental request, supplier confirmation/rejection, buyer/supplier cancellation, handover/completion, and availability calculation in the current main branch.
- Source review confirms confirmation serializes on the listing row with PostgreSQL `FOR UPDATE`, re-reads the booking under lock, and uses an inclusive-date sweep-line peak occupancy calculation before confirming. Availability reports peak concurrent occupancy over the requested date range; pending requests do not reserve stock by design.
- Buyer cancellation takes the same listing lock before changing a confirmed booking to cancelled. Supplier cancellation is restricted to confirmed bookings before start and before handover. No capacity race or incorrect aggregate was established in this review, so no speculative code change was made.
- Latest Actions run `46266681474` has both matrix jobs fail before runner initialization: `steps: []`, `runner_id: 0`, empty runner identity, and no logs URL. This is GitHub runner provisioning/startup evidence, not a test assertion result. Migration, compile, SQLite, and PostgreSQL tests remain unexecuted; production remains NO-GO until real CI/staging evidence exists.


### Order-document and private-storage security review — 30 November 2026

- Reviewed order/delivery/rental evidence downloads and private storage implementation against tenant authorization, object-name validation, cache controls, MIME handling, and filesystem race protections.
- Order-document downloads are scoped to the authorized parent order and matching document ID; participant membership is checked before file retrieval. Existing regression tests assert outsider denial, authenticated private/no-store response headers, nosniff/frame denial, malformed upload rejection, and cleanup after failed metadata commit.
- Delivery and rental evidence downloads likewise enforce participant/active-membership access and private response headers. The global authenticated-response policy adds no-store/private cache controls.
- Private storage restricts generated object keys to a fixed 48-hex filename plus allowed extension; local Linux operations use directory descriptors and no-follow flags, reject symlinks/non-regular files, and create files with restrictive permissions. S3 objects are private API reads/writes and use server-side AES256 encryption.
- No exploitable access or path traversal gap was established in this pass; no code change was made. The related automated tests are present but remain unexecuted because GitHub Actions jobs still terminate before runner initialization. Production remains NO-GO pending actual CI and staging evidence.


### RFQ → quote → order → payment → fulfillment audit — 30 November 2026

- Reviewed supplier quote submission/revision and buyer award under the shared RFQ row lock. Quote uniqueness per supplier/RFQ and order uniqueness per RFQ/quote are database-enforced; award rechecks buyer/supplier verification, quote expiry, linked spare-part ownership/category/publication, and stock under deterministic listing locks before creating inventory reservations and immutable invoice/commission snapshots.
- Reviewed payment initiation, manual admin verification, Midtrans webhook reconciliation, refund recording, and order lifecycle transitions. One active submitted/verified payment per order is enforced by a partial unique index in PostgreSQL and SQLite; normalized payment references and provider transaction IDs are unique. Admin review and webhook processing lock the parent order before the payment row; webhook uses signature verification, canonical provider status, amount/currency matching, and an idempotent event ledger.
- Fulfillment transitions require verified payment before work/completion; completion is blocked by active disputes or any refund record. Cancellation with verified payment requires the full amount to be recorded as refunded; submitted payments block cancellation. Spare-part reservations are released on cancellation and consumed on completion.
- This pass found no concrete RFQ/quote/order/payment state or tenant-authorization defect warranting a speculative patch. This is a source-level review only, not runtime validation. Current Actions run 46316681841 completed failure with both matrix jobs lacking initialized steps/runner metadata; migration, compile, SQLite, and PostgreSQL tests still have no execution evidence. Production remains NO-GO pending functioning CI and staging acceptance.


### Private upload, malware scanning, and storage/DB failure audit — 30 November 2026

- Cross-checked all four upload persistence paths in `app.py`: rental evidence, listing photos, order documents, and delivery evidence. All call the ClamAV INSTREAM adapter before storage; malware verdict rejects with 400, scanner unavailable/invalid response rejects with 503. Upload limits are enforced while reading bounded streams, and allowed extensions are checked against file signatures.
- Each upload creates a cryptographically random storage key. For the three transactional evidence/document paths, object writes are compensated by deleting the attempted object after SQL rollback; listing photo batches track stored keys and remove them after a failed batch. Cleanup failures are logged for operational follow-up rather than silently ignored.
- Rechecked production Docker configuration: production mode is explicit, ClamAV is an internal service, private upload volume is persistent, and web/database/cache/scanner networks are not exposed directly to the public edge. Caddy is the public HTTP(S) entry point. The deployment runbook still requires secrets outside Git, scanner EICAR acceptance, storage isolation, migration review, backup/restore, and staged smoke tests.
- Source review found no concrete upload scanning or transaction-compensation defect requiring an unverified patch. Residual operational risk: a failed compensation can leave an orphaned private object; logs alert operators, but a scheduled reconciliation/garbage-collection job is not yet evidenced as implemented. Do not delete unreferenced objects automatically until a safe grace-period and storage inventory policy are defined.
- CI remains a blocker: current rerun attempt failed with no job steps/runner execution, so these conclusions are static source review only. Production remains NO-GO until CI and staging gates are actually passed.


### CI runner requeue — 30 November 2026

- Requested GitHub's failed-job rerun for workflow run [46317850214](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46317850214) on reviewed commit `fc396e58dbb342271e18100b182c25d1c1599359`. The API accepted the rerun; both Python 3.11 and 3.12 matrix jobs are currently queued (attempt 2).
- This is a queued retry, not a pass. Wait for jobs to acquire runners and execute the workflow's migration, PostgreSQL schema, compile, SQLite, and PostgreSQL test steps. Do not change CI to skip those checks or infer test results from queue status.


### Dispute lifecycle and participant messaging audit — 30 November 2026

- Reviewed dispute creation, participant message posting, admin queue, admin status resolution, order completion/cancellation interactions, and notification routing in `app.py`.
- Dispute creation and admin resolution serialize through the parent Order before changing dispute state. Message writes lock the Order then the Dispute; company participants are restricted to the buyer/supplier companies and permitted active company roles. Admin messages are separately attributed, and notifications are sent to the opposing company/admin queue without including message bodies in notification text.
- Closed disputes reject further message writes; resolution/rejection requires a non-empty admin note; status changes are audit-logged. Completion is blocked while an order has an open or under-review dispute. Admin queue is role-guarded and limits the active queue to 300 records; admin views can access dispute details as platform support.
- No concrete tenant-boundary or lifecycle defect was established in this source review; no speculative code change was made. Automated dispute workflow and PostgreSQL locking tests remain unverified until CI jobs actually execute.


### Authentication input bounds — 30 November 2026

- Source review found registration, login, and company-invitation acceptance accepted unbounded password field lengths (subject only to the global request-body cap). Oversized inputs can impose avoidable parsing and password-hash/check work.
- Added a shared 256-character maximum. Registration and invitation acceptance reject longer values before password hashing or account creation; login rejects them before database lookup/password verification. Browser form fields also advertise the same maximum; the server remains authoritative.
- Added three regression tests covering oversized registration, login, and invitation passwords, including assertions that no account is created and the invitation remains pending.
- Changes integrated in commits `7f1befa` (tests) and `7fcaefa` (application). These tests are committed but not yet executed; CI runner availability remains a release blocker.


### Transactional email outbox concurrency and delivery semantics — 30 November 2026

- Reviewed the outbox model, idempotent enqueue path, worker CLI, admin retry route, SMTP adapter, and existing regression tests. The worker re-reads each candidate under a row-level `FOR UPDATE` lock and refreshes the ORM instance before sending; on PostgreSQL this serializes competing workers for the same row, and the second worker observes the committed status before deciding whether to send. The database unique idempotency key protects enqueue races through a nested savepoint.
- Retryable SMTP failures are recorded with exponential backoff and move to `dead` after eight failed attempts. When SMTP is not configured, the worker leaves the row unchanged. Admin retry is restricted to dead rows, resets retry metadata, and writes an audit event.
- Important delivery guarantee: SMTP and the database do not share a distributed transaction. If the SMTP server accepts a message and the worker process dies before the `sent` status commits, a later run may send that message again. The current integration therefore provides durable, retryable **at-least-once** delivery, not exactly-once delivery. Do not describe email delivery as exactly once; use a provider API with idempotency support if duplicate suppression across that crash window becomes a requirement.
- Existing tests cover enqueue idempotency, successful CLI delivery, SMTP-disabled queue retention, admin dead-letter retry, and duplicate-key conflict recovery. They do not yet prove two independent PostgreSQL workers racing on one due row or the SMTP-accepted/DB-commit crash window. Add those as staging/PostgreSQL acceptance tests when a runnable CI/staging environment is available.
- No speculative code change was made: the current row-lock approach is appropriate for the production PostgreSQL backend, while exact-once semantics cannot be guaranteed by an ordinary SMTP send. Static source review only; CI remains unverified and production remains NO-GO.


### Password recovery and session revocation — 30 November 2026

- Added /password-reset and /password-reset/<token> with a generic response to prevent account enumeration, IP rate limits, 30-minute expiry, single-use random tokens, and a new request invalidating previous unused tokens.
- Only the SHA-256 token digest is stored in the database. The raw token is included only in the transactional outbox message. Account lookup/token issuance and token consumption use a consistent User -> PasswordResetToken lock order.
- Password reset enforces the existing 12–256 character rule, records PASSWORD_RESET_COMPLETED, and increments User.auth_version. Flask-Login's user loader rejects older sessions; registration, login, and invitation acceptance stamp the current version. Strong session protection is enabled.
- Added migration 0026_password_reset_tokens, updated PostgreSQL schema acceptance, and added tests for token hash/expiry/single-use, generic unknown-email response, and invalidation of an already authenticated second session.
- Source is integrated, but tests and migration are not yet executed because Actions runner jobs still fail before exposing any steps. SMTP configuration and worker operation remain required for real recovery email delivery. Production remains NO-GO pending CI and staging acceptance.


## Authentication recovery and outbox worker review (30 November 2026)

Reviewed current `main` source at commit `6eb6ec7de932904bd76bdb2a64951bb3b171dca3`:

- Password recovery uses a random URL-safe bearer token; only its SHA-256 digest is persisted. Tokens expire after 30 minutes, are single-use, and a new request invalidates earlier active tokens for that account.
- Recovery requests return the same user-facing response for known and unknown email addresses and are rate-limited. Reset pages disable caching and set `Referrer-Policy: no-referrer`.
- Completing a reset locks the user before the token, increments `auth_version`, consumes the token and invalidates other active reset tokens. The user loader checks the session version, invalidating older browser sessions after password change.
- Password reset input is bounded to 256 characters and has regression coverage for over-limit requests. Migration `0026_password_reset_tokens` adds the token table and session version column; PostgreSQL schema acceptance expects revision 0026.
- The outbox worker reloads each candidate under a row lock and rechecks its status/due time before sending. Concurrent workers therefore serialize on the same message row; the lock is held during SMTP I/O. SMTP's external side effect cannot be made atomic with the database commit, so delivery remains at-least-once and a crash after SMTP acceptance but before commit can cause a duplicate.
- Production startup requires an HTTPS `PUBLIC_BASE_URL`, preventing reset links from being built from an untrusted request Host header in production.

**Validation boundary:** these are source-level findings, not executed acceptance results. GitHub Actions run `46320446853` was manually retried (attempt 3); both Python matrix jobs again terminated with `runner_id=0` and no steps. The latest password-recovery tests, migration 0026, schema acceptance and all other test suites remain unexecuted by that run. Keep production release NO-GO until CI/staging evidence exists.


## Platform-admin / company-owner permission boundary — 30 November 2026

A concrete authorization gap was found during tenant-boundary review. The company-role decorator previously checked only `company_role`. The interactive admin bootstrap creates the platform administrator with the model's default `company_role="owner"`; consequently, a platform administrator could pass company-owner-only routes such as company team invitation management even though the account is not a buyer/supplier tenant member. Invitation acceptance separately rejected an admin inviter, limiting downstream impact, but the route still allowed an invalid privilege path and created unusable invitations.

**Fix integrated into main:**
- `company_role_required` now requires the platform role to be `buyer` or `supplier` before checking the company-level role and active membership.
- Added regression test `test_platform_admin_cannot_use_company_owner_membership_permissions`, which gives a test platform admin the default owner label and verifies invitation creation is rejected with HTTP 403 and no invitation row is written.
- This preserves the separate `role_required("admin")` platform-administration boundary and prevents the default company-role value from becoming an authorization grant.

Commits:
- `ac551bf` — authorization fix.
- `4d57e2f` — regression test.

**Validation:** source and test are committed; regression test has not yet been executed because GitHub Actions runner allocation has repeatedly failed before steps. Continue PostgreSQL and cross-tenant E2E acceptance before production.

## Tenant-private company team read boundary and migration-chain review — 30 November 2026

A follow-up route audit found that `GET /company/team` called the active-membership helper but did not require a buyer/supplier tenant role. That helper intentionally only blocks inactive buyer/supplier memberships; it does not reject a platform administrator. A platform administrator associated with a company could therefore read the tenant's member email addresses, company roles, and pending invitations even though the write routes were already protected by `company_role_required`.

**Fix integrated into main:**
- `company_team` now explicitly requires the platform role to be `buyer` or `supplier` before reading tenant membership and invitation rows.
- Extended `test_platform_admin_cannot_use_company_owner_membership_permissions` to assert that the same platform-admin account receives HTTP 403 from `GET /company/team`, as well as the existing 403 on invitation creation and no invitation row.
- This keeps platform administration on dedicated admin screens and company team data behind the tenant membership boundary.

Commits:
- `2f4f875` — block platform admins from tenant team data.
- `de654e0` — add regression coverage for tenant team read denial.

**Migration-chain review:**
- Reviewed the Alembic revision identifiers and `down_revision` links from baseline `0001_metadata_baseline` through `0026_password_reset_tokens`.
- The 26 revisions form one continuous linear chain with no missing parent, duplicate revision, or parallel head identified in the reviewed files.
- CI is configured to run PostgreSQL `flask db upgrade` twice, inspect the migrated schema/constraints, compile the Python source, and run the application tests on SQLite and PostgreSQL.
- The chain has only been statically inspected; no migration has been executed against a fresh database in this review.

**Validation boundary:** the new authorization fix and regression test are committed but not executed. GitHub Actions run `46323686026` completed with both Python matrix jobs failing before any workflow steps were reported (no steps/logs exposed). This does not establish a code/test failure, but it is not a passing CI result. Production remains NO-GO until the workflow can execute successfully and staging acceptance is completed.


## Participant-workflow tenant identity hardening — 30 November 2026

The route-level audit found that several participant workflows used the lower-level `require_company_role` helper directly rather than the protected `company_role_required` decorator. Because the helper previously checked only the company-role label and active membership, a platform administrator whose account carried a tenant `company_id` and default `owner` label could be treated as a tenant participant in manual workflow paths.

**Fix integrated into main:**
- `require_company_role` now rejects platform roles other than `buyer` and `supplier` before evaluating company-level roles.
- RFQ conversation reads and writes explicitly require a buyer/supplier tenant identity; platform administrators must use the dedicated platform support workflows.
- Order dispute reads and creation now require the matching buyer/supplier role as well as the matching company ID. Platform dispute replies remain available through the separately authorized admin dispute-message route.
- The order-status route now determines buyer/supplier participation using both platform role and company ID. It preserves the explicit platform-admin operational override without mistaking an admin's associated company ID for tenant membership; admin actions continue to notify both companies.
- Expanded `test_platform_admin_cannot_use_company_owner_membership_permissions` to cover team, RFQ conversation, and dispute tenant boundaries.

Commits:
- `3511f04` — enforce tenant identity in participant workflows.
- `a81d5d6` — add platform-admin participant workflow regression coverage.

**Validation:** source and regression coverage are integrated. The new test has not executed. Latest Actions run for the previous change set `fd2769d` failed before exposing workflow steps; check the run for this commit separately. Continue reviewing every manual authorization path and do not treat static review as runtime acceptance.


**CI observation for this change set:** GitHub Actions run `46326657553` for commit `1f4956a` completed as failed. Both Python 3.11 and 3.12 jobs report no workflow steps and no logs URL. The authorization changes and regression assertions are confirmed present on `main`, but none of the CI commands has run in this attempt. Do not interpret this status as a pytest or migration failure; equally, do not mark it as passed.


## Buyer/supplier role-to-tenant alignment — 30 November 2026

A defense-in-depth audit found that several order/RFQ access paths accepted either participant company ID without consistently requiring the matching platform role. A buyer-role account associated with a supplier company (or the reverse, e.g. an inconsistent legacy account) could be mistaken for the other side of a transaction on some read/write paths.

**Fixes integrated into main:**
- RFQ conversation access now treats a buyer as the RFQ buyer only when both `role == buyer` and the buyer company ID match; awarded-supplier eligibility also requires `role == supplier`.
- Order delivery views derive buyer/supplier capabilities from both role and the corresponding order company ID.
- Order detail, invoice, delivery-evidence download, and order-document download now require the correct participant role/company pair (platform-admin support access remains explicit where already intended).
- Order messages, order updates, document uploads, and dispute reads/creation now require the correct buyer or supplier role for the corresponding side of the order.
- Added `test_mismatched_tenant_role_cannot_access_other_side_order_or_rfq`, simulating an account whose tenant company remains supplier but whose platform role has become buyer; it asserts denial on RFQ conversation, order detail, invoice, dispute, and message write paths.

Commits:
- `0432416` — align participant roles and tenant checks across core routes.
- `8fc4e8b` — close remaining cross-role order access paths.
- `cb676b4` — add cross-role tenant boundary regression coverage.

**Validation boundary:** source and regression coverage are committed, but tests have not executed. Latest workflow status must be checked after this commit; previous Actions jobs terminated before exposing any steps/logs. Static source review is not runtime acceptance.


**Additional dispute-channel closure:** the dispute reply endpoint also now requires the matching buyer/company or supplier/company pair for non-admin participants. Its regression case now posts a message from the deliberately mismatched supplier-tenant/buyer-role account and expects 404. Platform-admin dispute replies remain explicitly supported. Commits: `47e2410` (guard) and `9a6f32a` (test).


**Order workspace UX alignment:** the order detail template now mirrors the server-side buyer/supplier role checks for supplier commission visibility, fulfillment update forms, milestone selection, and supplier/buyer status controls. Platform admins no longer see tenant-only update forms merely because their account has a default company-role label. This is a UI consistency hardening; server authorization remains authoritative. Commit: `6eab5a8`.


## Hostinger VPS deployment runbook completion — 30 November 2026

The deployment guide previously led with the Render Blueprint even though the selected target for this project is Hostinger VPS. Updated `docs/DEPLOYMENT_RUNBOOK_ID.md` to make Hostinger Docker Compose the primary path and Render an alternative. The new section documents prerequisites/firewall boundaries, safe `.env` setup and Compose interpolation validation, first deployment, migration/admin bootstrap sequence, smoke test, SHA-pinned update workflow, service monitoring, database backup, private bucket backup/restore expectations, and the prohibition on deleting production volumes. This is documentation completion only; no VPS, DNS, TLS certificate, secrets, bucket, or production database has been provisioned by this change.

Commit: `f67b0b4`.


## Hostinger ClamAV signature-update network path — 30 November 2026

Deployment review found that the ClamAV service was attached only to the Compose `backend` network, which is configured `internal: true`. That isolates the scanner from external network access and can prevent `freshclam` from retrieving current virus definitions. Updated `docker-compose.hostinger.yml` to attach ClamAV to both the private backend network and a dedicated non-internal `egress` network. No host port is published; web-to-scanner traffic remains on the private backend network. Updated the Hostinger runbook to require this topology and prohibit publishing port 3310.

Commits:
- `9979b0c` — add private ClamAV egress network.
- `d805364` — document scanner egress and no-public-port rule.

**Validation:** Compose source was statically reviewed; `docker compose config`, container startup, ClamAV signature refresh, and EICAR acceptance have not been run on a Hostinger VPS. CI still has no allocated runner.


**CI follow-up after Hostinger/ClamAV changes:** run `46329442185` for commit `3313094` completed with both Python 3.11/3.12 jobs failed before any steps or log URL were exposed. The Compose/runbook changes are therefore source-reviewed only; this workflow does not validate YAML parsing or container startup. Production remains NO-GO.


## Warranty workflow tenant revalidation — 30 November 2026

A final pass over order-linked tenant workflows found that the warranty POST path rechecked participant company membership after acquiring the order lock, but did not recompute the buyer/supplier platform-role pairing at that point. It now recalculates both role + company_id identities after the lock, rejects non-participants, and rechecks active company membership before opening or changing a claim.

Regression coverage was extended in test_mismatched_tenant_role_cannot_access_other_side_order_or_rfq to assert that a buyer-role account still associated with the supplier tenant receives HTTP 404 for both warranty GET and POST.

Commits:
- 44bec36 — revalidate warranty tenant role after order lock.
- 7770a5b — cover cross-role warranty access denial.

**Validation boundary:** committed source and test assertions are present on main; pytest has not executed. This is not a CI pass or production acceptance.


## Rental evidence tenant revalidation — 30 November 2026

The rental evidence upload flow now recalculates supplier ownership or buyer participation after acquiring the listing and booking locks. It rejects requests unless the authenticated platform role and company ID match the corresponding side, then rechecks active membership and permitted company roles before accepting evidence. The existing cross-role regression fixture now includes a rental booking and asserts that a supplier-tenant account carrying the buyer platform role receives HTTP 404 when attempting to upload supplier-side rental evidence.

Commits:
- 1462ed4 — revalidate rental evidence tenant after locks.
- efe5742 — cover mismatched role denial for rental evidence.

**Validation boundary:** source and regression assertions are committed; the workflow tests have not executed. Production remains NO-GO pending successful CI and staging acceptance.


## Rental evidence ORM relationship correction — 30 November 2026

Static model inspection found an unrelated, misplaced RentalEvidence relationship declared on InventoryAdjustment using the same back-reference name as the valid RentalBooking.evidence relationship. Removed the erroneous InventoryAdjustment relationship and retained RentalBooking.evidence as the sole owner of the rental evidence collection. This avoids duplicate/conflicting ORM back-reference registration and restores the model boundary: evidence belongs to a rental booking, not an inventory adjustment.

Commit:
- 8e29abe — remove misplaced rental evidence relationship.

The existing rental evidence workflow test renders the buyer booking page after upload, exercising the RentalBooking.evidence collection. That test has not executed in this environment; the correction remains source-reviewed pending CI.


## Order conversation serialization and checkout guidance — 30 November 2026

Order-message writes now lock and refresh the parent Order before checking the authenticated buyer/supplier role + company pair. Recipient routing derives from the validated participant side rather than comparing company IDs alone. The existing conversation workflow test now asserts the persisted sender and recipient company IDs, in addition to platform-only contact filtering and finance-role write denial.

The post-award confirmation message was also corrected: it no longer incorrectly says Midtrans/payment gateway is inactive. It now directs the buyer to Midtrans checkout when enabled or bank-transfer confirmation for admin review, and explicitly states that AlatHub is not escrow and does not automate supplier payouts.

Commits:
- a770073 — serialize order messages and correct checkout guidance.
- 2913599 — assert order chat recipient tenant mapping.

**Validation boundary:** these changes are committed to main; pytest and payment acceptance tests remain unexecuted until GitHub Actions obtains a runner.


## Hostinger Compose configuration quality gate — 30 November 2026

GitHub Actions now validates the Hostinger Docker Compose file before Python setup by copying the non-secret example environment file and running docker compose config --quiet. This catches YAML/interpolation/required-variable errors in the production deployment topology without printing resolved secrets or attempting to connect to infrastructure. The CI job still needs an allocated runner before this new gate or the existing migration/tests can be considered executed.

Commit:
- dde3102 — add Hostinger Compose validation to CI.


## Payment capability documentation reconciliation — 30 November 2026

Removed stale deployment wording that described all payments as manual-only. The Hostinger runbook and production go-live checklist now accurately distinguish Midtrans Snap checkout (integrated in source but blocked from live use until merchant onboarding, production credentials, webhook and sandbox acceptance) from manual bank transfer verification. They also state that refunds/commission settlement are admin-recorded after funds move externally, AlatHub is not escrow, and automatic supplier payout is not provided.

Commits:
- 00ffc8b — align payment runbook with Midtrans Snap implementation.
- a665742 — correct payment capability note in go-live checklist.


The Hostinger environment example also no longer asks operators for MIDTRANS_CLIENT_KEY, which is not consumed by the current server-side Snap redirect flow. Only the server key and mode are required by the adapter.

Commit: da5f040 — remove unused Midtrans client key placeholder.


## Architecture and roadmap payment wording — 30 November 2026

Updated architecture guidance so it no longer implies that the application must not use payment credentials at all: the Midtrans server key is permitted only through deployment secrets and must never be stored in application tables, source control, or logs. The roadmap now describes the actual boundary: Midtrans Snap and manual bank transfer are not escrow; manual transfers require independent admin bank-statement verification, and refund/commission records follow funds handled outside the platform. The roadmap review date is refreshed to 30 November 2026.

Commits:
- d055617 — clarify payment secret and fund custody architecture.
- cc39296 — reconcile roadmap payment limits and review date.


## Rental evidence download tenant regression — 30 November 2026

Extended the cross-role tenant regression fixture with a private RentalEvidence metadata row and an assertion that an account retaining the supplier company ID but carrying the buyer platform role cannot download supplier-side rental evidence. The fixture's captured IDs were corrected to include the new evidence ID.

Commits:
- 4fdc0df — cover cross-role rental evidence download denial.
- 4c9cddc — fix rental evidence regression fixture unpacking.

This test remains unexecuted pending a functioning CI runner.


## Deployment script static checks in CI — 30 November 2026

Extended the quality gate so compileall includes the Python scripts under scripts/ (including post-deploy smoke checks and seed utility), and POSIX shell syntax is checked for scripts/hostinger_preflight.sh and deploy/entrypoint.sh. Together with the Hostinger Compose config validation, this gives the deployment scaffold syntax checks before database migrations and pytest run. These steps remain unexecuted while GitHub Actions jobs fail before runner allocation.

Commit: f1dbe88 — compile deployment scripts in CI.


## Production dependency minimization — 30 November 2026

Removed pytest from the production requirements installed into the Docker image. Added requirements-dev.txt, which includes requirements.txt plus pytest; GitHub Actions now installs this development set and caches both dependency manifests. README local setup/test instructions use requirements-dev.txt, while the production Dockerfile continues to install only requirements.txt. This reduces the production image's unnecessary test-tool surface without changing application runtime dependencies.

Commits:
- 7be197e — remove test runner from production dependencies.
- 691a7b2 — add development and CI test dependencies.
- b639b1b — install dev dependencies in CI.
- d03eed4 — document separate development and production dependencies.
- 0148dc7 — cache both production and development requirements.

CI execution remains blocked before runner allocation; dependency resolution and application tests are not yet verified by the hosted workflow.


The Docker build context now excludes requirements-dev.txt as well, so the test-only dependency manifest is not copied into the production image after the dependency split.

Commit: 6cbabca — exclude development requirements from Docker build context.


## Canonical origin for company invitation links — 30 November 2026

The tenant/security audit found that company invitations were the remaining credential-bearing email link built directly from the inbound request host. Password-reset links already prefer `PUBLIC_BASE_URL`, and production requires that HTTPS origin. Company invitation delivery and fallback links now use the same configured canonical origin when present; the request host is retained only as a local-development fallback.

Added regression coverage that sends an invitation request with an attacker-controlled Host header while `PUBLIC_BASE_URL` is configured and asserts that the emailed link uses only the canonical AlatHub origin.

Commits:
- 177b5b6 — use canonical public origin for company invitation links.
- 4c946ee — test company invitation links ignore untrusted request host.

**Validation boundary:** source and regression test are committed to main. The test has not executed because the hosted GitHub Actions runner has not been allocated. Production remains NO-GO pending successful CI and staging acceptance.

## Production checklist hardening — 30 November 2026

Added an explicit release gate requiring invitation and password-reset email links to use the configured HTTPS `PUBLIC_BASE_URL`, including a regression check with an untrusted inbound Host header. The invitation implementation and its Host-header regression are already committed (`177b5b6`, `4c946ee`); this checklist update makes the operational acceptance requirement visible alongside the other production controls. The regression has not been executed because the GitHub Actions runner-allocation blocker remains open.

Commit: 8d97a0f — add canonical email-link origin to production release gate.

## Password-reset canonical-origin regression — 30 November 2026

Added `test_password_reset_uses_canonical_public_origin_not_request_host` to `tests/test_app_workflows.py`. It posts a password-reset request with an attacker-controlled Host header while `PUBLIC_BASE_URL=https://market.alathub.id`, then asserts the queued reset email contains the canonical HTTPS origin and not the attacker host. This complements the company-invitation Host-header regression. Both tests are committed; execution remains pending an allocated GitHub Actions runner.

Commit: 86f5475 (test addition; follow-up commits correct the test's escaped-host pattern).

## Hostinger background scheduler consistency — 30 November 2026

The Compose deployment already runs `mail-worker`, which loops over expired stock-reservation cleanup and transactional email outbox processing every 60 seconds. The Hostinger runbook also contained a separate cron recipe for those same commands, creating an ambiguous duplicate-scheduler path. Updated the runbook to make Compose `mail-worker` the default and cron an alternative only when that service is disabled. Added a go-live checklist item requiring exactly one scheduler and staging verification of worker logs/outbox state.

Commits:
- `8f4abe9` — prevent duplicate Hostinger background schedulers.
- `97f8f60` — add single background scheduler acceptance gate.

This is a documentation/operations correction; no Hostinger worker or cron service has been provisioned or run by this change.
Runbook consistency follow-up: the password-recovery acceptance instructions were also aligned with the Compose worker default; cron is now explicitly an alternative only when `mail-worker` is disabled. Commit: `4c73d01`.


## Midtrans delayed settlement reconciliation — 30 November 2026

A payment-state review found that a terminal failure/expiry notification could mark a Midtrans payment rejected, after which a later provider-canonical settlement notification was ignored because the local payment was no longer `submitted`. The webhook now permits a provider-confirmed paid state to transition any not-yet-verified Midtrans attempt to `verified`; already verified payments remain unchanged, and terminal failure notifications still only reject submitted attempts. This preserves the provider's reconciled financial state without allowing a later failure notification to downgrade a verified payment.

The Midtrans webhook regression now simulates an expiry notification followed by a canonical settlement, asserts the payment moves from rejected to verified, and confirms the settlement notification remains idempotent on retry.

Commits:
- f556e02 — allow canonical Midtrans settlement to recover delayed payment.
- 9604464 — cover delayed Midtrans settlement after expiry notice.

**Validation boundary:** source and regression test are committed to main. Runtime execution remains pending because GitHub Actions runner allocation has not been confirmed; do not treat this change as CI-passed or production-accepted.


## Private order-document response hardening — 30 November 2026

The order-document route already enforced buyer/supplier tenant membership and scoped document IDs to the authorized order. The response now additionally sets `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`, and a restrictive `Content-Security-Policy: default-src 'none'; sandbox`, matching the handling used for private rental evidence. Regression coverage verifies the headers for an authorized participant while the existing cross-tenant denial checks remain in place.

Commits:
- dab6179 — harden private order document download headers.
- 7d4d85c — assert secure headers on authorized order document downloads.

**Validation boundary:** committed to main; execution awaits a functioning hosted runner and staging acceptance.


## Latest CI check — 30 November 2026

Inspected main HEAD run [46357345701](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46357345701), triggered by `426de368a32f90e1498506d38d955ac142725605`. Both Python matrix jobs completed as failure before runner allocation (`runner_id=0`, `steps=[]`); no workflow command or test log exists. This is not evidence of an application test failure or pass. SQLite/PostgreSQL tests, Alembic migration, schema checks, and compile remain **UNVERIFIED**. Owner action remains to restore eligible GitHub-hosted runner allocation or arrange an equivalent secured Linux runner, then execute the unchanged workflow. Production remains **NO-GO**.


## Hostinger Redis URL hardening — 30 November 2026

- Docker Compose embeds `REDIS_PASSWORD` directly in a Redis connection URL. Passwords containing reserved URL characters could break the web/worker Redis connection.
- `scripts/hostinger_preflight.sh` now rejects values outside URL-safe letters, digits, underscore, and hyphen. `.env.hostinger.example` and both deployment runbooks show `openssl rand -hex 32` as the safe generation pattern.
- Added `tests/test_hostinger_preflight.py` for valid and invalid password cases. Source and tests are committed, not executed.
- Re-ran failed jobs for Actions run [46361809316](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46361809316); both jobs again ended with `runner_id=0`, `steps=[]`. No compile, migration, or pytest step ran. Runtime validation remains **UNVERIFIED**; production remains **NO-GO**.


## 30 November 2026 — Background worker health monitoring

- [x] Replace silent `|| true` worker command handling with an explicit shell loop that logs job failures.
- [x] Publish heartbeat only after a successful job cycle; expose stale heartbeat through Docker healthcheck.
- [x] Add regression tests for healthy and failed worker cycles; add shell syntax check to CI.
- [x] Update Hostinger and Indonesian deployment runbooks with health/log inspection instructions.
- [ ] Execute the new tests and Compose validation on an allocated Linux runner; GitHub Actions currently fails before runner allocation, so these checks remain unverified.
- [ ] Validate worker health transitions and operator alerting in Hostinger staging. The healthcheck marks the container unhealthy but does not itself restart it or notify an operator.


## 30 November 2026 — Encrypted off-site backup runbook

- [x] Replace same-VPS-only pg_dump example with an SSH-streamed, age-encrypted off-site backup procedure.
- [x] Update restore drill to decrypt and stream to a separately named PostgreSQL drill database over SSH; enable pipefail for pipeline error propagation.
- [x] State explicitly that a dump retained only on the VPS is not an adequate backup.
- [ ] Provision the actual backup host, age recipient/identity custody, retention, monitoring, and scheduled job.
- [ ] Execute and document a real encrypted backup plus isolated restore drill on staging. No backup or restore has been executed by this change.


## 30 November 2026 — Backup pipeline and object-storage cleanup

- [x] Make backup/restore shell examples fail fast with `set -euo pipefail`; prevent partial backup files from being treated as final artifacts.
- [x] Close S3 streaming response bodies after reads, including exceptional reads via `finally`.
- [x] Add regression coverage for S3 streaming body closure.
- [ ] Execute regression suite on an allocated CI runner; runner allocation blocker remains unresolved.
- [ ] Provision off-site backup target, schedule encrypted backups, verify retention, and complete isolated PostgreSQL/object-storage restore drills in staging.


### Supplier eligibility revalidation at RFQ award — 30 November 2026

- Quote acceptance now revalidates the supplier's current published listing in the RFQ category and current province service coverage while holding the RFQ and supplier-company locks. A quote cannot be awarded if the supplier lost its marketplace eligibility after submission.
- Added parametrized regression coverage for a listing unpublished during buyer review and a province service area removed during buyer review. Expected outcome: HTTP 409, RFQ remains open, quote remains submitted, and no order is created.
- Commits: `694b12a` (application) and `d0d1b73` (regression tests). Test execution remains **UNVERIFIED** until GitHub Actions allocates a runner and reports actual steps/logs. Production remains **NO-GO**.


### Service-area write serialization — 30 November 2026

- Supplier service-area updates now lock and refresh the supplier Company row before replacing province coverage. This uses the same company-row lock acquired by RFQ quote submission and award, serializing coverage changes against eligibility checks on PostgreSQL.
- The award regression now removes the province through the authenticated `/supplier/service-areas` workflow, then confirms the buyer cannot award the stale quote. Listing-unpublish coverage remains a separate parameterized case.
- Commits: `2790405` (application) and `ccdb881` (workflow regression). Tests remain **UNVERIFIED** pending an Actions runner with actual step logs; production remains **NO-GO**.


### CI retry after RFQ eligibility changes — 30 November 2026

The push run [46368352743](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46368352743) for `ec120ea4b971175c6d663a762c6d15a527eb9cf0` failed before runner initialization. Both Python matrix jobs report `logs_url: null` and `steps: null`. A retry was requested (attempt 2); it again completed as failure with no runner steps or logs. Therefore none of the new RFQ eligibility tests, migrations, or existing tests have executed in this run. This remains a GitHub Actions runner allocation blocker, not a test assertion result. Keep all tests **UNVERIFIED** and production **NO-GO**.


### Database-level financial amount guards — 30 November 2026

- Added named CHECK constraints requiring payment_record.amount > 0 and payment_refund.amount > 0, alongside existing route-level validation. This protects direct ORM/SQL write paths as well as the web forms.
- Added Alembic revision 0027_positive_payment_amounts, which checks for legacy zero/negative rows before applying constraints and fails with a reconciliation message rather than silently altering financial history. It skips constraints already present from the metadata baseline and supports batch alteration for SQLite compatibility.
- Added four parametrized database-layer regression cases (zero and negative values for both payments and refunds) and extended PostgreSQL schema acceptance checks to require both constraints and revision 0027.
- Test execution remains UNVERIFIED until GitHub Actions obtains a runner; production remains NO-GO.

- Rental pricing integrity: database checks now reject negative mobilization/demobilization fees and negative overtime rates, and require any persisted daily rate to be strictly positive; migration `0028_rental_price_integrity` preflights legacy rows before applying constraints. Regression coverage added for invalid values. CI execution remains blocked by hosted-runner allocation.


### Rental pricing state invariant — 30 November 2026

- [x] Database CHECK: confirmed rental booking must have a non-null, positive agreed daily rate.
- [x] Alembic 0029 preflight: abort migration and report legacy confirmed bookings with missing/invalid rates; never fabricate contract price history.
- [x] Regression test at ORM/database layer; explicit prices added to confirmed rental fixtures.
- [ ] Run migration and regression suite on an allocated CI runner; prior hosted-runner failures were pre-initialization, so results remain **UNVERIFIED**.
- [ ] Reconcile any flagged legacy confirmed bookings during staging migration rehearsal; production remains **NO-GO** pending migration and acceptance.


### CI retry evidence — 30 November 2026

- [x] Retry latest failed matrix jobs for rental price guard changes.
- [ ] CI verification still blocked: run 46384876778 failed both Python jobs before runner initialization (`runner_id=0`, no steps/logs); migration/test suite did not execute.
- [ ] Await an actual allocated runner and review migration preflight + full test logs before staging/production acceptance.


### Rental lifecycle database integrity — 30 November 2026

- [x] Require positive agreed rate before confirmation (revision 0029).
- [x] Require handover timestamp, return timestamp, and non-empty return notes before completion (revision 0030).
- [x] Preflight legacy rows and stop migration rather than fabricating historical contract/return data.
- [x] Add direct-database regression coverage for invalid completion.
- [ ] Execute full Python 3.11/3.12, PostgreSQL migration, and workflow suites on hosted CI. Latest observed runner provisioning failure: run 46399696226 (runner_id=0, no steps/logs).
- [ ] Complete staging acceptance and operational configuration before production deployment.


### Spare-part fulfillment acceptance — 30 November 2026

- [x] Require delivery records for stock-reserved spare-part orders before completion.
- [x] Require all recorded deliveries to be delivered and buyer receipts accepted.
- [x] Add regression test for completion attempt without shipment.
- [ ] Run workflow suite on hosted CI and verify PostgreSQL behavior; current runner provisioning issue remains open.


### Buyer rental cancellation after handover guard — 30 November 2026

- [x] Buyer cancellation now rejects bookings with a recorded handover or return timestamp, even if the scheduled rental start date is still in the future.
- [x] Added regression coverage proving a handed-over booking remains confirmed and its cancellation reason is unchanged after a buyer cancellation attempt.
- Commits: 041cfc8 (route guard) and 8c4d314 (regression test).
- [ ] Execute the regression and full workflow suite on a functioning hosted runner. Latest run 46420316943 again failed before runner allocation (runner_id=0, no steps/logs); tests remain UNVERIFIED and production remains NO-GO.


### Spare-part cancellation after shipment record guard — 30 November 2026

- [x] Admin/participant cancellation now refuses to release reserved spare-part inventory when any delivery record exists for the order. This avoids returning stock to sellable inventory while shipment is prepared, in transit, or delivered.
- [x] Added regression test for an in-progress order with a reserved item and an in-transit delivery; cancellation must return HTTP 409 and preserve order, stock, and reservation state.
- Commits: 523affaf (application guard) and a63b171 (regression test).
- [ ] Execute regression and full workflow suite on an allocated CI runner; hosted runner allocation failures persist. Tests remain UNVERIFIED; production remains NO-GO.

## 2026-11-30 — payment gate before physical dispatch

- Supplier may create a `prepared` delivery record while payment is pending, allowing operational preparation without representing that goods have shipped.
- Transitions to `in_transit` and `delivered` now require at least one `PaymentRecord(status="verified")` for the order.
- Any refund record blocks further dispatch/delivery status progression until the payment/refund and dispute state is resolved by the platform.
- Regression coverage: an unpaid order cannot move a prepared delivery to `in_transit`; after a verified payment record is present, the normal dispatch and arrival workflow proceeds.
- Commits: `19a526f2bd4790aaaadfc1fa8a9527baf129fd3f` (application guard), `497a5043f9b584c367f0360ddab0194dd1b79240` (regression test).
- Verification status: code and test committed; hosted GitHub Actions runner provisioning has repeatedly failed before job allocation. The test suite is therefore still **UNVERIFIED** until a runner executes it.


## 2026-11-30 — Delivery-aware admin cancellation

- [x] Extend admin cancellation guard to every order with a delivery record, not only stock-reserved spare-part orders.
- [x] Add regression test for an in-progress non-stock order with a prepared delivery.
- [x] Record change and CI limitation in GitHub Issue #3.
- [ ] Run full Python 3.11/3.12 migration and workflow test matrix after GitHub runner provisioning is healthy.
- [ ] Complete PostgreSQL migration rehearsal and staging acceptance before Hostinger production deployment.

## 2026-11-30 — Rental cancellation invariant

- [x] Add ORM/database invariant preventing cancelled bookings from carrying handover or return timestamps.
- [x] Add migration 0031 with legacy-data preflight and no automatic data fabrication.
- [x] Add direct database regression test for invalid cancelled rental state.
- [ ] Rehearse migration against PostgreSQL and run the full CI test matrix.


### Latest CI infrastructure observation — 30 November 2026

- [x] Inspected workflow run [46427046582](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46427046582) for commit `6cfdd4ed4af6693e8e0b560469a68903179b02cc`.
- [x] Both Python 3.11 and 3.12 jobs terminated before runner allocation (`runner_id=0`, empty step lists); this is a hosted-runner provisioning failure, not a test pass or a demonstrated application failure.
- [ ] Execute migration 0031 and the full test suite on a functioning runner; tests remain **UNVERIFIED**.
- [ ] Preserve production **NO-GO** until actual CI logs, PostgreSQL migration rehearsal, staging acceptance, and production operations are verified.


### Rental evidence lifecycle review — 30 November 2026

- [x] Reviewed buyer/supplier evidence upload authorization and revalidation after listing/booking row locks; tenant participation and active company membership are checked again before storing evidence.
- [x] Confirmed uploads enforce supported JPG/PNG/PDF signatures, 10 MB maximum, malware scanning, private storage, rollback cleanup, and audit trail creation.
- [x] Confirmed evidence downloads re-check buyer/supplier tenant membership (or platform admin role) and send private/no-store plus nosniff/security headers.
- [x] Confirmed condition evidence is limited to active handover-to-return period; handover evidence requires an actual handover timestamp; return evidence is allowed after the return timestamp so the supplier can attach post-return documentation.
- [x] No additional code change was warranted in this pass; the database cancellation invariant added in migration 0031 closes the invalid cancelled-with-handover state.
- [ ] Execute the evidence workflow regression/full suite on a functioning hosted runner; current GitHub runner allocation issue remains unresolved.


## Payment, refund and commission lifecycle audit (1 December 2026)

Source-level review of the current payment/order/commission routes and persistence safeguards found the following control points:

- Commission snapshots are created from the order's stored quote/commission basis and protected by a unique order ledger. Existing snapshots are reused rather than silently recalculated.
- Mark-paid and waive actions lock the relevant order/ledger, check supplier-company ownership and allowed ledger states, require a reference/reason, and audit the decision. Paid references are normalized and protected against duplicates by a database uniqueness constraint, including concurrent submissions.
- Refund processing is restricted to verified payments, validates the requested amount against the verified amount less prior refunds, requires a reference, and records an audit event. Database uniqueness and amount constraints complement route-level validation.
- Order completion is gated by required fulfillment/receipt state, verified payment, absence of unresolved dispute/refund blockers, and the stock reservation/consumption lifecycle. Cancellation is blocked after fulfillment evidence exists and requires verified amounts to be fully refunded where applicable.
- These are source-review findings only. The regression suite and PostgreSQL lock/constraint behavior have not been executed because the GitHub Actions runner allocation blocker remains open. This review does not certify accounting reconciliation, provider-side refund execution, escrow, or supplier payout automation.

No production-readiness checkbox is closed by this review. Follow-up acceptance should include concurrent duplicate commission references, partial/multiple refund boundaries, webhook/refund races, and full order-to-ledger reconciliation against PostgreSQL.


## Admin company-verification provenance (1 December 2026)

- The Admin Control Center now shows the latest company verification/compliance decision event (verified, restored, suspended or rejected), event timestamp, actor account where available, and decision details.
- If a company is currently marked verified but no corresponding decision event exists in the available audit trail, the UI explicitly displays that the historical decision is not recorded. It does not invent an approver or change the company's status.
- Added a workflow regression test that approves a pending company through the admin route and asserts that the decision and admin actor appear in the dashboard.
- Commits: `64e8640` (admin view), `c47622d` (workflow test).

**Validation boundary:** test is committed but has not executed in CI. Existing legacy/demo companies may still have verified status without a historical approval event; review those records manually and preserve their data rather than automatically demoting them.

## Company compliance restoration regression (1 December 2026)

- [x] Added a workflow regression for the rejected → suspended → restored path.
- [x] Assert restoration returns the company to **rejected**, clears the suspension snapshot, retains the inactive member account, and records the restored compliance state.
- [ ] Execute this test and the complete workflow suite on a functioning CI runner; hosted runner allocation remains unresolved.
- [ ] Continue to keep production deployment blocked until CI, PostgreSQL migration rehearsal, and staging acceptance complete.

## Admin member-access status clarity (1 December 2026)

- [x] Company member rows now distinguish platform-level account deactivation from company-level membership deactivation; the previous combined label could mislead admins about who revoked access.
- [x] Added a dashboard regression test covering both states and ensuring the ambiguous legacy label is absent.
- [ ] Execute the focused test and full CI suite on a runner; recent hosted runs fail before test steps are allocated.



## Company restoration and membership boundary (1 December 2026)

- [x] Added a regression scenario for a verified company with a member whose company-level membership is disabled; company suspension and restoration must not override that separate membership decision.
- [x] Expected state after restoration: company returns to verified, platform account lock caused by company suspension is restored subject to its own account audit, while `company_member_active=False` remains unchanged.
- [ ] Execute this focused regression and the full suite on a functioning GitHub Actions runner. The latest hosted workflow failed at runner/job startup; no green test result is claimed.



## Admin company directory pagination (1 December 2026)

- [x] Admin Control Center company directory now paginates 50 records per page instead of silently truncating the directory at 100 companies.
- [x] Search and company/listing status filters are preserved when navigating between company pages; page numbers are clamped to the available range.
- [x] Added a workflow regression covering page boundaries and preservation of the pending-company filter.
- [ ] Execute the focused regression and full suite on a functioning GitHub Actions runner. Previous retries have failed before runner allocation (runner ID 0, no steps), so no test pass is claimed.
