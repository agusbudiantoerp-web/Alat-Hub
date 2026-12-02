# Order Reviews — Release Checkpoint

Feature branch: `feature/order-reviews-after-rfq-visits`
Stacked pull request: https://github.com/agusbudiantoerp-web/Alat-Hub/pull/9
Base dependency: https://github.com/agusbudiantoerp-web/Alat-Hub/pull/6 (migration revision 0032)

## Implemented in this branch
- Transaction-linked buyer/supplier review model; integer rating 1–5 and bounded screened text.
- Unique review per reviewer company/order, DB integrity checks, and migration revision 0033.
- Submission gated to completed orders, verified active company participants, and no open/in-review dispute.
- Delayed peer disclosure until both participants submit or 14 days elapse.
- Review reports and audited admin hide/restore/remove moderation.
- In-app notification, order-detail entry link, SQLite/PostgreSQL workflow regression tests, PostgreSQL schema checks, README notes.

## Explicitly not complete
- CI has not yet been confirmed green for PR #9.
- PR #9 is stacked on PR #6; after #6 is merged, retarget #9 to main and verify migration lineage.
- No public company aggregate score/rating card is implemented in this slice.
- No staging/production deployment; follow release gate Issue #4.

## Merge order
1. Review and merge PR #6 only after its owner accepts it and checks are green.
2. Retarget PR #9 to main, confirm 0032 -> 0033 Alembic lineage, run full CI.
3. Review PR #9 and merge only with owner approval.
4. Add public aggregate ratings only with sample-size disclosure and moderation/anti-abuse review.
