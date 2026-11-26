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
