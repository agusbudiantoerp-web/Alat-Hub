#!/usr/bin/env python3
"""One-time, transactional SQLite -> PostgreSQL data migration for AlatHub.
This utility migrates the current SQLite schema/data. The Flask application has
an opt-in PostgreSQL runtime path through PostgresConnectionFacade. A successful
data migration alone is not production acceptance: runtime, backup/restore, and
persistent private file storage gates must also pass.
"""
from __future__ import annotations
import argparse
from contextlib import closing
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

# Keep this order aligned with the foreign-key dependencies in app.SCHEMA.
# A source schema with any missing table is rejected before a target is touched.
TABLE_ORDER = [
    "schema_migrations",
    "users",
    "login_attempts",
    "audit_logs",
    "companies",
    "site_visits",
    "conversation_messages",
    "contact_moderation_events",
    "conversation_moderation_events",
    "listings",
    "rfqs",
    "supplier_plan_assignments",
    "company_verification_documents",
    "notifications",
    "platform_commission_policies",
    "company_memberships",
    "company_invitations",
    "company_audit_events",
    "site_visit_events",
    "quotes",
    "listing_reports",
    "contact_moderation_appeals",
    "company_rfq_quote_claims",
    "quote_revision_history",
    "orders",
    "contact_moderation_appeal_events",
    "order_commercial_invoices",
    "warranty_claims",
    "order_deliveries",
    "order_disputes",
    "order_events",
    "billing_invoices",
    "commission_accruals",
    "order_commission_snapshots",
    "transaction_attachments",
    "order_commercial_invoice_events",
    "warranty_claim_events",
    "order_delivery_events",
    "goods_receipts",
    "billing_invoice_events",
    "billing_payments",
    "commission_accrual_invoices",
    "billing_payment_reversals",
]
# These SQLite triggers protect immutable financial/audit records. Port them
# explicitly to PostgreSQL rather than silently dropping their guarantees.
APPEND_ONLY_GUARDS = [
    ("company_audit_events_no_update", "company_audit_events", "UPDATE", "company audit events are append-only"),
    ("company_audit_events_no_delete", "company_audit_events", "DELETE", "company audit events are append-only"),
    ("site_visit_events_no_update", "site_visit_events", "UPDATE", "site visit events are append-only"),
    ("site_visit_events_no_delete", "site_visit_events", "DELETE", "site visit events are append-only"),
    ("order_commercial_invoice_events_no_update", "order_commercial_invoice_events", "UPDATE", "commercial invoice events are append-only"),
    ("order_commercial_invoice_events_no_delete", "order_commercial_invoice_events", "DELETE", "commercial invoice events are append-only"),
    ("warranty_claim_events_no_update", "warranty_claim_events", "UPDATE", "warranty claim events are append-only"),
    ("warranty_claim_events_no_delete", "warranty_claim_events", "DELETE", "warranty claim events are append-only"),
    ("order_delivery_events_no_update", "order_delivery_events", "UPDATE", "delivery events are append-only"),
    ("order_delivery_events_no_delete", "order_delivery_events", "DELETE", "delivery events are append-only"),
    ("transaction_attachments_no_update", "transaction_attachments", "UPDATE", "transaction attachments are immutable"),
    ("transaction_attachments_no_delete", "transaction_attachments", "DELETE", "transaction attachments are immutable"),
    ("contact_moderation_appeal_events_no_update", "contact_moderation_appeal_events", "UPDATE", "contact moderation appeal events are append-only"),
    ("contact_moderation_appeal_events_no_delete", "contact_moderation_appeal_events", "DELETE", "contact moderation appeal events are append-only"),
    ("billing_payment_reversals_no_update", "billing_payment_reversals", "UPDATE", "payment reversals are append-only"),
    ("billing_payment_reversals_no_delete", "billing_payment_reversals", "DELETE", "payment reversals are append-only"),
    ("billing_invoice_events_no_update", "billing_invoice_events", "UPDATE", "billing invoice events are append-only"),
    ("billing_invoice_events_no_delete", "billing_invoice_events", "DELETE", "billing invoice events are append-only"),
    ("commission_accruals_no_delete", "commission_accruals", "DELETE", "commission accruals cannot be deleted"),
    ("commission_accrual_invoices_no_update", "commission_accrual_invoices", "UPDATE", "commission invoice links are immutable"),
    ("commission_accrual_invoices_no_delete", "commission_accrual_invoices", "DELETE", "commission invoice links are immutable"),
    ("quote_revision_history_no_update", "quote_revision_history", "UPDATE", "quote revision history is append-only"),
    ("quote_revision_history_no_delete", "quote_revision_history", "DELETE", "quote revision history is append-only"),
]

