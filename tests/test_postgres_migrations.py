from postgres_migrations import Migration, validate_migrations


def test_validate_migrations_sorts_by_version():
    migrations = [
        Migration(2, "add index", "CREATE INDEX ix ON items(id)"),
        Migration(1, "create items", "CREATE TABLE items(id BIGINT PRIMARY KEY)"),
    ]
    assert [m.version for m in validate_migrations(migrations)] == [1, 2]


def test_validate_migrations_rejects_duplicate_versions():
    migrations = [
        Migration(1, "first", "SELECT 1"),
        Migration(1, "duplicate", "SELECT 2"),
    ]
    import pytest
    with pytest.raises(ValueError, match="Duplicate migration version"):
        validate_migrations(migrations)


def test_validate_migrations_rejects_empty_sql():
    import pytest
    with pytest.raises(ValueError, match="empty SQL"):
        validate_migrations([Migration(1, "empty", "  ")])


def test_migration_checksum_is_deterministic():
    migration = Migration(1, "initial", "SELECT 1")
    assert migration.checksum == Migration(1, "initial", "SELECT 1").checksum
    assert migration.checksum != Migration(1, "initial", "SELECT 2").checksum


def test_migrations_are_immutable_by_checksum_contract():
    original = Migration(1, "initial", "CREATE TABLE items(id INT)")
    edited = Migration(1, "initial", "CREATE TABLE items(id BIGINT)")
    assert original.checksum != edited.checksum



class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement, parameters=None):
        self.connection.statements.append((statement, parameters))
        if statement.startswith("SELECT version"):
            self.rows = list(self.connection.ledger)
        elif statement.startswith("INSERT INTO alathub_schema_migrations"):
            version, name, checksum = parameters
            self.connection.ledger.append(
                {"version": version, "name": name, "checksum": checksum}
            )

    def fetchall(self):
        return self.rows


class FakeTransaction:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        self.before = list(self.connection.ledger)
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.connection.ledger = self.before
        return False


class FakeConnection:
    def __init__(self):
        self.ledger = []
        self.statements = []

    def transaction(self):
        return FakeTransaction(self)

    def cursor(self):
        return FakeCursor(self)


def test_apply_migrations_records_and_skips_applied_migrations():
    from postgres_migrations import apply_migrations

    connection = FakeConnection()
    migration = Migration(1, "initial", "CREATE TABLE demo(id BIGINT PRIMARY KEY)")
    assert apply_migrations(connection, [migration]) == [1]
    assert apply_migrations(connection, [migration]) == []
    assert len(connection.ledger) == 1


def test_apply_migrations_rejects_changed_applied_migration():
    import pytest
    from postgres_migrations import apply_migrations

    connection = FakeConnection()
    apply_migrations(
        connection,
        [Migration(1, "initial", "CREATE TABLE demo(id BIGINT PRIMARY KEY)")],
    )
    with pytest.raises(RuntimeError, match="differs from the applied ledger"):
        apply_migrations(
            connection,
            [Migration(1, "initial", "CREATE TABLE demo(id INTEGER PRIMARY KEY)")],
        )
