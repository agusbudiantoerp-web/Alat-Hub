# AlatHub Release Gate and Completion Checklist

This checklist is an engineering control, not a declaration that release gates have passed. The current branch is development; main and production must remain unchanged until gates are evidenced.

## A. CI runner availability — current blocker

Latest observed workflow run: `45723328165`, commit `b72e942102f32889cec6d969e475904dcdd31227` (26 November 2026).
GitHub job metadata reported:
- conclusion: failure;
- runner_id: 0;
- runner_name: empty;
- steps: empty;
- completed in approximately two seconds;
- no uploaded artifacts.

The job-log endpoint has not yielded usable execution logs. The latest run remains a runner-provisioning failure, not evidence of a Python test assertion failure. This evidence indicates the runner did not begin executing workflow steps; it does not establish a Python test failure. The diagnostics workflow is configured, but cannot upload diagnostics unless a runner starts.

Action required outside code: inspect repository Actions settings and billing/usage limits, account-level Actions availability, and GitHub status; confirm the workflow is permitted to run on ubuntu-latest. Do not change application code to mask a runner provisioning/account restriction.

## B. Release gates

### Product and workflow
- [x] Buyer registration, search, category, location and listing details
- [x] Supplier onboarding, ownership/verification review and listing moderation
- [x] RFQ lifecycle, supplier matching, quotation submission/revision/expiry
- [x] Buyer quotation comparison and explicit selection
- [x] Order lifecycle, cancellation and dispute handling
- [x] Notifications and audit trail
- [x] Admin roles and access boundaries
- [x] Reasoned account activation/deactivation with audit trail and affected-user notification
- [x] Reasoned listing deactivation/rejection and conditional moderation updates for stale admin actions
- [x] Conditional quotation revision/decision updates and accepted-row reread for immutable commercial snapshots
- [x] Immutable revision-by-revision quotation history; prior submitted values are archived before a revision, visible only to the RFQ buyer, submitting supplier, and admin, and protected by append-only database triggers.

### Billing foundation
- [x] Invoice and billing event schema exists (migration 9)
- [x] Admin draft invoice workflow exists
- [x] Supplier invoice view is scoped by supplier ID
- [x] Draft-only void operation and audit event exist
- [x] Manual payment ledger with unique per-invoice references, partial/full payment states, audit events and supplier notifications
- [x] Full payment reversal with immutable correction record and duplicate-reversal protection
- [x] Supplier-scoped invoice balances and payment history, including disclosure of full payment reversals
- [x] Admin outstanding, settled, overdue and draft summary
- [x] Admin-only draft invoice issuance with due date, immutable issue snapshot, event, audit and supplier notification
- [ ] Tax/legal invoice review
- [x] Versioned admin-only commission policy (0–10%, up to 2 decimals) with effective timestamp and audit reason
- [x] Immutable commission rate and quoted price snapshot captured when buyer accepts a quotation
- [x] Indicative commission accrual created when an order reaches completed status, based on accepted-order commission snapshot
- [x] Admin review/approve/void workflow for accruals, with mandatory notes, audit trail and supplier notification
- [x] Draft commission invoice creation from an approved accrual, with immutable one-to-one accrual/invoice link and duplicate prevention
- [ ] Tax review and issuance of commission invoices, cancellation adjustments, credit notes and settlement reconciliation
- [ ] Approved commercial commission rate and legal supplier fee disclosure
- [x] Admin-only full payment reversal ledger (append-only, one reversal per payment, reason, audit/event and net balance recalculation)
- [ ] Credit notes/refunds and partial reversals
- [ ] Payment provider, signed webhooks, idempotency and reconciliation
- [x] Basic accounts-receivable summary and supplier payment-history view (manual payment records only; no bank reconciliation)
- [ ] Finance reports reconciled against order commission and settlement events

### Security and operations
- [ ] Run full automated suite on a functioning GitHub runner
- [ ] Inspect and resolve all failures; preserve JUnit and diagnostics artifacts
- [ ] Validate production SECRET_KEY and secure cookie settings
- [ ] Review CSRF, rate limiting, authorization, upload validation and private file access
- [ ] Production PostgreSQL adapter and tested migration from SQLite
- [ ] Object storage/private document delivery, retention and deletion policy
- [ ] Automated encrypted off-site backup and successful restore drill
- [ ] Monitoring, error reporting, uptime checks and incident contacts
- [ ] HTTPS, domain, privacy notice, terms, supplier agreement and fee disclosure
- [ ] Staging acceptance test and security review

