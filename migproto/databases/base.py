"""What the staged runner needs from a database. It covers only what the runner already used.

The runner keeps run database creation and cleanup. Locks and schema diffs are not offered.
See docs/guides/adapters.md."""

from typing import Protocol


class DatabaseAdapter(Protocol):
    def run_guarded(self, dbname: str, statements: list[str]) -> list[dict]:
        """Run plan SQL on a disposable run database; one {"sql", "rowcount"} per statement.
        An implementation must refuse other databases and denied statements before running any."""
        ...

    def columns(self, dbname: str, table: str) -> list[str]:
        """Column names in table order."""
        ...
