# PostgreSQL runtime adapter — engineering inventory

Status: opt-in PostgreSQL runtime branch is integrated on `development`; SQLite remains the default. Runtime acceptance and production cutover are still pending. Do not point `DATABASE_PATH` at a PostgreSQL URL.

Reviewed source: `app.py` on branch `development`, blob `15f0bbe28d4be3cc9672739a363a6294247fb674`, 1,840 lines.

## Source-level compatibility inventory

| Pattern in current app.py | Count | Adapter work required |
|---|---:|---|
| `.execute(` calls | 193 | Centralize execution and parameter handling; audit every query |
| `?` characters | 403 | Replace SQLite qmark binding safely; do not blind-replace inside SQL strings |
| `sqlite3.connect(` | 4 | Route request, backup, snapshot, and migration connections through explicit backend-specific factories |
| `PRAGMA` references | 18 | Replace with backend-neutral health/metadata operations or PostgreSQL equivalents |
| `lastrowid` | 10 | Use `INSERT ... RETURNING id` and a consistent result contract |
| `INSERT OR IGNORE` | 2 | Translate to explicit `ON CONFLICT ... DO NOTHING` with correct conflict targets |
| `INSERT OR REPLACE` | 0 | The sole application call was replaced by explicit `ON CONFLICT(ip) DO UPDATE`; no SQLite REPLACE syntax remains in `app.py` |
| `executescript(` | 1 | Replace implicit multi-statement schema setup with versioned migrations |
| `row_factory` | 1 | Provide a mapping-row abstraction matching current named-column access |

Current SQLite trigger inventory (7):
- `billing_payment_reversals_no_update`
- `billing_payment_reversals_no_delete`
- `billing_invoice_events_no_update`
- `billing_invoice_events_no_delete`
- `commission_accruals_no_delete`
- `commission_accrual_invoices_no_update`
- `commission_accrual_invoices_no_delete`

The one-time migration utility explicitly recreates these seven guards. It does not make the application runtime PostgreSQL-compatible.

## Required adapter contract

Implement a small database layer with these explicit responsibilities:

1. Backend selection: `sqlite` or `postgresql` from validated environment configuration. SQLite remains the default for local development.
2. Connection lifecycle: one connection per Flask request, deterministic close/rollback behavior, and independent connections for backup/snapshot jobs.
3. Cursor/result compatibility: mapping-style row access, `fetchone`, `fetchall`, row counts, generated IDs, and consistent exception translation.
4. Transaction boundary: explicit begin/commit/rollback; nested transaction behavior must be defined before use.
5. SQL portability: parameter binding, conflict handling, identity retrieval, boolean/date handling, and pagination must be reviewed query by query.
6. Schema lifecycle: versioned migrations with an upgrade ledger; no `CREATE TABLE IF NOT EXISTS` as the only production schema management.
7. Health checks: backend-neutral connectivity, schema version, and referential-integrity checks. Never expose credentials or raw SQL errors publicly.

## Safe implementation sequence

### Phase A — tests before integration
- Capture existing SQLite behavior with regression tests for authentication, listing, RFQ, quotation, order, dispute, notifications, billing, payment reversal, commission, and audit events.
- Add adapter contract tests for connection lifecycle, rollback, row mappings, generated IDs, and error handling.
- Add a PostgreSQL service to CI and run the same business-flow tests against both engines.

### Phase B — adapter in isolation
- Add a separate module; do not replace `app.py` connection calls in one bulk edit.
- Implement connection and result primitives first.
- Test them against disposable SQLite and PostgreSQL databases.
- Add explicit SQL compatibility helpers for `RETURNING`, `ON CONFLICT`, and transaction handling.

### Phase C — route migration
- Migrate one coherent workflow at a time behind the adapter.
- Preserve existing authorization and supplier ownership checks.
- Run parity tests after each workflow group.
- Do not enable PostgreSQL in deployment until all route groups pass.

