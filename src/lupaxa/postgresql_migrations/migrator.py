"""Apply ordered SQL migration files to PostgreSQL."""

from __future__ import annotations

import datetime
import glob
import os

import psycopg

from lupaxa.postgresql_migrations.parsing import (
    MigrationParseError,
    extract_migration_info,
    migration_sort_key,
    should_apply_migration,
    split_sql_statements,
)

_TABLE_CREATION_QUERY = """
CREATE TABLE IF NOT EXISTS migrations (
    migration_id INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    date_applied TIMESTAMP NOT NULL
)
"""


class MigrationError(Exception):
    """Migration processing failed."""


class DatabaseMigrator:
    """Run numbered SQL files against a PostgreSQL database."""

    def __init__(
        self,
        *,
        username: str,
        password: str,
        hostname: str,
        database: str,
        migrations_dir: str,
        mode: str,
        dry_run: bool = False,
        port: int = 5432,
    ) -> None:
        self._user = username
        self._password = password
        self._host = hostname
        self._dbname = database
        self._port = port
        self._migrations_dir = migrations_dir
        self._mode = mode
        self._dry_run = dry_run
        self._connection: psycopg.Connection | None = None

    def _connect(self) -> psycopg.Connection:
        try:
            return psycopg.connect(
                dbname=self._dbname,
                user=self._user,
                password=self._password,
                host=self._host,
                port=self._port,
            )
        except psycopg.Error as err:
            raise MigrationError(f"Could not connect to database: {err}") from err

    def _initialize_migrations_table(self, cursor: psycopg.Cursor) -> None:
        cursor.execute(_TABLE_CREATION_QUERY)

    def _get_applied_migrations(self, cursor: psycopg.Cursor) -> set[int]:
        cursor.execute("SELECT migration_id FROM migrations")
        return {int(row[0]) for row in cursor.fetchall()}

    def _get_highest_applied_migration(self, cursor: psycopg.Cursor) -> int:
        cursor.execute("SELECT MAX(migration_id) FROM migrations")
        result = cursor.fetchone()
        if result is None or result[0] is None:
            return 0
        return int(result[0])

    def _get_migration_files(self) -> list[str]:
        migration_files = glob.glob(os.path.join(self._migrations_dir, "*.sql"))
        migration_files.sort(key=migration_sort_key)
        return migration_files

    def _apply_migration(
        self,
        cursor: psycopg.Cursor,
        *,
        migration_id: int,
        description: str,
        sql_statements: list[str],
        record_migration: bool,
    ) -> None:
        for statement in sql_statements:
            if statement.strip():
                cursor.execute(statement)
        if record_migration:
            cursor.execute(
                "INSERT INTO migrations (migration_id, description, date_applied) VALUES (%s, %s, %s)",
                (migration_id, description, datetime.datetime.now(datetime.UTC).replace(tzinfo=None)),
            )

    def _process_migrations(
        self,
        cursor: psycopg.Cursor,
        *,
        applied_migrations: set[int],
        highest_applied_migration: int,
        commit_each: bool,
    ) -> None:
        for migration_file in self._get_migration_files():
            file_name = os.path.basename(migration_file)
            try:
                migration_id, description = extract_migration_info(file_name)
            except MigrationParseError as err:
                raise MigrationError(str(err)) from err

            if not should_apply_migration(
                migration_id,
                mode=self._mode,
                applied_migrations=applied_migrations,
                highest_applied_migration=highest_applied_migration,
            ):
                continue

            with open(migration_file, encoding="utf-8") as handle:
                sql_statements = split_sql_statements(handle.read())

            try:
                self._apply_migration(
                    cursor,
                    migration_id=migration_id,
                    description=description,
                    sql_statements=sql_statements,
                    record_migration=not self._dry_run,
                )
                if commit_each and self._connection is not None:
                    self._connection.commit()
                print(f"Applied migration {migration_id}: {description}")
            except Exception as err:
                if self._connection is not None:
                    self._connection.rollback()
                raise MigrationError(f"Error applying migration {migration_id}: {err}") from err

    def run_migrations(self) -> None:
        """Connect, ensure the migrations table exists, and apply pending files."""
        self._connection = self._connect()
        assert self._connection is not None
        try:
            with self._connection.cursor() as cursor:
                if self._dry_run:
                    with self._connection.transaction(force_rollback=True):
                        self._initialize_migrations_table(cursor)
                        applied_migrations = self._get_applied_migrations(cursor)
                        highest_applied_migration = self._get_highest_applied_migration(cursor)
                        self._process_migrations(
                            cursor,
                            applied_migrations=applied_migrations,
                            highest_applied_migration=highest_applied_migration,
                            commit_each=False,
                        )
                    print("Dry run completed. No changes were made to the database.")
                else:
                    self._initialize_migrations_table(cursor)
                    self._connection.commit()
                    applied_migrations = self._get_applied_migrations(cursor)
                    highest_applied_migration = self._get_highest_applied_migration(cursor)
                    self._process_migrations(
                        cursor,
                        applied_migrations=applied_migrations,
                        highest_applied_migration=highest_applied_migration,
                        commit_each=True,
                    )
        except MigrationError:
            raise
        except Exception as err:
            raise MigrationError(f"Migration process failed: {err}") from err
        finally:
            self._connection.close()
            self._connection = None
