"""Versioned PostgreSQL schema migration primitives.

This runner is intentionally separate from the one-time SQLite data importer
and from the Flask runtime. Migration SQL must be reviewed, immutable after
release, and supplied explicitly by a future application migration package.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Iterable


LEDGER_TABLE = "alathub_schema_migrations"


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return sha256(self.sql.encode("utf-8")).hexdigest()


def validate_migrations(migrations: Iterable[Migration]) -> list[Migration]:
    ordered = sorted(migrations, key=lambda item: item.version)
    seen: set[int] = set()
    for migration in ordered:
        if not isinstance(migration.version, int) or migration.version < 1:
            raise ValueError("Migration versions must be positive integers.")
        if migration.version in seen:
            raise ValueError(f"Duplicate migration version: {migration.version}")
        seen.add(migration.version)
        if not migration.name.strip():
            raise ValueError(f"Migration {migration.version} must have a name.")
        if not migration.sql.strip():
            raise ValueError(f"Migration {migration.version} has empty SQL.")
    return ordered


def apply_migrations(connection, migrations: Iterable[Migration]) -> list[int]:
    """Apply pending migrations atomically and reject modified old migrations.

    Requires a psycopg 3 connection. Each migration and its ledger insert are
    committed in the same transaction. This runner does not create business
    tables until reviewed migration SQL is supplied.
    """
    ordered = validate_migrations(migrations)
    applied_now: list[int] = []

    with connection.transaction():
        with connection.cursor() as cursor:
            # Serialize migration runners across application workers/deployments.
            # Transaction-scoped lock is released automatically on commit/rollback.
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                ("alathub_schema_migrations",),
            )
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {LEDGER_TABLE} (
                    version BIGINT PRIMARY KEY,
                    name TEXT NOT NULL,
                    checksum CHAR(64) NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cursor.execute(
                f"SELECT version, name, checksum FROM {LEDGER_TABLE} ORDER BY version"
            )
            existing = {}
            for row in cursor.fetchall():
                if isinstance(row, dict):
                    version, name, checksum = row["version"], row["name"], row["checksum"]
                else:
                    version, name, checksum = row[0], row[1], row[2]
                existing[version] = (name, checksum)

            for migration in ordered:
                previous = existing.get(migration.version)
                if previous is not None:
                    if previous != (migration.name, migration.checksum):
                        raise RuntimeError(
                            f"Migration {migration.version} differs from the applied ledger; "
                            "create a new migration instead of editing an applied migration."
                        )
                    continue

                cursor.execute(migration.sql)
                cursor.execute(
                    f"""
                    INSERT INTO {LEDGER_TABLE} (version, name, checksum)
                    VALUES (%s, %s, %s)
                    """,
                    (migration.version, migration.name, migration.checksum),
                )
                applied_now.append(migration.version)

    return applied_now