## C. Explicit current limitations

Commission policies currently default to 0% until an administrator explicitly sets a policy. A policy snapshot records the rate and quote price at acceptance. When an order is marked completed, the app creates an indicative accrual for admin review. Approval is a review status only. An approved accrual can now create one internal draft commission invoice; the draft is not an issued demand, tax invoice, debit to supplier balance, collection, or settlement. Rate approval and the commercial basis (gross/net price, exclusions, tax and cancellation handling) remain business/legal decisions.

SQLite remains the default runtime and uploads use the configured filesystem. An opt-in PostgreSQL runtime and SQLite importer are present on `development`, but full acceptance and production cutover are pending. Shared object storage, automatic commission invoicing, tax invoice issuance, bank/payment-gateway processing, credit notes/partial reversals, and production monitoring are not established as implemented. Manual payment recording is an administrative ledger entry, not verified settlement. The app must be treated as a development/staging MVP, not a production-ready national marketplace.

## D. Latest implementation additions

- Admin account activation/deactivation now requires a reason, uses a conditional update to prevent stale concurrent decisions, records an audit event plus user notification, and exposes the recent decision history in the admin dashboard.
- Supplier quotations now reject missing delivery/mobilization, warranty, return/hand-back, or exclusion terms; suppliers must state when a term does not apply.
- Backup bundle verification was separated into a reusable function and a Click CLI wrapper so the restore command invokes the verifier directly rather than calling a decorated CLI command.

- Full payment reversal is append-only and surfaced in the supplier invoice history; reversal restores the net outstanding balance and is recorded in audit/event history.
- Regression test added for supplier visibility of reversed payments and restored balances. It has not run successfully in CI because no GitHub Actions runner was provisioned.

## E. Acceptance test protocol

After all implementation is completed and CI is available, execute one structured acceptance pass covering:
1. Fresh install and database migration.
2. Buyer/supplier/admin end-to-end RFQ and order.
3. Access control and privacy boundary tests.
4. Supplier verification document upload/download.
5. Draft invoice creation and issuance, supplier isolation, manual payment recording, partial/full settlement, full payment reversal, draft void and immutable audit.
6. Backup, restore and recovery.
7. Load/concurrency and deployment health.
8. Review generated test reports and sign off before any main merge or production deployment.

## PostgreSQL data-import completion state — 2026-11-26

The one-time importer package now includes read-only source access and a consistent SQLite read snapshot, schema allowlist and foreign-key order checks, configurable bounded batches, parent/identity sequence handling, row-count reconciliation, streaming SHA-256 content parity, transactional PostgreSQL writes, append-only guard recreation, and deterministic source cleanup.

A live end-to-end importer acceptance test has been added to the PostgreSQL-enabled test suite. **Implementation is present; execution and acceptance remain pending** because the repository's observed GitHub Actions runner has not provisioned. Do not run this against production data or merge/deploy until the test suite executes on a functioning runner and the full application runtime compatibility gate is complete.

## Migration operator runbook

The detailed, Windows PowerShell-friendly dry-run/apply procedure is documented in [SQLITE_TO_POSTGRES_MIGRATION_RUNBOOK.md](SQLITE_TO_POSTGRES_MIGRATION_RUNBOOK.md). It explicitly limits use to disposable staging databases, explains the row-count and SHA-256 evidence, and records that uploaded files are not included in the database copy.

## Adapter contract follow-up

Added nested transaction/savepoint behavior and corrected placeholder lexer edge cases, with regression coverage. Added a live psycopg adapter test module to the PostgreSQL CI suite. The latest push-triggered Actions job still ends in a runner-level failure with no steps or logs available (runner_id 0); therefore it does not provide evidence of a Python test failure or a passing test run. Runtime integration remains blocked pending executable CI and route-by-route SQL compatibility.

## Latest adapter work

