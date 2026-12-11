# AlatHub V1 production-readiness gates

This checklist is the release control for the first public deployment. A green unit-test
workflow or a running Flask development server is not, by itself, production approval.

## 1. Integration and build

- [ ] Review every open pull request for scope, dependencies, conflicts, and security impact.
- [ ] Merge only reviewed changes in dependency order; preserve the original feature branches.
- [ ] Run the complete CI matrix against the final integrated commit (supported Python versions,
      SQLite workflow tests, PostgreSQL workflow tests, migration/schema checks, and deployment checks).
- [ ] Confirm the local checkout is on the intended release commit and has no uncommitted changes.
- [ ] Run the smoke test against the integrated application.

## 2. Buyer, supplier, and admin end-to-end flows

- [ ] Buyer registration, login, company verification, RFQ creation, supplier invitation,
      quotation comparison, revision, acceptance, order, and receipt.
- [ ] Supplier registration, verification, listing moderation, listing photo upload,
      RFQ response, quotation, inventory reservation/release, delivery, and warranty response.
- [ ] Admin verification, listing moderation, member suspension/restoration, audit export,
      dispute resolution, payment verification/refund, and operational dashboard.
- [ ] Verify company/role isolation for every private route and object (including guessed IDs).
- [ ] Verify suspended/rejected accounts cannot mutate existing workflows, while contractual
      access to existing orders and remedies follows the documented policy.

## 3. Payment and financial controls

- [ ] Keep online payment disabled until merchant onboarding, production credentials,
      canonical webhook configuration, and provider sandbox/UAT acceptance are complete.
- [ ] Test duplicate, delayed, out-of-order, invalid-signature, expired, and late-settlement
      webhook events; confirm idempotency and audited reconciliation.
- [ ] Reconcile payment, refund, invoice, commission, and order totals against database records.
- [ ] Confirm manual transfer verification and refund actions are restricted to authorized admins.

## 4. Anti-circumvention and content safety

- [ ] Test contact filtering across registration, listings, RFQs, quotations, messages,
      order notes, document names/content, and notification/email templates.
- [ ] Test obfuscated email, phone, URL, social handles, Unicode, encoded text, and long payloads.
- [ ] Treat text scanning as heuristic, not proof that all contact exchange is blocked.
- [ ] Image OCR, QR-code decoding, and visual contact moderation are not implemented;
      decide and implement a moderation workflow before claiming image-based bypass prevention.
- [ ] Confirm public pages never expose private email, phone, documents, internal notes,
      storage keys, or supplier/buyer private identifiers.

## 5. Production infrastructure and operations

- [ ] Use a supported production database topology: managed PostgreSQL, or the documented Hostinger PostgreSQL 16 Compose service on a persistent volume with private networking and encrypted off-VPS backups plus a successful restore drill. Use shared Redis, private durable S3-compatible object storage, and reachable ClamAV; do not use SQLite or ephemeral local storage for production.
- [ ] For Render, provision a separate reachable ClamAV daemon/service and configure `CLAMAV_HOST`/`CLAMAV_PORT` for both web and background worker; `render.yaml` does not provision ClamAV. Do not assume the web container's localhost can reach a separate scanner.
- [ ] Configure unique strong SECRET_KEY, production database credentials, SMTP, object-storage
      credentials, provider secrets (only when enabled), and HTTPS.
- [ ] Verify Alembic upgrade on a production-like database; rehearse backup and restore.
- [ ] Verify worker scheduling, email outbox retry/dead-letter handling, log redaction,
      monitoring, alerting, and incident contacts.
- [ ] Test deployment rollback and confirm uploaded files remain private and durable.
- [ ] Review Terms, Privacy Policy, buyer/supplier agreements, payment/refund policy,
      commission disclosure, dispute policy, and customer-support procedures.

## Release decision

Do not announce V1 as production-ready until all applicable gates above are checked,
the final integrated CI is green, and a production-like end-to-end acceptance run is recorded.
Record deferred items with an owner, risk, mitigation, and target date; do not silently treat
them as complete.
