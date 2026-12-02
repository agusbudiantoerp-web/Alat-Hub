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
- Feature head `5ad9a62ee284ce76db9f209b44e549e4757bc82c` passed CI run [46983705815](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46983705815): Python 3.11/3.12, fresh migration, PostgreSQL schema/constraints, compile, and SQLite/PostgreSQL workflow suites.
- Latest audit fix also requires both sides' reviews to remain in submitted/published status before mutual disclosure; public supplier aggregates ignore hidden/removed peer submissions. A regression test covers the hidden-peer privacy case. Confirm the CI triggered by the latest head is green before review/merge.
- PR #9 remains stacked on PR #6. After #6 merges, retarget #9 to `main`, verify the 0032 → 0033 migration lineage, and rerun the complete CI.

## Merge and release order
1. Repository owner reviews and merges PR #6 after accepting its green checks.
2. Retarget PR #9 to `main` after the dependency is merged; rerun CI on the new head.
3. Repository owner reviews and merges PR #9 only after checks and migration lineage pass.
4. Complete staging and operational acceptance in [Issue #4](https://github.com/agusbudiantoerp-web/Alat-Hub/issues/4) before any public production launch.

No production deployment is represented by these CI results.