Nested transaction savepoint semantics are implemented for SQLite and psycopg, and a live PostgreSQL adapter contract suite has been added. The test suite now includes real-server checks for adapter behavior and all seven append-only financial protections. CI is still not executable: the latest observed job ended with `failure`, no job steps/logs, and runner ID 0. This remains an infrastructure blocker rather than an accepted test result.

The live PostgreSQL acceptance suite has been expanded to include the opt-in SQLite-compatible facade and nested psycopg savepoint behavior. All are pending execution because Actions is still failing before runner steps begin.

## PostgreSQL Flask runtime — implementation status

The development branch now contains an opt-in PostgreSQL path in Flask and a PostgreSQL-mode run of the existing marketplace smoke suite, plus a dedicated buyer/supplier/RFQ/quote/order integration test. Fresh schema setup uses the versioned migration runner; imported databases are recognized by the baseline ledger written by the SQLite importer. SQLite remains the default backend.

Acceptance remains pending. Latest GitHub Actions run `45753940074` completed as failure, but the job metadata contains no steps or logs (runner provisioning failure); this is not a passing test report and does not identify a Python assertion failure. Do not enable PostgreSQL in production or cut over until the CI runner executes the entire suite and operational backup/restore and concurrency tests pass.

The importer and PostgreSQL app initializer now share a schema-checksum baseline protocol: import writes the migration ledger row transactionally; Flask verifies it and idempotently seeds legacy migration versions 1–14. The live importer test includes this startup handoff, not only raw data verification.

## Explicit backend selection and fail-closed behavior

The development Flask branch accepts `DATABASE_BACKEND=postgresql` only with a valid `DATABASE_URL` and a validated `DATABASE_SCHEMA`. Missing or invalid configuration raises an error; it never silently falls back to SQLite. SQLite remains the default. A smoke test covers this fail-closed configuration.

## Engineering snapshot and remaining acceptance

The PostgreSQL runtime path is now implemented on `development`, and the test workflow includes the full marketplace smoke suite under PostgreSQL in addition to SQLite and migration/importer tests. The code deliberately remains opt-in and fail-closed. Latest Actions jobs still fail before steps/logs are exposed, so no test report has run; all automated acceptance results remain pending. Remaining gates include a functioning runner, complete SQLite+PostgreSQL suite, concurrency/rollback rehearsal, PostgreSQL backup/restore drill, and review of uploaded-file storage and production configuration.

## Latest CI execution evidence — 2026-11-26 12:19 WIB

The latest inspected development-branch workflow is run **493** (head `56066dcd25450a0bdae45e6a335cedea9327b158`). GitHub reports the job completed with failure, but the job record has `runner_id=0`, an empty `steps` array, and no runner name. The preceding run records show the same pre-step failure pattern.

This is runner/provisioning evidence, not a pytest failure report. No source-level pass/fail conclusions can be drawn from these runs. Retry/acceptance is blocked until GitHub provisions a runner and executes the workflow steps; do not label the suite green or diagnose application defects from these empty job records.

## Dedicated PostgreSQL acceptance workflow — 2026-11-26

The CI workflow now has a separate PostgreSQL acceptance step covering:
- the full `tests/test_smoke.py` marketplace suite with PostgreSQL selected;
- `tests/test_app_postgres_integration.py`;
- `tests/test_postgres_migrations_integration.py`;
- `tests/test_sqlite_to_postgres_importer_integration.py`.

A separate JUnit artifact is configured for the dedicated runtime/migration suite. This makes PostgreSQL test execution explicit and keeps its report distinct from the default SQLite suite.

The workflow change is committed as `be479c7afea56495214e408ef41db6b5043f49bb`. GitHub Actions run 495 was created for that commit but failed before exposing any job steps; the job returned an empty step list and no logs. Consequently the newly added PostgreSQL acceptance commands have **not been demonstrated to execute**. This is an infrastructure blocker, not a test pass or a test failure.

Do not merge, deploy, or declare PostgreSQL cutover complete until a functioning runner executes every workflow step, all JUnit reports are inspected, and the remaining backup/restore and uploaded-file storage gates are signed off.

## Supplier verification review concurrency guard — 2026-11-26

