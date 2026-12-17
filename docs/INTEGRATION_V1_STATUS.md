# AlatHub V1 Integration Branch Log

This branch is an isolated integration target. The default `main` branch is intentionally unchanged during integration and acceptance testing.

## Branch
- Integration branch: `integration/alathub-v1`
- Starting point: `main` at `1c4ae0a6ca7b4620e7340e57174c369f9814187a`
- Do not deploy this branch directly to production.

## Integrated pull requests
The following PRs were merged into this integration branch only, after checking the exact PR head CI result and GitHub mergeability:
- #6 RFQ site-visit scheduling foundation
- #13 verified-supplier rental operations and evidence access
- #14 order-document access revocation after verification loss
- #15 delivery-evidence access revocation after verification loss
- #16 verified-supplier listing-photo upload and private-read controls
- #17 awarded-RFQ chat access revocation after verification loss
- #18 verified-supplier delivery update controls
- #19 verified-buyer payment submission controls
- #21 verified-company RFQ lifecycle controls
- #23 verified-buyer goods-receipt controls
- #25 admin payment review queue filters and pagination
- #26 pending-tenant dispute remedy access tests
- #28 company verification approval notifications
- #29 supplier listing moderation notifications
- #30 buyer notification for new supplier quotes
- #31 supplier RFQ invitation email notifications
- #32 company verification rejection email notices
- #33 company suspension email notices
- #36 matched-RFQ email alerts for verified suppliers
- #37 RFQ closure email notifications
- #39 commission paid/waived email notices
- #40 dispute workflow email notifications
- #41 order-document and warranty email notices
- #43 RFQ site-visit scheduling email notifications
- #45 payment-provider redirect protections
- #46 late Midtrans settlement reconciliation
- #47 V1 production-readiness release gates

## Held for conflict resolution or further review
| PR | Scope | Current handling |
|---|---|---|
| #2 | Company accounts foundation / RC22 integration | GitHub reports merge conflict; major foundation PR requires separate audit and conflict resolution |
| #9 | Completed-order reviews and moderation | Draft PR; do not merge until marked ready and reviewed |
| #12 | Legacy/canonical contact-exchange guard unification | GitHub reports merge conflict; port/rebase required |
| #22 | Verified-tenant order status commitments | GitHub reports merge conflict |
| #24 | Safe rental exits while supplier verification is pending | GitHub reports merge conflict |
| #27 | Rejected-company correction access | GitHub reports merge conflict |
| #34 | Supplier email for direct RFQ invitations | GitHub reports merge conflict |
| #35 | Buyer email when supplier declines RFQ invitation | GitHub reports merge conflict |
| #38 | Payment and fulfillment transactional emails | GitHub reports merge conflict |
| #42 | Cross-tenant order financial snapshot consistency | Superseded by PR #55; core financial snapshot guard and regression coverage are now ported directly into this integration branch |
| #44 | Strict internal transactional email targets | GitHub reports merge conflict |
| #55 | Commission and invoice cross-tenant consistency | Core tenant-link validation and regression coverage have been ported directly into this integration branch in commits `4ef868c` and `3372365`; original PR remains separate and is not a promotion path |
| #56 | Verified-company order commitments and fulfillment updates | Core implementation and regression test have been ported directly into this integration branch in commits `2c8ea3b` and `dc36409`; original PR remains separate and is not a promotion path |

A PR marked conflicted is not considered integrated even if its original branch CI passed. Resolve it against the current integration head, then rerun CI.

## Latest validation status — 6 December 2026
- Integration validation PR: #48, head `dc364097cf53e9d73374f95e1baa0aacf15f0c80` (167 commits ahead of the recorded `main` base).
- Exact-head workflow run `47584264691` failed for both Python matrix jobs before any job step was created; the job step lists are empty and downloadable logs are unavailable.
- PR #55 exact-head run `47584924415` and PR #56 exact-head run `47584931204` showed the same pre-step failure pattern.
- Failed jobs were requested to rerun. These outcomes are classified as CI runner/workflow initialization failures, not application test failures. No PR is approved for merge on this evidence.
- Added an isolated `GitHub runner preflight` job (no PostgreSQL service) to the CI workflow in commit `c77aa15b643203df5fb3436f3d4ed321d8eae4f8`.
- The exact-head run `47587627858` failed the runner-preflight job as well as both Python matrix jobs; all three jobs report no step summaries and no downloadable logs. This isolates the current failure to GitHub Actions job/runner startup rather than the PostgreSQL service or application test steps.
- Integration commits `2c8ea3b` and `dc36409` add database row locks and verified-company gates to order status transitions and fulfillment milestones, plus regression coverage proving pending companies cannot advance orders or create milestone side effects.
- Follow-on commits `4ef868c` and `3372365` validate the buyer/RFQ/supplier relationships before creating or returning commission and invoice snapshots, including legacy records; regression coverage rejects cross-tenant quote links and mismatched legacy ledgers/invoices.
- Contact guard commits `ce7a01d`, `448a43b`, and `5938f5a` add IDN-to-ASCII normalization and Unicode full-stop handling to detect internationalized external domains, with regression tests for Unicode domains and separators. `d792763` documents the text-only moderation boundary and need for manual review of image/QR contact attempts.
- Upload-control commits `0968033`, `a9626b7`, `dbb85d4`, and `5eb8244` apply the same contact guard to filenames for listing photos, rental evidence, delivery evidence, and order documents. Client-supplied path components are stripped and filenames are capped at 255 characters; regression tests reject email-bearing upload names.
- Exact-commit workflow runs `47589886216` (app change) and `47589894450` (regression test) again failed all jobs before any step summaries were created; runner-preflight and both Python matrix jobs have `steps: null`, with no downloadable job logs. Application test results therefore remain unknown, not failed or passed.
- PR #55 and #56 remain separate and unmerged; their relevant security changes are now ported to this integration branch. The original PRs are not promotion paths.
- Exact-commit runs `47590759370` (filename validation code) and `47590804898` (filename regression tests) also failed before any steps were created across runner-preflight and both Python matrix jobs; no downloadable logs are available. This repeats the runner-startup failure pattern; the newly added test results remain unknown.
- The production go-live checklist now explicitly includes IDN/Unicode contact-evasion tests, upload filename checks, and manual image/QR contact moderation.
- Recheck after GitHub-hosted runner availability is restored. Require runner-preflight, both Python 3.11 and 3.12 jobs, migration/schema checks, and SQLite/PostgreSQL pytest suites to execute and pass before promotion.

## Integration rules
1. Merge only into this branch, never directly into `main`, during the integration phase.
2. Check dependency order and changed-file overlap before each merge.
3. Require green GitHub Actions checks for the exact PR head after retargeting.
4. Recheck mergeability after GitHub recalculates the merge result.
5. Run the full test suite and buyer/supplier/admin end-to-end acceptance flows after the batch is integrated.
6. Review database migrations, payment reconciliation, tenant authorization, private file access, and off-platform contact controls.
7. Record failures and fixes before considering promotion to `main`.

## Production hold points
- Do not enable live online payments until merchant onboarding, production credentials, canonical webhook configuration, and sandbox/UAT are accepted.
- Text-based contact scanning is heuristic; it is not OCR/QR or image-based moderation.
- Production infrastructure, backups/restore, monitoring, and rollback must be verified before deployment.

### Dispute input validation hardening — 6 December 2026
- Dispute creation now accepts only the five UI-supported categories (delivery, quality, payment, scope, other) and enforces the 80-character category and 5,000-character description limits server-side.
- Admin resolution notes are contact-screened and capped at 5,000 characters before any dispute state or audit mutation.
- Regression coverage rejects unsupported categories and oversized resolution notes while asserting that the existing dispute remains open and no duplicate dispute is created.
- These source and test changes are committed to the integration branch; execution remains pending because the current GitHub Actions runner issue prevents job steps from starting.

### Payment and refund reconciliation visibility — 6 December 2026
- The admin payment queue now identifies the payment method and, for Midtrans Snap, displays sandbox/production mode and the provider order ID needed for provider-side reconciliation.
- The queue calculates the amount already refunded and remaining refundable balance per payment. The refund form's browser-side maximum is set to the remaining balance; server-side order locking, cumulative refund validation, normalized unique bank references, audit logging, and notification controls remain authoritative.
- Fully refunded payments no longer show another refund-entry form. The UI explicitly states that a refund entry is only recorded after the bank transfer has actually been made; AlatHub does not execute the bank transfer or escrow itself.
- Regression coverage checks partial and fully refunded balances, remaining input limits, hidden refund form after full refund, and Midtrans provider metadata in the admin queue.
- Private order documents, delivery evidence, and rental evidence remain stored through the private-storage adapter and are served through authenticated, tenant-scoped routes with `private, no-store` headers; public listing photos are exposed only for published listings of verified suppliers.


### RFQ site-visit compliance serialization — 6 December 2026
- Site-visit creation now locks and refreshes the selected supplier company row before checking its verified status and invitation/quote relationship.
- This serializes new visit requests with concurrent supplier verification changes, preventing a stale eligibility read from creating a visit for a supplier whose verification is being revoked.
- This is a source-level concurrency hardening change. Runtime regression and PostgreSQL row-lock behavior remain subject to the blocked CI and staging acceptance gates.


### RFQ site-visit supplier picker consistency — 6 December 2026
- The buyer's supplier dropdown now includes only suppliers with an active invitation (`invited`/`quoted`) or an existing quote, matching the server-side eligibility rule.
- Added a regression test confirming expired invitations are not presented as selectable suppliers.
- Execution remains pending due to GitHub Actions runner initialization failures; no test pass is claimed.


### Duplicate RFQ site-visit request guard — 6 December 2026
- RFQ site-visit creation now rejects a second active (`requested`/`accepted`) visit for the same supplier and RFQ. The already-acquired RFQ row lock serializes concurrent requests before the outstanding-visit check.
- Added regression coverage confirming the second request returns HTTP 409 and does not create another visit.
- Test execution remains blocked by GitHub Actions runner startup; this is not reported as passed.


### Rental request eligibility locking — 6 December 2026
- Buyer rental-request creation now locks and refreshes the listing first, then locks and refreshes buyer and supplier company rows before checking listing publication/type, stock bounds, and verification status. This aligns its lock order with supplier-side booking decisions and avoids trusting stale pre-lock ORM state.
- Added regression coverage that pending supplier verification and an unpublished listing both prevent a rental request and leave no booking row.
- The tests are committed but remain unexecuted because GitHub Actions runner jobs have been failing before step creation; no pass is claimed.


### Latest workflow after rental request locking — 6 December 2026
- Exact-head workflow run `47595182698` completed with failure for Python 3.11, Python 3.12, and runner preflight; all three jobs returned `steps: null`.
- No application test, migration, or schema-check step was created. The rental regression tests are committed but not executed; result is unknown, not pass/fail at the application level.
- PR #48 remains draft and unmerged; `main` remains unchanged pending functioning CI and staging E2E validation.


### Order completion finality — 6 December 2026
- The source audit found that `/orders/<id>/updates` rejected cancelled orders but still accepted new buyer/supplier milestone updates after an order had reached `completed`.
- The route now rejects updates for both cancelled and completed orders with HTTP 409; completed-order corrections must use the dispute/admin support path rather than altering the fulfillment timeline.
- Added regression coverage for buyer and supplier attempts after completion and verifies no update or audit row is created.
- Commits: `a0a842b` and `369d5c1`.
- Tests have been added but not executed. GitHub Actions runner initialization remains the validation blocker; do not merge or deploy based on source review alone.