### Phase D — operational readiness
- Test concurrent writes, lock contention, rollback, restart recovery, backup/restore, and migration from a production-sized sanitized copy.
- Validate uploaded-file storage separately; database migration does not copy local files.
- Reconcile table counts, foreign keys, financial ledgers, and audit history.
- Keep SQLite backup read-only and define a tested rollback window.

## Acceptance gates

PostgreSQL runtime is not complete until all are true:
- The same business-flow suite passes on SQLite and PostgreSQL.
- No unreviewed SQLite-only SQL remains in application paths.
- All seven append-only protections are verified by negative UPDATE/DELETE tests on PostgreSQL.
- Transaction rollback and concurrent payment/order updates pass.
- Schema migration is repeatable on a fresh database and safely rejects unsupported versions.
- Backup/restore and rollback rehearsal is signed off.
- No production secret or customer data is committed to the repository.

## Explicit non-goals of the current phase

This inventory does not implement a PostgreSQL adapter, payment gateway, object storage, or a production deployment. It is a source-derived implementation plan intended to prevent an unsafe driver swap.


## Isolated connection primitive — 2026-11-26

A first isolated module now exists at `database_backend.py`. It provides:
- SQLite connection creation with mapping rows, foreign keys, and busy timeout.
- PostgreSQL connection creation using psycopg 3 and dictionary rows when the PostgreSQL extra is installed.
- Explicit close helper and a transaction context that commits on success and rolls back on exceptions.

A separate `tests/test_database_backend.py` covers the SQLite connection contract, commit/rollback behavior, invalid backend/location combinations, and safe close of a null connection.

**This module is not imported by `app.py` and is not a complete adapter.** It does not translate qmark placeholders, `lastrowid`, `PRAGMA`, `INSERT OR REPLACE`, or schema DDL. No PostgreSQL server integration test has run yet. Keep production configuration SQLite-only.


## SQL placeholder compatibility helper — 2026-11-26

Added `qmark_to_format(sql)` to the isolated backend module. It converts SQLite qmark bind markers to psycopg format markers while preserving question marks inside single-quoted strings, double-quoted identifiers, line comments, and block comments. Regression cases cover doubled single quotes and actual newlines ending line comments.

Limitations are intentional and explicit:
- PostgreSQL JSON question-mark operators are not supported by this translator.
- Nested block comments and PostgreSQL dollar-quoted strings are not parsed.
- The helper does not execute queries, infer parameter counts, translate `lastrowid`, rewrite `INSERT OR IGNORE/REPLACE`, or convert SQLite DDL.
- It is not wired into `app.py`; no existing route behavior has changed.

Optional driver dependency is listed in `requirements-postgres.txt` and is not added to the default runtime requirements.


## Query result facade and generated identifiers — 2026-11-26

Added `DatabaseSession` and `QueryResult` to the isolated backend module:
- `execute()` provides one execution interface for SQLite and PostgreSQL and uses the qmark translator for PostgreSQL.
- `QueryResult` exposes `fetchone()`, `fetchall()`, `rowcount`, and an explicit `lastrowid` compatibility property.
- `execute_insert()` retrieves SQLite `cursor.lastrowid`; for PostgreSQL it appends a validated `RETURNING <id_column>` clause and captures the generated key.
- `open_database_session()` creates the connection and facade together.

Identifier validation only accepts simple ASCII identifiers beginning with a letter or underscore. PostgreSQL INSERT statements passed to `execute_insert()` must not already contain a RETURNING clause.

The new contract tests cover SQLite insert/read behavior and generated IDs, plus PostgreSQL SQL generation using a fake cursor. The fake cursor test checks statement construction only; it is **not** a PostgreSQL server integration test. The facade remains isolated and is not imported by `app.py`. It does not yet cover all application-specific query patterns, executemany, server-side cursors, savepoints, or conflict/replace semantics.


## Versioned migration runner and live PostgreSQL CI — 2026-11-26

Added `postgres_migrations.py`, a separate PostgreSQL migration ledger runner. It validates positive unique versions, names and SQL, records SHA-256 checksums, skips already-applied identical migrations, and rejects an edited migration version. The ledger read supports both tuple rows and psycopg dictionary rows. Each migration and its ledger record execute in the same connection transaction.