The admin document-review route now checks the affected-row count from its conditional `UPDATE ... WHERE status='pending'` before creating notifications or audit events. If another admin has already changed the document after the initial read, the stale request rolls back and returns HTTP 409; it cannot overwrite the first decision or emit duplicate side effects. A regression test covers repeated review requests and verifies the original decision, audit history, and notification count remain unchanged.

The change is committed on `development` as:
- Application: `005783564c76dde6868ddc66927ed6228d3facd7`
- Regression test: `12b8f3250b691556bb357291d140994b3240fa8f`

The regression test is stored but has not been executed successfully because GitHub Actions has not provisioned a runner. This change does not close the broader private-file persistence/object-storage, backup/restore, or production security gates.

## Invoice balance serialization — 2026-11-26

Manual payment posting and full payment reversal now serialize balance-changing work at the invoice level:
- PostgreSQL: acquire `SELECT ... FOR UPDATE` on the invoice row before reading the balance or writing a payment/reversal.
- SQLite: begin an immediate write transaction before reading the balance when no transaction is already active.
- Reversal resolves the payment's invoice, locks that invoice, then reloads the payment/invoice data before checking and recording the reversal.

This closes the race where two different payment references could each validate against the same outstanding amount and collectively overpay an invoice. A regression test covers partial payment, rejection of an overpayment, acceptance of the exact remaining balance, and the resulting ledger event count.

Commits on `development`:
- Application: `8f3edc523ca0edffd68508d7a79aaddc168af58d`
- Regression test: `c8caa96fefee1ec95ee804c0dbd38a4cd43fb5bc`

The test is committed but has not been executed successfully. CI runner provisioning remains an unresolved release blocker; PostgreSQL concurrency acceptance still requires a live PostgreSQL test environment. This guard does not replace payment-gateway reconciliation or bank-statement reconciliation.

## Commission invoice creation serialization — 2026-11-26

Commission draft invoice creation now serializes access to the source accrual before checking that it remains approved and before creating the invoice/link:
- PostgreSQL locks the accrual row with `SELECT ... FOR UPDATE`.
- SQLite starts `BEGIN IMMEDIATE` when no transaction is active.
- The existing one-to-one constraints on `commission_accrual_invoices.accrual_id` and `invoice_id` remain the database-level duplicate barrier.
- The regression test additionally asserts that a repeated draft request leaves exactly one invoice link, one commission-accrual invoice event, and one draft audit entry.

Commits:
- Application: `74f6281d43b7eade97cb409586b5dc63254e87dd`
- Regression test: `a494efbf73e2928044a4e2409bacd4c90b9111f7`

The regression test is committed but has not been executed successfully. This is not evidence of a live concurrent multi-admin test; PostgreSQL concurrency acceptance still requires a working CI runner and PostgreSQL test service.

## Listing image rollback cleanup — 2026-11-26

Listing images are written before the listing database transaction. The listing create/edit route now wraps the metadata write, audit entry, admin notifications, and commit in one guarded block. If any part fails, it rolls back the database transaction and removes the newly uploaded image, preventing orphaned files. The existing replaced image is removed only after the new metadata transaction commits.

Regression test: `test_listing_image_is_removed_when_database_transaction_fails` simulates an audit persistence failure after the image has been saved and verifies both that the file is removed and that no listing row remains.

Commits:
- Application: `c0f0a950c00a1894d7963ca253ac0ba41efe56bb`
- Regression test: `80da3b91e22eef5e1631657b868074eba069036a`

The test is committed but not yet executed successfully. This addresses local transaction/file consistency, not multi-instance shared storage or offsite backup.

## Private document path validation — 2026-11-26

The company verification download endpoint now validates the stored filename against the UUID-based filename format and the allowed PDF/JPG/JPEG/PNG extensions, resolves the final filesystem path, verifies it remains inside the private company-document directory, and checks that the stored MIME type matches the file extension before serving it. This is defense in depth against corrupted or tampered database metadata becoming a path traversal/file disclosure.

A regression test inserts a deliberately tampered relative path and verifies the private download endpoint returns 404 rather than serving a file outside the private document directory.

Commits:
- Application guard: `5adcc5f1dcadfd43c9f152e4335eb556416382fd`
- Regex correction: `a593154c06df8dd1475627ca7b19f2dc75295e79`
- Regression test: `c6718f3b728bb6a03b8b1e85a839581ddc86463f`

