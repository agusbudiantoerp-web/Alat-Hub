# AlatHub

B2B marketplace for heavy equipment and spare parts in Indonesia.

## Product direction

AlatHub connects contractors, mining companies, construction and infrastructure businesses with equipment owners, dealers, distributors, and spare-parts suppliers.

The initial product workflow is:

1. Buyers browse equipment and spare-parts listings.
2. Buyers submit a Request for Quotation (RFQ).
3. Relevant suppliers review the RFQ and submit quotations.
4. Buyers compare quotations and decide whether to accept or decline.
5. The platform records order and status history.
6. Administrators verify companies and listings and monitor platform activity.

The initial commercial model is marketplace + RFQ + supplier quotations. Escrow/payment processing is not a launch prerequisite.

## Technology direction

- Backend: Python / Flask (retain the existing MVP foundation).
- Development database: SQLite.
- Production database: PostgreSQL.
- Deployment target: Render, subject to production-readiness checks.

## Repository status

This repository is the source-control home for the AlatHub project. The first commit establishes product scope and engineering documentation. It does **not** represent a completed application or a production-ready release.

The existing local MVP is the baseline to be migrated into this repository after its source files and database are reviewed. Do not commit .env files, credentials, production secrets, virtual environments, or private customer data.

## Planned engineering work

See the implementation roadmap in docs/ROADMAP.md and the target architecture in docs/ARCHITECTURE.md.

## Local development (planned)

The exact setup instructions will be added after the application source and dependency versions are committed and verified.

## Security

Report security concerns privately to the repository owner. Never publish credentials, API keys, database dumps containing personal data, or production configuration in issues or commits.
