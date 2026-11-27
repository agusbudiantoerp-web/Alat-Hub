# Order-message moderation and anti-circumvention — implementation specification

Status: **design / not yet implemented** on `development`. This document must not be read as a feature-completion claim.

## Purpose

The order thread is the preferred communication channel after a quote is accepted. A report mechanism must let either order party flag a message that contains contact details, external payment instructions, threats, spam, or attempted fee circumvention. Reporting a message must not silently change the order, cancel a quote, or create a financial charge.

## User flow

1. Only the buyer or supplier attached to the order may report a message in that order.
2. A user may report a message written by the other party, never their own message.
3. Require a category and a short explanation; cap explanation length and apply CSRF/rate limiting.
4. Suppress duplicate open reports for the same reporter/message and show a neutral confirmation.
5. Notify active administrators with a link to a restricted moderation queue.
6. Keep the original message and report evidence immutable; do not delete or rewrite the chat as a moderation shortcut.
7. Admin decisions must include reviewer, timestamp, status, and a reason for action/dismissal. Use conditional updates so concurrent reviewers cannot overwrite each other.
8. Notify the reporter of the decision. If the admin action affects an account, notify the affected user without exposing the reporter's identity or private report text unnecessarily.

## Required categories

- Direct contact / off-platform solicitation
- External payment or fee circumvention
- Fraud, impersonation, or misleading claim
- Harassment / threat
- Spam / irrelevant content
- Other

## Data and privacy requirements

- Store message ID, order ID, reporter ID, category, explanation, status, decision note, reviewer ID, and UTC timestamps.
- Enforce order-party authorization server-side; never trust a message or order ID supplied by the browser.
- Admin queue must display only the minimum message, order, and account context required to investigate.
- Do not expose reports in public listing pages or to the other order party.
- Establish a retention/deletion schedule before production. Legal holds and abuse evidence need documented handling.
- Add equivalent SQLite schema and a versioned PostgreSQL migration; update health checks, backup/restore, importer/migration tests, and the application migration ledger.

## Acceptance tests required

- Buyer and supplier can report only counterpart messages in their own order.
- Outsider, unauthenticated user, admin-as-reporter, and own-message report are rejected.
- Duplicate open reports are suppressed; a closed report can be submitted again only according to the configured policy.
- CSRF, invalid category, oversized explanation, and rate limit are enforced.
- Admin queue is admin-only; non-admin gets 403.
- Concurrent admin decisions cannot create duplicate notifications/audit side effects.
- Report creation and decision each generate an audit event and correct notifications.
- Report evidence is not visible to the counterpart or public.
- SQLite and PostgreSQL migrations, backup/restore, and health checks include the new table.
- Run focused tests and the complete suite on a functioning CI runner before marking this package complete.

## Anti-bypass limits

Message filtering, contact masking, reports, and moderation add friction and evidence; they cannot guarantee that two companies will never identify each other or transact elsewhere. AlatHub must earn retention through verified supplier quality, comparable quotations, secure order records, dispute support, delivery milestones, warranties, transparent platform fees, and post-transaction reputation. Do not promise escrow or payment protection until funds are actually handled by a compliant payment system.
