import sqlite3

import pytest

from database_backend import (\n    DatabaseSession, close_database, connect_database,\n    open_database_session, qmark_to_format, transaction,\n)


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
        ("SELECT ? -- ignore ?\nFROM users", "SELECT %s -- ignore ?\nFROM users"),
        ("SELECT ? /* ignore ? */ + ?", "SELECT %s /* ignore ? */ + %s"),
        ("SELECT 'it''s ?' AS note, ?", "SELECT 'it''s ?' AS note, %s"),
    ],
)
def test_qmark_to_format_preserves_quoted_text_and_comments(source, expected):
    assert qmark_to_format(source) == expected


def test_qmark_to_format_rejects_non_string():
    with pytest.raises(TypeError, match="SQL statement must be a string"):
        qmark_to_format(None)



def test_sqlite_session_execute_and_result_facade(tmp_path):
    session = open_database_session("sqlite", str(tmp_path / "session.sqlite3"))
    try:
        session.execute("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        result = session.execute_insert("INSERT INTO item(name) VALUES (?)", ("bucket",))
        assert result.lastrowid == 1
        assert result.rowcount == 1
        row = session.execute("SELECT id, name FROM item WHERE id=?", (1,)).fetchone()
        assert row["name"] == "bucket"
        assert row["id"] == 1
        assert session.execute("SELECT id FROM item").fetchall()[0]["id"] == 1
    finally:
        session.close()


def test_execute_insert_rejects_unsafe_identifier(tmp_path):
    session = open_database_session("sqlite", str(tmp_path / "identifier.sqlite3"))
    try:
        with pytest.raises(ValueError, match="simple SQL identifier"):
            session.execute_insert(
                "INSERT INTO item(name) VALUES (?)",
                ("x",),
                id_column="id; DROP TABLE item",
            )
    finally:
        session.close()


def test_postgresql_session_translates_and_appends_returning():
    class FakeCursor:
        rowcount = 1

        def __init__(self):
            self.statement = None
            self.parameters = None
            self._row = {"id": 73}

        def execute(self, statement, parameters):
            self.statement = statement
            self.parameters = parameters

        def fetchone(self):
            row, self._row = self._row, None
            return row

        def fetchall(self):
            return []

    class FakeConnection:
        def __init__(self):
            self.cursor_instance = FakeCursor()

        def cursor(self):
            return self.cursor_instance

        def close(self):
            self.closed = True

    conn = FakeConnection()
    session = DatabaseSession(conn, "postgresql")
    result = session.execute_insert(
        "INSERT INTO equipment(name) VALUES (?)",
        ("Excavator",),
    )
    assert conn.cursor_instance.statement == (
        "INSERT INTO equipment(name) VALUES (%s) RETURNING id"
    )
    assert conn.cursor_instance.parameters == ("Excavator",)
    assert result.lastrowid == 73
    assert result.rowcount == 1


def test_postgresql_execute_rejects_existing_returning_clause():
    class FakeCursor:
        rowcount = 1

        def execute(self, statement, parameters):
            self.statement = statement

    class FakeConnection:
        def cursor(self):
            self.cursor_instance = FakeCursor()
            return self.cursor_instance

    session = DatabaseSession(FakeConnection(), "postgresql")
    with pytest.raises(ValueError, match="do not supply it in SQL"):
        session.execute_insert(
            "INSERT INTO equipment(name) VALUES (?) RETURNING id",
            ("Excavator",),
        )