The test is committed but not executed successfully yet. Private document files still rely on the configured persistent upload volume; a shared object-storage backend and offsite backup are not implemented.

## Media integrity audit command — 2026-11-26

Added `flask --app app audit-media` to compare database references for listing images and private company documents with files on the configured upload volume. Default mode is dry-run and reports missing referenced files and orphan files without deleting anything. Explicit `--delete-orphans` enables deletion only for regular orphan files whose names match the UUID and allowed-extension formats generated by the upload handlers; unrelated files and symlinks are left untouched. Deployment guidance warns to run cleanup in a single-instance maintenance window and notes that database backups do not include uploaded files.

Commits:
- CLI command: `a09a50b6f8b3fe28cc5db0e7cdce7bc45cdce4d4`
- CLI regression test: `8a5b2baa7e1bd36b80c0098a3d7105135d720bc9`
- Deployment instructions: `3fffe4eff0ad8ea89c974784c4839da90dc14617`

The CLI regression test is committed but has not been executed successfully. File storage is still local to the configured persistent volume; shared object storage, external file backups, and restore drills remain release requirements.


Media cleanup hardening commits:
- Restrict orphan candidates to generated UUID filenames: `b292c6906be9803ad24f1c10e71dbab9b8a6caff`
- Test that unrelated root/private files survive explicit cleanup: `fef8faeea8da3029a1d7145b054eee90df7da770`
- Deployment usage clarification: `e0af34bd87d3ecc0703485a92a134669fe3261b4`

## Unpublished listing image cache protection — 2026-11-26

The listing media endpoint now distinguishes public approved/active images from owner/admin previews of pending or inactive listings. Preview responses are marked `private, no-store, max-age=0` with `Pragma: no-cache`; only approved images from active suppliers retain the public 24-hour cache. All image responses also set `X-Content-Type-Options: nosniff`. A regression test checks the private preview and public approved cache headers.

Commits:
- Application: `5e35ee80a7b7c2aae7252e90a09a46bc9cfacd85`
- Regression test: `97fda64a3592a29bce05e0003cf2f41adcdfffde`

The regression test is committed but not yet executed successfully.


## Backup integrity follow-up — 2026-11-26

SQLite backup creation now checks both `PRAGMA integrity_check` and `PRAGMA foreign_key_check` before reporting success. Restore validates the same two conditions against the source backup before creating the pre-restore snapshot or replacing the active database. A source with broken foreign-key references is rejected without touching the active database. Regression coverage is committed; execution remains pending until GitHub provisions a runner.


## Quotation revision history completion — 2026-11-26

Every pre-acceptance supplier revision now archives the previous submitted values with a monotonically increasing revision number before updating the current quote. The history table rejects UPDATE and DELETE, and dashboard queries scope history to the RFQ buyer, the submitting supplier, or admin. Regression coverage verifies the archived price/revision number and append-only protections. The test is committed but has not yet been executed successfully because GitHub Actions runner provisioning remains blocked; implementation is present, acceptance is pending.


## Buyer/supplier contact privacy update — 2026-11-27

On `development`, the dashboard data queries for buyer/supplier quotation and order views no longer select counterpart phone numbers. The UI states that contact details remain private and directs users to RFQ, quotation notes, order status, in-app notifications, and dispute handling. Admin-level account review remains separate.

Regression assertions were updated for the accepted-quotation and order-confirmation paths:
- accepted buyer quotation does not render supplier phone;
- accepted alternative quotation does not render supplier phone;
- supplier order confirmation does not render buyer phone.

Application commit: `a1470d15e6b308cf37d3bcd6d4c375d853e7f2dc`
Regression test commit: `7ab698a142753955d99e21a3c7382a01eb8ba009`
Policy and FAQ copy update: `5722e539c2ec9b6b6e8fe29d2bff1f7aae63b260`

