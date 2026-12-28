"""The database and migration operations a staged run uses, as two small interfaces.

They cover only what migproto/runner/staged.py already did. The runner keeps stage order, gates,
verdicts, run database creation and cleanup. Locks, schema diffs and rollback to a chosen
migration are not offered. See docs/release/v0.1.0/adapters.md."""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..core import db


class DatabaseAdapter(Protocol):
    def run_guarded(self, dbname: str, statements: list[str]) -> list[dict]:
        """Run plan SQL on a disposable run database; one {"sql", "rowcount"} per statement.
        An implementation must refuse other databases and denied statements before running any."""
        ...

    def columns(self, dbname: str, table: str) -> list[str]:
        """Column names in table order."""
        ...


class MigrationEngine(Protocol):
    """Each call returns the finished command. The runner reads its exit code and output."""

    def sqlmigrate(self, version: str, migration: str,
                   dbname: str) -> subprocess.CompletedProcess:
        """The SQL of one migration, without applying it."""
        ...

    def apply_migration(self, version: str, migration: str, dbname: str,
                        log_path: Path) -> subprocess.CompletedProcess:
        ...

    def reverse_to_previous(self, version: str, dbname: str,
                            log_path: Path) -> subprocess.CompletedProcess:
        """Go back to the one migration fixed when the engine was built; callers cannot choose."""
        ...


class PostgresAdapter:
    """PostgreSQL through migproto/core/db.py, whose target and statement guards always apply."""

    def run_guarded(self, dbname: str, statements: list[str]) -> list[dict]:
        return db.run_guarded(dbname, statements)

    def columns(self, dbname: str, table: str) -> list[str]:
        return db.columns(dbname, table)


@dataclass(frozen=True)
class DjangoMigrationEngine:
    """Django migrations of one app label. `manage` runs manage.py for an app version."""

    manage: Callable[..., subprocess.CompletedProcess]
    app_label: str
    previous_migration: str

    def sqlmigrate(self, version: str, migration: str,
                   dbname: str) -> subprocess.CompletedProcess:
        return self.manage(version, ["sqlmigrate", self.app_label, migration], dbname)

    def apply_migration(self, version: str, migration: str, dbname: str,
                        log_path: Path) -> subprocess.CompletedProcess:
        return self.manage(version, ["migrate", self.app_label, migration], dbname, log_path)

    def reverse_to_previous(self, version: str, dbname: str,
                            log_path: Path) -> subprocess.CompletedProcess:
        return self.manage(version, ["migrate", self.app_label, self.previous_migration],
                           dbname, log_path)
