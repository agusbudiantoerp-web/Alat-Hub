# Latest verification checkpoint — 2 December 2026

Branch: `main`  
Source commit: `cf695d0a4050faeecbc7de1a02874f3f01050d53`  
CI run: [#1380](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46849832510) — **SUCCESS**  
Earlier corroborating runs: [#1379](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46843653032) and [#1375](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46841484365) — **SUCCESS**

## Current verified CI scope
Run #1380 completed both Python 3.11 and 3.12 matrix jobs. Both jobs passed:
- Hostinger Docker Compose configuration validation;
- fresh PostgreSQL migration and repeat-upgrade check;
- PostgreSQL schema/constraint verification;
- Python and deployment-script compilation;
- full pytest workflow suite on SQLite;
- full pytest workflow suite on PostgreSQL 16;
- explicit enforcement that both database test results succeeded.

The earlier runner-allocation incident is resolved for these runs. The old snapshot below is retained as historical evidence and must not be read as the current CI status.

## Current release decision
**NO-GO for public production.** Green CI validates the committed automated checks; it does not establish that an actual VPS/domain is provisioned, staging E2E has passed, backups have been restored successfully, production secrets/services are configured, Midtrans merchant/live payment is accepted, or legal/operational sign-off is complete.

Outstanding release gates are tracked in [Issue #4](https://github.com/agusbudiantoerp-web/Alat-Hub/issues/4) and the [production go-live checklist](PRODUCTION_GO_LIVE_CHECKLIST.md). The Hostinger runbook is a deployment procedure, not evidence that deployment has occurred.

## Integration branch warning
RC22 PR #2 remains draft. GitHub comparison at this checkpoint reports the feature branch diverged substantially from current main (878 commits ahead, 1,383 behind; 64 files changed). Do not merge or force-push this branch. Reconstruct intended feature commits onto a fresh branch based on current main, review the complete diff, and rerun CI against the exact integration SHA.

---

# AlatHub V1 — Release Readiness Snapshot

Tanggal pemeriksaan: 29 November 2026  
Branch: `main`  
Commit yang diperiksa: `a3f45f8738fa5fe45d20b4f524f6cd436e03d91f`

Dokumen ini merangkum status source dan prasyarat rilis. Keberadaan implementasi di repository bukan bukti bahwa alur telah lulus pengujian atau siap menerima transaksi publik.

## 1. Fitur yang sudah tersedia di source

| Area | Implementasi pada source | Batas verifikasi |
|---|---|---|
| Akun & perusahaan | Registrasi, login, tim perusahaan, undangan, status compliance, moderasi admin | Uji role dan race PostgreSQL masih wajib |
| Marketplace | Listing alat berat, dump truck, dan suku cadang; detail listing publik; foto privat; cakupan layanan | Uji browser desktop/mobile dan tenant isolation |
| RFQ & quotation | RFQ buyer, invitation supplier, quote multi-item, revisi, award, snapshot order | E2E dan concurrency acceptance belum lulus |
| Rental | Permintaan tanggal, kapasitas unit, konfirmasi supplier, pencarian availability, pembatalan, tarif harian/mingguan/bulanan, serah-terima/pengembalian dan bukti privat | Calendar UX, acceptance PostgreSQL, kontrak bisnis tetap perlu |
| Stok suku cadang | Reservasi saat award quote, ledger penyesuaian, expiry 24 jam dan pelepasan stok saat pembatalan | Uji concurrency dan rekonsiliasi stok fisik |
| Order & fulfillment | Invoice, dokumen privat, pengiriman, penerimaan, dispute, diskusi, garansi, audit | E2E lintas buyer/supplier/admin belum tersertifikasi |
| Pembayaran | Integrasi Midtrans Snap dan webhook bertanda tangan, rekonsiliasi status kanonik, idempotency; pencatatan manual tetap tersedia | Merchant onboarding, credential, sandbox acceptance, konfigurasi webhook dan refund operations |
| Notifikasi | Notifikasi in-app dan transactional email outbox, worker, retry dan dead-letter admin | SMTP/provider dan deliverability harus diuji |
| SEO publik | Meta description, Open Graph dasar, canonical, robots dan sitemap | Domain resmi dan crawl/indexing setelah deploy |
| Deployment | Docker Compose untuk Hostinger VPS: web, PostgreSQL, Redis, ClamAV, Caddy; preflight dan runbook | Belum dijalankan di VPS nyata; DNS, HTTPS, storage, secrets, backup dan restore belum diverifikasi |

## 2. Kondisi CI yang teramati

Pembaruan source pada commit ini juga menambahkan enforcement bukti transfer manual di sisi server dan retry Midtrans menggunakan payment attempt/provider order ID yang sama setelah timeout. Regression tests telah ditambahkan; eksekusinya tetap menunggu runner GitHub Actions.

Workflow terbaru: [GitHub Actions run 46252602457](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46252602457) pada commit `a3f45f8738fa5fe45d20b4f524f6cd436e03d91f`.

Kedua job matrix (Python 3.11 dan 3.12) berakhir sebelum langkah pertama; API GitHub mengembalikan `steps: null` dan `logs_url: null`. Tidak ada langkah compile, migration, schema check, atau pytest yang dapat dibuktikan telah dijalankan.

Ini adalah kegagalan alokasi runner GitHub Actions, bukan hasil test aplikasi. Status seluruh test tetap **UNVERIFIED**. Jangan menandai CI lulus atau menyimpulkan ada bug aplikasi hanya dari run tersebut.

## 3. Blocker sebelum produksi

1. Pulihkan alokasi GitHub-hosted runner atau jalankan workflow identik pada runner Linux terkontrol; semua langkah wajib hijau.
2. Jalankan migration upgrade dua kali pada database PostgreSQL staging kosong dan verifikasi revision serta constraints.
3. Jalankan seluruh pytest pada SQLite dan PostgreSQL 16, termasuk uji concurrency dan cross-tenant authorization.
4. Jalankan browser E2E buyer → supplier → admin → RFQ/quote → order → payment → fulfillment → dispute/refund/warranty.
5. Provision Hostinger **VPS** (bukan shared hosting standar untuk aplikasi Flask ini), domain/DNS, HTTPS, firewall, PostgreSQL, Redis, ClamAV, private S3-compatible storage dan monitoring.
6. Uji backup PostgreSQL + object storage dan restore ke environment terpisah.
7. Konfigurasikan SMTP dan uji email; konfigurasikan Midtrans sandbox dan webhook sebelum mengaktifkan payment gateway.
8. Selesaikan privacy policy, terms buyer/supplier, payment/refund/commission terms, data retention, support contact dan prosedur eskalasi sengketa.
9. Buat admin pertama melalui prosedur interaktif; jangan gunakan akun demo/default untuk production.
10. Lakukan staging smoke test dan minta persetujuan owner/operator sebelum production release.

## 4. Batasan yang wajib dikomunikasikan

- Midtrans integration di source tidak berarti merchant telah disetujui atau transaksi live telah diuji.
- Integrasi ini bukan escrow dan tidak menyediakan automatic supplier payout.
- Refund tetap mengikuti prosedur dan kemampuan provider/merchant yang telah disetujui; jangan menjanjikan refund otomatis sebelum acceptance.
- Contact guard berbasis teks bukan jaminan anti-bypass; OCR/QR dan analisis konten gambar belum tersedia.
- SMS/push notification belum tersedia; notifikasi in-app dan email outbox tersedia sesuai konfigurasi.
- Deployment scaffold belum berarti aplikasi sudah online di Hostinger.

## 5. Keputusan rilis

**NO-GO untuk production publik pada commit yang diperiksa.**

Perubahan source selanjutnya dapat terus diintegrasikan ke `main`, tetapi status GO hanya boleh diberikan setelah seluruh blocker di atas memiliki bukti eksekusi, hasil staging, dan persetujuan operator. Pertahankan data existing; backup dan review schema wajib sebelum migrasi database yang sudah berisi data.


### Payment reconciliation update — 29 November 2026

Midtrans webhook matching was tightened: signed event status code must match the canonical provider status response; supplied transaction/fraud status fields must also match; canonical currency must be IDR and gross amount must match exactly. Regression tests are committed. The latest code still requires active GitHub Actions runner allocation and sandbox merchant acceptance; production payment is not approved.


### Latest payment hardening — 29 November 2026

Midtrans adapter now rejects non-object provider responses, non-string tokens/redirect URLs, cross-environment Snap hosts, nonstandard ports, URL userinfo/fragments, and status responses with a mismatched transaction ID. Strict webhook-to-canonical status matching is also in place. Regression tests are committed but remain unverified until Actions executes on a runner.


### Admin verification queue update — 29 November 2026

- The dedicated company-verification queue is now paginated at 50 pending companies per page, ordered by registration time and ID. It displays the total pending count and provides previous/next navigation; page numbers are validated and clamped to the available range.
- The queue filters strictly to `verification_status = pending`; already verified, rejected, or suspended companies are not shown as awaiting review. The verify action remains a separate admin-only POST and rejects any company that is no longer pending.
- Added a regression test covering 51 pending companies, exclusion of an already verified company, page navigation, and out-of-range page clamping. Test execution remains unverified while GitHub Actions jobs fail before runner steps.


### Regression-test correction — 29 November 2026

- The outbox duplicate-key regression now replaces the model query class within a scoped monkeypatch, forcing both pre-insert existence checks to miss. The second insert must therefore hit the database unique constraint inside the nested transaction; the test then verifies the surrounding audit write still commits. This exercises the intended race-recovery branch rather than merely testing the ordinary existing-row short circuit.


### Company verification authorization regression — 29 November 2026

- Added workflow coverage proving a supplier/owner cannot approve its own company, an administrator can approve a pending company, the approval is audit-logged, and repeated approval is rejected with a conflict response. This complements the paginated pending-only review queue.


### Email outbox administration update — 29 November 2026

- The admin transactional-email queue now paginates at 50 rows per page. Status filters are retained while navigating; total count, page count, invalid page handling, and exclusion of records outside the selected status are covered by a regression test. Email content remains hidden in the admin list.
- Source and regression test are committed. Test execution remains unverified until the GitHub Actions runner issue is resolved.


### Commission receipt reconciliation guard — 29 November 2026

- Admin commission settlement now normalizes bank references (trim and collapse whitespace) and rejects a reference already recorded as paid on another commission ledger.
- A database-level case-insensitive unique expression index protects concurrent settlement attempts; the index applies only to paid rows with non-empty references, so pending, waived, and legacy blank references do not block one another.
- Migration 0025 checks legacy paid-reference collisions before creating the index. If duplicate historical references exist, deployment stops with an actionable error; reconcile those records before retrying.
- Added workflow and database-constraint regression tests. Execution remains unverified until GitHub Actions obtains a runner.


### Commission ledger administration — 29 November 2026

- The admin commission ledger now displays 50 rows per page, with deterministic newest-first ordering, total-row/page counts, previous/next navigation, and clamping for invalid or out-of-range page numbers.
- The aggregate amount of commission currently due remains calculated across the full ledger, not just the visible page.
- Added regression coverage for a 51-row ledger and page clamping. Execution remains unverified until the Actions runner issue is resolved.


The PostgreSQL schema acceptance script now requires Alembic revision `0025_commission_receipt_reference_guard` and verifies the commission-ledger reference index. This prevents a successful migration run from being mistaken for a complete schema rollout when the latest guard is absent.


### Suspended company-member access control — 29 November 2026

- Added a shared active-membership guard to company-role decorators and in-route permission checks. Suspended buyer/supplier members can no longer use role-gated company workflows.
- Added explicit active-membership checks to participant reads of order details, proforma invoices, delivery workspaces, private delivery evidence, private order documents, warranty claims, and order disputes. Admin access remains separate.
- Added regression coverage that disables a buyer company member and verifies denial across the order workspace and private evidence/document endpoints.
- This is application-level authorization hardening; execute the full regression suite and PostgreSQL-backed checks before production release.


### Private RFQ and commission read authorization — 29 November 2026

- RFQ conversation reads now enforce active company membership before revealing negotiation history. Previously authenticated members whose company access was deactivated are denied with HTTP 403, including GET requests.
- Supplier commission-invoice reads now apply the same active-membership requirement; administrator access remains separate.
- Added regression coverage for a buyer member whose access is revoked after a successful RFQ conversation.
- Source and regression test are committed. Runtime execution remains unverified until GitHub Actions produces runner steps and test logs.


### Company-member read boundary extension — 29 November 2026

- The shared role-based route decorator now rejects inactive buyer/supplier company members before rendering tenant pages. Dashboard and company-team reads also enforce the active-membership guard explicitly.
- Added regression coverage proving a previously authenticated member cannot read the dashboard or company team after membership deactivation.
- This closes a broader tenant-read gap beyond transactional documents and conversations. Full regression and PostgreSQL verification remain pending CI runner execution.


### Suspended-member regression fixture correction — 29 November 2026

- Corrected the private order/evidence access regression fixture to authenticate the buyer member while membership is still active, then revoke membership in a separate transaction before requesting protected resources. This specifically tests an already-issued session, rather than accidentally testing only the login-time rejection.
- Test source correction is committed; execution remains pending a GitHub Actions runner with step logs.


### Delivery-evidence and notification membership boundary — 29 November 2026

- Delivery-evidence upload now checks active company membership after confirming the requester is a buyer/supplier participant and before processing the file. This closes a write-path gap where a previously authenticated but deactivated member could otherwise reach the upload workflow.
- Notification list and mark-read endpoints now enforce active membership too, preventing stale sessions from continuing to read or mutate company-related notifications after access revocation. Logout remains available.
- Regression tests cover blocked delivery evidence upload and notification list/bulk-read access after membership deactivation.
- Changes are committed; test execution remains pending GitHub Actions runner logs.

### Financial lifecycle and stock reservation audit — 29 November 2026

- Source review confirmed payment submissions are serialized on the parent order, constrained to one active submitted/verified payment per order, matched to the invoice amount, and require buyer-uploaded private transfer proof for manual verification. Midtrans attempts persist a deterministic provider order ID before network I/O; webhook processing reconciles canonical provider status, order, amount and IDR currency.
- Refund entries are admin-recorded only against verified payments, use normalized unique bank references, and cannot exceed the verified payment amount. An order with verified funds cannot be cancelled until the full verified amount has been recorded as refunded. Partial refunds block further execution/completion.
- Spare-part stock is reserved atomically when a quote is accepted; cancellation releases it and completion consumes it. The 24-hour expiry CLI skips orders with submitted or verified payments and releases only eligible unpaid reservations.
- Operational requirement added to the Hostinger deployment guide and Indonesian runbook: schedule `expire-part-stock-reservations` every five minutes and `process-mail-outbox` every minute, then verify both on staging. These jobs do not run automatically merely because the web service is deployed.
- No automatic refund transfer, escrow, or supplier payout is implemented. Refund-to-commission treatment remains a business-policy decision and must not be inferred by code. Manual commission receipts are bookkeeping records, not proof of automated payout.
- This was a source/documentation audit, not runtime acceptance. CI and PostgreSQL concurrency tests remain unverified while GitHub Actions jobs fail before runner steps/logs; production remains NO-GO.

### Private listing-photo membership revocation — 29 November 2026

- Access review found that an unpublished/paused listing photo remained readable by any authenticated account in the owning company, even after that supplier member had been deactivated. Public photos on published listings of verified companies remain intentionally public.
- The private-photo owner path now requires supplier role, matching company, and active membership; administrator access remains separate. Added regressions for a stale authenticated session after membership revocation and for preserving anonymous access to genuinely public listing photos.
- Source and tests are committed. Execution remains unverified until GitHub Actions provides runner steps and test logs.


### Company administrator privilege boundary — 29 November 2026

- Company admins can invite procurement, finance, and staff members, but cannot grant another company-admin role. Only the company owner may issue an Admin invitation. The POST handler enforces this independently of the form, and the form hides the privileged choice from admins.
- Regression coverage was added for an accepted company admin attempting to invite a peer admin; expected result is HTTP 403 with no invitation row created.
- Commits: `376b0f1` (application), `e32bab9` (regression test), `2db5b5b` (finalization tracker).
- The commit-triggered Actions run `46265995055` still reports both Python matrix jobs failed with `steps: null` and `logs_url: null`. The application test has therefore not been executed or verified. Production remains NO-GO.


### Legacy invitation privilege revalidation — 29 November 2026

- Hardened invitation acceptance as well as invitation creation: a pending Admin invitation created by a company Admin under older rules is now revoked at acceptance and cannot create a privileged account. Only an Owner-originated Admin invitation remains acceptable.
- Added a regression test that seeds a legacy pending invitation from an Admin, attempts acceptance, and asserts HTTP 404, revoked status, no user creation, and an audit event.
- Runtime execution remains pending because GitHub Actions runner jobs have been failing before any steps are initialized.


### Password recovery implementation — 30 November 2026

The application now includes email-based password recovery, one-time hashed tokens with 30-minute expiry, account-enumeration-safe responses, rate limits, token rotation, audit events, and auth_version-based revocation of older sessions. Migration 0026 and PostgreSQL schema assertions are included. This is not yet operationally accepted: SMTP/outbox delivery, migration, reset workflow tests, and session revocation must pass on an allocated CI runner and staging. Keep production NO-GO until then.


### CI runner allocation update — 30 November 2026

Latest inspected main-branch run: [46357345701](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46357345701), triggered by commit `426de368a32f90e1498506d38d955ac142725605`. Both matrix jobs (Python 3.11 and 3.12) completed as `failure` before any workflow step started; GitHub job metadata reports `runner_id=0` and `steps=[]`. No compile, migration, schema validation, or pytest command is evidenced as executed. This remains a hosted-runner allocation/entitlement blocker, not an application test failure. All runtime tests remain **UNVERIFIED** and production remains **NO-GO**. Do not change application code or weaken the test matrix to disguise this infrastructure failure.


### Hostinger Redis URL validation — 30 November 2026

The Hostinger Compose configuration inserts `REDIS_PASSWORD` directly into `RATELIMIT_STORAGE_URI`. A password containing URL delimiters (for example `@`, `:`, `/`, or `#`) can therefore produce an invalid Redis connection URL. The preflight now accepts only URL-safe letters, digits, underscore, and hyphen; the environment template and both deployment guides explain generating a value with `openssl rand -hex 32`. Regression tests were added for an accepted URL-safe password and rejection of URL delimiters. Commits: `287258e`, `1a3fcd6`, `7ad1529`, `aed6b6d`, `599929f`. The tests have not executed because GitHub Actions runner allocation remains blocked.

The latest run for commit `599929f782ef877eddff6cefa9fd963ffb02d9ee` was re-run once. Both Python matrix jobs again ended before runner allocation (`runner_id=0`, `steps=[]`); no test command ran. Production remains **NO-GO**.


### Background worker observability — 30 November 2026

- Replaced the inline worker loop that suppressed command exit statuses with `scripts/mail_worker.sh`. The script logs each failed job and refreshes a heartbeat only after a successful cycle; SMTP processing remains conditional on SMTP configuration.
- Added a Docker healthcheck that marks `mail-worker` unhealthy when no successful heartbeat has been written for three minutes. Updated the Hostinger deployment guide and Indonesian runbook with health/log monitoring steps.
- Added shell syntax validation to CI and regression tests for successful heartbeat and failure behavior. These tests have not executed: the GitHub-hosted runner allocation issue remains unresolved. Docker Compose validation and runtime health behavior are likewise unverified until a runner/staging host is available.
- This improves observability but does not automatically restart an unhealthy worker or send an external alert. Operators must monitor container health and logs; production remains **NO-GO**.


### Encrypted off-site PostgreSQL backup procedure — 30 November 2026

- Corrected the Indonesian runbook: the previous example wrote a SQL dump into a directory on the VPS itself, which is not an off-site backup. The revised example streams pg_dump over SSH from the VPS, encrypts it with age on the separate backup/operator host, and restores by streaming decrypted SQL to a separately named drill database over SSH.
- The restore drill now enables shell pipefail so SSH/decryption/restore pipeline failures cannot be silently reported as success. The Hostinger deployment guide explicitly requires encrypted off-VPS database backups.
- This is a documentation/runbook correction only. No backup job, age key, off-site target, or restore drill has been provisioned or executed. Operator configuration and staging restore evidence remain required; production remains **NO-GO**.


### Backup pipeline and S3 connection cleanup — 30 November 2026

- Hardened the Indonesian operator backup/restore examples with Bash `set -euo pipefail`, a restrictive umask, SSH batch mode, required environment checks, and a temporary `.partial` backup file that is renamed only after the encrypted pipeline succeeds. Restore commands now stop immediately on decryption, SSH, or PostgreSQL errors.
- Closed the boto3 S3 `StreamingBody` in a `finally` block after private-object reads to release the underlying HTTP connection even when reading raises. Added a regression test for stream closure.
- The new regression test and operational command examples have not been executed in a live environment. Off-site target, SSH access, age keys, backup scheduling/retention, and restore drill remain operator/staging prerequisites. Production remains **NO-GO**.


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


### Confirmed rental booking price invariant — 30 November 2026

- The database now rejects a rental booking in `confirmed` state unless its agreed daily rate is present and strictly positive. This closes the nullable-rate gap in the prior general positive-rate check (SQL CHECK expressions permit NULL/UNKNOWN unless explicitly guarded).
- Added Alembic revision `0029_confirmed_rental_rate`; migration preflights existing confirmed bookings and stops with a reconciliation message if historical rows have no valid rate. It does not invent or backfill contract prices.
- Added database-layer regression coverage and updated existing confirmed-booking fixtures to carry explicit rates.
- Source and regression test changes are committed to `main`. Hosted CI has previously failed before runner allocation; this new regression remains **UNVERIFIED** until an actual runner executes it. Production remains **NO-GO**.


### CI runner allocation retry — rental price invariant — 30 November 2026

The latest workflow [46384876778](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46384876778), for commit `6e8eb7c8b614ce1d4b28dbee00f9edbac73beea3`, was retried after the first attempt failed. Both Python 3.11 and 3.12 jobs again terminated before runner allocation: `runner_id=0`, empty steps, and no job logs. No tests or migrations ran in this attempt. This is an infrastructure failure, not a test result. Test status remains **UNVERIFIED**; production remains **NO-GO**.


### Completed rental handover/return integrity — 30 November 2026

- Database CHECK constraint now requires every completed rental booking to have a handover timestamp, return timestamp, and non-empty trimmed return notes. This prevents direct ORM/SQL writes from bypassing the supplier workflow's completion requirements.
- Added Alembic revision `0030_completed_rental_return`, chained after `0029_confirmed_rental_rate`. It preflights legacy completed rows and aborts with a reconciliation message instead of fabricating timestamps or notes.
- Added a regression assertion that attempts to mark a handed-over booking completed without return data and expects a database integrity failure; the normal return workflow remains covered.
- Hosted Actions run [46399696226](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46399696226) again failed before runner allocation (`runner_id=0`, no steps/logs). This change is committed but test execution remains **UNVERIFIED**. Production remains **NO-GO**.


### Stock-backed spare-part fulfillment gate — 30 November 2026

- Completion now requires at least one recorded delivery whenever an order has inventory reservations created from stock-backed spare-part quote lines. Every recorded delivery must be marked delivered and have a buyer goods receipt with status accepted.
- This closes the omission path where a supplier could leave delivery records empty and a buyer could complete a stock-reserved parts order without recording physical fulfillment. Non-stock RFQ/service/rental workflows without inventory reservations retain their existing completion path.
- Added workflow regression coverage for a paid, in-progress stock-reserved spare-part order attempting completion without a delivery; expected HTTP 409 and unchanged order status.
- CI remains infrastructure-blocked; tests are committed but **UNVERIFIED** until a hosted runner executes the workflow.


## 2026-11-30 — Admin cancellation guard for all delivered-order workflows

- Admin cancellation now rejects any order that already has an `OrderDelivery` record, regardless of whether the order has stock reservations. This prevents a rental/service or other non-stock order from being administratively cancelled after fulfillment tracking has begun.
- Stock reservation release remains available only when no delivery record exists; the existing stock-reservation guard and regression test remain in place.
- Regression coverage: `test_admin_cannot_cancel_order_with_delivery_record_without_stock_reservation`.
- Commits: `15aa80662ecf955f48b271469f8f9044fcca9b3b` (application), `a9ceb2dd83f1b62836b98ef48032b86bbbd169e9` (test).
- CI run `46425940655` failed before any job steps were created (`steps=[]` on both Python jobs). This is not evidence of an application test failure or pass; tests remain unverified.
- Release decision remains **NO-GO** until hosted CI executes, migrations are rehearsed against the target PostgreSQL version, and staging acceptance is completed.

## 2026-11-30 — Rental cancellation database invariant

- Added database CHECK `ck_rental_booking_cancelled_before_handover`: a cancelled rental booking cannot contain `handover_at` or `returned_at`.
- Added migration `0031_rental_cancel_before_handover`, chained after `0030_completed_rental_return`. It preflights legacy cancelled bookings and aborts with a reconciliation message rather than erasing or fabricating fulfillment history.
- ORM metadata and regression test `test_cancelled_rental_cannot_have_handover_or_return_timestamp_at_database_level` are aligned with the migration.
- Commits: `e3c15342de0dd4a109c451546014cd083aea9519` (model), `85dc7a4322c03e227b5dc8d5d755847b74809c18` (migration), `1d99a011bc8f85825f3e2faef94c73aecbbf385c` (test).
- Migration rehearsal and CI execution are still required; production remains **NO-GO** until those gates and staging acceptance pass.
