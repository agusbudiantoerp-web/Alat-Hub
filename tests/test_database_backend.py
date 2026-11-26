import sqlite3
import sys
import types

import pytest

from database_backend import (
    DatabaseSession, HybridRow, PostgresConnectionFacade, close_database, connect_database,
    open_database_session, qmark_to_format, transaction,
)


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


def test_sqlite_session_execute_and_result_facade(tmp_path):
    session = open_database_session("sqlite", str(tmp_path / "session.sqlite3"))
    try:
        session.execute("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL)").close()
        result = session.execute_insert("INSERT INTO item(name) VALUES (?)", ("bucket",))
        assert result.lastrowid == 1
        assert result.rowcount == 1
        result.close()
        with session.execute("SELECT id, name FROM item WHERE id=?", (1,)) as query:
            row = query.fetchone()
            assert row["name"] == "bucket"
            assert row["id"] == 1
        with session.execute("SELECT id FROM item") as query:
            assert query.fetchall()[0]["id"] == 1
    finally:
        session.close()


def test_sqlite_executemany_inserts_all_rows_and_reports_count(tmp_path):
    session = open_database_session("sqlite", str(tmp_path / "batch.sqlite3"))
    try:
        session.execute("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL)").close()
        with session.executemany(
            "INSERT INTO item(name) VALUES (?)",
            [("Excavator",), ("Bulldozer",), ("Wheel loader",)],
        ) as result:
            assert result.rowcount == 3
        with session.execute("SELECT name FROM item ORDER BY id") as result:
            assert [row["name"] for row in result.fetchall()] == [
                "Excavator", "Bulldozer", "Wheel loader"
            ]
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


class FakeCursor:
    rowcount = 1

    def __init__(self, row=None):
        self.statement = None
        self.parameters = None
        self.history = []
        self._row = row
        self.closed = False
        self.batch = None
        self.fail_on = None

    def execute(self, statement, parameters=()):
        self.statement = statement
        if statement == self.fail_on:
            raise FakeIntegrityError("simulated unique violation")
        self.parameters = parameters
        self.history.append(("execute", statement, parameters))

    def executemany(self, statement, parameter_sets):
        self.statement = statement
        self.batch = list(parameter_sets)
        self.history.append(("executemany", statement, self.batch))

    def fetchone(self):
        row, self._row = self._row, None
        return row

    def fetchall(self):
        return []

    def close(self):
        self.closed = True


class FakeIntegrityError(Exception):
    pass


class FakeConnection:
    def __init__(self, cursor):
        self.cursor_instance = cursor
        self.rollback_calls = 0

    def cursor(self):
        return self.cursor_instance

    def rollback(self):
        self.rollback_calls += 1

    def commit(self):
        pass

    def close(self):
        self.closed = True


@pytest.mark.parametrize(
    ("pk_column", "pk_value"),
    [("id", 73), ("supplier_id", 19), ("accrual_id", 44), ("order_id", 82)],
)
def test_postgresql_insert_returns_explicit_primary_key(pk_column, pk_value):
    cursor = FakeCursor({pk_column: pk_value})
    session = DatabaseSession(FakeConnection(cursor), "postgresql")
    result = session.execute_insert(
        "INSERT INTO sample(value) VALUES (?)",
        ("test",),
        id_column=pk_column,
    )
    assert ("execute", f"INSERT INTO sample(value) VALUES (%s) RETURNING {pk_column}", ("test",)) in cursor.history
    assert result.lastrowid == pk_value
    result.close()
    assert cursor.closed


def test_postgresql_insert_requires_explicit_primary_key():
    cursor = FakeCursor({"id": 1})
    session = DatabaseSession(FakeConnection(cursor), "postgresql")
    with pytest.raises(ValueError, match="requires an explicit id_column"):
        session.execute_insert("INSERT INTO sample(value) VALUES (?)", ("x",))


def test_postgresql_executemany_translates_placeholders():
    cursor = FakeCursor()
    session = DatabaseSession(FakeConnection(cursor), "postgresql")
    result = session.executemany(
        "INSERT INTO sample(value) VALUES (?)",
        [("one",), ("two",)],
    )
    assert ("executemany", "INSERT INTO sample(value) VALUES (%s)", [("one",), ("two",)]) in cursor.history
    assert cursor.history[-1][1].startswith("RELEASE SAVEPOINT")
    result.close()
    assert cursor.closed


def test_postgresql_execute_rejects_existing_returning_clause():
    cursor = FakeCursor()
    session = DatabaseSession(FakeConnection(cursor), "postgresql")
    with pytest.raises(ValueError, match="do not supply it in SQL"):
        session.execute_insert(
            "INSERT INTO equipment(name) VALUES (?) RETURNING id",
            ("Excavator",),
            id_column="id",
        )


def test_qmark_parser_preserves_nested_block_comments_exactly():
    sql = "SELECT ? /* outer ? /* nested ? */ still outer ? */ + ?"
    assert qmark_to_format(sql) == (
        "SELECT %s /* outer ? /* nested ? */ still outer ? */ + %s"
    )


def test_qmark_parser_preserves_postgresql_dollar_quoted_bodies():
    sql = "SELECT ?, $$ body ? $$, $fn$ BEGIN RETURN ?; END $fn$, ?"
    assert qmark_to_format(sql) == (
        "SELECT %s, $$ body ? $$, $fn$ BEGIN RETURN ?; END $fn$, %s"
    )


