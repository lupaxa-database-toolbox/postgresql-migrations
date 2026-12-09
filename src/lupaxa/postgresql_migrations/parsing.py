"""Pure helpers for migration file names and application modes."""

from __future__ import annotations

import os
import re

_MIGRATION_ID_PREFIX = re.compile(r"^(\d+)_")


class MigrationParseError(ValueError):
    """A migration filename does not match the required pattern."""


def extract_migration_info(filename: str) -> tuple[int, str]:
    """Parse ``{id}_{description}.sql`` into migration id and description."""
    basename = os.path.basename(filename)
    match = _MIGRATION_ID_PREFIX.match(basename)
    if not match:
        raise MigrationParseError(f"Filename {basename} does not match the required pattern")
    migration_id = int(match.group(1))
    description = basename.split("_", 1)[1].rsplit(".", 1)[0]
    return migration_id, description


def migration_sort_key(path: str) -> int:
    """Sort migration paths by numeric id prefix."""
    migration_id, _ = extract_migration_info(os.path.basename(path))
    return migration_id


def should_apply_migration(
    migration_id: int,
    *,
    mode: str,
    applied_migrations: set[int],
    highest_applied_migration: int,
) -> bool:
    """Return whether a migration should run under the given mode."""
    if mode == "default":
        return migration_id not in applied_migrations
    if mode == "high-watermark":
        return migration_id > highest_applied_migration
    raise ValueError(f"Unknown migration mode: {mode!r}")


def split_sql_statements(sql_content: str) -> list[str]:
    """Split SQL file content on semicolons, keeping non-empty statements."""
    return [statement for statement in sql_content.split(";") if statement.strip()]
