# AlatHub V1 Integration Branch Log

This branch is an isolated integration target. The default `main` branch is intentionally unchanged during integration and acceptance testing.

## Branch
- Integration branch: `integration/alathub-v1`
- Starting point: `main` at `1c4ae0a6ca7b4620e7340e57174c369f9814187a`
- Do not deploy this branch directly to production.

## Integrated pull requests
| PR | Scope | Result |
|---|---|---|
| #6 | RFQ site-visit scheduling foundation | Merged after exact-head CI success |
| #43 | RFQ site-visit scheduling email notifications | Merged after exact-head CI success; depends on #6 |

## Held for further review
| PR | Scope | Current handling |
|---|---|---|
| #9 | Completed-order reviews and moderation | Draft PR; do not merge until marked ready and reviewed |
| #12 | Unify legacy and canonical contact-exchange guards | Retargeted to this branch; GitHub reports a merge conflict. Rebase/port required before integration |
| #47 | V1 production-readiness release gates | Documentation-only; exact-head CI still running at last check |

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
