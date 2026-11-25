# AlatHub Implementation Roadmap

This roadmap is a delivery plan, not a claim that the listed work is complete.

## Baseline already demonstrated manually in the local MVP

- Buyer, supplier, and administrator demo accounts can log in.
- Supplier dashboard displays supplier-owned demo listings.
- Buyer can submit an equipment RFQ.
- Supplier dashboard displays that RFQ.
- Supplier can submit a quotation.
- Buyer dashboard displays the submitted quotation.
- Administrator dashboard displays listings and RFQs.

These are manual observations from the local MVP. Automated acceptance tests and production security have not yet been established.

## Phase 0 — Source baseline and reproducibility

- [ ] Import the reviewed local MVP source code into this repository.
- [ ] Exclude virtual environments, local secrets, generated caches, and private database content.
- [ ] Record Python and dependency versions.
- [ ] Add deterministic setup and run instructions.
- [ ] Add automated tests for existing behavior before refactoring.

Exit criteria: a clean checkout can install dependencies, initialize a test database, start the app, and pass baseline tests.

## Phase 1 — Security and authorization

- [ ] Use environment-only production secrets; fail closed when required secrets are absent.
- [ ] Add CSRF protection to state-changing forms.
- [ ] Add login throttling and safe password handling.
- [ ] Enforce role checks on every protected route and object-level ownership checks.
- [ ] Ensure public listing queries include active and approved/verified status.
- [ ] Prevent public access to unapproved listing details.
- [ ] Define RFQ supplier visibility rules and minimize buyer data disclosure.
- [ ] Add secure session cookie settings for production.
- [ ] Add input validation and safe error handling.

Exit criteria: automated tests prove unauthorized users cannot access or mutate another party's records.

## Phase 2 — Data model and migrations

- [ ] Normalize company and user relationships.
- [ ] Add explicit listing approval and company verification states.
- [ ] Model RFQs and RFQ line items.
- [ ] Model quotations, quotation line items, revisions, expiry, and supplier response status.
- [ ] Add orders and immutable status history.
- [ ] Add schema migrations and indexes.
- [ ] Test SQLite development and PostgreSQL production compatibility.

Exit criteria: migrations can create and upgrade an empty database without losing valid records.

## Phase 3 — Marketplace

- [ ] Equipment and spare-parts categories.
- [ ] Search, filters, sorting, and pagination.
- [ ] Indonesia province/city coverage and delivery/mobilization fields.
- [ ] Equipment specifications: type, brand, model, capacity, year, condition, availability, rental/sale terms.
- [ ] Spare-part specifications: part number, brand, compatible equipment, condition, stock, warranty.
- [ ] Listing images and document handling with file validation.
- [ ] Public visibility limited to approved listings.

## Phase 4 — RFQ and quotation engine

- [ ] Buyer creates and manages RFQs.
- [ ] RFQ supports multiple line items, quantities, target location, needed date, and attachments.
- [ ] Supplier matching by category and service region.
- [ ] Supplier submits one quotation per RFQ with controlled revisions.
- [ ] Explicit price unit, currency, quantity, tax, delivery/mobilization, lead time, and quotation expiry.
- [x] Buyer can review supplier quotations in a consolidated dashboard table.
- [x] Buyer can accept or decline a quotation.
- [ ] Buyer requests revision, accepts, or declines a quotation.
- [ ] RFQ and quotation state transitions are validated server-side.
- [ ] Notifications and activity history.

## Phase 5 — Order workflow

- [x] Create an order from an accepted quotation.
- [x] Supplier confirms/declines, starts, and completes an order.
- [x] Buyer cancellation before work starts.
- [x] Order status history.
- [ ] Buyer and supplier order views.
- [x] Order confirmation and status history.
- [ ] Cancellation and dispute/contact workflow.
- [ ] No escrow or payment custody in the initial launch unless separately designed and legally reviewed.

## Phase 6 — Admin Control Center

- [ ] Company verification queue and document review.
- [ ] Listing approval, rejection, suspension, and reason tracking.
- [ ] User and company suspension controls.
- [ ] RFQ, quotation, and order monitoring.
- [ ] Reports, complaints, and audit logs.
- [ ] Administrative actions require authorization and are recorded.

## Phase 7 — Commercial model and analytics

- [ ] Supplier subscription plans and entitlements.
- [ ] Commission rules and transparent fee disclosures.
- [ ] Verification service workflow.
- [ ] Invoice and payment status records (without handling funds unless separately approved).
- [ ] Platform activity and conversion analytics.

## Phase 8 — Production readiness

- [ ] PostgreSQL deployment configuration.
- [ ] Database backup and restore procedure.
- [ ] Structured logging and monitoring.
- [ ] Production environment variables and secret rotation.
- [ ] Privacy notice, terms, supplier/buyer policies, and contact process.
- [ ] Accessibility and responsive UI review.
- [ ] Load, security, regression, and end-to-end acceptance tests.
- [ ] Deployment runbook and rollback plan.

## Release gate

Do not label the platform production-ready until all critical security tests, core Buyer–Supplier–Admin workflows, database migration tests, backup/restore checks, and deployment smoke tests pass.
