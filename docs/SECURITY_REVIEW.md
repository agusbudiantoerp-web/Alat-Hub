# AlatHub — Security Review Register

**Review date:** 2 December 2026  
**Branch reviewed:** main  
**Reviewed application source commit:** 2c16463aaddb509f140ba8a8cd72795616389ac9  
**Review type:** source-level review of repository and regression-test coverage, plus CI run #1375 evidence. This is not a penetration test or complete independent security audit.

## Scope reviewed

### 1. Tenant isolation for order workspaces

- Order detail verifies that the signed-in company is the buyer or supplier on the order; platform admin has a separate support path.
- Invoice, delivery, warranty, dispute, message, update, payment, and private-document routes apply participant or administrator checks before disclosing transaction content or accepting mutations.
- Private document retrieval scopes the document by both order_id and document_id; object storage is reached only after the authorization check.
- Regression test test_order_workspace_and_actions_are_isolated_from_unrelated_buyer checks outsider 404 responses for order detail, invoice, private document, delivery, warranty, dispute, and several write endpoints.
- Regression test test_supplier_commission_statement_is_private_and_printable covers supplier tenant boundaries and rejects an inconsistent ledger/order/quote supplier mapping.

### 2. Public marketplace and supplier profiles

- Marketplace listing queries include only published listings belonging to verified companies.
- Supplier public profiles return 404 unless the company is verified and display only published listings.
- The public profile currently displays company name, city/province, service-area provinces, listing information, and a count of completed AlatHub orders. It does not render company email or telephone contact fields.
- Regression coverage exists for keyword/category/province filters, hidden draft listings, unverified supplier profile denial, and the absence of email/telephone labels in the public profile.

### 3. Administrative reports and exports

- Operational reports, audit views, and CSV exports are guarded by the platform-admin role.
- CSV cells beginning with spreadsheet formula/control prefixes are neutralized.
- Operational report export excludes private message bodies and dispute descriptions; each record type is capped at 5,000 rows. Audit export supports event/date filtering and is capped at 10,000 rows. Both exports add an explicit truncation notice when a cap is reached and use private/no-store response headers.
- Regression tests cover non-admin denial, invalid date ranges, formula-safe cells, and exclusion of private dispute content.

### 4. RFQ communications and order messaging

- RFQ messaging checks buyer ownership, awarded supplier participation, or the supplier's current listing/category/region eligibility while the RFQ remains open.
- RFQ message writes lock and refresh the RFQ first, then lock and refresh the sender Company; verification status, award participation, listing eligibility, service-area coverage, and RFQ state are re-read after the locks. A suspended company with an already-authenticated session cannot continue sending messages.
- After award, buyer messaging is restricted to the awarded supplier; suppliers message the buyer company.
- Order messaging is restricted to buyer/supplier participants and allowed internal company roles.
- Notification inbox and single-item read actions are scoped to the authenticated recipient; regression coverage rejects cross-user reads without changing the owner's notification state. Legacy notification targets are revalidated before rendering.
- Local development storage creates its private directory with POSIX mode `0700` and each object with mode `0600`; production is required to use the separately configured private object-storage bucket. Private document persistence is coordinated with SQL metadata: if the database flush/commit fails after the object is written, the SQL transaction is rolled back and the just-written private object is deleted. A regression test simulates commit failure and checks that no orphan file remains.
- Secure session-cookie default follows the effective Flask environment (`FLASK_ENV=production`), while an explicit configuration override remains available for controlled test/deployment setups.
- Continue adversarial tests for withdrawn/expired invitations, suspended companies, stale eligibility, and cross-company message IDs on PostgreSQL.

### 5. Private document upload controls

- Upload requests are bounded by the application request limit; the document route separately reads at most 8 MiB plus one byte and rejects empty or oversized files.
- The route allows only PDF, JPEG, and PNG extensions and checks the corresponding leading file signature before scanning.
- ClamAV INSTREAM scanning runs before private storage. Malware detections are rejected and audited; scanner errors or invalid responses fail closed with service-unavailable behavior.
- Local development objects use exclusive creation and restrictive POSIX permissions. Production startup requires PostgreSQL, shared Redis, configured private object storage, and ClamAV.
- Regression coverage now rejects a spoofed `.pdf` filename containing non-PDF bytes before any object or SQL metadata is created.
- The signature check is a basic type gate, not full structural parsing or content-disarm/reconstruction. PDF/image parser hardening and malware scanning remain necessary operational controls.

### 5C. Rental capacity confirmation

- A source review found that supplier booking confirmation summed every confirmed booking that intersected the requested date range. This could reject a valid booking when existing reservations overlapped the request on separate days but did not occupy units simultaneously.
- Confirmation now uses an inclusive-date sweep-line calculation and compares the requested quantity against peak concurrent occupancy, matching the marketplace availability rule.
- A regression test covers two separate confirmed date windows and a new booking spanning both; it asserts confirmation is allowed when peak occupancy plus requested quantity stays within listing stock.
- The regression executed in CI run #1375; production-like staging concurrency acceptance remains required.

