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
| #42 | Cross-tenant order financial snapshot consistency | GitHub reports merge conflict |
| #44 | Strict internal transactional email targets | GitHub reports merge conflict |

A PR marked conflicted is not considered integrated even if its original branch CI passed. Resolve it against the current integration head, then rerun CI.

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
