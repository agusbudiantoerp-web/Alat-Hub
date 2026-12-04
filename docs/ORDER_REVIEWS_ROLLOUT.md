# Order Reviews — Release Checkpoint

Feature branch: `feature/order-reviews-after-rfq-visits`
Stacked pull request: https://github.com/agusbudiantoerp-web/Alat-Hub/pull/9
Base dependency: https://github.com/agusbudiantoerp-web/Alat-Hub/pull/6 (migration revision 0032)

## Implemented in this branch
- Transaction-linked buyer/supplier reviews; integer rating 1–5 and bounded, contact-screened text.
- One review per reviewer company/order, database integrity constraints, and migration revision 0033.
- Submission gated to completed orders, verified active company participants, and no open/in-review dispute.
- Blind peer disclosure until both companies submit or 14 days elapse.
- Company report workflow and audited admin hide/restore/remove moderation; restore returns reviews to submitted state and does not bypass blind-disclosure eligibility. Hidden/removed peer reviews do not count as a mutual-disclosure submission.
- In-app notifications and order-detail entry point.
- Supplier profile displays an aggregate score only after at least 3 disclosed reviews; hidden/removed reviews are excluded, and individual review text is not exposed as a public review feed.
- SQLite/PostgreSQL workflow regression tests and PostgreSQL schema checks.

## Verification

- Latest PR #9 head: `5ef255443c1f665afb6c5a877135d2cf282d75ca`.
- Exact-head CI [run #47220452076](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47220452076) completed successfully on Python 3.11 and 3.12. Both matrix jobs passed fresh PostgreSQL migration, schema/constraint verification, Python compilation, SQLite workflow tests, and PostgreSQL workflow tests.
- The preceding run [#47218159345](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47218159345) failed because the reputation test fixture aged all three reviews before the aggregate assertion. The fixture was corrected in the current head; the implementation behavior was correct.
- PR #9 remains draft and stacked on PR #6 because migration 0033 depends on revision 0032. The green run validates this feature-branch head only; it is not an integrated-main or staging acceptance result.

## Merge and release order
1. Repository owner reviews and merges PR #6 after accepting its green checks.
2. Retarget PR #9 to `main` after the dependency is merged; rerun CI on the new head.
3. Repository owner reviews and merges PR #9 only after checks and migration lineage pass.
4. Complete staging and operational acceptance in [Issue #4](https://github.com/agusbudiantoerp-web/Alat-Hub/issues/4) before any public production launch.

No production deployment is represented by these CI results.