def postgres_append_only_guard_ddl():
    statements = []
    for trigger_name, table_name, event, message in APPEND_ONLY_GUARDS:
        function_name = trigger_name + "_fn"
        statements.append(
            f"CREATE OR REPLACE FUNCTION {function_name}() RETURNS trigger "
            f"LANGUAGE plpgsql AS $alathub_guard$ BEGIN "
            f"RAISE EXCEPTION USING ERRCODE = '23000', MESSAGE = '{message}'; "
            f"END; $alathub_guard$"
        )
        statements.append(
            f"CREATE TRIGGER {trigger_name} BEFORE {event} ON {table_name} "
            f"FOR EACH ROW EXECUTE FUNCTION {function_name}()"
        )
    return statements


def _rewrite_unquoted_sql(sql: str, transform):
    """Apply keyword rewrites only outside SQL strings, quoted identifiers and comments."""
    output, segment = [], []
    i, state = 0, "plain"
    while i < len(sql):
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ""
        if state == "plain":
            if ch in ("'", '"', "`"):
                if segment:
                    output.append(transform("".join(segment)))
                    segment = []
                state = {"'": "single", '"': "double", "`": "backtick"}[ch]
                output.append(ch)
            elif ch == "[":
                if segment:
                    output.append(transform("".join(segment)))
                    segment = []
                state = "bracket"
                output.append(ch)
            elif ch == "-" and nxt == "-":
                if segment:
                    output.append(transform("".join(segment)))
                    segment = []
                state = "line_comment"
                output.append("--")
                i += 1
            elif ch == "/" and nxt == "*":
                if segment:
                    output.append(transform("".join(segment)))
                    segment = []
                state = "block_comment"
                output.append("/*")
                i += 1
            else:
                segment.append(ch)
        elif state == "single":
            output.append(ch)
            if ch == "'" and nxt == "'":
                output.append(nxt)
                i += 1
            elif ch == "'":
                state = "plain"
        elif state == "double":
            output.append(ch)
            if ch == '"' and nxt == '"':
                output.append(nxt)
                i += 1
            elif ch == '"':
                state = "plain"
        elif state == "backtick":
            output.append(ch)
            if ch == "`":
                state = "plain"
        elif state == "bracket":
            output.append(ch)
            if ch == "]":
                state = "plain"
        elif state == "line_comment":
            output.append(ch)
            if ch == "\n":
                state = "plain"
        elif state == "block_comment":
            output.append(ch)
            if ch == "*" and nxt == "/":
                output.append(nxt)
                i += 1
                state = "plain"
        i += 1
    if segment:
        output.append(transform("".join(segment)))
    if state in ("single", "double", "backtick", "bracket", "block_comment"):
        raise ValueError("Unterminated quoted token or comment in SQLite table DDL")
    return "".join(output)


def convert_table_ddl(sql: str) -> str:
    """Convert supported SQLite table DDL without rewriting literals or identifiers."""
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("SQLite table DDL must be a non-empty string")

    def transform(segment):
        segment = re.sub(
            r"\bINTEGER\s+PRIMARY\s+KEY\b(?![^,]*\bREFERENCES\b)",
            "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
            segment,
            flags=re.I,
        )
        segment = re.sub(r"\bINTEGER\b", "BIGINT", segment, flags=re.I)
        segment = re.sub(r"\bREAL\b", "DOUBLE PRECISION", segment, flags=re.I)
        return re.sub(r"\bAUTOINCREMENT\b", "", segment, flags=re.I)

    converted = _rewrite_unquoted_sql(sql.strip(), transform)
    return re.sub(r"^CREATE TABLE\s+", "CREATE TABLE ", converted, flags=re.I)

