"""scripts/release/check_publication.py on synthetic records, and on the real one.

The real record may stay pending: these tests check that it is reported, not that it is approved.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_publication", ROOT / "scripts" / "release" / "check_publication.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

PLAN = """# Plan
| Area | Needed |
|---|---|
| Wrong table | x |
## Package 4: publication decisions
| Area | Needed |
|---|---|
| Alpha | x |
| Beta | y |
"""
ALPHA = "| Alpha | Approved | Use it | 2026-01-02 | `LICENSE` | [review](evidence.md#result) |\n"
BETA = "| Beta | Approved | Publish | 2026-01-03 | None | [review](evidence.md) |\n"
RECORD = ("# Decisions\n\n| Area | Status | Decision | Date | Files | Evidence |\n"
          "|---|---|---|---|---|---|\n" + ALPHA + BETA)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "docs" / "decisions").mkdir(parents=True)
    (tmp_path / check.PLAN).write_text(PLAN)
    (tmp_path / check.RECORD).write_text(RECORD)
    (tmp_path / "docs" / "decisions" / "evidence.md").write_text("reviewed\n")
    (tmp_path / "LICENSE").write_text("terms\n")
    return tmp_path


def test_a_complete_record_passes_without_authorizing_publication(repo, capsys):
    assert check.problems(repo) == []
    assert check.main(repo) == 0
    assert "does not authorize publication" in capsys.readouterr().out


@pytest.mark.parametrize("old, new, expected", [
    ("Use it", "", "Alpha: no decision"),
    ("Use it", "Pending", "Alpha: no decision"),
    ("| Alpha | Approved", "| Alpha | Pending", "Alpha: status is Pending"),
    ("2026-01-02", "2026-02-30", "Alpha: no valid date"),
    ("[review](evidence.md#result)", "reviewed", "Alpha: no relative evidence link"),
    ("[review](evidence.md#result)", "[ci](https://example.com)", "Alpha: no relative evidence link"),
    ("`LICENSE`", "", "Alpha: name files"),
    ("`LICENSE`", "`../LICENSE`", "Alpha: file not found"),
    (BETA, "", "Beta: 0 rows in the record"),
    (BETA, BETA + BETA, "Beta: 2 rows in the record"),
    ("| Beta |", "| Gamma |", "Gamma: 1 rows in the record, 0 in the plan"),
    ("| None |", "|", "Beta: 5 cells"),
])
def test_one_incomplete_row_fails(repo, old, new, expected):
    assert old in RECORD
    (repo / check.RECORD).write_text(RECORD.replace(old, new, 1))
    assert any(line.startswith(expected) for line in check.problems(repo))
    assert check.main(repo) == 1


@pytest.mark.parametrize("name", ["LICENSE", "docs/decisions/evidence.md", check.RECORD, check.PLAN])
def test_one_missing_file_fails(repo, name):
    (repo / name).unlink()
    assert any(Path(name).name in line for line in check.problems(repo))
    assert check.main(repo) == 1


def test_required_rows_come_from_the_plan(repo):
    with (repo / check.PLAN).open("a") as plan:
        plan.write("| Delta | z |\n")
    assert check.problems(repo) == ["Delta: 0 rows in the record, 1 in the plan"]


def test_every_pending_row_in_the_real_record_is_reported():
    rows = [line.split("|") for line in (ROOT / check.RECORD).read_text().splitlines()
            if line.startswith("|")]
    pending = [row[1].strip() for row in rows if row[2].strip() == "Pending"]
    found = check.problems()
    for area in pending:
        assert f"{area}: status is Pending, not Approved" in found
    if pending:
        assert check.main() == 1
    # Incomplete is fine. A dropped row, bad column or malformed table is not.
    assert not [line for line in found if "in the plan" in line or "cells" in line
                or "columns" in line or "no table" in line]
