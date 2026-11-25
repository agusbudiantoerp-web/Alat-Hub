# Architecture Decision Record: Production data and file services

Date: 2026-11-25
Status: Accepted as implementation plan; not yet implemented

## Context

The current Flask application is SQLite-specific. The runtime opens connections with `sqlite3.connect`, uses SQLite pragmas, SQLite row behavior, and SQLite-specific backup/restore operations. The migration script is a data-transfer utility; it does not make the application PostgreSQL-compatible.

Listing images and private supplier documents are currently stored on the application filesystem under the configured upload directory. This is suitable only when the deployment has persistent storage attached and a single application instance. It is not a safe shared-storage design for horizontally scaled instances.

## Decision

Do not enable PostgreSQL by merely accepting `DATABASE_URL`. Implement and validate a database adapter before enabling it.

The adapter work must include:
1. A single connection/session interface used by routes and CLI commands.
2. PostgreSQL driver and connection-pool lifecycle, including request teardown.
3. SQL portability review: placeholders, generated IDs, booleans, timestamps, conflict handling, constraints, and transaction boundaries.
4. Versioned schema migrations with upgrade and rollback strategy.
5. Migration rehearsal using a copy of representative SQLite data, preserving IDs and foreign-key relationships.
6. Automated parity tests that run the same core workflow suite against SQLite and PostgreSQL.
7. Concurrency tests for quotation acceptance, order transitions, duplicate reports, and dispute creation.
8. Backup, restore, and recovery drills for the selected production database.

Do not route PostgreSQL URLs through SQLite's `DATABASE_PATH` setting. Keep unsupported database configurations rejected until all adapter tests pass.

## File storage decision

Introduce a storage interface with at least:
- `save_public_image`
- `save_private_document`
- `open_public_image`
- `open_private_document`
- `delete_object`

Local filesystem storage remains the development adapter. Production storage must use a private object-storage bucket with:
- random object keys, not user-provided filenames;
- private-by-default access;
- short-lived signed downloads or an authenticated application proxy for private documents;
- content-type and file-signature validation;
- malware scanning before supplier documents are made available to reviewers;
- size limits, retention/deletion rules, and audit records;
- credentials supplied only through deployment secrets.

Never expose private company documents through a public bucket or permanent public URL.

## Release gates

The platform must not accept real transactions until:
- PostgreSQL runtime tests and migration rehearsal pass;
- file-storage access-control tests pass;
- backup and restore drills are recorded;
- staging deployment and rollback are rehearsed;
- security and privacy policies receive appropriate review;
- end-to-end buyer, supplier, and admin acceptance tests pass.

## Current implementation status

As of this decision record, PostgreSQL runtime support and object-storage adapters are not implemented. The existing SQLite migration script is not evidence of runtime compatibility. No production deployment or restore drill is claimed.
