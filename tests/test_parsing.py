"""Migration filename parsing and mode filtering."""

from __future__ import annotations

import pytest

from lupaxa.postgresql_migrations.parsing import (
    MigrationParseError,
    extract_migration_info,
    should_apply_migration,
    split_sql_statements,
)


def test_extract_migration_info_parses_standard_name() -> None:
    assert extract_migration_info("001_create_users.sql") == (1, "create_users")


def test_extract_migration_info_uses_basename() -> None:
    assert extract_migration_info("/tmp/migrations/010_add_index.sql") == (10, "add_index")


def test_extract_migration_info_rejects_invalid_name() -> None:
    with pytest.raises(MigrationParseError):
        extract_migration_info("create_users.sql")


@pytest.mark.parametrize(
    ("mode", "migration_id", "applied", "highest", "expected"),
    [
        ("default", 2, {1}, 1, True),
        ("default", 1, {1}, 1, False),
        ("high-watermark", 2, {1}, 1, True),
        ("high-watermark", 1, set(), 1, False),
        ("high-watermark", 3, {1, 2}, 2, True),
    ],
)
def test_should_apply_migration(mode: str, migration_id: int, applied: set[int], highest: int, expected: bool) -> None:
    assert should_apply_migration(migration_id, mode=mode, applied_migrations=applied, highest_applied_migration=highest) is expected


def test_split_sql_statements_ignores_empty_segments() -> None:
    assert split_sql_statements("SELECT 1;;\nSELECT 2;") == ["SELECT 1", "\nSELECT 2"]
