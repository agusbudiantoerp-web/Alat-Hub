"""Isolated database connection primitives for AlatHub.

This module is deliberately not wired into app.py yet. The current Flask
application remains SQLite-only until SQL portability and workflow parity
have been implemented and accepted.
"""
from __future__ import annotations

import os
import re
import sqlite3
from itertools import count
from contextlib import contextmanager
from typing import Any, Iterable, Iterator, Literal

Backend = Literal["sqlite", "postgresql"]


def connect_database(
    backend: Backend,
    database: str,
    *,
    sqlite_timeout: float = 5.0,
) -> Any:
    """Open a connection with mapping-style rows and safe defaults."""
    if not isinstance(database, str) or not database.strip():
        raise ValueError("Database location must be a non-empty string.")

    if backend == "sqlite":
        if "://" in database or database.startswith(("postgres://", "postgresql://")):
            raise ValueError("SQLite backend requires a local database path, not a URL.")
        path = os.path.expanduser(database)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        connection = sqlite3.connect(path, timeout=sqlite_timeout)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(f"PRAGMA busy_timeout={max(0, int(sqlite_timeout * 1000))}")
        return connection

    if backend == "postgresql":
        if not database.startswith(("postgres://", "postgresql://")):
            raise ValueError("PostgreSQL backend requires a postgres:// or postgresql:// URL.")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL driver is missing. Install requirements-postgres.txt."
            ) from exc
        return psycopg.connect(database, row_factory=dict_row)

    raise ValueError(f"Unsupported database backend: {backend!r}")


def close_database(connection: Any | None) -> None:
    """Close a connection if one was opened."""
    if connection is not None:
        connection.close()


_savepoint_counter = count(1)


@contextmanager
def transaction(connection: Any) -> Iterator[Any]:
    """Commit/rollback atomically, using a savepoint for nested transactions.

    psycopg 3 supplies native nested transaction/savepoint handling. SQLite uses
    explicit SAVEPOINT statements when a transaction is already active.
    """
    if isinstance(connection, sqlite3.Connection):
        nested = connection.in_transaction
        savepoint = f"alathub_sp_{next(_savepoint_counter)}"
        if nested:
            connection.execute(f"SAVEPOINT {savepoint}")
        else:
            connection.execute("BEGIN")
        try:
            yield connection
        except BaseException:
            if nested:
                connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            else:
                connection.rollback()
            raise
        else:
            if nested:
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            else:
                connection.commit()
        return

    native_transaction = getattr(connection, "transaction", None)
    if callable(native_transaction):
        with native_transaction():
            yield connection
        return

    # Conservative fallback for DB-API connections without savepoint support.
    try:
        yield connection
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()