The latest queried commit status returned no status checks; this is not a green CI result. The regression suite must still execute on a functioning runner. Contact masking reduces direct-lead leakage but cannot prevent external identification, Order-scoped messaging, listing reporting, and admin moderation now exist on `development`; dedicated message abuse reports and successful CI execution remain open.
\n\n## Order messaging implementation — 2026-11-27\n\n`development` now includes order-scoped buyer/supplier conversation at `/order/<id>/messages`. Access is restricted to the order parties and authorized admin; message records are append-only, bounded to 4,000 characters, sender-rate-limited (20 per five minutes), and counterpart notifications are created. Basic regex controls reject phone-like strings, email addresses, URLs, and common direct-contact/external-payment phrases. A dashboard link opens the thread.\n\nSQLite schema and backup/health checks include `order_messages`; PostgreSQL migration `0004_order_scoped_messaging.sql` is wired into the migration runner and application migration ledger version 16. A focused regression test covers access isolation, message persistence, notifications, and contact filtering. The test has not yet been executed by a successful GitHub Actions runner; do not treat this as CI acceptance or production approval. Admin abuse reporting/moderation and stronger bypass controls remain outstanding.\n

## Order-message bypass filter hardening — 2026-11-27

The order-thread contact guard now normalizes Unicode compatibility characters and removes invisible formatting characters before checking email/URL/contact patterns. It also detects common spaced-out bypass terms (for example, spelling a messaging-app name with separators) and phone-length digit sequences. Regression cases were added for obfuscated messaging-app wording and a zero-width character inserted into an email address.

Commits on `development`:
- Filter hardening: `ec128d89a7ee3395c6fac4b0c8310498936d3e11`
- Regression cases: `153466516ebf8fb447e7240ab1757d76aaa908f2`
- Test fixture correction: `87c858783c5343a9b1760555c4b1547f12680d89`

These changes are defense-in-depth, not a guarantee that users cannot exchange external contact details. The regression suite has not been executed by a successful CI runner. Continue to use moderation, platform messaging, transaction milestone records, and clear platform value/fee policy; do not claim complete bypass prevention.


## CI execution status — 2026-11-27

GitHub Actions run [45924196900](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45924196900) concluded `failure`, but its job record shows `runner_id=0`, no runner name, and no executed steps. This indicates the job did not reach test execution. Treat it as a GitHub Actions runner allocation/availability failure; it provides no pytest pass/fail evidence. Retry when a runner is available and inspect the job log before changing application code based on this run.


## CI runner check — 2026-11-27 (latest inspected)

Latest run inspected: [45926364548](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45926364548), commit `2d6385a578cc9b670f9c3956517fcddbfa0c32b7`. Job metadata again reports `runner_id=0`, an empty runner name, and `steps=[]`; it finished in approximately two seconds. A retry of the earlier run was also attempted, but the newest push-triggered run has the same pre-step result. No pytest output or JUnit artifact is evidence of execution. This remains an Actions runner allocation/availability blocker, not a code-test verdict.

## Message-level moderation follow-up — 2026-11-27

The order-message moderation specification is committed at [docs/ORDER_MESSAGE_MODERATION.md](ORDER_MESSAGE_MODERATION.md) (`e57f3f2ab838d071414d66681a198133e35a02af`). Dedicated message reports and their admin queue are **not implemented yet**. The order thread's contact filter and the separate listing-report queue do not substitute for message-specific report handling. The implementation must include SQLite/PostgreSQL migration parity and focused authorization/privacy/concurrency tests before this item can be marked complete.


## Order-message abuse reporting — implementation committed 2026-11-27

The development branch now includes report controls on counterpart messages, server-side order-party and sender authorization, category and explanation validation, duplicate-open suppression backed by a partial unique index, an admin-only moderation queue, conditional review/action/dismiss decisions, reviewer metadata, audit events, notifications, SQLite schema, PostgreSQL migration 0005 and runtime registration, health-table check, dashboard navigation, and focused smoke regression coverage.

Commits:
- Application workflow and SQLite schema: 1cc5f16ad9e3ce6e4ef92e6296e5ec59a98b1398
- PostgreSQL application migration registration: 1bfb6a8387fedee71058e32c6ac3ca88547afafe
- PostgreSQL migration file: 72714dadec998be8ceafceb8d653aade599f83d1
- Regression test: d3e44fd49dd7bcd756bd7b3b4315c6e9d6989d1e
- Admin dashboard navigation: e5e3b18f9ec5d6bdcd9a52d2647edcf447743241

