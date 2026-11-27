# SQLite to PostgreSQL migration runbook

Status: implementation and documentation prepared; **not yet accepted by a live test run**.
The Flask application has an opt-in PostgreSQL runtime on `development`, but that path has not passed acceptance. This procedure is for a disposable development/staging target only; it is not production cutover authorization.

## What the importer does

`scripts/migrate_sqlite_to_postgres.py` performs a one-time SQLite-to-PostgreSQL copy:
- Opens the existing SQLite source read-only and holds a consistent read transaction.
- Runs SQLite integrity and foreign-key checks, then verifies the exact 43-table allowlist and parent-before-child order.
- Refuses a PostgreSQL target containing any base tables in the selected schema.
- Creates tables in dependency order, copies rows in bounded batches, recreates explicit indexes and 23 append-only protections, and synchronizes available identity sequences.
- Verifies row counts and a streaming SHA-256 content checksum for every table before the PostgreSQL transaction commits.
- Rolls back the target transaction on an error and closes the source connection on all exits.

The importer migrates database records only. It does not copy listing images, supplier verification documents, transaction evidence files, other uploaded files, Flask secrets, or production configuration.

## Windows PowerShell — dry run

1. Make a verified copy of the SQLite database. Do not point the migration at the only copy.
2. Install the optional PostgreSQL driver in the project's virtual environment:

   ```powershell
   python -m pip install -r requirements-postgres.txt
   ```

3. Set the PostgreSQL connection string for a disposable empty database:

   ```powershell
   $env:ALATHUB_PG_URL = "postgresql://USER:PASSWORD@HOST:5432/EMPTY_TEST_DATABASE"
   ```

4. Run the dry-run (no PostgreSQL writes):

   ```powershell
   python scripts/migrate_sqlite_to_postgres.py --source "C:\path\to\verified-copy.sqlite3" --target-url $env:ALATHUB_PG_URL
   ```

Review every source table count and resolve any integrity, schema-allowlist, or foreign-key-order error before proceeding.

## Apply to a disposable target only

After a separate backup and a successful dry run, run:

```powershell
python scripts/migrate_sqlite_to_postgres.py --source "C:\path\to\verified-copy.sqlite3" --target-url $env:ALATHUB_PG_URL --apply --batch-size 1000
```

The target schema must be empty. The command is transactional; if creation, copying, index/trigger creation, sequence synchronization, row counts, or checksums fail, PostgreSQL rolls back the transaction.

## Acceptance evidence required

Save the complete console output and confirm:
- All 43 table row counts match.
- Each table's SHA-256 verification line appears.
- The importer exits successfully and the PostgreSQL transaction commits.
- The live integration test passes on the CI PostgreSQL service.
- A separate sanitized business-flow parity suite validates users, listings, RFQ/quotes, orders, invoices, payments, reversals, commission and audit records.
- Uploaded files are separately copied and verified with an approved storage plan.

## Do not cut over yet

SQLite remains the default runtime. The opt-in PostgreSQL path uses `DATABASE_BACKEND=postgresql` and a validated `DATABASE_URL`; it must fail closed if configuration is missing or invalid. Do not enable it in production, merge/cut over, or delete the SQLite backup until the full route compatibility, security, backup/restore, and staging acceptance gates pass.

After a successful import, the target contains 44 base tables: 43 application tables plus `alathub_schema_migrations`. The importer records the initial schema checksum, and the Flask initializer verifies this baseline without rerunning the schema DDL. It then ensures the application migration-history table has versions 1–25. The end-to-end acceptance test covers this handoff.


Current schema inventory: 43 application tables plus the PostgreSQL migration ledger after initialization. Versioned runtime migrations include company accounts, conversations, site visits, company RFQ quote claims, deliveries/goods receipts, warranty, commercial invoices, contact moderation, transaction attachments (0012), and moderation appeals (0013). The importer recreates all 23 append-only protections found in the current SQLite schema. Full CI execution and live acceptance are still required.