def integer_primary_key_columns(table_info_rows):
    """Return integer primary-key column names from SQLite PRAGMA table_info rows."""
    columns = []
    for row in table_info_rows:
        # sqlite3.Row supports named access; tuples use PRAGMA's documented positions.
        name = row["name"] if isinstance(row, sqlite3.Row) else row[1]
        declared_type = row["type"] if isinstance(row, sqlite3.Row) else row[2]
        primary_key_position = row["pk"] if isinstance(row, sqlite3.Row) else row[5]
        if str(declared_type).strip().upper() == "INTEGER" and int(primary_key_position) > 0:
            columns.append(name)
    return columns


def sync_identity_sequences(source, target_cursor, sql_module):
    """Advance every imported integer identity, including non-'id' primary keys."""
    for table_name in TABLE_ORDER:
        info = source.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        for column_name in integer_primary_key_columns(info):
            target_cursor.execute(
                "SELECT pg_get_serial_sequence(%s, %s)",
                (table_name, column_name),
            )
            sequence_row = target_cursor.fetchone()
            if not sequence_row or not sequence_row[0]:
                continue
            statement = sql_module.SQL(
                "SELECT setval(%s::regclass, COALESCE(MAX({column}), 1), MAX({column}) IS NOT NULL) "
                "FROM {table}"
            ).format(
                column=sql_module.Identifier(column_name),
                table=sql_module.Identifier(table_name),
            )
            target_cursor.execute(statement, (sequence_row[0],))


def validate_foreign_key_table_order(source, table_order):
    """Fail early if a referenced table would be created after its child."""
    positions = {name: index for index, name in enumerate(table_order)}
    for child in table_order:
        rows = source.execute(f'PRAGMA foreign_key_list("{child}")').fetchall()
        for row in rows:
            parent = row["table"] if isinstance(row, sqlite3.Row) else row[2]
            if parent in positions and positions[parent] >= positions[child]:
                raise ValueError(
                    f"Invalid migration order: {child} references {parent}, "
                    "but the referenced table is not created first."
                )



def validate_append_only_source_guards(source):
    """Require source SQLite triggers to match the reviewed immutable-record guards."""
    rows = source.execute(
        "SELECT name, tbl_name, sql FROM sqlite_master WHERE type='trigger'"
    ).fetchall()
    actual = {row["name"]: row for row in rows}
    expected = {trigger_name: (table_name, event, message)
                for trigger_name, table_name, event, message in APPEND_ONLY_GUARDS}
    missing = set(expected) - set(actual)
    unexpected = set(actual) - set(expected)
    invalid = []
    for trigger_name in sorted(set(expected) & set(actual)):
        table_name, event, message = expected[trigger_name]
        row = actual[trigger_name]
        definition = (row["sql"] or "").upper()
        if row["tbl_name"] != table_name:
            invalid.append(f"{trigger_name}: attached to {row['tbl_name']}, expected {table_name}")
            continue
        if not re.search(r"\bBEFORE\s+" + re.escape(event) + r"\b", definition):
            invalid.append(f"{trigger_name}: expected BEFORE {event}")
        if not re.search(r"RAISE\s*\(\s*ABORT\b", definition):
            invalid.append(f"{trigger_name}: missing SQLite RAISE(ABORT) enforcement")
        if message.lower() not in (row["sql"] or "").lower():
            invalid.append(f"{trigger_name}: expected enforcement message is missing")
    if missing or unexpected or invalid:
        details = []
        if missing:
            details.append("missing: " + ", ".join(sorted(missing)))
        if unexpected:
            details.append("unexpected: " + ", ".join(sorted(unexpected)))
        if invalid:
            details.append("invalid: " + "; ".join(invalid))
        raise ValueError(
            "Source append-only trigger schema does not match the reviewed allowlist ("
            + "; ".join(details) + "). Refusing migration."
        )

