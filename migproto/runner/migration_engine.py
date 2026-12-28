"""The migration operations a staged run uses, as a small interface. The database one is in
migproto/databases/base.py.

It covers only what migproto/runner/staged.py already did. The runner keeps stage order, gates
and verdicts. Rollback to a chosen migration is not offered. See docs/guides/adapters.md."""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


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
