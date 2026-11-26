# Company accounts and team management — RC10 foundation

## Implemented on the development branch

- Added a normalized `companies` entity separate from legacy `users.company` text.
- Added `company_memberships`, `company_invitations`, and append-only `company_audit_events`.
- Existing buyer/supplier accounts are backfilled into separate company records while preserving user IDs, passwords, role values, RFQs, listings, quotations, orders, invoices, and audit records.
- New buyer/supplier registration creates a company and an owner membership.
- Company names are not used as proof of common ownership. Two registrations with identical free-text company names receive separate organization IDs. This prevents accidental cross-company data exposure.
- Company owner/company admin can create a seven-day invitation. Only a SHA-256 hash of the invitation token is stored. The raw token is shown once in the response.
- A new invitee can create an account from the invitation link. An already existing account can accept only if it has no company membership; accounts created through normal registration already own a separate organization and cannot yet switch/join another organization.
- Invitation acceptance checks email, account type, expiry, revocation/acceptance state, and the one-company membership constraint.
- Organization page displays company state, membership roles, and active invitations.
- Membership and invitation events are written to an append-only organization audit table.
- SQLite schema initialization includes the additive foundation. PostgreSQL has a separate immutable versioned migration (0004) and application migration label 16.

## Important scope boundary — not yet a complete multi-user procurement workspace

This is the identity and invitation foundation, not the final organization-wide authorization rollout.

The existing marketplace workflows still use individual user IDs as the primary ownership boundary in many routes and queries. Therefore, an invited procurement staff member does **not yet** automatically inherit visibility over all RFQs, quotations, orders, invoices, disputes, and documents belonging to their organization. Do not advertise shared procurement visibility as complete until every affected read/write query has been converted to company scope and covered by cross-company isolation tests.

The legacy `users.role` continues to control current buyer/supplier route access. Membership roles are stored separately and are not yet a full permission matrix. The next implementation must migrate one workflow at a time to organization-level ownership and explicit permission checks, preserving user-level actor attribution.

## Operational limitations

- Invitations are copy-and-share links; outbound email delivery is not integrated.
- A user belongs to one company in this release. Existing account-to-company transfer, multi-company memberships, and active-organization switching are not implemented.
- Company verification remains internal document review. No external registry API or government verification is implied.
- Company status and membership state must be checked server-side on every organization-sensitive operation.
- The feature is not production accepted until SQLite and PostgreSQL migration/route parity, invitation lifecycle, cross-company authorization, concurrency, and full acceptance tests run successfully.

## Required next work

1. Organization-scoped RFQ, quotation, order, dispute, invoice, and document access.
2. Role/permission matrix for owner, company admin, procurement manager/staff, finance, viewer, supplier manager/staff.
3. Invitation revocation, resend, membership suspension/removal, and owner transfer.
4. Company profile edits with audit and collision-safe legal identity fields.
5. PostgreSQL migration and application parity acceptance.
6. Tests proving one company's users cannot read or mutate another company's data.
