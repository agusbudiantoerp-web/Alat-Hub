"""Database connection primitives and opt-in PostgreSQL compatibility for AlatHub.

The development Flask branch can select PostgreSQL explicitly. SQLite remains
the default; PostgreSQL runtime acceptance and production cutover are pending.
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
    postgres_schema: str | None = None,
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
        connection_options = {}
        if postgres_schema is not None:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", postgres_schema):
                raise ValueError("PostgreSQL schema must be a simple SQL identifier.")
            connection_options["options"] = f"-c search_path={postgres_schema}"
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL driver is missing. Install requirements-postgres.txt."
            ) from exc
        return psycopg.connect(database, row_factory=dict_row, **connection_options)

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
        elif (
            sql[i:i + 4].upper() == "LIKE"
            and (i == 0 or not (sql[i - 1].isalnum() or sql[i - 1] == "_"))
            and (i + 4 == len(sql) or not (sql[i + 4].isalnum() or sql[i + 4] == "_"))
        ):
            # SQLite's default LIKE is case-insensitive for ASCII; use ILIKE
            # in PostgreSQL to preserve marketplace search behavior.
            out.append("ILIKE")
            i += 4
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


class HybridRow(dict):
    """Mapping row with SQLite-compatible integer positional indexing."""

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            try:
                return tuple(self.values())[key]
            except IndexError:
                raise IndexError(key) from None
        return super().__getitem__(key)


class CompatibleCursor:
    """Cursor facade preserving common sqlite3.Cursor access patterns."""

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

    @property
    def description(self) -> Any:
        return self._cursor.description

    def _row(self, row: Any) -> Any:
        if row is None or isinstance(row, HybridRow):
            return row
        if isinstance(row, dict):
            return HybridRow(row)
        description = self._cursor.description or ()
        names = [
            column.name if hasattr(column, "name") else column[0]
            for column in description
        ]
        return HybridRow(zip(names, row))

    def fetchone(self) -> Any:
        return self._row(self._cursor.fetchone())

    def fetchall(self) -> list[Any]:
        return [self._row(row) for row in self._cursor.fetchall()]

    def fetchmany(self, size: int = 1) -> list[Any]:
        return [self._row(row) for row in self._cursor.fetchmany(size)]

    def close(self) -> None:
        if not self._closed:
            self._cursor.close()
            self._closed = True

    def __enter__(self) -> "CompatibleCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


class PostgresConnectionFacade:
    """Opt-in SQLite-shaped execution facade used by Flask PostgreSQL mode.

    SQLite remains the default backend. PostgreSQL mode is selected explicitly
    through DATABASE_BACKEND and remains gated on the full runtime acceptance
    suite, operational backup/restore, and production-storage review.
    """

    _savepoint_ids = count(1)

    _primary_keys = {
        "supplier_plan_assignments": "supplier_id",
        "commission_accrual_invoices": "accrual_id",
        "order_commission_snapshots": "order_id",
        "schema_migrations": "version",
        "login_attempts": "ip",
    }

    def __init__(self, connection: Any):
        self.connection = connection

    @classmethod
    def _prepare_insert(cls, statement: str, *, append_returning: bool = True) -> tuple[str, str | None, bool]:
        ignore = bool(re.search(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", statement, re.I))
        replace = bool(re.search(r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+", statement, re.I))
        if replace:
            raise RuntimeError(
                "SQLite INSERT OR REPLACE is not portable; rewrite this operation "
                "as an explicit PostgreSQL ON CONFLICT DO UPDATE."
            )
        if ignore:
            statement = re.sub(
                r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+",
                "INSERT INTO ",
                statement,
                count=1,
                flags=re.I,
            )
            if not re.search(r"\bON\s+CONFLICT\b", statement, re.I):
                statement = statement.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"

        match = re.match(
            r"^\s*INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)",
            statement,
            flags=re.I,
        )
        if not match or not append_returning or re.search(r"\bRETURNING\b", statement, re.I):
            return statement, None, False
        table = match.group(1).lower()
        primary_key = cls._primary_keys.get(table, "id")
        return statement.rstrip().rstrip(";") + f" RETURNING {primary_key}", primary_key, True

    def _raise_compatible_integrity_error(
        self,
        error: Exception,
        *,
        cursor: Any = None,
        savepoint: str | None = None,
    ) -> None:
        try:
            import psycopg
        except ImportError:
            raise error

        is_integrity_error = isinstance(error, psycopg.IntegrityError)
        if cursor is not None and savepoint is not None:
            # Recover the failed statement for both constraint and SQL errors.
            # This keeps the surrounding transaction usable when possible.
            try:
                cursor.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
            except Exception:
                self.connection.rollback()
        elif is_integrity_error:
            self.connection.rollback()

        if is_integrity_error:
            raise sqlite3.IntegrityError(str(error)) from error
        raise error

    @staticmethod
    def _statement_savepoint(statement: str) -> str | None:
        if re.match(r"^\s*(INSERT|UPDATE|DELETE|MERGE)\b", statement, re.I):
            return f"alathub_stmt_{next(PostgresConnectionFacade._savepoint_ids)}"
        return None

    def execute(self, statement: str, parameters: tuple[Any, ...] | list[Any] = ()) -> CompatibleCursor:
        prepared, pk, added_returning = self._prepare_insert(statement)
        cursor = self.connection.cursor()
        savepoint = self._statement_savepoint(prepared)
        try:
            if savepoint:
                cursor.execute(f"SAVEPOINT {savepoint}")
            cursor.execute(qmark_to_format(prepared), parameters)
        except Exception as error:
            try:
                self._raise_compatible_integrity_error(
                    error, cursor=cursor, savepoint=savepoint
                )
            finally:
                cursor.close()
        generated_id = None
        if added_returning:
            row = cursor.fetchone()
            if row is not None:
                generated_id = row[pk] if isinstance(row, dict) else row[0]
        if savepoint:
            cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
        return CompatibleCursor(cursor, generated_id)

    def executemany(
        self,
        statement: str,
        parameter_sets: Iterable[tuple[Any, ...] | list[Any]],
    ) -> CompatibleCursor:
        prepared, _, added_returning = self._prepare_insert(statement, append_returning=False)
        if added_returning:
            raise ValueError("executemany does not support generated-ID RETURNING; use a batch without lastrowid")
        cursor = self.connection.cursor()
        savepoint = self._statement_savepoint(prepared)
        try:
            if savepoint:
                cursor.execute(f"SAVEPOINT {savepoint}")
            cursor.executemany(qmark_to_format(prepared), parameter_sets)
        except Exception as error:
            try:
                self._raise_compatible_integrity_error(
                    error, cursor=cursor, savepoint=savepoint
                )
            finally:
                cursor.close()
        if savepoint:
            cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
        return CompatibleCursor(cursor)

    def commit(self) -> None:
        self.connection.commit()

    def rollback(self) -> None:
        self.connection.rollback()

    def close(self) -> None:
        self.connection.close()

    @property
    def raw_connection(self) -> Any:
        return self.connection


class DatabaseSession:
    """Backend-aware low-level session facade; Flask uses PostgresConnectionFacade."""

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
    postgres_schema: str | None = None,
) -> DatabaseSession:
    return DatabaseSession(
        connect_database(backend, database, sqlite_timeout=sqlite_timeout, postgres_schema=postgres_schema),
        backend,
    )