Added `tests/test_postgres_migrations.py` for ordering, duplicate/empty migration rejection, checksum determinism, ledger idempotency, and immutable applied migrations using a fake connection.

Added `tests/test_postgres_migrations_integration.py` for live server behavior. The tests create an isolated temporary schema, apply and re-run a migration, verify the ledger and inserted data, and reject a changed applied migration. They skip locally unless `ALATHUB_TEST_DATABASE_URL` is configured.

GitHub Actions now provisions PostgreSQL 16 as a healthy service, installs the optional psycopg dependency, and sets `ALATHUB_TEST_DATABASE_URL` for the test suite.

Important boundaries:
- No business-table migration SQL has been registered with this runner yet.
- The runner is separate from the one-time SQLite data importer.
- The Flask app remains SQLite-only; no route has been switched to PostgreSQL.
- CI execution must be confirmed from the actual workflow run before claiming tests passed.


## Initial AlatHub PostgreSQL schema migration — 2026-11-26

Added `migrations/postgres/0001_initial_schema.sql`, derived from the current `app.py` schema inventory:
- 22 application tables, in dependency-aware creation order.
- 17 distinct application indexes (duplicate declarations in `app.py` collapsed).
- 7 append-only PostgreSQL trigger/function protections.
- SQLite integer primary keys converted to PostgreSQL BIGINT identity columns.

The migration is executed through the versioned migration ledger, not by the Flask app at startup. A live PostgreSQL integration test now applies this complete migration in a temporary schema, re-runs it to check idempotency, and asserts the expected table and trigger counts. A separate source-level test checks the migration inventory.

This is a schema migration artifact, not proof that the entire SQLite importer or Flask runtime is PostgreSQL-ready. Full data parity, all route query compatibility, and actual CI execution remain outstanding. Do not run it against a non-empty production schema.

## Batch execution and cursor lifecycle hardening — 2026-11-26

The isolated adapter now also provides:
- `DatabaseSession.executemany()` for SQLite and psycopg batch execution using the same placeholder conversion.
- `QueryResult.close()` and context-manager support so callers can deterministically release cursors after fetching.
- An explicit PostgreSQL `id_column` requirement for `execute_insert()`. This avoids assuming every table uses an `id` key; the current schema includes primary keys such as `supplier_id`, `accrual_id`, and `order_id`.
- SQLite continues to use the driver's native `lastrowid`; the optional `id_column` is only validated when supplied.

Contract tests now cover SQLite batch inserts, PostgreSQL batch statement translation with a fake cursor, explicit nonstandard primary-key names, and cursor closure. These are adapter-level tests only. They have not been executed in this environment, and fake PostgreSQL cursors do not replace a live PostgreSQL integration test.

The module remains deliberately isolated from `app.py`. Runtime integration, full business-flow parity, CI verification, and production cutover remain blocked until the complete SQL inventory and acceptance suite are addressed.

## SQLite/PostgreSQL schema parity and identity sequence correction — 2026-11-26

A second source comparison found two application columns introduced by additive SQLite migrations but missing from the original PostgreSQL initial schema:
- `quotes.commercial_terms`
- `orders.accepted_snapshot`

Both are now included in the PostgreSQL initial schema with the same non-null JSON-text defaults used by the SQLite application. The source-level migration tests assert their presence.

The SQLite-to-PostgreSQL importer previously advanced identity sequences only for tables with a primary-key column literally named `id`. It now detects integer primary-key columns from SQLite table metadata and synchronizes each corresponding PostgreSQL identity sequence, including `schema_migrations.version`, `supplier_plan_assignments.supplier_id`, `commission_accrual_invoices.accrual_id`, and `order_commission_snapshots.order_id`. Text primary keys such as `login_attempts.ip` are excluded.

These are source changes and regression tests. They have not yet been executed against a local or CI PostgreSQL service in this session. The Flask runtime remains SQLite-only, and production migration is still not authorized.

## Shared primary/foreign key identity correction — 2026-11-26

