import sqlite3

import pytest

from database_backend import close_database, connect_database, qmark_to_format, transaction


def test_sqlite_connection_uses_mapping_rows_and_foreign_keys(tmp_path):
    path = tmp_path / "nested" / "adapter.sqlite3"
    conn = connect_database("sqlite", str(path))
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
        conn.execute("INSERT INTO parent(label) VALUES (?)", ("AlatHub",))
        row = conn.execute("SELECT id, label FROM parent").fetchone()
        assert row["label"] == "AlatHub"
        assert row["id"] == 1
    finally:
        close_database(conn)


def test_transaction_commits_on_success(tmp_path):
    conn = connect_database("sqlite", str(tmp_path / "commit.sqlite3"))
    try:
        conn.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        with transaction(conn):
            conn.execute("INSERT INTO sample(value) VALUES (?)", ("committed",))
        assert conn.execute("SELECT value FROM sample").fetchone()["value"] == "committed"
    finally:
        close_database(conn)


def test_transaction_rolls_back_on_exception(tmp_path):
    conn = connect_database("sqlite", str(tmp_path / "rollback.sqlite3"))
    try:
        conn.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        with pytest.raises(RuntimeError, match="force rollback"):
            with transaction(conn):
                conn.execute("INSERT INTO sample(value) VALUES (?)", ("not committed",))
                raise RuntimeError("force rollback")
        assert conn.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 0
    finally:
        close_database(conn)


def test_sqlite_backend_rejects_postgresql_url():
    with pytest.raises(ValueError, match="local database path"):
        connect_database("sqlite", "postgresql://localhost/alathub")


def test_postgresql_backend_rejects_sqlite_path():
    with pytest.raises(ValueError, match="requires a postgres"):
        connect_database("postgresql", "instance/alathub.sqlite3")


def test_unknown_backend_is_rejected():
    with pytest.raises(ValueError, match="Unsupported database backend"):
        connect_database("mysql", "mysql://localhost/alathub")


def test_close_database_accepts_none():
    close_database(None)



@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("SELECT * FROM users WHERE id=? AND active=?", "SELECT * FROM users WHERE id=%s AND active=%s"),
        ("SELECT '?' AS marker, ? AS value", "SELECT '?' AS marker, %s AS value"),
        ('SELECT "?" AS marker, ? AS value', 'SELECT "?" AS marker, %s AS value'),
        ("SELECT ? -- ignore ?\\nFROM users", "SELECT %s -- ignore ?\\nFROM users"),
        ("SELECT ? /* ignore ? */ + ?", "SELECT %s /* ignore ? */ + %s"),
        ("SELECT 'it''s ?' AS note, ?", "SELECT 'it''s ?' AS note, %s"),
    ],
)
def test_qmark_to_format_preserves_quoted_text_and_comments(source, expected):
    assert qmark_to_format(source) == expected


def test_qmark_to_format_rejects_non_string():
    with pytest.raises(TypeError, match="SQL statement must be a string"):
        qmark_to_format(None)