### Delivery evidence finality — 6 December 2026
- `/orders/<id>/deliveries/<delivery_id>/evidence` now rejects buyer and supplier evidence uploads after the parent order reaches `completed` or `cancelled` (HTTP 409), after tenant and supplier-verification authorization checks.
- Regression coverage extends the end-to-end delivery/receipt workflow: after finalization, both supplier arrival evidence and buyer receipt evidence are rejected and the evidence row count remains unchanged.
- Commits: `6b5d1d4` and `4335c36`.
- Source-level review only; tests have not been executed because the repository's GitHub Actions runner initialization issue remains unresolved.



### Midtrans reconciliation and refund-aware payment state — 6 December 2026
- Commits `468582f`, `ede8967`, `1699b52`, `156323b`, `8c40717`, `0b3a2d9`, `3e977ab`, `731e5aa`, `a9339ae`, and `078811b` add a shared refund-aware payment summary and tests; order detail, admin payment queue, and operational CSV now distinguish gross payment, cumulative refunds, net retained funds, remaining refundable amount, and effective state (`paid`, `partially_refunded`, `refunded`, `pending`, `failed`, or `refund_overrun`).
- Webhook and reconciliation now use one locked canonical-status transition function. Admins can request a provider status refresh for a submitted Midtrans attempt through the payment queue. A Flask CLI command (`flask --app wsgi reconcile-midtrans --older-than-minutes 10 --limit 100`) queries stale submitted attempts independently of webhooks. Provider timeouts are reported and leave the payment attempt available for a later retry.
- Payment event idempotency is based on the semantic canonical status fields rather than the full webhook JSON, so repeated inquiries/notifications for the same provider state do not create duplicate ledger events or repeat payment side effects. The order/payment row-lock sequence is shared between webhook and reconciliation.
- Added regression tests for partial/full refund state presentation and CSV reporting, and for pending -> repeated pending -> settlement recovery via admin reconciliation without sending a webhook.
- **Validation status:** source changes are committed to the integration branch, but they are not yet accepted as tested. Exact-head Actions run `47619299674` for commit `731e5aa` failed in all three jobs before any steps were created (`steps: null)); this is not evidence that the new tests passed or failed. The latest commits after that run also need a fresh exact-head run. Keep PR #48 draft/unmerged; do not deploy until CI executes migrations and the full SQLite/PostgreSQL suites, then perform Midtrans Sandbox E2E.



### Exact-head CI retry after reconciliation implementation — 6 December 2026
- Latest source/test head at this checkpoint: `fc1b1d9f6f10d87d860b8d3a9a4fcc8302cca7c0`.
- Exact-head workflow run `47619516659` was retried (attempt 2). Python 3.11, Python 3.12, and runner-preflight all again failed with `steps: null`; GitHub's job-log download returned `BlobNotFound`. No compile, migration, SQLite, or PostgreSQL test step ran.
- This is an infrastructure validation blocker; it is not evidence that the implementation passes or fails application tests. Keep PR #48 draft/unmerged and do not deploy.


### Midtrans retry and late-settlement concurrency — 7 December 2026
- A second-payment edge case was found during source review: after one Midtrans attempt expires, the buyer may create a new submitted attempt. If the earlier attempt later settles, the previous partial unique index (submitted OR verified) rejected the settlement transition because the newer attempt was still submitted.
- The payment guard now enforces only one submitted attempt per order. A previously rejected attempt can be reconciled to verified even when a newer attempt is pending; multiple verified rows are retained as separate real-money receipts so an accidental double payment can be refunded against the correct payment record.
- Added Alembic revision 0033_payment_attempt_active_index, updated SQLAlchemy metadata, expanded the admin-reconciliation regression to create a newer submitted retry before the old attempt settles, and advanced the PostgreSQL schema gate to require revision 0033.
- Commits: e673a60, 89df0ae, 25763a9, 9edac81, and 84faa55.
- This is source-integrated only; tests and migration have not executed successfully in GitHub Actions. Latest retrievable run logs returned BlobNotFound; all jobs reported no step summaries. Do not infer an application test result from this runner/logging failure.
- PR #48 remains draft/unmerged; no promotion to main or production deployment is authorized.


### Multiple Midtrans receipts and checkout lockout — 7 December 2026
- Follow-up review found that a late verified settlement can coexist with a newer submitted retry. Selecting an arbitrary first active row could pick the retry and allow a further checkout even though the order already has a verified receipt.
- Checkout now explicitly checks for any verified payment before reusing/creating a submitted attempt and returns HTTP 409 when a verified receipt exists.
- Order detail now lists every payment attempt/receipt separately, with refund totals and net retained amount calculated per payment record. This avoids presenting only the newest attempt as if it represented the entire order's payment history.
- Added a regression test for a verified late settlement plus a newer submitted retry; it asserts checkout is blocked before contacting Midtrans and no additional payment row is created.
- Source/test changes are committed but not executed; GitHub Actions runner initialization remains an acceptance blocker. Keep PR #48 draft/unmerged.


### Multi-receipt refund allocation and report consistency — 8 December 2026
- Extended order-detail refund history to identify the originating payment record for every refund, so refunds against separate verified receipts cannot be mistaken as one pooled transfer.
- Expanded the refund-aware order/CSV regression to model two verified receipts (Midtrans Rp1,000,000 and manual bank transfer Rp500,000) with independent partial refunds (Rp250,000 and Rp100,000). The expected retained amounts are Rp750,000 and Rp400,000 respectively, shown separately for each receipt and its own refund reference.
- The operational CSV remains a payment-level ledger: each payment row is keyed by `order_id` and carries its own gross/refund/net/effective status. It is not a single consolidated order-balance statement; order-level settlement accounting and accounting-system reconciliation remain a separate acceptance item.
- Commits: `e8df36e`, `4674992`, and `94e8a2f`.
- Source/test changes are integrated but have not been executed. Keep PR #48 draft/unmerged until exact-head CI, migration/schema checks, and Midtrans Sandbox E2E pass.
### Order-level settlement and commission reconciliation — 8 December 2026
- The admin operational CSV now adds one `order_settlement` row for every order selected by the order-created date range, alongside the existing order, payment-receipt, commission, and dispute rows.
- Settlement aggregation intentionally reads the complete payment history for each selected order, even when an individual receipt predates the selected report window. This prevents a date-filtered order report from omitting older receipts that still contribute to the order's current financial position.
- `verified_gross_received_idr` sums only payment records in `verified` state. `verified_refunded_idr` sums refund entries linked to those verified receipts. `verified_net_retained_idr` is gross verified receipts less those refunds. `pending_payment_idr` is reported separately and never counted as cash received.
- `outstanding_balance_idr` is invoice total less verified net retained; it can be negative when the order is overpaid. `overpayment_idr` separately reports the positive excess above invoice total. The export does not silently cap or discard overpayment/negative-balance information.
- The settlement row also carries the immutable commission snapshot basis, amount, and current ledger status. Commission remains based on the accepted quote's item subtotal snapshot (excluding tax and delivery charge), and becomes due only after order completion. The system does not automatically deduct or transfer commission. A cancelled/refunded order's commission is not silently waived; an admin must use the explicit waiver workflow with a reason.
- Added regression coverage for two verified receipts, independent partial refunds, one pending receipt, a receipt outside the selected report window, overpayment, and the commission snapshot. Expected sample reconciliation: invoice Rp1,000,000; verified gross Rp1,300,000; refunds Rp200,000; net retained Rp1,100,000; pending Rp150,000; overpayment Rp100,000; commission Rp20,000.
- Source and regression test are committed to `integration/alathub-v1`. GitHub Actions exact-head execution remains unverified; do not interpret committed tests as passing. Keep PR #48 draft/unmerged and `main` unchanged until executable CI, migration/schema checks, and staging E2E validation pass.
### Exact-head CI retry for settlement report — 8 December 2026
- Exact integration-head push run `47933749382` and pull-request run `47933763374` both failed before any job steps were created. Runner-preflight and both Python matrix jobs reported `steps: null`; no job logs were downloadable.
- A retry of the failed pull-request jobs was requested and returned the same pre-step failure pattern. Python compilation, migrations, schema validation, SQLite tests, and PostgreSQL tests therefore remain unexecuted/unverified for this head.
- This is classified as a GitHub Actions runner/job initialization blocker, not an application test failure or pass. Keep PR #48 draft/unmerged; do not promote to `main` or deploy.
### Settlement CSV numeric-safety correction — 8 December 2026
- The settlement export now emits calculated monetary fields as numeric strings directly, rather than passing negative balances through the spreadsheet-formula guard. This preserves negative outstanding balances as usable numeric values while free-text fields remain formula-escaped.
- The new regression test now strips the UTF-8 BOM correctly before `csv.DictReader` parsing, checks all 26 settlement columns, and verifies the negative balance remains numeric text without a formula-escape apostrophe.
### Commission settlement evidence in order reconciliation — 8 December 2026
- The order-level settlement row additionally exposes the commission rate in basis points, payment reference, paid timestamp, and waiver timestamp. This makes a commission ledger's current state and its recorded settlement/waiver evidence visible beside the order's receipt/refund reconciliation.
- The settlement regression now validates all 30 CSV columns and checks the commission rate and empty paid/waiver evidence for a commission that is currently due.

## Midtrans late duplicate settlement alert — 8 December 2026

- A late settlement for a previously rejected Midtrans attempt can arrive after another payment attempt for the same order has already been verified.
- The reconciliation handler now preserves the newly confirmed receipt as a verified payment fact, records the gateway event as `duplicate_paid_receipt`, and sends an admin notification/email plus an audit event requiring duplicate-receipt review and refund handling.
- The duplicate receipt is not presented as an ordinary single-payment success to the buyer/supplier. The original verified payment remains unchanged.
- Regression coverage: `test_late_midtrans_settlement_after_another_verified_receipt_alerts_admin`.
- This is source-level integration only until GitHub Actions executes the test suite and the PostgreSQL/SQLite matrix successfully.

- Admin operations visibility: the payment reconciliation queue now highlights gateway events classified as `duplicate_paid_receipt` and `paid_after_cancelled_order`, and lists other verified receipts on the same order for review. Regression coverage also checks that the duplicate-settlement warning is visible in the admin queue.
- Admin notification links for late duplicate settlements and payments received after order cancellation now open the payment queue with `status=all`, so verified exception receipts are visible immediately rather than hidden by the default submitted-only filter.


### Manual bank-transfer receipt after order cancellation — 8 December 2026
- Source review found that an admin could verify a submitted manual bank transfer after its order had already been cancelled. The receipt must remain recorded as a real verified payment fact, but it must not look like an ordinary payment that can restart fulfilment.
- Manual verification on a cancelled order now adds an explicit warning to the payment record, writes a dedicated audit event, and sends an admin notification/email linking to the all-status payment queue. The order remains cancelled and ordinary buyer/supplier payment-success notifications are suppressed.
- The payment queue surfaces this warning for follow-up and refund evidence. A regression test covers the cancelled order, private transfer proof, verified receipt, audit, admin outbox/notification, queue visibility, and absence of ordinary success notices.
- Source/test changes are committed only; GitHub Actions still fails before runner steps are created, so this regression is not yet executed. Keep PR #48 draft/unmerged.


### Payment-method-specific proof guidance in admin queue — 8 December 2026
- Source review found the admin payment queue unconditionally displayed the missing manual bank-transfer proof warning for every payment method, including Midtrans Snap. This could confuse admins because Midtrans must be reconciled against the provider API and does not use an uploaded bank-transfer document.
- The queue now requests private transfer proof only for `bank_transfer_manual`; Midtrans displays explicit provider-status reconciliation guidance instead. Regression assertions verify that the Midtrans row no longer displays the manual-proof warning.
- The change is integrated on `integration/alathub-v1`. It is source/test coverage only until GitHub Actions creates runnable steps; no test pass is claimed.


### Refund review queue visibility — 8 December 2026
- Source review found that recording a refund redirected the admin to the default submitted-only payment queue. Since refunded payments are already `verified`, the admin could land on a queue that hid the payment/refund just recorded.
- The refund action now redirects to `/admin/payments?status=all`, keeping the payment and its cumulative refund state visible for immediate reconciliation. The existing late-settlement/refund regression now asserts the redirect target.
- This is source-level integration only until GitHub Actions allocates runners and executes the test matrix; no test pass is claimed.


### Combined duplicate settlement after order cancellation — 8 December 2026
- Source audit found that a late Midtrans settlement on an already-cancelled order took the cancellation exception branch before duplicate-receipt classification. If another payment was already verified, the second receipt was flagged only as late-after-cancellation, hiding the separate duplicate-receipt condition in the admin queue.
- Duplicate receipt classification now takes precedence while retaining the cancelled-order warning/note. The handler emits both cancellation and duplicate-settlement audit/notification records; the admin queue shows the duplicate warning and explicitly says not to restart fulfilment.
- Regression coverage now exercises a second Midtrans settlement when the order is already cancelled and another receipt is verified, asserting both exception records and combined admin visibility.
- Source and regression coverage are integrated on `integration/alathub-v1`; execution remains pending because GitHub Actions jobs still fail before step creation. No test pass is claimed.


### Duplicate receipt queue cross-reference visibility — 8 December 2026
- Follow-up review found that the admin queue built the list of sibling verified receipts but rendered it only in the manual-payment-after-cancellation branch. The duplicate-Midtrans warning therefore instructed admins to inspect the other receipt without displaying its payment ID and amount.
- The sibling receipt list now renders directly under the duplicate-settlement warning, including when the order is cancelled. Regression assertions require the cross-reference label and the other verified payment ID to appear in the queue.
- This remains source-level integration until GitHub Actions can allocate runners and execute the test suite; no test pass is claimed.


### Manual transfer duplicate-receipt reconciliation — 8 December 2026
- Source audit found that manual bank-transfer verification rejected a second distinct receipt whenever another payment on the same order was already verified. That prevented the platform from recording a genuine second bank receipt and reconciling the funds.
- The guard against reusing the same already-verified transaction reference remains. A second distinct manual receipt can now be recorded as verified, while the order lifecycle remains unchanged; the record is marked as a duplicate and triggers a dedicated audit event, admin notification, and email. Ordinary buyer/supplier payment-success notifications are suppressed for the duplicate receipt.
- The admin payment queue now surfaces manual duplicate receipts alongside Midtrans duplicate settlements and lists the other verified payment IDs for reconciliation. Regression coverage asserts receipt preservation, audit/notification/email, queue visibility, and no ordinary success notification.
- Source/test integration only; execution remains pending until GitHub Actions allocates runners and runs SQLite/PostgreSQL validation.


### Payment-attempt index downgrade safety — 8 December 2026
- Source review found that migration 0033 intentionally permits multiple verified receipts per order, while its downgrade restores the older unique index across submitted and verified rows. A normal rollback could therefore fail when legitimate or duplicate receipts already exist.
- The downgrade now checks for conflicting rows before dropping the current index and raises an actionable error listing affected order IDs. The current index and payment rows remain untouched until the ledger is reconciled.
- Added a regression test that creates two verified receipts for one order, invokes the downgrade, and verifies that it refuses safely while preserving the active index and both receipts.
- Integrated on `integration/alathub-v1`; execution remains unverified because GitHub Actions runner jobs are failing before step creation. Do not treat the regression as passing or merge/deploy on source review alone.


## Payment reporting precision guard — 8 December 2026
- Tightened `services/payment_state.py` so payment and refund amounts with fractions smaller than one cent are rejected rather than silently rounded during reporting.
- Decimal values beyond the supported quantization precision now raise a clear validation error instead of leaking a Decimal `InvalidOperation`.
- Added regression coverage for sub-cent gross/refund values and oversized decimal precision in `tests/test_payment_state.py`.
- These tests are committed but remain unexecuted until GitHub Actions can initialize a runner; no CI pass is claimed.


### Exact-head CI recheck — 8 December 2026, 16:14 UTC+8
- Rechecked PR #48 head `906edb8f2b1adff8b5d91d7078f32160db3983b8` against push workflow run `48015982004`.
- GitHub reports all three jobs completed with failure: Python 3.12 migration + tests, GitHub runner preflight, and Python 3.11 migration + tests. Each job record has `steps: null`; downloadable job logs are unavailable.
- Because even the runner-only preflight did not create a step, no application code, migration, schema check, compile step, or pytest suite was executed. Application test status remains unknown (not passed and not demonstrated to fail).
- The CI workflow file is present on the integration branch and GitHub reports the workflow active. The available evidence does not identify the precise runner-startup cause; repository owner should inspect Actions usage/billing, organization/repository Actions policies, and hosted-runner availability.
- No speculative application change was made in response to an infrastructure-only failure. PR #48 remains draft/unmerged; `main` is unchanged and no production deployment is authorized.


### CI triggered by latest audit-log commit — 8 December 2026
- The documentation-only commit `ce1ef517f0aa8c9515dda6eeed09a51f79b6eec0` triggered exact-head workflow run `48017781615`.
- All three jobs again completed as failures before step creation; Python 3.11, Python 3.12, and runner preflight each report `steps: null`. No job logs are available.
- This confirms the runner startup blocker persists even for a documentation-only commit. It does not provide an application test result. No application source was changed in this follow-up.


### GitHub Actions runner assignment evidence — 8 December 2026
- Inspected the individual job records for run `48017781615` through the GitHub Actions Jobs API.
- All three jobs were assigned label `ubuntu-latest` but report `runner_id: 0`, empty `runner_name`, empty runner group, and `steps: []`. Their start/completion timestamps are only about one to two seconds apart.
- This is direct evidence that GitHub did not assign a hosted runner to these jobs. It does not identify whether the cause is account spending limits, exhausted included minutes, repository/organization Actions policy, or a GitHub-hosted runner incident; those settings are not readable through the connected repository integration.
- Next owner-side checks: repository Settings → Actions → General (allowed actions and workflow permissions); account billing/usage and spending limits for Actions; organization policy if applicable; GitHub Status for Actions runner incidents. Do not change payment code or weaken CI gates to mask this infrastructure blocker.


## GitHub branch protection audit — 9 December 2026
- A live GitHub REST read of `main` reports `protected: false`, `protection.enabled: false`, and required status-check enforcement `off` with no required contexts. The repository rulesets endpoint returned HTTP 403 (GitHub reports that this feature requires GitHub Pro or a public repository); no ruleset state is inferred from that blocked endpoint.
- This means the documented merge gate is currently procedural, not enforced by branch protection. Keep PR #48 draft and do not merge while the exact-head validation workflow cannot create runner steps.
- Before any future promotion, a repository administrator should enable a `main` branch rule requiring pull requests and the successful CI status checks, disallow force pushes/deletions, and restrict direct pushes as appropriate. Select the exact required check names only after a successful workflow run exposes them; do not guess check identifiers.
- Re-read branch protection after configuration and verify that the required checks are enforced. This documentation records the observed configuration gap; it does not change repository settings.


### Refund balance and retained-cash semantics — 9 December 2026
- Source review found that the shared payment summary derived `remaining_refundable` from gross minus refunds even when the payment attempt was still `submitted` or had been `rejected`. The admin queue also independently displayed that gross-minus-refunds amount as the refundable balance.
- Corrected the shared summary so only `verified` receipts contribute to `net` retained cash and `remaining_refundable`. Submitted/rejected/unknown attempts now contribute zero confirmed retained cash and zero refundable balance; the gross amount and original lifecycle status remain separately visible.
- Updated the admin reconciliation queue to use the shared `remaining_refundable` value instead of recalculating a balance locally. Added parameterized regression coverage for submitted, rejected, and unknown states.
- Commits: `fd31b2d`, `e5c0f17`, `01df7af`, `fe8a9b1`, and `f673c9b`.
- **Validation:** source and test changes are committed to `integration/alathub-v1`; no test pass is claimed. Wait for exact-head CI jobs to start and execute before acceptance. PR #48 remains draft/unmerged; `main` and production are unchanged.


### Midtrans canonical status HTTP response guard — 9 December 2026
- Source review found that `fetch_midtrans_status` validated the returned JSON and provider order ID but did not explicitly require HTTP 200 before accepting the response body. The adapter now rejects every non-200 response before parsing it, so an error response cannot be treated as canonical transaction state even if its body contains settlement-like fields.
- Added a gateway regression test where an HTTP 503 response contains a syntactically valid settlement payload; the lookup must raise `PaymentGatewayError`.
- Commits: `acc819e` and `fef712b` on `integration/alathub-v1`. Source and test are integrated; runtime execution remains unverified until GitHub Actions creates runner steps and executes the test suite. Keep PR #48 draft/unmerged and do not deploy.

- Follow-up hardening: the HTTP status guard now treats a missing response status as invalid without leaking an AttributeError; the successful-response fixture explicitly returns HTTP 200, and a separate regression test verifies that a settlement-shaped body without an HTTP status is rejected.
- Follow-up commits: `105b455`, `156a006`, and `bb23e35`. These remain source-level changes; no runtime test pass is claimed.


### Midtrans Get Status API result-code validation — 9 December 2026
- Follow-up source audit found that the adapter checked transport HTTP 200 and matched the returned order ID, but did not independently validate Midtrans `status_code`. Midtrans documents `status_code` as the result of the Get Status API action (distinct from `transaction_status`); a not-found response can carry API `status_code: 404`. The adapter now requires `status_code == "200"` before returning canonical status data.
- Added a regression case where transport HTTP 200 wraps a settlement-shaped payload but the provider API result code is 404; the adapter must reject it. The success fixture now includes the documented successful API result code and IDR currency.
- Source: Midtrans Get Status API documentation and technical FAQ: https://docs.midtrans.com/docs/get-status-api-requests and https://docs.midtrans.com/docs/technical-faq.
- Commits: `e8d567f` and `7b838ae`. This is source/test integration only; runtime tests have not been executed. PR #48 remains draft/unmerged pending executable CI and full acceptance.


### Webhook status-code context correction — 9 December 2026
- Corrected a semantic mismatch in webhook cross-checking: the signed notification's `status_code` is not directly comparable to the Get Status API response's `status_code`. Midtrans documents the latter as the result of the Get Status API action (200 means the transaction was found, regardless of transaction state); transaction state must be compared through `transaction_status`.
- `notification_matches_provider` now compares order ID, amount, transaction status, currency, and fraud status, while signature verification independently authenticates the webhook payload. It no longer compares the two context-specific `status_code` values.
- Updated end-to-end fixtures so canonical Get Status API responses use `status_code: 200` for pending/expire/settlement states, while the signed expiry webhook retains its own notification status code. Added a regression assertion for webhook `status_code: 202` matching canonical API `status_code: 200` when both describe `transaction_status: expire`.
- Official Midtrans references: https://docs.midtrans.com/docs/get-status-api-requests and https://docs.midtrans.com/docs/technical-faq.
- Commits: `aa918c0` (gateway), `86c7472` (gateway tests), `ab5309c` (workflow tests). Source/test integration only; runtime tests and CI have not passed or been executed. PR #48 remains draft/unmerged.

### Midtrans status-code semantics and latest CI retry — 9 December 2026
- Commit `48f6f77` clarifies that the signed webhook `status_code` and the Get Status API response `status_code` belong to different Midtrans API contexts. The webhook's signed status code is not compared with the Get Status API action result; reconciliation requires the API response's own successful `status_code=200`, then matches order ID, amount, transaction status, currency, and applicable fraud status.
- Regression coverage accepts an expiry notification carrying webhook `status_code=202` when the canonical Get Status API response has `status_code=200` and both report `transaction_status=expire`. Canonical API fixtures use `200`; webhook expiry fixture retains `202`.
- Exact-head pull-request workflow run `48186631877` for `48f6f77a71a3472d523a2880ec78d46a382ebbcb` was retried. The runner-preflight, Python 3.11, and Python 3.12 jobs again completed with failure while all three job records had `steps: null` and no downloadable job logs. No migration, PostgreSQL schema check, compile step, SQLite test, or PostgreSQL test is evidenced as having started. Application validation therefore remains unknown, not passed or failed.
- A source-level follow-up reviewed the Midtrans gateway and the shared locked payment transition. No additional unambiguous code defect was established in this pass; no speculative source change was made. Commission treatment for refunds recorded after order completion remains an explicit accounting-policy decision.
- PR #48 remains draft and unmerged on `integration/alathub-v1`; `main` and production remain unchanged. Do not merge or deploy until GitHub Actions actually creates and passes the runner preflight, both Python matrix jobs, fresh/repeated PostgreSQL migrations, schema acceptance, and SQLite/PostgreSQL test suites, followed by Midtrans Sandbox E2E.


### Scheduled Midtrans reconciliation in Hostinger worker — 9 December 2026
- Operational audit found that the `reconcile-midtrans` Flask CLI existed but `scripts/mail_worker.sh` did not invoke it. Consequently, delayed/missed webhooks depended on a manual admin inquiry or an external scheduler that was not part of the supplied Hostinger Compose stack.
- The worker now runs canonical reconciliation when `MIDTRANS_SERVER_KEY` is configured, by default every five worker cycles (about five minutes), checking up to 25 attempts at least 10 minutes old. `MIDTRANS_RECONCILE_EVERY_CYCLES` can tune the cadence. A failed reconciliation cycle does not refresh the worker heartbeat.
- Added worker-script regression tests for scheduled invocation and unhealthy-heartbeat behavior on a reconciliation failure.
- Commits: `96d6ce1` and `e83a0d7`. These changes are integrated into `integration/alathub-v1`; execution is pending an Actions runner that actually starts job steps. Do not merge or deploy until shell/Python tests, the complete CI matrix, database migration/schema checks, and Midtrans Sandbox E2E pass.

- Follow-up commit `49c28cd` adds an application-level regression test for the scheduled `reconcile-midtrans` CLI: it proves that only attempts older than the configured cutoff are queried, a canonical settlement is applied, and the gateway event/audit record are created. This test is committed but remains unexecuted until CI runners initialize.


### Exact-head CI evidence — 9 December 2026 (integration head 52b59a3)
- Re-read PR #48 and the exact branch head: `52b59a3dc11fc57baabe8aeb7b99100c3dd086f2`; PR remains open, draft, and unmerged.
- Exact-head push workflow run `48221666334` completed with failure. The three jobs (GitHub runner preflight, Python 3.12 migration + tests, Python 3.11 migration + tests) all have `steps: null`; GitHub did not expose any executed job steps. Therefore this run provides no evidence that shell checks, migrations, schema validation, or pytest started, and no application test result can be called pass or fail.
- Source review of the refund path confirms it locks the parent order before the payment row, accepts refunds only against verified receipts, caps cumulative refunds at the verified payment amount, and relies on a normalized unique reference index as the final duplicate guard. Commission remains a separate snapshot ledger; no automatic commission reversal or recalculation is introduced because post-completion refund accounting treatment has not been approved as a business policy.
- No source behavior was changed in this review. PR #48 remains the validation gate; keep it draft/unmerged and do not deploy until exact-head runner jobs execute and pass the full migration/schema and application test matrix, followed by Midtrans Sandbox E2E.


### Scheduled Midtrans CLI failure-path coverage — 9 December 2026
- Commit `b651439a5234217474f90be0f721223c11c55402` adds `test_scheduled_midtrans_cli_fails_closed_when_provider_lookup_fails`.
- The regression test asserts a provider timeout makes `reconcile-midtrans` exit non-zero, leaves the payment attempt in `submitted` so it remains retryable, and creates neither a gateway event nor a reconciliation audit event for the failed lookup.
- This complements the existing stale-vs-fresh successful CLI reconciliation test and the worker heartbeat failure tests.
- The test is committed but not executed. The latest observed exact-head Actions run for the previous head failed before runner allocation (`runner_id: 0`, empty steps for all three jobs). Do not infer a test result. Keep PR #48 draft/unmerged until CI runs the migration/schema and both database test suites, then perform Midtrans Sandbox E2E.


### Exact-head CI evidence — 9 December 2026 (integration head ebfcd02)
- Re-read PR #48 and confirmed the exact integration head is `ebfcd02dfb47411fcdc523f2cc708cb65a198ecb`; PR remains open, draft, and unmerged.
- Exact-head push run `48242474094` and pull-request run `48242478510` both completed with failure. For each run, GitHub returned three jobs (runner preflight, Python 3.11, Python 3.12), each with `steps: null`; no downloadable job logs were provided.
- No runner execution, Compose validation, dependency installation, migration, PostgreSQL schema check, compile step, SQLite pytest, or PostgreSQL pytest is evidenced by these runs. Application test outcomes remain unknown.
- The workflow definition still declares `ubuntu-latest` for all three jobs. The observed job metadata does not establish the cause of runner startup failure; do not attribute it to billing, permissions, quota, workflow syntax, or application code without additional evidence.
- No application source change was made based solely on this infrastructure evidence. Keep PR #48 draft/unmerged; do not merge or deploy until runner jobs execute, both database test suites and migration/schema checks pass, and Midtrans Sandbox E2E is completed.


### Exact-head CI evidence — 9 December 2026 (integration head 7b91b13)
- Re-read PR #48; current head is `7b91b13ae5ca2493e22d0d01a29746b57c4efbbe`. PR remains open, draft, and unmerged.
- Exact-head push run `48242669096` and pull-request run `48242680796` both completed with failure.
- Each run returned three failed jobs: GitHub runner preflight, Python 3.11 migration + tests, and Python 3.12 migration + tests. The job summaries returned `steps: null`; the preflight step list is empty. No job execution is evidenced.
- The current workflow file still specifies `ubuntu-latest` for all three jobs and includes a runner-only preflight. Since GitHub exposes no runner allocation or step execution in these job records, the underlying startup cause remains undetermined. Do not attribute it to application code, billing, quota, permissions, or workflow syntax without evidence.
- No migrations, PostgreSQL schema checks, compile checks, SQLite tests, or PostgreSQL tests can be claimed as executed or passed from these runs.
- Keep PR #48 draft/unmerged. Continue only with source-level review and reproducible fixes; promotion requires an actual runner execution, passing migration/schema checks and both database test suites, then Midtrans Sandbox E2E and the remaining V1 acceptance gates.


### Exact-head CI evidence — 9 December 2026 (integration head 33980db)
- The documentation-only evidence commit `33980db1939a1039eb8da79ca062e4b68c0c9dd3` triggered exact-head push run `48242958446` and pull-request run `48242964947`; both completed with failure.
- Both runs again returned three failed jobs (runner preflight and Python 3.11/3.12) with `steps: null`; the preflight job also returned no step summaries. No runner execution, migration, schema check, or pytest execution is evidenced.
- The workflow file was reviewed directly at this branch head: all jobs use `ubuntu-latest`; preflight is runner-only and does not depend on PostgreSQL. This confirms the workflow explicitly attempts a basic runner job, but does not identify the external reason jobs are not initialized.
- No CI result is claimed as an application test failure or pass. Keep PR #48 draft/unmerged and continue to require real execution of the complete matrix and Midtrans Sandbox E2E before promotion.


### Exact-head CI recheck — 9 December 2026 (integration head dd96f02)
- Re-read PR #48 and confirmed the exact integration head is `dd96f029501a0936420172d2e7309d4e95044fd4`; PR remains open, draft, and unmerged.
- Exact-head push run `48243903262` and pull-request run `48243912298` both completed with failure.
- Each run returned the three expected jobs (GitHub runner preflight, Python 3.11 migration + tests, and Python 3.12 migration + tests). All six job records have `steps: null`; the preflight job log endpoint returned 404 because no downloadable job log exists.
- No runner step, migration, PostgreSQL schema check, compile step, SQLite pytest, or PostgreSQL pytest is evidenced as having executed. Application test outcomes remain unknown—not passed and not demonstrated to fail.
- Re-reviewed the Midtrans canonical-status adapter, webhook cross-check, shared payment transition, scheduled reconciliation CLI, and Hostinger worker integration. No additional unambiguous source defect was established in this pass; no speculative application change was made.
- Keep PR #48 draft/unmerged. Promotion still requires actual runner execution, passing migration/schema checks and both Python/database test suites, followed by Midtrans Sandbox E2E and remaining V1 acceptance gates. Do not deploy this branch to production.

## Midtrans duplicate reconciliation lock release — 9 December 2026

- Source audit found that the idempotent duplicate-snapshot branch in `apply_midtrans_provider_status` returned while its parent-order/payment row-lock transaction remained open. The scheduled CLI reuses the scoped database session across a batch, so repeated `pending` snapshots could retain prior row locks while the next provider inquiry was in flight.
- Commit `dcdc3dc` commits the read-only duplicate check before returning, releasing the transaction locks immediately.
- Commit `e6353c2` adds a regression test for an already-recorded pending snapshot. Follow-up commits `e36ab93`, `ab093ce`, and `518626a` strengthen it to process a second historical rejected attempt in the same batch, verify both provider inquiries run, confirm the duplicate branch closes its transaction before the next item, and respect the one-active-submitted-attempt partial unique index. The test is committed but not yet executed.
- This is a source change plus committed regression coverage. It is **not yet runtime-validated**; wait for exact-head GitHub Actions execution and full migration/SQLite/PostgreSQL tests. Keep PR #48 draft and do not merge or deploy.


### Midtrans source review and CI recheck — 9 December 2026 (head f82aadd)
- Re-read the Midtrans Snap adapter, shared payment-state derivation, checkout retry path, webhook handler, canonical status transition, scheduled reconciliation command, worker schedule, and migration `0033_payment_attempt_active_index`.
- The review reconfirmed that checkout attempts/provider order IDs are persisted before network I/O; redirects are restricted to the selected Midtrans HTTPS host; webhook signatures are checked before canonical status inquiry; canonical status requires HTTP 200 and API `status_code=200`; only IDR settlement or accepted capture is treated as paid; and the scheduled worker reconciles stale submitted/rejected attempts.
- The active-attempt migration checks for duplicate submitted attempts before creating its partial unique index. Its downgrade explicitly refuses to remove the guard if multiple submitted/verified receipts would make the old index unsafe.
- No new unambiguous application defect was established in this source review, so no speculative payment-source change was made.
- Exact-head PR workflow run `48252653295` completed with failure for Python 3.11, Python 3.12, and runner preflight. All three job summaries have an empty step list; all three log downloads return `BlobNotFound` (404). No checkout, migration, schema validation, compile, or pytest execution is evidenced.
- PR #48 remains draft/unmerged. This source review is not runtime validation. Keep `main` unchanged and do not deploy; require successful runner initialization, migrations/schema validation, both SQLite/PostgreSQL test suites, and Midtrans Sandbox E2E before promotion.

## Latest payment audit and CI retry — 9 December 2026
- Re-reviewed Midtrans checkout creation, persisted provider order IDs/idempotency, signed webhook verification, canonical status inquiry, notification/status matching, payment-state derivation, refund uniqueness constraints, and the current CI workflow at integration head `0d44d01f0cfaaac4b4285cef3f7cf6d9214b6259`.
- No new confirmed application defect was found in this source-level pass; no speculative payment-source change was made.
- Exact-head Actions run `48260275934` failed on attempt 1 before job steps were created. A retry was accepted by GitHub (attempt 2), but all three jobs (runner preflight, Python 3.11, Python 3.12) again completed as failed with `steps: null`.
- Downloading each job log returned `BlobNotFound`; no runner output, migration result, schema result, or pytest result is available. The workflow file is active and includes an isolated runner preflight plus PostgreSQL migration/schema and SQLite/PostgreSQL test steps, but none are evidenced as executed in this run.
- PR #48 remains draft and unmerged. Do not merge or deploy until the runner can create steps and the required database/test/E2E gates actually pass.

### Render background worker and deployment-runbook consistency — 11 December 2026
- Source audit found that `render.yaml` defined only the web service even though the application relies on the scheduled worker for transactional email outbox delivery, expiring spare-part reservations, and periodic Midtrans status reconciliation. Render therefore had no declared process to execute those jobs.
- Added a dedicated `alathub-background-worker` Render worker running `sh scripts/mail_worker.sh`, with PostgreSQL, shared Redis, SMTP, private object storage, ClamAV, public URL, and optional Midtrans environment variables. Added `MIDTRANS_MODE` and `MIDTRANS_SERVER_KEY` to the Render web service as well so checkout and worker reconciliation use the same merchant mode/credentials.
- Corrected Hostinger and Indonesian deployment runbooks: PostgreSQL migration is executed by the one-shot Compose `migrate` service; web entrypoint starts Gunicorn only. Both `web` and `mail-worker` wait for successful migration completion. The runbooks now explicitly warn against competing manual migrations or duplicate cron schedulers.
- Commits: `9161fee` (Render worker and Midtrans environment), `a78f957` (Hostinger migration instructions), `53656c4` (Indonesian deployment runbook).
- Validation is pending exact-head GitHub Actions execution. These are source/configuration and documentation changes, not proof of Render deployment, worker runtime, SMTP delivery, or Midtrans Sandbox acceptance. Keep PR #48 draft/unmerged and do not deploy until CI and staging acceptance pass.

### Render scanner dependency and latest runner evidence — 11 December 2026
- Follow-up audit confirmed the production app requires a reachable ClamAV daemon, but the Render blueprint intentionally does not provision one. The Render web and background worker both require a real external `CLAMAV_HOST`/`CLAMAV_PORT`; `localhost` is not a valid substitute for a separate service. Updated the Indonesian runbook and V1 readiness gates to make this an explicit infrastructure dependency and require TCP/INSTREAM staging acceptance before deployment.
- Exact-head PR workflow run `48727323351` and push run `48727315706` were queried directly through the GitHub Actions jobs API. Every job has `runner_id=0`, blank `runner_name`, and an empty `steps` array; jobs started and completed within roughly 1–2 seconds. The PR workflow retry produced the same runnerless result. This confirms no application steps executed; it is not a pytest result.
- Note: issue #3's December 2 resolution documents successful mainline runner allocation at that earlier time. The December 11 integration-branch runs demonstrate a renewed/current runnerless result on this exact integration head; historical mainline success does not validate this branch.
- Commits: `ab22248` (Render ClamAV runbook), `f2b97f4` (production gate), followed by this evidence record. Keep PR #48 draft/unmerged and production NO-GO.

### Render shared application secret — 11 December 2026
- A deployment review found that the Render web and worker services each used `generateValue: true` for `SECRET_KEY`, which could create different Flask signing/application secrets across processes.
- Changed the worker's `SECRET_KEY` to a dashboard-supplied secret and documented that operators must set it to the exact same strong value used by the web service. No secret value is committed to Git.
- This is a source/configuration correction only; Render deployment and worker startup have not been executed. Exact-head CI remains required before merge.

### Render secret consistency and worker interval guard — 11 December 2026
- Render's web and background worker services previously generated separate Flask `SECRET_KEY` values. The worker now requires an explicitly supplied value, and the deployment runbook requires operators to copy the exact same secret into both services.
- The background worker now validates `WORKER_INTERVAL_SECONDS`; empty, non-numeric, or non-positive values fall back to 60 seconds rather than causing a tight loop of failed `sleep` commands. Added regression coverage for the non-numeric case.
- Commits: `437bb94`, `4d6e1e6`, `231e13b`, `0f6f2ea`, `034b98f`.
- Source/configuration changes are integrated, but execution remains unverified until exact-head Actions jobs create steps and complete. Render deployment, SMTP delivery, ClamAV reachability, and Midtrans Sandbox acceptance have not been performed.


### Exact-head CI retry and payment/refund source review — 11 December 2026
- Re-ran the failed push workflow for integration head `c6cb0c869018c3822c7a465f72cf67473f1d9d4e` (run `48733906261`, attempt 2). Runner preflight and both Python 3.11/3.12 jobs again completed as failures with `steps: null`; the PR-triggered run `48733911622` has the same no-step result. No checkout, migration, pytest, or application test step executed. This is still an Actions job/runner initialization blocker; it is not evidence that the application tests passed or failed.
- Re-reviewed the admin refund workflow: verified-payment requirement, finite positive whole-rupiah amount validation, parent-order/payment locking, duplicate-reference rejection, cumulative refund cap, audit trail, and notification behavior are present. Existing tests cover sequential partial/full refunds, overrun rejection, duplicate references, and state aggregation. A true concurrent PostgreSQL refund race test remains a validation gap and should be added/run before production acceptance; do not infer concurrency safety solely from SQLite tests.
- No source changes to refund policy were made. Refund entries record an admin-confirmed transfer; the application does not initiate bank transfers. Reporting treatment and commission reversal policy remain subject to explicit business approval.
- PR #48 remains draft/unmerged, `main` remains unchanged, and production remains NO-GO until exact-head CI executes the migration and both database test suites, followed by buyer/supplier/admin E2E and payment sandbox acceptance.


### PostgreSQL concurrent refund regression test added — 11 December 2026
- Added a PostgreSQL-only integration test in `tests/test_app_workflows.py` that submits two simultaneous admin refund requests of Rp600,000 against one verified Rp1,000,000 payment using independent Flask clients and database sessions.
- Expected invariant: exactly one request succeeds, the competing request receives HTTP 409, and the committed refund total remains Rp600,000. The test explicitly skips SQLite because SQLite does not implement PostgreSQL `SELECT ... FOR UPDATE` semantics.
- Commit: `79f8c4449dfa290d25ada6eebd26174404a3de3e`. This adds regression coverage but is not yet an executed/pass result; exact-head GitHub Actions must run the PostgreSQL suite.

### Refund concurrency regression and latest CI state — 11 December 2026
- Commit `79f8c4449dfa290d25ada6eebd26174404a3de3e` adds a PostgreSQL-only regression test that submits two concurrent Rp600,000 refund requests against one verified Rp1,000,000 payment. The expected result is one accepted request, one HTTP 409 conflict, and exactly one persisted refund.
- Commit `26a74cda04e3e233847804bc228ae0e48d6a9c7c` records the coverage. A source review confirms the test uses the existing application/admin fixtures, valid RFQ/quote/order/payment model fields, independent Flask test clients, and the same parent-order lock used by the refund endpoint. This is a static review only; it is not a test execution result.
- Exact-head push run `48743963120` (attempt 2) and pull-request run `48743968872` both completed as failures. Runner-preflight and Python 3.11/3.12 jobs all report `steps: null`; no checkout, migration, schema check, or pytest step ran. Treat this as a GitHub Actions job/runner initialization blocker, not an application test failure or pass.
- PR #48 remains draft and unmerged. The integration branch remains 405 commits ahead and 0 behind `main`. Do not merge or deploy until exact-head CI executes and passes the full migration, schema, SQLite, and PostgreSQL validation suite, followed by buyer/supplier/admin E2E acceptance.

### Follow-up exact-head Actions retry — 11 December 2026
- Documentation-only head `bdce86557760fe98e1dc55f8e821576c8b92a362` automatically triggered push run `48746308472` and PR run `48746317084`; both completed with failure.
- All three jobs in both runs again have no step records (`steps: null`). GitHub workflow definition remains `active`; workflow configuration is not disabled.
- GitHub's job-log download endpoint returned BlobNotFound for all jobs in the earlier retry, consistent with no runner-produced logs being available. There is still no evidence that checkout, migrations, or tests started.
- Do not modify application assertions, skip gates, or weaken the workflow to make these checks appear green. The blocker requires GitHub Actions runner/service investigation or a successful rerun with actual step logs.

### Latest exact-head Actions retry — 11 December 2026
- Integration head `4990f72b55434b65a1360b80ad50dcec69292ce0` triggered push run `48747322485` and PR run `48747329693`; both completed as failures before any job step was created.
- Retried the failed jobs on push run `48747322485` (attempt 2). All three jobs (runner preflight, Python 3.11, Python 3.12) again completed with failure, `runner_id: 0`, blank runner names, and empty step lists. The retry does not provide a checkout, migration, schema, compile, or pytest result.
- The failure reproduces on the runner-only preflight job as well as both database test jobs. This is evidence of an Actions job/runner startup failure, not an application test failure or pass. No CI assertions, test coverage, or merge gates were weakened.
- Source review in this batch rechecked the Midtrans checkout path (order lock, persisted deterministic payment ID before provider I/O, idempotent retry, active-attempt uniqueness), signed webhook plus canonical provider inquiry, shared locked status transition, and refund ledger controls. This remains a source review; no live Midtrans Sandbox transaction or application test suite was executed in this batch.
- PR #48 remains draft/unmerged; `main` remains unchanged. Do not promote or deploy until GitHub Actions executes and passes the migration/schema and SQLite/PostgreSQL suites, then complete buyer/supplier/admin E2E and Midtrans Sandbox acceptance.

### Exact-money validation hardening in Midtrans adapter — 11 December 2026
- Source review found that `rupiah_integer()` documented exact whole-rupiah handling but accepted Python binary floats after converting them through `str()`. This allowed a float to cross a financial boundary despite the exact-representation contract.
- Commit `606e0b964135a9bb95b84b8703e7a842a058e7c1` now rejects float inputs explicitly and rejects boolean values masquerading as integer payment IDs (`bool` subclasses `int` in Python).
- Commit `fdd238724649c72105acae9a8aaf3558b65628f1` adds regression cases for float nominal and boolean payment ID rejection.
- These changes are committed to `integration/alathub-v1`. Runtime tests have not been executed because the current GitHub Actions runner initialization issue persists; no test pass is claimed. Re-run exact-head CI and require the full SQLite/PostgreSQL suite before merge.


### Latest Midtrans exact-head CI retry — 11 December 2026
- Integration head `de6250161b3f984d4ff53a39ce03c8d24ef73415` triggered push run `48759058364` and pull-request run `48759063401`.
- Both original runs failed across runner-preflight and Python 3.11/3.12 jobs. Retried the failed jobs on both runs. The push retry and PR retry again completed with all three jobs having empty step arrays, `runner_id: 0`, and blank runner names.
- No checkout, dependency installation, migration, PostgreSQL schema check, compile, SQLite pytest, or PostgreSQL pytest step ran. This is still an Actions runner/job startup failure, not an application test failure or pass.
- The Midtrans exact-money code and regression tests are present on this integration head, but their runtime result remains unverified. Do not weaken or bypass CI gates. PR #48 remains draft/unmerged and `main` remains unchanged pending executable CI and full acceptance.


### Goods-receipt finalization guard — 11 December 2026
- Source review found that the buyer goods-receipt endpoint serialized on the parent order and checked buyer verification/delivery state, but did not reject an order already marked `completed` or `cancelled`. A late receipt could therefore add a new operational record after order finality.
- The endpoint now returns HTTP 409 for both terminal order states before creating a GoodsReceipt, delivery event, notification, or audit record.
- Added parametrized regression coverage for completed and cancelled orders, asserting no receipt/event/audit side effects.
- Commits: `37ff739` and `9ad5d56`.
- Exact-head push run `48760753770` and pull-request run `48760758890` both failed before any job steps were created (`steps: null`). No Python compilation, migrations, SQLite tests, or PostgreSQL tests executed. Keep PR #48 draft/unmerged; this source change is not yet runtime-validated.


### Rental buyer-compliance revalidation — 11 December 2026
- Supplier rental confirmation now locks and re-reads the buyer company as well as the listing and supplier company. A buyer company suspended/rejected/pending after submitting its request can no longer receive a new confirmed rental commitment; the confirmation requires current `verified` status and returns HTTP 409 otherwise.
- The lock order is Listing -> Buyer Company -> Supplier Company -> Booking, aligned with rental request creation. Risk-reducing supplier rejection/cancellation remains available under its existing rules.
- Added regression coverage asserting a suspended buyer's pending rental request remains unconfirmed and creates no confirmation audit event.
- Commits: `125c63d` (guard), `0480b34` (regression test).
- Runtime validation remains blocked until GitHub Actions can allocate runners; no test pass is claimed.


### Rental IDR precision guard — 11 December 2026
- Rental confirmation accepted positive fractional Decimal amounts for the daily/period rate and optional mobilization, demobilization, and overtime fees. Since the marketplace prices these fields in IDR, fractions of one rupiah are now rejected before the booking is confirmed.
- Added parametrized route regression coverage for all four amount fields; rejected submissions leave the booking in `requested` state and do not create a confirmation audit event.
- Commits: `83e9700` (validation), `c64ba3d` (regression tests).
- This change has been committed to the integration branch; runtime validation still depends on GitHub Actions runner allocation and has not yet passed.


### Listing price precision and parsing guard — 11 December 2026
- Supplier listing creation now parses indicative IDR prices with `Decimal`, rejects fractional rupiah, non-finite values, negative values, and values above the existing cap. Invalid Decimal input is handled as a validation error rather than an unhandled server exception.
- The listing form now advertises whole-rupiah increments. Regression coverage includes fractional input, malformed text, and NaN; no listing may be created for these values.
- Commits: `f10eb4d` (validation), `a25ebbf` (tests).
- Runtime test status remains unverified because GitHub Actions runner jobs have repeatedly failed before steps are initialized.


### RFQ quote component precision guard — 11 December 2026
- RFQ quote validation previously required only the final invoice total to be whole-IDR. Fractional line prices or fractional tax/delivery charges could therefore offset one another and still produce a whole total, despite individual commercial line items being fractional rupiah.
- The quote submission now requires every item unit price, tax amount, and delivery/mobilization charge to be whole IDR independently, as well as preserving the final-total guard. The RFQ form now advertises whole-rupiah increments.
- Added regression cases for fractional unit price, tax, and delivery charge where the combined invoice total would otherwise be a whole rupiah amount.
- Commits: `3bbff5d` (validation/form), `518039a` (regression tests).
- Runtime tests remain blocked by GitHub Actions runner startup failures; no test pass is claimed.


### Buyer compliance revalidation at RFQ award — 11 December 2026
- The buyer quote-award endpoint previously blocked suspended/rejected companies but still allowed a company whose verification had regressed to `pending` to create a new order from an existing quote.
- Award now requires the buyer company to be currently `verified` while its row is locked, matching the current verification gate for new rental commitments and payment checkout. Existing dispute/support workflows are not changed by this commercial-commitment gate.
- Added regression coverage: a pending buyer cannot award an existing quote; RFQ remains open, quote remains submitted, and no order is created.
- Commits: `7d917fe` (guard), `30f76ab` (test).
- CI runtime validation remains blocked by runner startup failures; no test pass is claimed.


### Midtrans webhook, payment review, and refund lock-order audit — 11 December 2026
- Re-reviewed the exact integration-head source for Midtrans webhook processing, manual-payment review, refund recording, and the worker reconciliation command.
- The webhook verifies the signed notification, derives the order/payment identifiers from the deterministic provider order ID, fetches the canonical Midtrans status, compares transaction state/amount/currency, and only then enters the shared locked state-transition function.
- Manual payment review rejects Midtrans attempts (which can only be provider-reconciled), rechecks the invoice amount and private buyer proof for manual transfers, and serializes against submissions/refunds through the parent-order lock.
- Refund recording locks the parent order and payment, requires a verified receipt, validates whole-rupiah amount and normalized reference, enforces the cumulative refund ceiling, and commits an audit record. It records a refund only; it does not initiate a bank transfer.
- The scheduled worker uses the same canonical status transition as the webhook/admin reconciliation and deliberately withholds its health heartbeat when a scheduled task fails.
- This was a source-level consistency review; no further code change was justified by the reviewed paths. Runtime behavior remains unverified until GitHub Actions initializes runner steps and the SQLite/PostgreSQL suites execute successfully.

### Midtrans fraud-status parity regression coverage — 11 December 2026
- Added parameterized gateway tests proving a signed webhook's optional `fraud_status` must match the canonical Get Status response when supplied.
- The cases cover matching accepted/denied states and mismatched challenge/accepted states. This protects the existing fail-closed comparison used before the canonical status transition.
- Runtime test execution is still pending a functioning GitHub Actions runner; this commit does not claim the new tests passed.

### Midtrans notification amount fail-closed coverage — 11 December 2026
- Added parameterized cases proving the webhook/canonical status comparison rejects non-finite gross amounts (NaN, positive infinity, and negative infinity) on either side.
- This locks in the existing Decimal finite-value guard against malformed provider payloads; no runtime pass is claimed until CI can execute.


### Midtrans fraud-status omission guard — 11 December 2026
- Tightened webhook/canonical comparison so that when either payload includes a fraud decision, both must include the same non-empty decision. A missing or empty webhook field can no longer bypass comparison against a canonical fraud state (and vice versa).
- Added regression cases for missing and empty fraud-status values alongside matching/mismatching decisions.
- This is source-level hardening; CI runner startup remains blocked and no test pass is claimed.

### Rental pricing form precision alignment — 11 December 2026
- The supplier rental confirmation form still advertised fractional increments (0.01) for the daily/period rate, mobilization, demobilization, and overtime fields, while the server correctly rejects fractional-rupiah amounts.
- Updated all four browser input increments to whole rupiah (1) and added a regression test that checks the rendered supplier form matches the backend precision rule.
- Commits: c80d3ca (form), 5340630 (regression test).
- Runtime test execution remains unverified until GitHub Actions can initialize runners; no test pass is claimed.


### Rental evidence download authorization — 11 December 2026
- Source audit found the private rental evidence download route checked tenant membership and supplier verification but did not enforce the company-role allowlist already required for evidence uploads. Finance-only members could therefore download operational handover/return evidence.
- Commit `9284cdd` applies the existing `owner/admin/procurement/staff` role allowlist to non-admin downloads; tenant isolation and supplier verification checks remain in place.
- Commit `9aa48a2` adds regression coverage asserting a finance-role buyer receives HTTP 403 while the owner can still download.
- Runtime test execution is not yet confirmed. Keep PR #48 draft/unmerged and `main` unchanged until exact-head CI executes all migration and test steps successfully.


### Delivery evidence download authorization — 11 December 2026
- A follow-up audit found the same role mismatch in private delivery-evidence downloads: tenant membership and supplier verification were checked, but the download route did not enforce the operational-role allowlist used by uploads.
- Commit `b42ffc6` applies the existing `owner/admin/procurement/staff` allowlist to non-admin downloads. Finance-only members remain able to use financial order records but cannot download dispatch/arrival/receipt evidence.
- Commits `1c6d136`, `0e58bd2`, and `1df5d55` add and refine regression coverage for finance-role denial alongside the existing inactive-member and tenant-isolation checks.
- This is source-level integration; GitHub Actions has not provided usable job logs and runtime execution remains unverified. Keep PR #48 draft/unmerged and `main` unchanged until exact-head migration and test jobs execute and pass.


### Private listing-photo role authorization — 11 December 2026
- Source review found unpublished/paused listing-photo reads allowed any active verified supplier-company member, while the photo-management/upload route is restricted to `owner/admin/procurement`.
- Commit `e21363a` applies the same role allowlist to private listing-photo reads. Public photos on published listings remain publicly accessible; admin access is unchanged.
- Commit `fe8cd77` extends the private-photo regression test to prove a finance-only member receives HTTP 403 while an authorized supplier member can view the photo.
- Runtime execution remains unverified pending executable exact-head CI. Keep PR #48 draft/unmerged and `main` unchanged until migrations and full test suites execute and pass.


### Private order-document role authorization — 11 December 2026
- Source audit found the order-document download route checked tenant membership and supplier verification but did not apply the company-role allowlist already enforced for uploads (`owner/admin/procurement/finance/staff`). An active member with an unapproved role could read documents without upload permission.
- Commit `c9d6a0c` applies the same allowlist to non-admin downloads for both buyer and supplier participants; admin access and existing tenant/supplier-verification checks remain unchanged.
- Commit `d7311cc` adds regression coverage that an active `observer` membership is denied HTTP 403.
- Runtime execution remains unverified pending exact-head CI. Keep PR #48 draft/unmerged and `main` unchanged until migration and full test jobs execute and pass.


### Midtrans configuration isolation — 11 December 2026
- Source review found the gateway treated an explicitly supplied empty configuration mapping as if no configuration had been supplied, falling back to process environment variables. That could make isolated callers/tests unexpectedly inherit a live server key or production mode.
- Commit `957373b` changes fallback behavior to use process environment only when `config is None`; an explicit empty mapping remains empty for both checkout settings and webhook signature verification.
- Commit `678659c` adds regression coverage with ambient environment credentials present, proving an explicit empty configuration does not inherit them.
- This is source-level hardening; runtime execution remains unverified until exact-head CI jobs actually run.

### Exact-head CI retry status — 11 December 2026
- The workflow for integration head `e30d1e0cb6b0ce0109c73834063c5a487aaa15a8` is run `48779358425`. After a failed initial attempt, a failed-jobs rerun was requested and accepted by GitHub.
- The rerun again completed with all three jobs (runner preflight, Python 3.11, and Python 3.12) failing before any step records were created (`steps: null`). No checkout, migration, schema validation, compile, SQLite pytest, or PostgreSQL pytest step ran; this is not an application test failure or pass.
- Keep PR #48 draft/unmerged and `main` unchanged. Do not weaken or bypass CI; promotion remains blocked until GitHub Actions can initialize runners and all required checks execute successfully.


### Marketplace and rental discovery pagination — 12 December 2026
- Public marketplace search now paginates filtered published listings at 24 per page, uses a stable `created_at/id` order, clamps out-of-range page numbers, and preserves search/type/category/province filters across navigation. Regression coverage exercises a 30-listing result set and filter continuity.
- Rental availability search now applies the same bounded pagination and stable ordering after its date/province/quantity filters. Capacity calculations are limited to the current page's listing IDs, while the requested date range and quantity are preserved across page navigation. Regression coverage exercises 26 rental listings and verifies page continuity.
- Commits: `79bbc8a`, `c0f2b5b`, `22d7ea7`, `2a545d6`, `c6bccc1`.
- Exact-head Actions run `48896381643` for `c6bccc1094d333eda3163aeed79eecd4a91c38e1` completed with runner-preflight and Python 3.11/3.12 jobs all failing before any steps were created (`steps: null`). No application code, migration, or test step ran; no pytest result exists. This is still a GitHub runner initialization blocker, not an application test failure or pass.
- PR #48 remains draft and unmerged; `main` remains unchanged. Do not promote or deploy until exact-head preflight, migration/schema checks, and full test suites execute and pass.


### Rental booking history pagination — 12 December 2026
- Buyer rental history previously stopped at the newest 200 records; supplier rental management stopped at 300. Older requests/bookings could disappear from the operational UI even though they remained in the database.
- Both tenant-scoped views now paginate 25 rows per page with stable `created_at DESC, id DESC` ordering, a clamped page number, visible total count, and previous/next navigation. Buyer filtering remains restricted to the active buyer company; supplier filtering remains restricted to listings owned by the active supplier company.
- Added regression coverage with 27 bookings for buyer and supplier views, verifies page boundaries/navigation, and confirms a second buyer cannot see the first buyer's rental history.
- Commits: `be25c08` (buyer view), `290dcc6` and `eb14554` (buyer pagination/tenant regression), `976edf2` (supplier view), `08786c8` (supplier pagination regression).
- These tests are committed but not yet executed; exact-head GitHub Actions validation remains required. No pass is claimed.


### Private notification inbox pagination — 12 December 2026
- The user notification inbox previously displayed only the latest 100 records. It now paginates 25 records per page, orders deterministically by `created_at DESC, id DESC`, displays the total and current page, and clamps out-of-range page requests.
- The recipient filter remains applied before counting and pagination, so notifications belonging to another user are not included in either page or total count. Persisted notification payloads continue to be sanitized before rendering.
- Added regression coverage with 27 notifications for one user and a separate user's private notification; verifies both pages, navigation, and recipient isolation.
- Commits: `8b3e5aa` (implementation), `2d58490` (regression test).
- Regression test is committed but has not yet run. Exact-head CI remains the required validation gate.


## Admin audit trail pagination — 12 December 2026
- The admin Audit Trail previously returned only the latest 200 matching records with no navigation.
- The integration branch now paginates the filtered audit query in stable descending created_at, id order, 50 records per page. The event filter is preserved when navigating, and out-of-range page numbers clamp to the final page.
- Added regression coverage with 205 matching audit records, checking the first and fifth pages, filter continuity, and page clamping.
- The CSV export remains separately capped at 10,000 rows with its existing truncation notice; this UI change does not expand export volume.
- Runtime test execution is still pending a GitHub Actions runner that successfully creates job steps. No test pass is claimed.


### RFQ site-visit history pagination — 12 December 2026
- The buyer/supplier RFQ site-visit view previously loaded only the first 100 matching visit records, with no way to reach older history.
- The tenant-scoped visit query now paginates 25 records per page, uses deterministic `visit_at ASC, id ASC` ordering, clamps out-of-range pages, and displays total/page navigation. Buyer and supplier filters remain applied before counting and pagination.
- Added regression coverage with 27 visit records to verify page boundaries, previous/next navigation, and page clamping.
- Commits: `8f1d94b` (implementation), `f75023a` (regression test).
- Runtime validation remains pending: the latest exact-head GitHub Actions jobs still fail before any step records are created. No test pass is claimed.


### Supplier inventory adjustment history pagination — 12 December 2026
- The supplier spare-part inventory page previously showed only the latest 50 stock adjustments, without navigation to older audit history.
- Stock-adjustment history now paginates 25 rows per page with deterministic `created_at DESC, id DESC` ordering, a visible total, and clamped page navigation. The query remains scoped to the active supplier company before counting or pagination.
- Added regression coverage with 27 adjustments and a second tenant's private adjustment; verifies page boundaries, navigation, clamping, and tenant isolation.
- Commits: `56988d2` (implementation), `cad9694` (regression test).
- Runtime validation remains pending executable GitHub Actions jobs; no test pass is claimed.


### Supplier inventory listing pagination — 12 December 2026
- The supplier spare-part inventory page also loaded every matching listing in one query. This is now paginated at 25 listings per page with stable `stock_qty ASC, title ASC, id ASC` ordering, count-before-pagination, and clamped navigation.
- Listing pagination uses its own `listing_page` parameter and preserves the independent stock-adjustment `page` parameter, so navigating either section does not reset the other.
- Expanded `tests/test_inventory_pagination.py` to cover 27 supplier listings and 27 stock adjustments, both independent page boundaries, page clamping, and tenant isolation.
- Commits: `c72449a` (listing pagination), `a27176c` (regression test).
- Runtime validation remains pending executable CI; no test pass is claimed.


## RFQ conversation history pagination
- The RFQ message view now counts and paginates only messages where the current tenant is sender or recipient, with a stable chronological order and 25 messages per page.
- Older/newer navigation is provided without changing the existing RFQ participant authorization or message-send rules.
- Added regression coverage for page boundaries, out-of-range page clamping, and preventing messages from a different RFQ from appearing in the conversation.
- Commits: `87d347a` (implementation), `9526d43` (regression test).
- The regression test has not been executed in CI; the exact integration-head workflow must complete its runner preflight and test jobs before this change can be accepted.


## Company team page pagination
- The company team page now independently paginates tenant-owned members and pending invitations (25 rows per list page), with stable ordering and separate page parameters.
- Navigation for one list preserves the current page of the other list; tenant filters remain in place before counts and row retrieval.
- Added regression coverage for both lists, page boundaries, out-of-range page clamping, and exclusion of another company's member and invitation.
- Commits: `bc884ef` (implementation), `22a2f91` (regression test).
- Test execution remains pending an exact-head GitHub Actions run that successfully initializes its jobs.


## Buyer and supplier dashboard pagination
- Buyer dashboard RFQ history is tenant-scoped and paginated at 25 records per page, with stable newest-first ordering and clamped page numbers.
- Supplier dashboard independently paginates matching RFQs and the supplier's own listings at 25 records per page; changing one list's page preserves the other list's page.
- Added regression coverage for buyer tenant isolation, supplier matching RFQs, both supplier lists, page boundaries, and out-of-range clamping.
- Commits: `19f0c79` (implementation), `a536d6c` (regression tests).
- Test execution remains pending; current GitHub Actions runs have been failing before job steps are created, so no test pass is claimed.

## Order warranty history pagination
- The buyer/supplier warranty page now loads at most 25 claims per request, counts only claims belonging to the current order, and uses stable newest-first ordering with an ID tie-breaker.
- Added page navigation and total/page indicators; out-of-range page numbers clamp to the final page.
- Regression coverage creates 27 claims and checks both page boundaries, ordering, and page clamping.
- The regression test has been added but remains unexecuted until GitHub Actions creates job steps and completes the SQLite/PostgreSQL test suites.

## Order delivery history pagination
- The order fulfillment page now loads at most 25 deliveries per request, scoped to the current order, with stable newest-first ordering and an ID tie-breaker.
- Status events, goods receipts, and private evidence are loaded only for delivery IDs on the current page; this avoids loading every delivery's supporting history at once.
- Added page navigation and total/page indicators. The status-event section is explicitly labeled as covering deliveries on the current page.
- Regression coverage creates 27 deliveries and events and checks page boundaries, associated event scoping, and out-of-range clamping.
- The regression test has been added but remains unexecuted pending a GitHub Actions run that reaches test steps.

## Order dispute history pagination
- The order dispute page now loads at most 25 disputes per request, scoped to the current order, with stable newest-first ordering.
- Discussion messages are fetched only for the disputes visible on the current page and ordered chronologically with an ID tie-breaker.
- Added page navigation, total/page indicators, and regression coverage for 27 disputes with associated messages and out-of-range page clamping.
- The regression test has been added but remains unexecuted pending CI jobs that reach the test steps.



### Supplier rental calendar pagination
- The supplier rental calendar previously loaded every rental listing owned by the supplier and every confirmed booking overlapping the displayed month.
- The calendar now displays 25 tenant-owned rental assets per page, with stable title/ID ordering and clamped page numbers. Booking rows are fetched only for the listing IDs visible on the selected page; month navigation preserves the asset page.
- Added regression coverage with 27 assets and bookings on separate pages, checking page boundaries, booking isolation, and out-of-range page clamping.
- Commits: `93a5649` (implementation), `1e77b96` (regression test).
- Test execution remains unverified while GitHub Actions jobs fail before creating steps.



### Rental calendar SQL aggregation
- Follow-up review found that asset pagination alone still materialized every confirmed booking overlapping the month for the visible assets.
- Replaced booking-row materialization with one grouped SQL aggregation: one result row per visible rental asset and one summed capacity expression per calendar day. Confirmed overlapping bookings are summed; requested bookings remain excluded.
- Extended the calendar regression test with overlapping confirmed bookings and an unconfirmed request to verify per-day aggregation and reservation semantics.
- Commits: `d6bc9d1` (SQL aggregation), `db44464` (regression coverage).
- Tests remain unexecuted until GitHub Actions can initialize runner steps.



### Order detail conversation pagination
- The order detail page previously loaded and rendered the entire order conversation on every request.
- Conversation history is now tenant/order-scoped before count and pagination, with 25 messages per page and stable chronological ordering by creation time and ID. Older/newer navigation preserves the order context and clamps invalid page numbers.
- Added regression coverage with 27 messages on one order and a private message on another order, checking page boundaries, isolation, and page clamping.
- Commits: `cfab47a` (implementation), `bc3ede0` (regression test).
- Test execution remains unverified until GitHub Actions runner initialization is restored.


### Order detail activity, execution and document history pagination
- Extended the order detail page pagination beyond the conversation to the order activity timeline, execution updates, and private order documents.
- Each collection is independently scoped to the current order, counted before loading, limited to 25 rows, ordered deterministically with an ID tie-breaker, and clamps invalid page numbers.
- Added regression coverage for 27 activity events and 27 execution updates, checking both page boundaries and ordering. Private document download authorization remains unchanged.
- Runtime execution remains unverified until GitHub Actions can initialize runner steps.


### Order payment and refund history pagination
- Order detail payment and refund histories now each load at most 25 rows per page, scoped to the current order, with deterministic newest-first ordering and page clamping.
- Payment summaries still include the full refund total for each payment visible on the current page. Those totals are calculated with a grouped SQL aggregate over only the visible payment IDs, rather than loading every refund row into application memory.
- Added regression coverage with 27 payment records and 27 refund records, checking page boundaries and payment refund summaries.
- Tests remain unexecuted until CI runners can initialize successfully.


### Admin payment reconciliation refund-history bounds
- The admin payment queue continues to paginate payments at 25 per page. Supporting refund details are now bounded to the five latest refund rows per visible payment, while the displayed refunded balance is calculated from every refund through a grouped SQL aggregate.
- This preserves correct remaining-refundable calculations and audit visibility without loading an unbounded refund history into memory for each admin queue page.
- Added a regression test with seven refunds to verify the full aggregate total and five-row recent-history display.
- Tests remain unexecuted until CI runner initialization succeeds.


### Payment amount consistency — 12 December 2026
- Manual payment submission now rejects invalid, non-finite, non-positive, or fractional-IDR invoice totals before creating a payment attempt. Admin verification independently rejects fractional or mismatched payment/invoice values, including legacy records.
- Refund creation validates both the refund amount and the source verified payment amount as finite, positive whole rupiah. This prevents corrupt legacy fractional balances from entering the refund ledger.
- Regression coverage exercises fractional invoice submission, fractional source-payment refunds, and fractional admin verification. Midtrans webhook and canonical reconciliation paths already enforce whole-IDR amounts and IDR currency.
- The integration branch also releases database transactions before Midtrans network requests and re-locks/revalidates payment state after responses, preventing provider latency from holding row locks and stale checkout responses from overwriting a concurrently settled attempt.
- Commits: `00e9087`, `775365c`, `1005e78`, `9c633d4`, `82c7f76`, `4d50713`, `1d84bed`, `4d1e523`.
- Regression tests are present but remain unexecuted; no test pass is claimed until the repository CI runner executes the migration and SQLite/PostgreSQL suites.


### Refund ledger exact reconciliation — 12 December 2026
- Order cancellation now requires the aggregate refunds for every verified receipt to equal that receipt's amount exactly. A legacy/corrupt over-refund is no longer interpreted as a completed refund; it fails closed for admin reconciliation.
- Added regression coverage that deliberately creates an over-refunded legacy ledger, asserts cancellation is rejected without changing order status, restores the exact balance, and confirms the existing fully-refunded cancellation path.
- Commits: `8a2c0d1` (guard), `c63825f` (regression test).
- Test execution remains pending a functioning GitHub Actions runner; no pass is claimed.


### Payment lifecycle rejects refund-ledger overages — 12 December 2026
- The order start/completion gate now validates every verified receipt amount as finite, positive whole IDR and rejects negative, non-finite, or over-refund aggregates before counting retained paid balances. An exactly fully refunded duplicate remains eligible for reconciliation; an over-refunded or malformed ledger does not.
- Added regression coverage using a deliberately over-refunded duplicate Midtrans receipt: order progression returns 409 and leaves the lifecycle status unchanged; after removing the corrupt fixture, the existing exact-full-refund resolution flow remains covered.
- Commits: `af72c08` (lifecycle guard), `572aaa9` (regression test).
- Tests remain unexecuted pending successful GitHub Actions runner initialization.


### Background worker SMTP health gate — 12 December 2026
- The worker previously skipped the transactional email outbox when `SMTP_HOST` or `SMTP_FROM` was absent, but still refreshed its heartbeat. On deployments where those Render worker variables were left unset, the worker could therefore report healthy while all queued transactional email remained undelivered.
- The worker now logs an explicit configuration error and marks the cycle unhealthy without refreshing its heartbeat until both required SMTP settings are present. Existing mail delivery behavior is unchanged when configured.
- Added a regression test for the missing-SMTP case and updated healthy-cycle fixtures to supply SMTP configuration.
- Commits: `6382fed` (worker health gate), `2a235e8` (regression test).
- The new regression test is committed but has not yet been executed; exact-head CI is still required.


### Midtrans webhook signature input validation — 12 December 2026
- Source review found that a malformed non-ASCII `signature_key` could reach `hmac.compare_digest`, which raises `TypeError` for non-ASCII strings and turns an invalid webhook into an HTTP 500 response.
- Signature verification now requires the exact 128-character hexadecimal SHA-512 representation before constant-time comparison. Invalid length, non-hexadecimal, and non-ASCII inputs fail closed with `False`.
- Added parameterized regression coverage for short, long, non-hexadecimal, and non-ASCII signatures.
- Commits: implementation and regression test are recorded in the branch history immediately before this note. Runtime execution remains unverified until exact-head CI executes the payment tests.


### Midtrans scheduled reconciliation queue priority — 12 December 2026
- Source review found that the scheduled worker ordered all stale attempts only by creation time. A backlog of older rejected attempts could therefore consume the batch limit repeatedly and delay newer unresolved submitted attempts.
- Scheduled reconciliation now prioritizes stale `submitted` attempts before `rejected` attempts, then preserves oldest-first ordering within each status. Rejected attempts remain eligible for late-settlement recovery after submitted attempts.
- Added regression coverage with an older rejected attempt, an eligible stale submitted attempt, and a fresh submitted attempt; a batch limit of one must select the stale submitted attempt.
- Runtime validation remains pending: GitHub Actions has not initialized test steps on recent runs. This change is committed to the integration branch only; no test pass is claimed.

- Follow-up implementation commit: `a2333e2` uses portable descending ordering of the two eligible status values (`submitted` before `rejected`) rather than a SQL CASE expression; oldest-first ordering remains within each status. This avoids adding a dependency on an unverified SQL expression import.


### Manual transfer proof binding and latest exact-head validation — 13 December 2026
- Manual bank-transfer payment attempts now persist the exact buyer-uploaded `Bukti transfer` document ID they were submitted with. The admin payment queue resolves that exact document rather than silently switching to a newer upload.
- Admin review revalidates the linked document at decision time: it must still exist, belong to the same order, have been uploaded by the buyer company, and retain the exact `Bukti transfer` category. Legacy payment rows without a proof link retain a deterministic fallback to the latest matching proof.
- Added migration `0035_payment_transfer_proof_link`, PostgreSQL schema-gate coverage for the nullable foreign key, and a regression test proving that changing the linked document's category causes review to return HTTP 409 even when an older valid proof remains on the order.
- Commits: `778543c` (link implementation), `f6106ee` (submission regression), `d9e11cd` (migration), `e57822f` and `3d0c2c9` (schema checks), `218e036` (review guard), `94bd220` (review regression).
- Exact-head GitHub Actions run `49046262821` for `94bd2205f8da467131caca27165e4121464295f6` completed as failed. The runner-preflight and Python 3.11/3.12 jobs all returned `steps: null`; no application, migration, or schema-check step executed. This is not evidence of an application test pass or failure.
- PR #48 remains draft and unmerged. Keep `main` unchanged; require executable CI, SQLite/PostgreSQL migration and test suites, and staging acceptance before promotion.


### RFQ site-visit operational-role isolation — 13 December 2026
- Source review found that the RFQ site-visit workspace enforced active membership and RFQ tenant linkage but did not restrict read access by company role. Finance-only members could therefore read operational visit locations, agendas, and supplier responses even though comparable operational workspaces exclude finance-only roles.
- The GET/POST workspace now applies the operational role allowlist: Owner, Admin, Procurement, and Staff. Existing buyer/supplier ownership checks and narrower mutation permissions remain unchanged.
- Added regression coverage proving buyer-finance and supplier-finance members receive HTTP 403, while the buyer and supplier owners retain access.
- Commits: `bb0fe07` (authorization guard), `fcca06d` (regression test).
- Exact-head push workflow run `49049873324` failed before job steps were created. Runner preflight and Python 3.11/3.12 jobs all returned `steps: null`; pytest and migration checks did not execute. No test pass is claimed.
- PR #48 remains draft/unmerged; `main` is unchanged. Require executable CI and staging acceptance before promotion.


### Company invitation redemption serialization — 13 December 2026
- Invitation redemption now locks and refreshes the inviter account after locking the company and invitation rows. This serializes acceptance against concurrent platform/account suspension and company-member access revocation, preventing a stale inviter eligibility read from authorizing a new member.
- Extended the regression test to submit both GET and POST redemption attempts after the inviter account or company membership is disabled; neither path may create the invited account.
- Source-level change only. The current GitHub Actions runner initialization failure still prevents claiming pytest or PostgreSQL lock tests as executed.


### Session revocation across account and membership status changes — 13 December 2026
- Account suspension/restoration and company membership deactivation/reactivation now increment the user's `auth_version`. Company-wide suspension increments it for every member as well.
- This closes a session-resurrection gap: a browser session left idle during suspension/offboarding could otherwise become usable again if access was restored before that browser made another request.
- Regression tests now keep sessions idle across the full suspend/reactivate cycle and assert that reactivation does not restore the old session; a fresh login is required.
- Source changes and tests are committed to the integration branch. GitHub Actions has not yet executed test steps, so runtime validation remains pending.

### Integration head and validation checkpoint — 13 December 2026
- Current integration head before this note: `752d96b4035454a237104535fcb83baea41fb40c` (`integration/alathub-v1`). It includes the account/company-membership session revocation hardening described above.
- Retried failed jobs for exact-head GitHub Actions run `49053578181` (attempt 2). GitHub again returned failure for runner preflight and both Python 3.11/3.12 jobs with `steps: null`; job logs were not available. No checkout, migration, schema validation, compile, or pytest step can be confirmed as executed.
- This is an Actions job-initialization/runner blocker, not evidence that application tests passed or failed. Do not interpret the workflow conclusion as a test-suite result.
- PR #48 remains a draft against `main`; do not merge or deploy until the runner can execute the full migration/schema and SQLite/PostgreSQL test matrix, followed by staging E2E acceptance.

### Midtrans post-settlement reversal operations — 13 December 2026
- Canonical Midtrans `deny`/`cancel` after a previously verified payment is retained as a provider reversal event; historical `paid_at` remains available for audit, and the order is not silently advanced or rolled back. Admin notification, audit log, and cycle-aware outbox keys cover repeated settlement/reversal cycles.
- The admin payment reconciliation queue now surfaces `provider_reversal_after_paid` as the highest-priority alert, with explicit instructions to reconcile provider funds, order state, refunds, and fulfillment before treating the receipt as available cash.
- Regression assertions cover a settlement-to-reversal cycle and the admin queue alert. Commits: `670e9380408659661c0c4517cdeae07fb813e235`, `a2ca5acfe5378f1d0c143779e1a1135327020eae`; notification-cycle coverage: `60620c8e9457ddc2cb6af5029fa2253dda662665`, `b669a9d9b0dc8624e62b7075c82cb086b88538ae`.
- Exact-head Actions run `49075471227` did not create job steps (`steps: null`) for Python 3.11, Python 3.12, or runner preflight. This does not establish an application test pass or failure; migration, SQLite, PostgreSQL, and E2E execution remain unverified.
- PR #48 remains a draft validation PR. Keep `main` unchanged and do not merge or deploy until executable CI, migration/schema checks, and sandbox E2E acceptance pass.

### Midtrans verified-receipt reversal monitoring — 13 December 2026
- Fixed a missed-reversal gap: the scheduled reconciliation query previously selected only `submitted` and `rejected` Midtrans attempts, so a verified settlement could never be re-queried if its later reversal webhook was lost.
- The admin reconciliation action now permits a verified Midtrans receipt to be checked again. The scheduled worker also checks verified receipts for 30 days after `paid_at`, while submitted/rejected attempts remain eligible under the existing stale-attempt policy.
- Reconciliation cursor throttling now requires `provider_checked_at` to be null or older than the configured CLI cutoff, preventing every worker cycle from immediately re-querying the same still-pending or verified rows. The partial index is widened in migration `0036_midtrans_verified_reversal_monitoring`.
- Regression coverage exercises both worker-discovered settlement-to-deny reversal and admin-triggered reversal after a verified payment. These are source-level additions; CI still must execute the tests and migration before merge.

### Rate-limit regression test and latest CI checkpoint — 15 December 2026
- Commit `4eda025054f92b56c585139a7470120e29dcc087` adds an executable Flask-Limiter regression test: ten invalid login POSTs from one client IP remain within the configured limit and the eleventh must return HTTP 429.
- Exact-head pull-request workflow run `49426784277` was created for that commit and completed as failed. GitHub returned all three jobs (runner preflight, Python 3.11, and Python 3.12) with `steps: null`; the run started at 00:11:57Z and ended at 00:12:00Z. No checkout, migration, schema, or pytest step ran.
- Therefore the new rate-limit test and the full application suite remain unexecuted; no pass or application failure is inferred from this run. The failure is still at Actions job initialization.
- PR #48 remains draft and unmerged. Keep `main` unchanged; require actual runner execution, migration/schema validation, SQLite/PostgreSQL tests, and staging E2E acceptance before promotion.


### Midtrans refund snapshot idempotency fix and CI checkpoint — 16 December 2026
- Commit `c793a91ef998f1660a73a11f42c50e4ebe167737` restricts legacy webhook-event-key fallback to snapshots without refund/chargeback details. This prevents a partial-refund snapshot from colliding with an earlier settlement event and being incorrectly discarded as a duplicate.
- Focused marketplace regression tests were executed locally by the user after the preceding marketplace filter changes: 4 passed, 315 deselected. The four focused payment tests after the preceding payment fixes had 3 passed and 1 failed (the partial-refund admin alert); the latest `c793a91` fix has not yet been locally re-tested.
- Exact-head Actions runs `49758073306` (push) and `49758084475` (pull request) both failed before runner startup. All three jobs (runner preflight, Python 3.11, Python 3.12) have empty `steps`, runner ID 0, and no runner name. No checkout, migration, schema check, compile, or pytest step ran. This remains an infrastructure/job-initialization failure, not an application test result.
- Required next validation: pull the exact integration head, rerun the Midtrans partial-refund regression, then the four payment reconciliation regressions and the complete SQLite suite. Restore executable GitHub Actions runner capacity and run the PostgreSQL migration/schema/test matrix before merge.
- PR #48 remains draft and unmerged. `main` remains unchanged; no production deployment is authorized by this checkpoint.
