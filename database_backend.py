"""Isolated database connection primitives for AlatHub.

This module is deliberately not wired into app.py yet. The current Flask
application remains SQLite-only until SQL portability and workflow parity
have been implemented and accepted.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator, Literal, Any

Backend = Literal["sqlite", "postgresql"]


def connect_database(
    backend: Backend,
    database: str,
    *,
    sqlite_timeout: float = 5.0,
) -> Any:
    """Open a connection with mapping-style rows and safe defaults.

    PostgreSQL support here is only a connection primitive; it does not
    translate SQLite SQL, qmark placeholders, PRAGMA, lastrowid, or schema.
    """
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


@contextmanager
def transaction(connection: Any) -> Iterator[Any]:
    """Commit on success and roll back on any exception."""
    try:
        yield connection
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()



def qmark_to_format(sql: str) -> str:
    """Translate SQLite-style ? bind markers to psycopg %s markers.

    Question marks inside single/double quoted strings, quoted identifiers,
    line comments, and block comments are preserved. This deliberately does
    not support PostgreSQL JSON '?' operators or nested block comments; use
    native PostgreSQL SQL for those statements instead.
    """
    if not isinstance(sql, str):
        raise TypeError("SQL statement must be a string.")

    out = []
    i = 0
    state = "normal"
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

        if state == "line_comment":
            out.append(ch)
            if ch == "\\n":
                state = "normal"
            i += 1
            continue

        if state == "block_comment":
            out.append(ch)
            if ch == "*" and nxt == "/":
                out.append(nxt)
                i += 2
                state = "normal"
                continue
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
            state = "line_comment"
            out.extend((ch, nxt))
            i += 2
        elif ch == "/" and nxt == "*":
            state = "block_comment"
            out.extend((ch, nxt))
            i += 2
        elif ch == "?":
            out.append("%s")
            i += 1
        else:
            out.append(ch)
            i += 1

    return "".join(out)
