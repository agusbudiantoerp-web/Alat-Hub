# AlatHub Target Architecture

## 1. Architecture principles

- Keep the existing Flask foundation; do not rewrite the application framework without a demonstrated need.
- Separate HTTP routes, business rules, persistence, and templates so authorization and workflow rules are testable.
- Treat the database as the source of truth for RFQ, quotation, verification, and order states.
- Enforce authorization on the server for every operation; hiding a button is not access control.
- SQLite remains the default local backend. An opt-in PostgreSQL runtime exists on `development`; production use is blocked until route parity, CI, concurrency, backup/restore, and staging acceptance pass.
- Do not store payment credentials or hold buyer funds in the initial marketplace release.

## 2. Suggested application layers

- Routes / blueprints: request parsing, authentication requirements, response rendering.
- Services: RFQ matching, quotation submission/revision, acceptance, verification, order creation.
- Models / repositories: database entities and queries.
- Forms / validation: type, range, required-field, and cross-field validation.
- Templates / static: responsive user interface.
- Tests: unit, route authorization, database integration, and end-to-end workflow tests.

Suggested Flask blueprints:
- auth
- marketplace
- buyer
- supplier
- rfq
- quotation
- admin
- account

## 3. Core entities and relationships

- User belongs to a Company and has a role or permission set.
- Company may have multiple users and verification records.
- Listing belongs to a Company and a Category.
- RFQ belongs to a Buyer Company and contains one or more RFQ Items.
- Supplier access to an RFQ is granted by matching rules, not by exposing all RFQs by default.
- Quotation belongs to one RFQ and one Supplier Company and contains one or more Quotation Items.
- Target behavior: quotation revisions preserve previous submitted versions. Current runtime updates one submitted quote row in place; immutable revision history is still a release follow-up.
- An accepted quotation creates an Order; the accepted quotation snapshot is retained.
- Order status changes create append-only Order Status History records.
- Administrative actions create Audit Log records.

## 4. State models

### Company verification
pending -> under_review -> verified
pending / under_review -> rejected
verified -> suspended

### Listing
draft -> pending_review -> published
pending_review -> rejected
published -> suspended
published -> archived

Only published listings from verified, non-suspended companies are publicly discoverable.

### RFQ
draft -> open -> closed
open -> awarded
open -> cancelled
closed / awarded / cancelled are terminal for new supplier quotations unless an explicit admin workflow reopens the RFQ.

### Quotation
draft -> submitted -> revised
submitted / revised -> accepted
submitted / revised -> declined
submitted / revised -> expired
accepted / declined / expired are terminal.

A Supplier may revise a quotation only while it is still eligible and before expiry. Every revision must preserve a snapshot and timestamp.

### Order
created -> supplier_confirmed -> in_progress -> completed
created / supplier_confirmed -> cancelled
Dispute handling is a separate workflow and must not silently rewrite status history.

All transitions must be checked by service-layer rules and persisted with actor, timestamp, and reason where relevant.

## 5. Quotation data semantics

A quotation line should store at least:
- description / referenced RFQ item
- quantity
- unit of measure (for example unit, day, month, set)
- unit price
- currency (IDR for the initial Indonesia-focused release)
- tax treatment or tax amount, explicitly identified
- delivery / mobilization charge, where applicable
- lead time or availability date
- quotation valid-until date
- supplier notes and exclusions

Do not overload one field for both lead time and quotation validity. Do not assume rental and sale pricing use the same unit.

## 6. RFQ matching and privacy

- Match suppliers using relevant category and service/delivery region.
- Allow administrators to configure or override matching rules.
- Suppliers see only RFQs they are eligible to respond to or have been explicitly invited to.
- Reveal buyer company/contact information only to the extent needed by the workflow and platform policy.
- Record invitations and supplier access for auditability.

## 7. Security baseline

- Passwords stored only as secure password hashes.
- CSRF tokens on state-changing browser forms.
- Secure, HttpOnly, SameSite session cookies; Secure enabled in HTTPS production.
- Production secret key supplied through environment configuration and no insecure fallback.
- Role and object-level authorization in service/route layer.
- Rate limits for authentication and sensitive actions.
- Strict validation of user input and uploaded file type, size, and storage location.
- No secrets, local database containing personal information, or user uploads committed to Git.
- Security-relevant events recorded without logging passwords, tokens, or sensitive document contents.

## 8. Deployment boundary

- Web process: Flask application served by a production WSGI server.
- Database: SQLite is the default and suitable only for the current single-instance development/staging footprint. The opt-in PostgreSQL path on `development` is not production-approved until all release gates pass.
- Static assets: application static directory or a suitable asset host.
- User-uploaded documents/images: current implementation uses the configured application filesystem (persistent disk required). Shared private object storage, malware scanning, retention/deletion controls, and multi-instance access are not yet implemented.
- Configuration: environment variables and managed secrets.
- Operations: database backups, restore drills, health checks, structured logs, and rollback instructions.

## 9. Explicit non-goals for initial launch

- Escrow or custody of customer funds.
- Automated lending or credit scoring.
- Complex ERP integrations.
- Native mobile apps.

These can be considered after core marketplace workflows, trust controls, and operating procedures are stable.


## Current workflow implementation note

The current quotation runtime supports one supplier quotation per RFQ and allows the supplier to revise it while its status remains submitted. Buyer acceptance/rejection and supplier revision use conditional status updates, and the accepted commercial snapshot is immutable in the order. However, pre-acceptance revisions currently overwrite the same quotation row; a separately retrievable immutable revision-history table is not yet implemented. Do not represent this as a full revision archive.