Review of the SQLite schema showed three tables whose primary key is also a foreign key to a parent row:
- `supplier_plan_assignments.supplier_id` references `users.id`
- `commission_accrual_invoices.accrual_id` references `commission_accruals.id`
- `order_commission_snapshots.order_id` references `orders.id`

These keys must be supplied from the parent record, not generated independently. The PostgreSQL initial schema now keeps them as BIGINT primary keys with their foreign-key references and no identity generator. The SQLite DDL converter applies the same rule. Identity synchronization now asks PostgreSQL whether a sequence exists and skips ordinary shared keys that have no identity sequence.

Regression tests cover both shared primary/foreign keys and ordinary integer identity primary keys. These changes are not yet runtime-integrated or verified by an executed CI run.

## Foreign-key dependency order guard — 2026-11-26

A programmatic comparison of the current `app.py` SQLite schema and the importer allowlist confirms that the existing 22-table order already places all referenced parent tables before their child tables. In particular, `platform_commission_policies` is created before `order_commission_snapshots`; no reorder was required.

To prevent a future regression, the importer now inspects SQLite `PRAGMA foreign_key_list` metadata and rejects an invalid table order before touching the PostgreSQL target. Tests cover both a valid dependency order and an intentionally invalid child-before-parent order.

## Full schema parity regression gate — 2026-11-26

The source comparison now covers all 22 SQLite application tables against all 22 PostgreSQL tables, including exact column-name sets after the two additive quote/order fields. Separate regression tests compare all seven SQLite append-only triggers to the PostgreSQL guard allowlist and compare all explicit application index names.

The dependency validator is also tested against the complete SQLite `SCHEMA` from `app.py`, rather than only a synthetic two-table example. This guards the actual table creation order used by the importer.

The audit's current static comparison found no missing/extra tables or columns, and all seven trigger names and all 17 explicit index names match. This is a source inspection result, not an executed pytest or live PostgreSQL result.

## Bounded importer memory and batch control — 2026-11-26

The one-time SQLite importer now accepts `--batch-size` (default 1,000) and copies each table using SQLite `fetchmany()` plus PostgreSQL `executemany()`. It no longer materializes an entire large table in Python memory before insertion. Each table's copied row count is checked against the source count, and the existing transaction still rolls back the target as a whole if any table, index, guard, sequence, or count check fails.

Regression tests verify bounded batch sizes, complete row order/content, and rejection of invalid batch sizes or table identifiers. The tests have been added but not executed in this session.

## Full row-level content parity gate — 2026-11-26

After importing and checking row counts, the importer now streams each table from both databases in primary-key order and computes SHA-256 over canonical row encodings. It compares both stream counts and digests before the PostgreSQL transaction can commit. This catches data changes or corruption that equal row counts alone would not detect, including altered invoice/payment/commission history.

The checksum uses bounded fetch batches and deterministic ordering; text primary keys use SQLite BINARY and PostgreSQL C collation to keep ordering comparable. A regression test verifies identical data passes and a changed row fails. The source is read-only and held in a SQLite read transaction for a consistent snapshot during the import.

This is a source-level implementation and test addition. The full importer and checksum gate have not yet been executed against a live PostgreSQL service.

## Complete importer live acceptance test — 2026-11-26

Added `tests/test_sqlite_to_postgres_importer_integration.py`, gated by the CI PostgreSQL service environment. It builds a temporary SQLite database from the authoritative current `app.py` schema, inserts a probe user with a non-default ID, invokes the actual importer CLI entry point against a disposable PostgreSQL schema, and verifies:
- the imported record is present;
- the PostgreSQL identity sequence advances beyond the imported ID;
- all 22 application tables are created;
- all seven append-only triggers are installed;
- the importer runs with a deliberately small batch size, exercising multi-batch flow;
- importer row counts and streaming SHA-256 checksums pass before transaction commit.

This test is written but has not run successfully in CI yet. It does not authorize production migration or runtime cutover.

## Adapter contract hardening and live test coverage — 2026-11-26

