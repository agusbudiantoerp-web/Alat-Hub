# Order Review Implementation Contract

Status: engineering contract for Issue #8. This document is not a claim that the feature is implemented.

## Baseline and isolation
- Branch `feature/order-reviews` is rooted at verified main commit `1c4ae0a6ca7b4620e7340e57174c369f9814187a`.
- Do not merge or cherry-pick the divergent `development` branch or draft PR #2.
- Preserve all existing order, invoice, delivery, receipt, dispute, warranty, and messaging behavior.

## Domain model (proposed)
A review belongs to one order and one reviewer company, and targets the other order participant company.
Required fields: id, order_id, reviewer_company_id, target_company_id, reviewer_user_id, rating (integer 1..5), review_text (bounded; optional), status (pending/published/hidden/removed), created_at, updated_at, submitted_at, moderation reason and actor/time when moderated.
Database uniqueness: `(order_id, reviewer_company_id)`; check constraints for rating and distinct reviewer/target companies. Add indexes for target/status and order.
Use a versioned migration consistent with the repository's Alembic conventions and PostgreSQL release-schema checks.

## Eligibility and workflow
- Authenticate and require buyer/supplier role; resolve company and order participant from server-side records only.
- Review is allowed only when the order's canonical completion/acceptance state qualifies. Confirm the exact existing status/event semantics in code before implementation.
- Reject cancelled, unpaid, disputed-open, or otherwise ineligible orders. Revalidate eligibility while holding the order row lock to prevent duplicate/race submissions.
- Permit each participant company at most one review per order. If edits are supported, use a short explicit edit window and audit each revision; otherwise make submissions immutable except moderation.
- Do not reveal a counterparty's pending review before the disclosure policy is satisfied. Avoid retaliatory edits or unilateral removal.

## Content, privacy and moderation
- Apply CSRF, request-size limits, contact-detail moderation, rate limiting, safe escaping, and company/tenant authorization.
- Do not publish private order details, personal phone/email, invoice data, or delivery evidence in reviews.
- Include a report action and admin moderation workflow with reason, audit event, and reversible hide/restore where policy permits.
- Notify counterparties only with a safe internal destination and neutral content; never expose review text through notification previews without screening.
- Aggregate ratings only for verified companies; show review count and avoid presenting a one-review score as a robust ranking.

## Required regression matrix
1. Buyer can review eligible supplier after completion; supplier can review eligible buyer.
2. Pending, unpaid, cancelled, open-dispute, and incomplete orders cannot be reviewed.
3. Nonparticipant company, unrelated user, wrong role, and suspended/rejected company are denied.
4. Duplicate submissions are rejected, including concurrent attempts.
5. Contact exchange, excessive text, CSRF, and rate-limit cases are rejected.
6. Review publication/disclosure timing follows the chosen anti-retaliation policy.
7. Admin hide/restore/report workflow is authorized and audited; rejected content is not publicly rendered.
8. Aggregate is company-scoped, verified-company-only, count-aware, and excludes hidden/removed reviews.
9. Existing order lifecycle, payment, invoice, dispute, warranty, and message tests remain green.

## Completion gates
Implementation is complete only after migration, routes/UI, tests, README, SQLite and PostgreSQL 16 schema/integration gates, Python 3.11/3.12 CI, and a reviewed PR. This feature branch is not a production deployment.