def open_readonly_source(path):
    """Open an existing SQLite database read-only using a properly escaped URI."""
    database_uri = Path(path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(database_uri, uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("BEGIN")
    return connection


def copy_table_in_batches(source, target_cursor, sql_module, table_name, batch_size=1000):
    """Copy one allowlisted SQLite table to PostgreSQL without loading it all in memory."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
        raise ValueError("table_name must be a simple SQL identifier")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")

    source_cursor = source.execute(f'SELECT * FROM "{table_name}"')
    columns = [description[0] for description in source_cursor.description]
    insert = sql_module.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql_module.Identifier(table_name),
        sql_module.SQL(",").join(map(sql_module.Identifier, columns)),
        sql_module.SQL(",").join(sql_module.Placeholder() for _ in columns),
    )
    copied = 0
    try:
        while True:
            rows = source_cursor.fetchmany(batch_size)
            if not rows:
                break
            target_cursor.executemany(insert, [tuple(row) for row in rows])
            copied += len(rows)
    finally:
        source_cursor.close()
    return copied


def table_content_checksum(source, target_cursor, sql_module, table_name, batch_size=1000):
    """Compare canonical row streams, ordered by each table's primary key."""
    info = source.execute(f'PRAGMA table_info("{table_name}")').fetchall()
    primary_keys = sorted(
        [row for row in info if int(row["pk"]) > 0],
        key=lambda row: int(row["pk"]),
    )
    if not primary_keys:
        raise ValueError(f"Cannot checksum {table_name}: no primary key is declared")

    source_order = ", ".join(
        f'"{row["name"].replace(chr(34), chr(34)*2)}" COLLATE BINARY'
        if str(row["type"]).strip().upper() in ("TEXT", "CHAR", "VARCHAR")
        else f'"{row["name"].replace(chr(34), chr(34)*2)}"'
        for row in primary_keys
    )
    target_order = sql_module.SQL(",").join(
        sql_module.SQL("{} COLLATE \"C\"").format(sql_module.Identifier(row["name"]))
        if str(row["type"]).strip().upper() in ("TEXT", "CHAR", "VARCHAR")
        else sql_module.Identifier(row["name"])
        for row in primary_keys
    )

    source_cursor = source.execute(
        f'SELECT * FROM "{table_name}" ORDER BY {source_order}'
    )
    target_cursor.execute(
        sql_module.SQL("SELECT * FROM {} ORDER BY {}").format(
            sql_module.Identifier(table_name), target_order
        )
    )
    source_hash = hashlib.sha256()
    target_hash = hashlib.sha256()
    source_count = target_count = 0

    def update_digest(digest, rows):
        for row in rows:
            payload = json.dumps(
                tuple(row), ensure_ascii=False, separators=(",", ":"),
                allow_nan=False, default=str,
            ).encode("utf-8")
            digest.update(len(payload).to_bytes(8, "big"))
            digest.update(payload)

    try:
        while True:
            rows = source_cursor.fetchmany(batch_size)
            if not rows:
                break
            update_digest(source_hash, rows)
            source_count += len(rows)
        while True:
            rows = target_cursor.fetchmany(batch_size)
            if not rows:
                break
            update_digest(target_hash, rows)
            target_count += len(rows)
    finally:
        source_cursor.close()

    if source_count != target_count or source_hash.digest() != target_hash.digest():
        raise RuntimeError(
            f"Content checksum mismatch for {table_name}: "
            f"source_rows={source_count}, target_rows={target_count}, "
            f"source_sha256={source_hash.hexdigest()}, target_sha256={target_hash.hexdigest()}"
        )
    return source_count, source_hash.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Path to source SQLite database")
    parser.add_argument("--target-url", required=True, help="PostgreSQL connection URL")
    parser.add_argument("--apply", action="store_true", help="Execute migration; default is dry-run")
    parser.add_argument("--batch-size", type=int, default=1000, help="Rows per insert batch (default: 1000)")
    args = parser.parse_args()
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be a positive integer")
    if urlparse(args.target_url).scheme not in ("postgres", "postgresql"):
        raise SystemExit("--target-url must use postgres:// or postgresql://")
    sql = None
    if args.apply:
        try:
            import psycopg
            from psycopg import sql
        except ImportError:
            raise SystemExit("Install dependencies: pip install -r requirements-postgres.txt")

    with closing(open_readonly_source(args.source)) as source:
        integrity = source.execute("PRAGMA integrity_check").fetchone()[0]
        fk_errors = source.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or fk_errors:
            raise SystemExit(f"Source database is not clean: integrity={integrity}, foreign_key_errors={len(fk_errors)}")
        present = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        expected = set(TABLE_ORDER)
        missing = expected - present
        unexpected = present - expected
        if missing or unexpected:
            details = []
            if missing:
                details.append("missing: " + ", ".join(sorted(missing)))
            if unexpected:
                details.append("not in migration allowlist: " + ", ".join(sorted(unexpected)))
            raise SystemExit("Source schema does not match the migration allowlist (" + "; ".join(details) + "). Update TABLE_ORDER and review dependencies before retrying.")
        try:
            validate_foreign_key_table_order(source, TABLE_ORDER)
            validate_append_only_source_guards(source)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        counts = {name: source.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in TABLE_ORDER}
        print("Source integrity: OK")
        for name in TABLE_ORDER:
            print(f"  {name}: {counts[name]} rows")
        if not args.apply:
            print("DRY RUN ONLY. Re-run with --apply after taking a verified backup.")
            return
    
        with psycopg.connect(args.target_url) as target:
            with target.cursor() as cur:
                existing = cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema() AND table_type='BASE TABLE'").fetchone()[0]
                if existing:
                    raise SystemExit("Target schema is not empty; refusing to overwrite existing tables.")
                for name in TABLE_ORDER:
                    row = source.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
                    cur.execute(convert_table_ddl(row["sql"]))
                for name in TABLE_ORDER:
                    copied = copy_table_in_batches(
                        source, cur, sql, name, batch_size=args.batch_size
                    )
                    if copied != counts[name]:
                        raise RuntimeError(
                            f"Copied-row mismatch for {name}: {counts[name]} != {copied}"
                        )
                indexes = source.execute("SELECT sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name").fetchall()
                for index in indexes:
                    cur.execute(index["sql"])
                # Preserve append-only protections that are implemented as SQLite triggers.
                for statement in postgres_append_only_guard_ddl():
                    cur.execute(statement)
                sync_identity_sequences(source, cur, sql)
                # Record the reviewed initial schema as a baseline so the
                # PostgreSQL app migration runner does not re-create imported tables.
                schema_migration_path = (
                    Path(__file__).resolve().parents[1]
                    / "migrations"
                    / "postgres"
                    / "0001_initial_schema.sql"
                )
                schema_migration_checksum = hashlib.sha256(
                    schema_migration_path.read_bytes()
                ).hexdigest()
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS alathub_schema_migrations (
                        version BIGINT PRIMARY KEY,
                        name TEXT NOT NULL,
                        checksum CHAR(64) NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cur.execute(
                    "INSERT INTO alathub_schema_migrations(version,name,checksum) "
                    "VALUES(%s,%s,%s)",
                    (1, "AlatHub initial schema", schema_migration_checksum),
                )
                for name, expected in counts.items():
                    actual = cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name))).fetchone()[0]
                    if actual != expected:
                        raise RuntimeError(f"Row-count mismatch for {name}: {expected} != {actual}")
                    checked_rows, checksum = table_content_checksum(
                        source, cur, sql, name, batch_size=args.batch_size
                    )
                    if checked_rows != expected:
                        raise RuntimeError(f"Checksum row-count mismatch for {name}: {expected} != {checked_rows}")
                    print(f"  verified {name}: rows={checked_rows}, sha256={checksum}")
        print("Migration committed. Row counts match. Test the PostgreSQL-compatible application before cutover.")
    
if __name__ == "__main__":
    main()