The isolated backend contract has received additional source-level hardening:
- qmark conversion now preserves nested block comments without duplicating comment characters, handles PostgreSQL dollar-quoted bodies, and correctly exits line comments at an actual newline;
- SQLite nested transactions use SAVEPOINT/ROLLBACK TO/RELEASE, while psycopg 3 uses its native nested transaction context;
- new regression tests cover nested commit/rollback, dollar-quoted and nested-comment SQL, and a live PostgreSQL adapter contract for mapping rows, generated IDs, batch execution, cursor lifecycle, and rollback.

The adapter remains intentionally isolated. The live PostgreSQL contract test is gated by `ALATHUB_TEST_DATABASE_URL`; neither it nor the full application parity suite has been accepted by a successful CI run.

## Nested transaction contract and live adapter acceptance — 2026-11-26

SQLite adapter transactions now preserve an outer transaction when an inner unit fails by using a savepoint; a successful nested unit releases its savepoint without committing the caller's outer transaction. Psycopg 3 uses its native nested transaction context, which maps to a savepoint when a transaction is already active.

Added regression tests for inner rollback with continued outer work and nested success. Added a live PostgreSQL adapter acceptance module that verifies mapping rows, INSERT RETURNING identity, executemany, cursor context closure, and transaction rollback in an isolated temporary schema. This module is configured to run in the existing PostgreSQL 16 CI job.

These are implementation and test artifacts. The current Actions runner has failed before executing steps, so no pass/fail result from Python tests is available yet.

## SQLite-shaped PostgreSQL connection facade — 2026-11-26

Added an opt-in `PostgresConnectionFacade` and `CompatibleCursor` to bridge common application call patterns while preserving mapping and positional row access. It currently supports:
- `execute` and `executemany` with qmark translation;
- automatic primary-key `RETURNING` for single INSERTs, including the known shared/nonstandard key tables;
- safe `INSERT OR IGNORE` translation to `ON CONFLICT DO NOTHING`;
- explicit rejection of SQLite `INSERT OR REPLACE` semantics rather than silently changing data behavior;
- cursor fetch/close/context-manager behavior and `lastrowid` compatibility.

Contract tests cover the translation and generated-ID cases. This facade remains opt-in and has not been wired into Flask. SQLite schema startup, PRAGMA maintenance, backups, all route SQL, and conflict semantics still need a deliberate PostgreSQL branch and end-to-end parity coverage. Do not enable it by setting an environment variable.

## Live facade parity additions

The PostgreSQL integration suite now also exercises the SQLite-shaped facade against the PostgreSQL service: `INSERT OR IGNORE` and conflict/no-row behavior, generated `lastrowid`, batch inserts without a RETURNING clause, qmark SELECTs, mapping and positional row access, and nested savepoint rollback that preserves the outer transaction.

## First application SQL portability fix

The login-attempt reset path in `app.py` no longer uses SQLite's `INSERT OR REPLACE` delete-and-reinsert behavior. It now uses an explicit conflict-key upsert (`ON CONFLICT(ip) DO UPDATE`) supported by modern SQLite and PostgreSQL, preserving the existing reset semantics without a hidden delete. A smoke regression test covers an expired lockout window and confirms the row is reset rather than duplicated.

This removes the one known `INSERT OR REPLACE` call from the application SQL inventory. The remaining PostgreSQL runtime blockers are startup/schema handling, PRAGMA and backup/restore paths, generated-ID cursor behavior across the full route set, and complete route parity.

## Flask runtime branch integration — 2026-11-26

The Flask application now has an explicit opt-in `DATABASE_BACKEND=postgresql` path on the development branch:
- opens a schema-scoped psycopg connection through the compatibility facade;
- initializes a fresh PostgreSQL schema through the versioned migration runner;
- recognizes a SQLite-imported target through the importer's initial-schema checksum ledger;
- seeds the legacy application migration history (versions 1–14) idempotently;
- provides PostgreSQL-aware `db-status` and `/health` responses;
- refuses to run SQLite backup/restore commands against PostgreSQL;
- preserves the existing SQLite default and health response.