### 5B. Payment checkout input validation

- A source review found that the Midtrans checkout email guard was checking for literal backslash sequences instead of actual carriage-return and line-feed characters.
- The guard now rejects CR and LF characters before any provider network request.
- A regression test covers both CR and LF injection attempts and asserts that the provider client is not called.
- The regression test is included in the CI-tested application snapshot; staging acceptance remains required.

### 5A. ClamAV INSTREAM protocol regression

- The scanner sends the documented `zINSTREAM\\0` command and 32-bit network-order chunk lengths, followed by a zero-length terminator.
- Clamd's stream response is NUL-terminated. The adapter reads through the NUL delimiter with a bounded 4 KiB response; it does not wait for newline/EOF.
- A clean ` OK` response is accepted, ` FOUND` is rejected as malware, and malformed, oversized, unterminated, or unavailable responses fail closed.
- Regression fixtures cover clean, infected, invalid, and missing-NUL responses. These fixtures were exercised in the passing CI run #1375.

### 6A. Payment evidence and retry safety — 29 November 2026

- Manual bank-transfer verification now has a server-side evidence gate: an admin cannot mark a `bank_transfer_manual` payment verified unless a private document classified exactly as `Bukti transfer` was uploaded by the buyer company for that same order. The admin screen warning is therefore backed by route enforcement, not only UI guidance.
- Midtrans payment attempts now commit the AlatHub payment row and deterministic provider order ID before external network I/O. If a provider request times out after the provider may have created the transaction, a buyer retry reuses the same payment ID and provider idempotency key instead of creating a second payment attempt.
- Regression tests cover missing manual-transfer proof and a simulated Midtrans timeout followed by a successful retry using the same persisted payment attempt. These tests were included in the application CI suite; staging acceptance remains required.
- Provider timeout leaves the payment attempt pending with no redirect URL so the same attempt can be retried; operations must still monitor provider status and webhook reconciliation before any payment is treated as received.

### 6. Payment, refund, commission, and lifecycle consistency

- Payment submission is limited to the buyer company and pre-fulfillment order states; it is blocked after refunds are recorded.
- Midtrans Snap checkout persists a payment attempt and provider order ID before requesting checkout, uses server-side credentials and an idempotency key, and validates the returned HTTPS provider redirect host. Browser redirects are not accepted as proof of payment.
- Midtrans notifications are checked using the SHA-512 signature, then reconciled against the provider's canonical status API. The application accepts only IDR settlement or capture with fraud status explicitly accepted; webhook order ID and gross amount must match the provider response. Provider status is checked before the application marks the payment verified.
- Manual bank-transfer verification remains available as a separate route. Admin refund entries are records of funds already transferred outside AlatHub; they do not initiate bank transfers. No escrow, automatic supplier payout, or automatic refund money movement is provided.
- Payment review and refund writes serialize through the parent Order before the PaymentRecord; cumulative refunds and reference uniqueness are checked. Commission settlement and waiver serialize through Order then CommissionLedger and validate supplier consistency.
- These controls rely on PostgreSQL row locks for concurrency guarantees. CI run #1375 passed the PostgreSQL 16 integration suite, but a production-like staging workflow and operational acceptance remain outstanding.

## Current known release blockers