def test_nested_sqlite_transaction_uses_savepoint_and_keeps_outer_work(tmp_path):
    conn = connect_database("sqlite", str(tmp_path / "nested-savepoint.sqlite3"))
    try:
        conn.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        with transaction(conn):
            conn.execute("INSERT INTO sample(value) VALUES ('outer-before')")
            with pytest.raises(RuntimeError, match="inner rollback"):
                with transaction(conn):
                    conn.execute("INSERT INTO sample(value) VALUES ('inner')")
                    raise RuntimeError("inner rollback")
            conn.execute("INSERT INTO sample(value) VALUES ('outer-after')")
        values = [row[0] for row in conn.execute("SELECT value FROM sample ORDER BY rowid")]
        assert values == ["outer-before", "outer-after"]
    finally:
        conn.close()


def test_nested_sqlite_transaction_can_commit_inner_savepoint(tmp_path):
    conn = connect_database("sqlite", str(tmp_path / "nested-commit.sqlite3"))
    try:
        conn.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        with transaction(conn):
            conn.execute("INSERT INTO sample(value) VALUES ('outer')")
            with transaction(conn):
                conn.execute("INSERT INTO sample(value) VALUES ('inner')")
        assert conn.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 2
    finally:
        conn.close()


def test_postgres_facade_translates_insert_ignore_and_preserves_lastrowid():
    cursor = FakeCursor({"version": 14})
    facade = PostgresConnectionFacade(FakeConnection(cursor))
    result = facade.execute(
        "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
        (14, "migration", "timestamp"),
    )
    assert any(
        item[0] == "execute"
        and item[1] == (
            "INSERT INTO schema_migrations(version,name,applied_at) "
            "VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING version"
        )
        for item in cursor.history
    )
    assert cursor.history[-1][1].startswith("RELEASE SAVEPOINT")
    assert result.lastrowid == 14
    result.close()


def test_postgres_integrity_error_rolls_back_only_statement_savepoint(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "psycopg",
        types.SimpleNamespace(IntegrityError=FakeIntegrityError),
    )
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    facade = PostgresConnectionFacade(connection)
    statement = "INSERT INTO sample(value) VALUES (%s) RETURNING id"
    cursor.fail_on = statement

    with pytest.raises(sqlite3.IntegrityError, match="simulated unique violation"):
        facade.execute("INSERT INTO sample(value) VALUES (?)", ("duplicate",))

    executed = [item[1] for item in cursor.history if item[0] == "execute"]
    savepoint = next(sql for sql in executed if sql.startswith("SAVEPOINT "))
    assert f"ROLLBACK TO SAVEPOINT {savepoint}" in executed
    assert f"RELEASE SAVEPOINT {savepoint}" in executed
    assert connection.rollback_calls == 0
    assert cursor.closed


def test_postgres_statement_error_recovers_savepoint_and_preserves_error(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "psycopg",
        types.SimpleNamespace(IntegrityError=FakeIntegrityError),
    )
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    facade = PostgresConnectionFacade(connection)
    statement = "UPDATE sample SET value=%s"
    cursor.fail_on = statement

    with pytest.raises(FakeIntegrityError, match="simulated unique violation"):
        facade.execute("UPDATE sample SET value=?", ("updated",))

    executed = [item[1] for item in cursor.history if item[0] == "execute"]
    savepoint = next(sql for sql in executed if sql.startswith("SAVEPOINT "))
    assert f"ROLLBACK TO SAVEPOINT {savepoint}" in executed
    assert f"RELEASE SAVEPOINT {savepoint}" in executed
    assert connection.rollback_calls == 0
    assert cursor.closed


def test_postgres_statement_savepoints_use_unique_names():
    names = [
        PostgresConnectionFacade._statement_savepoint("UPDATE sample SET value=?")
        for _ in range(3)
    ]
    assert len(set(names)) == 3
    assert all(name.startswith("alathub_stmt_") for name in names)


def test_postgres_facade_batch_insert_does_not_add_returning():
    cursor = FakeCursor()
    facade = PostgresConnectionFacade(FakeConnection(cursor))
    result = facade.executemany(
        "INSERT OR IGNORE INTO sample(value) VALUES (?)",
        [("a",), ("b",)],
    )
    assert ("executemany", "INSERT INTO sample(value) VALUES (%s) ON CONFLICT DO NOTHING", [("a",), ("b",)]) in cursor.history
    assert cursor.history[-1][1].startswith("RELEASE SAVEPOINT")
    result.close()


def test_postgres_facade_rejects_sqlite_replace_semantics():
    facade = PostgresConnectionFacade(FakeConnection(FakeCursor()))
    with pytest.raises(RuntimeError, match="INSERT OR REPLACE is not portable"):
        facade.execute("INSERT OR REPLACE INTO sample(id,value) VALUES (?,?)", (1, "x"))


def test_hybrid_row_supports_named_and_positional_columns():
    row = HybridRow({"id": 8, "name": "loader"})
    assert row["id"] == 8
    assert row[0] == 8
    assert row[1] == "loader"


def test_postgresql_schema_identifier_is_validated_before_driver_import():
    with pytest.raises(ValueError, match="simple SQL identifier"):
        connect_database(
            "postgresql",
            "postgresql://localhost/alathub",
            postgres_schema="tenant; DROP SCHEMA public",
        )


def test_qmark_to_format_preserves_sqlite_case_insensitive_like_semantics():
    sql = "SELECT * FROM listings WHERE title LIKE ? AND note NOT LIKE '?' -- LIKE ?"
    assert qmark_to_format(sql) == (
        "SELECT * FROM listings WHERE title ILIKE %s AND note NOT ILIKE '?' -- LIKE ?"
    )