The existing 63-test marketplace smoke suite can now be run in a separate PostgreSQL mode using `ALATHUB_RUN_POSTGRES_APP_TESTS=1`; the CI workflow includes that additional run. SQLite-only schema/backup tests are explicitly skipped in this mode, while the core buyer/supplier/RFQ/quote/order and billing routes are included in the shared smoke suite. A dedicated PostgreSQL end-to-end marketplace test also exercises registration, RFQ, quote acceptance, order events, and migration history.

**Runtime code is integrated in development, but not accepted or production-ready yet.** The latest workflow still fails before runner steps are available; the test report has not been generated. Keep SQLite as the production backend until the complete CI suite passes and backup/restore and concurrency gates are rehearsed.

## Import baseline and Flask initialization handoff

On successful import, the importer now writes the reviewed initial-schema checksum into `alathub_schema_migrations` within the same PostgreSQL transaction as the imported schema/data and verification. When Flask starts on that imported schema, its migration initializer validates the checksum, does not replay the initial DDL, and idempotently seeds the legacy application migration history. The live importer acceptance test verifies this handoff before checking the next generated identity value.

## Opt-in PostgreSQL runtime configuration (development/staging only)

The Flask backend is selected explicitly; it never infers PostgreSQL from a path string:

```text
DATABASE_BACKEND=postgresql
DATABASE_URL=postgresql://<user>:<password>@<host>:5432/<database>
DATABASE_SCHEMA=alathub_staging
```

Use a dedicated, initially empty schema for a fresh setup, or a schema fully imported by the verified SQLite importer and containing its `alathub_schema_migrations` checksum baseline. The initializer refuses a non-empty untracked schema and validates the baseline before seeding application migration history.

SQLite remains the default when `DATABASE_BACKEND` is unset. Never commit credentials. Install the optional driver with `pip install -r requirements-postgres.txt`. This is for gated CI/staging only, not a production cutover recommendation.

## Current engineering snapshot — 2026-11-26

The development branch now contains the opt-in Flask PostgreSQL connection path, guarded fresh/imported-schema initialization, SQLite-shaped cursor/row/insert compatibility, qmark and case-insensitive LIKE translation, integrity-error rollback/translation, and portable login-attempt upsert. The test package includes the existing 63-test app smoke suite in PostgreSQL mode, a dedicated marketplace workflow test, live adapter tests, financial append-only guard tests, and the full importer-to-Flask-baseline handoff test.

This is an implementation snapshot, not a completion certificate. The application remains SQLite by default; PostgreSQL acceptance, concurrency, and backup/restore rehearsal are still pending. Do not switch production settings or merge to `main` based on source inspection alone.


## Flask runtime integration status

The development branch now wires the opt-in PostgreSQL backend into Flask through `PostgresConnectionFacade`. SQLite remains the default. This is implementation status only; PostgreSQL production acceptance remains blocked on executable CI, full route-level compatibility tests, concurrency and rollback rehearsal, backup/restore verification, and durable private upload storage.


## Current schema parity update — RC19/RC20/RC21

The earlier dated notes above describe intermediate states and are superseded by the current branch inventory:
- The SQLite application schema plus the two feature schema modules now contains 43 application tables.
- PostgreSQL migrations 0012 and 0013 add transaction evidence and contact moderation appeals; the runtime application migration history is seeded through version 25.
- The SQLite-to-PostgreSQL importer allowlist is now 43 tables in foreign-key dependency order, plus the PostgreSQL migration ledger on target.
- Importer append-only protection inventory now matches all 23 SQLite triggers, including organization/site-visit/delivery/warranty/commercial-invoice history, private transaction evidence, and moderation appeal events.
- Source-level parity tests now compare the complete 43-table schema, all explicit indexes, and all 23 append-only guards across the application schema modules and PostgreSQL migrations.
- The live importer integration test is updated to expect 43 application tables, 44 base tables after adding the migration ledger, and 23 user-defined triggers. It has not been successfully executed because the current GitHub Actions job has been failing before runner allocation.

These are implementation and source-inspection facts, not a passing CI or production-readiness claim. PostgreSQL remains opt-in and requires a real live integration run, backup/restore rehearsal, route parity, concurrency review, and storage strategy before cutover.