def qmark_to_format(sql: str) -> str:
    """Translate SQLite qmark bind markers to psycopg %s markers.

    Quoted strings/identifiers, line and nested block comments, and PostgreSQL
    dollar-quoted strings are preserved. PostgreSQL JSON '?' operators remain
    unsupported by this compatibility helper and must use native SQL separately.
    """
    if not isinstance(sql, str):
        raise TypeError("SQL statement must be a string.")

    out: list[str] = []
    i = 0
    state = "normal"
    block_depth = 0
    dollar_delimiter = ""

    while i < len(sql):
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ""

        if state == "single":
            out.append(ch)
            if ch == "'" and nxt == "'":
                out.append(nxt)
                i += 2
                continue
            if ch == "'":
                state = "normal"
            i += 1
            continue

        if state == "double":
            out.append(ch)
            if ch == '"' and nxt == '"':
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                state = "normal"
            i += 1
            continue

        if state == "dollar":
            if sql.startswith(dollar_delimiter, i):
                out.append(dollar_delimiter)
                i += len(dollar_delimiter)
                state = "normal"
            else:
                out.append(ch)
                i += 1
            continue

        if state == "line_comment":
            out.append(ch)
            if ch == "\n":
                state = "normal"
            i += 1
            continue

        if state == "block_comment":
            if ch == "/" and nxt == "*":
                out.extend((ch, nxt))
                block_depth += 1
                i += 2
            elif ch == "*" and nxt == "/":
                out.extend((ch, nxt))
                block_depth -= 1
                i += 2
                if block_depth == 0:
                    state = "normal"
            else:
                out.append(ch)
                i += 1
            continue

        if ch == "'":
            state = "single"
            out.append(ch)
            i += 1
        elif ch == '"':
            state = "double"
            out.append(ch)
            i += 1
        elif ch == "-" and nxt == "-":
            out.extend((ch, nxt))
            i += 2
            state = "line_comment"
        elif ch == "/" and nxt == "*":
            out.extend((ch, nxt))
            i += 2
            state = "block_comment"
            block_depth = 1
        elif ch == "$":
            match = re.match(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$", sql[i:])
            if match:
                dollar_delimiter = match.group(0)
                out.append(dollar_delimiter)
                i += len(dollar_delimiter)
                state = "dollar"
            else:
                out.append(ch)
                i += 1
        elif ch == "?":
            out.append("%s")
            i += 1
        else:
            out.append(ch)
            i += 1

    return "".join(out)


class QueryResult:
    """Small result facade with explicit cursor lifecycle."""

    def __init__(self, cursor: Any, generated_id: Any = None):
        self._cursor = cursor
        self._generated_id = generated_id
        self._closed = False

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def lastrowid(self) -> Any:
        return self._generated_id

    def fetchone(self) -> Any:
        return self._cursor.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cursor.fetchall()

    def close(self) -> None:
        if not self._closed:
            self._cursor.close()
            self._closed = True

    def __enter__(self) -> "QueryResult":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


class DatabaseSession:
    """Backend-aware execution facade; intentionally not wired into Flask yet."""

    def __init__(self, connection: Any, backend: Backend):
        if backend not in ("sqlite", "postgresql"):
            raise ValueError(f"Unsupported database backend: {backend!r}")
        self.connection = connection
        self.backend = backend

    def execute(self, sql: str, parameters: tuple[Any, ...] | list[Any] = ()) -> QueryResult:
        if self.backend == "sqlite":
            cursor = self.connection.execute(sql, parameters)
        else:
            cursor = self.connection.cursor()
            cursor.execute(qmark_to_format(sql), parameters)
        return QueryResult(cursor)

    def executemany(
        self,
        sql: str,
        parameter_sets: Iterable[tuple[Any, ...] | list[Any]],
    ) -> QueryResult:
        """Execute a statement for each parameter set and return its cursor result."""
        if self.backend == "sqlite":
            cursor = self.connection.executemany(sql, parameter_sets)
        else:
            cursor = self.connection.cursor()
            cursor.executemany(qmark_to_format(sql), parameter_sets)
        return QueryResult(cursor)

    def execute_insert(
        self,
        sql: str,
        parameters: tuple[Any, ...] | list[Any] = (),
        *,
        id_column: str | None = None,
    ) -> QueryResult:
        """Execute one INSERT and expose its generated primary key.

        SQLite uses cursor.lastrowid. PostgreSQL requires the caller to specify
        the actual primary-key column because AlatHub tables do not all use
        a column named 'id' (for example supplier_id and accrual_id).
        """
        if id_column is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", id_column):
            raise ValueError("id_column must be a simple SQL identifier")

        if self.backend == "sqlite":
            cursor = self.connection.execute(sql, parameters)
            return QueryResult(cursor, cursor.lastrowid)

        if id_column is None:
            raise ValueError("PostgreSQL execute_insert requires an explicit id_column")
        if re.search(r"\breturning\b", sql, flags=re.IGNORECASE):
            raise ValueError("execute_insert adds RETURNING; do not supply it in SQL")
        cursor = self.connection.cursor()
        statement = qmark_to_format(sql.rstrip().rstrip(";")) + f" RETURNING {id_column}"
        cursor.execute(statement, parameters)
        row = cursor.fetchone()
        if row is None:
            cursor.close()
            raise RuntimeError("PostgreSQL INSERT returned no generated ID")
        generated_id = row[id_column] if isinstance(row, dict) else row[0]
        return QueryResult(cursor, generated_id)

    def close(self) -> None:
        self.connection.close()


def open_database_session(
    backend: Backend,
    database: str,
    *,
    sqlite_timeout: float = 5.0,
) -> DatabaseSession:
    return DatabaseSession(
        connect_database(backend, database, sqlite_timeout=sqlite_timeout),
        backend,
    )