Implementation is committed; tests have not yet executed successfully. Acceptance remains pending until SQLite and PostgreSQL test runs, concurrency behavior, and report privacy are verified on a functioning CI runner.


## 2026-11-27 — Message-report race and regression fixture

The message-report endpoint now inserts atomically against the partial unique index, so concurrent duplicate submissions are suppressed without a check-then-insert race. The focused test fixture was aligned to the live RFQ schema, duplicate admin creation was removed, and assertions now require admin notification and deny the moderation queue to non-admin users. Commits: [c691b2d](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/c691b2d2974c57f8f06e6e29b765f6e77f458bb5), [b8166f3](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/b8166f36beff7c7225a6fa432816b92dcc550919), [9bd3415](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/9bd34156ff1103c0caaa240864fdcc6b77395c38). Latest run [45928758894](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45928758894) again failed before runner allocation: runner_id=0, empty runner name, and zero steps. This is not a pytest pass or failure; acceptance remains pending.


## 2026-11-27 — Completed-order mutual reputation

Implemented one-time mutual ratings for buyer and supplier after an order reaches `completed`. Each side can score punctuality, quality, and communication from 1–5; ratings are tied to the completed order, unique per reviewer/order, and reflected as an average plus count on each party's dashboard. Optional comments are capped and screened for off-platform contact/payment details. Non-parties, non-completed orders, and repeat submissions are rejected. SQLite schema version 18 and PostgreSQL migration 0006 are registered. Main implementation commits: [dbc4f90](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/dbc4f90eab29fe844a5a7ea474612087a9e493da), [18d3ebc](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/18d3ebc75892a20b744d0fe66ad4741c92fed2b9), [511e457](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/511e457e92284b607b7d7fa4387c897e942c70d5), [d8c8dda](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/d8c8dda824f627ca5d1944573998404a2b44d37a), [d513e88](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/d513e88d3c5c4d7ad9568a5f393d00d70b297b2a), [e3f2149](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/e3f2149a2d3993e8cddbdc24c6331db34096adbe), [42b6d0a](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/42b6d0a8cd9158de389c440a3618241f8300572f). Acceptance remains pending until GitHub Actions allocates a runner and completes the tests.


The review comment scanner's regular-expression escapes were corrected in [6b288af](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/6b288af3f972d06ae87daa35e01298847c170c0f). Latest Actions run [45929254879](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45929254879) still terminated before runner allocation (runner_id=0, empty runner name, zero steps); the suite has not executed.


Reputation is now shown to counterparties at the point of decision: buyers see supplier average and rating count in quotation comparisons; suppliers see buyer reputation in matching RFQs. These scores are based only on one-time reviews attached to completed orders. Commits: [4fc8417](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/4fc8417c35f6dbe56cc6a066cb3c907b926be356), [4afd07d](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/4afd07d0fd0cacbee08efb6b06450de1f2aa8e49). The latest workflow run [45929343255](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45929343255) still ends before any job step because GitHub did not allocate a runner.


## 2026-11-27 — Order milestone evidence

