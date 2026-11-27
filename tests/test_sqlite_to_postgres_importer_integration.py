"""Live integration test for the complete one-time SQLite -> PostgreSQL importer."""
import os
import re
import sqlite3
import sys
import uuid
from pathlib import Path

import pytest

DATABASE_URL = os.environ.get("ALATHUB_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="ALATHUB_TEST_DATABASE_URL is not configured",
)


def test_full_sqlite_importer_migrates_and_verifies_a_real_database(tmp_path, monkeypatch):
    import psycopg
    from scripts import migrate_sqlite_to_postgres
    from postgres_app_runtime import initialize_postgres_database

    app_source = Path("app.py").read_text(encoding="utf-8")
    schema_match = re.search(r'SCHEMA\s*=\s*"""([\s\S]*?)"""', app_source)
    assert schema_match, "Authoritative SQLite schema was not found in app.py"

    source_path = tmp_path / "alathub-source.sqlite3"
    source = sqlite3.connect(source_path)
    source.execute("PRAGMA foreign_keys=ON")
    source.executescript(schema_match.group(1))
    transaction_source = Path("transaction_attachments.py").read_text(encoding="utf-8")
    transaction_match = re.search(
        r'TRANSACTION_ATTACHMENT_SCHEMA\\s*=\\s*"""([\\s\\S]*?)"""',
        transaction_source,
    )
    assert transaction_match
    source.executescript(transaction_match.group(1))
    appeals_source = Path("contact_moderation_appeals.py").read_text(encoding="utf-8")
    appeals_match = re.search(
        r'CONTACT_APPEALS_SCHEMA\\s*=\\s*"""([\\s\\S]*?)"""',
        appeals_source,
    )
    assert appeals_match
    source.executescript(appeals_match.group(1))
    source.execute(
        "INSERT INTO users (id,email,password_hash,role,company,created_at) "
        "VALUES (41,'migration-probe@example.test','test-hash','buyer','Probe Co','2026-11-26')"
    )
    source.commit()
    source.close()

    schema_name = "alathub_import_test_" + uuid.uuid4().hex
    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f'CREATE SCHEMA "{schema_name}"')

    target = psycopg.connect(DATABASE_URL)
    target.execute(f'SET search_path TO "{schema_name}"')
    target.commit()
    real_connect = psycopg.connect
    monkeypatch.setattr(psycopg, "connect", lambda _url: target)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate_sqlite_to_postgres.py",
            "--source", str(source_path),
            "--target-url", DATABASE_URL,
            "--apply",
            "--batch-size", "2",
        ],
    )

    try:
        migrate_sqlite_to_postgres.main()
        # psycopg connection context closes its connection on exit; reopen the
        # disposable schema for post-import assertions.
        target = real_connect(DATABASE_URL)
        target.execute(f'SET search_path TO "{schema_name}"')
        target.commit()
        # Verify that the Flask initializer recognizes the importer's baseline
        # migration checksum and only seeds the legacy app migration history.
        # The importer records immutable schema baseline v1; runtime then
        # applies the separately versioned active-dispute index migration v2.
        assert initialize_postgres_database(target) == list(range(2, 14))
        assert initialize_postgres_database(target) == []
        active_dispute_index = target.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname=%s "
            "AND indexname='uq_order_disputes_one_active_per_order'",
            (schema_name,),
        ).fetchone()
        assert active_dispute_index is not None
        assert target.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 25
        assert target.execute(
            "SELECT email FROM users WHERE id=41"
        ).fetchone() == ("migration-probe@example.test",)
        next_user = target.execute(
            "INSERT INTO users(email,password_hash,role,company,created_at) "
            "VALUES ('sequence-probe@example.test','test-hash','buyer','Probe Co','2026-11-26') "
            "RETURNING id"
        ).fetchone()[0]
        assert next_user == 42

        table_count = target.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema=%s AND table_type='BASE TABLE'",
            (schema_name,),
        ).fetchone()[0]
        assert table_count == 44  # 43 application tables plus migration ledger
        trigger_count = target.execute(
            "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname=%s AND NOT t.tgisinternal",
            (schema_name,),
        ).fetchone()[0]
        assert trigger_count == 23
        ledger = target.execute(
            "SELECT version, checksum FROM alathub_schema_migrations"
        ).fetchone()
        expected_checksum = __import__("hashlib").sha256(
            Path("migrations/postgres/0001_initial_schema.sql").read_bytes()
        ).hexdigest()
        assert ledger == (1, expected_checksum)
    finally:
        monkeypatch.setattr(psycopg, "connect", real_connect)
        target.close()
        with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE')