1. **Automated CI has passed for the reviewed application commit.** GitHub Actions run [#1375](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46841484365), commit `2c16463aaddb509f140ba8a8cd72795616389ac9`, completed successfully on Python 3.11 and 3.12, including SQLite tests, PostgreSQL 16 integration tests, and migration/schema checks. The follow-up documentation commit is being checked by run [#1376](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46842895602); run a fresh CI check for the exact release candidate SHA before deployment. CI does not establish production readiness or staging acceptance.
2. **PostgreSQL race verification is outstanding.** Run the concurrency matrix on PostgreSQL 16 staging; SQLite does not implement equivalent row-level locking semantics.
3. **Infrastructure is not provisioned by this repository.** Production requires PostgreSQL, shared Redis, private S3-compatible object storage, reachable ClamAV, secrets, HTTPS/domain, monitoring, backups, and a verified restore drill.
4. **External operational services are not configured.** Email/SMS/push delivery, support ownership, incident response, and legal/privacy/retention terms need operational setup and approval.
5. **Product limitations remain.** Midtrans Snap is implemented in source but remains disabled until merchant credentials, webhook configuration, and sandbox acceptance are completed. Manual bank-transfer verification remains available. Refund records require an independently completed bank transfer; escrow and automatic supplier payout are not provided. Text contact filtering does not inspect embedded image/PDF OCR or QR content.

## Required next verification

- Confirm all checks for the exact release-candidate commit are green; run #1375 is the verified application baseline, not a substitute for checking later code changes.
- Execute the complete buyer → supplier → admin → order → payment → fulfillment → dispute/refund workflow on PostgreSQL 16.
- Execute adversarial cross-company and company-role tests for every sensitive read and write route, including notification targets, exports, private files, commission statements, and RFQ messages.
- Perform dependency/security scanning and a staging restore drill.
- Close the production go-live checklist with named business and operations owners.

## Decision

**NO-GO for public production launch at this review point.** The source contains substantial authorization, tenant-scoping, audit, and state-transition controls, but staging acceptance, production-like concurrency validation, infrastructure provisioning, operational controls, and legal readiness are not yet verified.


### Midtrans webhook state binding — 29 November 2026

- Webhook reconciliation now checks the signed event's `status_code` against the provider status response, and when present also checks `transaction_status` and `fraud_status`. Canonical status must explicitly be IDR and gross amount must match exactly.
- This prevents a signed but stale webhook state from being paired with a newer provider lookup and incorrectly advancing a payment.
- Regression coverage added for mismatched provider status code, transaction status, and currency.
- Implementation commit: `4f3b9db5b293503583689fd020aabc0e02984002`; regression commit: `02d71c6f0287d70dca8c3c20fca0d3dc9a7e8050`.
- CI run #1375 passed the configured suite; staging and production-like acceptance remain outstanding. Do not treat committed tests as passed.


### Midtrans provider response validation — 29 November 2026

- Checkout responses must be JSON objects with a non-empty string token and redirect URL.
- Redirects must use HTTPS on the exact host for the configured environment (sandbox or production), with no credentials, fragment, or nonstandard port. A sandbox deployment cannot redirect a user to the production Snap host and vice versa.
- Status lookup responses must be JSON objects whose `order_id` exactly matches the requested provider transaction.
- Regression tests cover cross-environment URLs, nonstandard ports, userinfo, fragments, and non-object JSON responses.
- Implementation commits: `5cb06a26bb9417b995aaa41db8175e30447d90c5`, `6d7f676a11eb11620ba7ea85619fdeef545eab65`; tests: `51ee45e8ca12020dda44f0eae70e73d4b8b6bd74`.
- The relevant application test suite passed in CI run #1375; run staging and production-like acceptance before release.


### Midtrans provider ID uniqueness — 29 November 2026

- New payment attempts now flush with a nullable provider ID, then assign the deterministic `AH-{order_id}-P{payment_id}` before commit. They no longer use a shared sentinel string that could collide with the unique provider-order index when buyers start checkouts for different orders concurrently.
- Retry also repairs the temporary legacy sentinel value `pending` if an attempt was persisted by an earlier iteration.
- Implementation commits: `728c5d804d8c6982703a096ffb6f35a44a85a81f`, `83bc43161e4e01b113908941eb82030a3c7c81ff`.
- Regression suite includes retry reuse; PostgreSQL 16 integration and migration/schema checks passed in CI #1375, while staging concurrency acceptance remains required.


### Mandatory webhook transaction state — 29 November 2026

The signed Midtrans notification must include a non-empty `transaction_status` and it must match the canonical status API response. If the webhook supplies a currency field, it must be IDR; the canonical provider status must always be IDR. Missing or stale transaction state is rejected for provider retry/reconciliation rather than advancing payment state. Implementation: `169afce49df5e04c8bb5b72ffb86a7dcb502e91f`; regression: `c541c966b265f479185b2f97b108aed16eac1ab7`.


### 7. Password recovery and session invalidation — 30 November 2026

- Added a self-service password recovery request that returns the same user-facing response for known and unknown email addresses, reducing account enumeration.
- Active account lookup is rate-limited and serialized on the User row. A new request invalidates older unused reset tokens before creating a new random token. Only the SHA-256 token hash is stored in the database; the raw token is delivered through the existing transactional email outbox.
- Reset links expire after 30 minutes, are single-use, and are checked again under User -> PasswordResetToken row locks. The password must meet the same 12–256 character policy as registration and invitation acceptance. Completion writes an audit event and invalidates other existing login sessions by incrementing User.auth_version.
- Flask-Login strong session protection is enabled. The user loader rejects sessions whose auth_version does not match the database; registration, normal login, and invitation acceptance stamp the current version into the session.
- Added regression coverage for successful reset, one-time token use, hashed token storage, expiry, generic unknown-email response, and invalidation of a second browser session. PostgreSQL schema acceptance now requires migration 0026 and its token indexes.
- These are source and test additions only. CI run #1375 executed the covered test suite; SMTP delivery, token-link handling, PostgreSQL locking, and old-session invalidation must pass staging acceptance before production. Password reset email is not delivered until SMTP is configured and the outbox worker is running.