Implemented supplier-submitted milestones for mobilization, dispatch, arrival, inspection, and handover. Buyer acknowledgement is one-time and append-only; rejection with a required explanation automatically creates a delivery dispute and notifies admins. Evidence records accept a text description and document reference code rather than external URLs, reducing contact leakage. SQLite and PostgreSQL enforce append-only evidence and acknowledgement rows. PostgreSQL migration [0007_order_milestones.sql](https://github.com/agusbudiantoerp-web/Alat-Hub/blob/development/migrations/postgres/0007_order_milestones.sql) is registered as app migration version 19; SQLite-to-PostgreSQL importer now covers all 28 schema tables and carries the new guards. Implementation commits: [d07d5bc](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/d07d5bc5ed2aa3ed6e9dc8ad05ddeb216188171d), [5804c4d](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/5804c4d7e4d1a617fc9e81fe938346495eb70944), [d906a00](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/d906a0017271a87f291c36bb7801ce183034b87e), [d8904db](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/d8904db764b9b91451a27eecc1a33924364e74eb), [c96dfbf](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/c96dfbf37ce2f73f27281d9ff1445de020d9054c), [74f75ba](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/74f75ba1f0ad7c9c32c0f877ab19a5f8ae50deac), [7ab8109](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/7ab8109b866d9d4139bca5ea3258dcd1ba98c71d), [346b165](https://github.com/agusbudiantoerp-web/Alat-Hub/commit/346b1657b895f3a94d4c27d548efdf8086fdf02a). Test execution remains pending because GitHub Actions has not allocated a runner in recent runs.


The SQLite-to-PostgreSQL importer allowlist was reconciled against the live SQLite schema: all 28 tables are now included, with 13 append-only guards carried into PostgreSQL. A structural consistency check confirmed zero missing/extra tables and the expected guard/migration ledger entries. Latest Actions run [45929914627](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45929914627) still failed before runner allocation (runner_id=0, no runner name, no steps), so this structural check is not a substitute for executing pytest.


## 2026-11-27 — Private order evidence attachments

Milestone records now support private PDF/JPG/PNG attachments up to 5 MiB. The application checks the file signature or decodes image content, stores generated UUID names under `UPLOAD_FOLDER/private/order-evidence`, and exposes a download endpoint only to the order parties or an admin. Responses are forced downloads with private/no-store, nosniff, and sandbox headers. Attachment metadata is append-only. PostgreSQL migration [0008_order_milestone_attachments.sql](https://github.com/agusbudiantoerp-web/Alat-Hub/blob/development/migrations/postgres/0008_order_milestone_attachments.sql) is registered as application migration version 20; SQLite-to-PostgreSQL migration coverage is now 29/29 tables and 15 append-only guards. Automated coverage was extended for upload, party-only download, and immutable metadata. **Production blocker:** configure durable private object storage; local filesystem storage is not sufficient on ephemeral hosting. Test execution remains pending until GitHub allocates a runner.


## Private evidence storage — 2026-11-27

Status implementasi: adapter lokal/S3-compatible sudah di-commit ke branch development. Route upload/download order evidence menggunakan adapter dan tetap memeriksa otorisasi order sebelum file dikirim. Bucket tidak boleh publik; tidak ada public object URL atau presigned URL. S3 PutObject meminta SSE AES-256 dan Cache-Control private/no-store. Skrip `scripts/migrate_private_evidence_to_s3.py` mengunggah bukti lokal yang sudah ada dan memverifikasi SHA-256 tanpa menghapus sumber.

Release blockers:
1. Belum ada bucket S3-compatible atau secret provider yang dikonfigurasi/diuji pada staging.
2. Migrasi existing evidence belum dijalankan; jangan ubah backend ke S3 sebelum migrasi terverifikasi 100%.
3. CI terbaru masih gagal sebelum runner memulai job (steps kosong), sehingga belum ada hasil pytest dari run tersebut.
4. Tetap lakukan backup dan restore drill serta uji akses buyer/supplier/admin dan penolakan outsider sebelum production.


## Supplier verification enforcement — 2026-11-27

An admin-approved NIB is now the prerequisite for public supplier discovery and quotation submission. Unverified suppliers may upload documents and preview their own draft listings, but their listings are not published to buyers, RFQ matching/notifications exclude them, and quote submission is denied. Admins cannot approve a listing before NIB approval. Supplier NIB review is an internal AlatHub document check, not an authoritative government validation.

Company verification files and order milestone evidence now use separate private object-storage prefixes. Existing local files for both tables must be migrated and SHA-256 verified before switching production to S3-compatible storage.


Buyer companies may also submit NIB through the shared company verification workflow. This is voluntary and shown to suppliers as a trust signal on RFQs. The latest NIB submission controls the status; a newer pending/rejected document temporarily removes the verified state until an admin reviews it.


CI check terbaru pada branch development: run 45936589182 gagal sebelum runner menjalankan step; job tidak menyediakan daftar steps (null). Retry kedua juga gagal sebelum step. Dengan demikian tidak ada hasil pytest untuk commit tersebut; jangan menyebut test suite lulus.


Latest verification-gate regression commit: cda8d87df7c0518ea189ea86042d4e29cdcc8376. GitHub Actions run [45936761733](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/45936761733) and retry attempt 2 both ended before any runner steps were created (steps=null). No pytest assertions were executed; source-level implementation and test fixtures are committed, but executable acceptance evidence remains pending.
