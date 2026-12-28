"""scripts/release/check_publication.py on synthetic records, and on the real one.

The real record may stay pending: these tests check that it is reported, not that it is approved.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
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
| Release | z |
"""
COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER = COMMIT[::-1]
PASS = f"Fresh-clone result: PASS for commit `{COMMIT}`"
EVIDENCE = f"# Result\n\nreviewed\n\n{PASS}\n"
ALPHA = "| Alpha | Approved | Use it | 2026-01-02 | `LICENSE` | [review](evidence.md#result) |\n"
BETA = "| Beta | Approved | Publish | 2026-01-03 | None | [review](evidence.md) |\n"
RELEASE = (f"| Release | Approved | Publish commit `{COMMIT}` | 2026-01-04 | None "
           "| [clone](evidence.md#result) |\n")
RECORD = ("# Decisions\n\n| Area | Status | Decision | Date | Files | Evidence |\n"
          "|---|---|---|---|---|---|\n" + ALPHA + BETA + RELEASE)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "docs" / "release").mkdir(parents=True)
    (tmp_path / check.PLAN).write_text(PLAN)
    (tmp_path / check.RECORD).write_text(RECORD)
    (tmp_path / "docs" / "release" / "evidence.md").write_text(EVIDENCE)
    for name in check.REQUIRED_FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("text\n")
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
    ("evidence.md#result", "evidence.md#gone", "Alpha: heading not found: evidence.md#gone"),
    ("[review](evidence.md) |", "[review](evidence.md), [here](#gone) |",
     "Beta: heading not found: #gone"),
    (f"Publish commit `{COMMIT}`", "Harsha approves publishing", "Release: decision must be"),
    (f"Publish commit `{COMMIT}`", f"Do not publish commit `{COMMIT}`", "Release: decision must be"),
    (COMMIT, COMMIT[:7], "Release: decision must be"),
    (COMMIT, COMMIT.upper(), "Release: decision must be"),
    (COMMIT, "HEAD", "Release: decision must be"),
    (COMMIT, OTHER, f"Release: no fresh-clone result for {OTHER}"),
    ("[clone](evidence.md#result)", "[license](../../LICENSE)", "Release: no fresh-clone result"),
    ("[clone](evidence.md#result) |\n", f"[self](publication.md) |\n\n{PASS}\n",
     "Release: no fresh-clone result"),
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


@pytest.mark.parametrize("evidence, expected", [
    ("The fresh clone passed.", "no fresh-clone result"),
    (PASS.replace(COMMIT, OTHER), "no fresh-clone result"),
    (PASS.replace(COMMIT, COMMIT[:7]), "no fresh-clone result"),
    (f"```text\n{PASS}\n```", "no fresh-clone result"),
    (f"<!--\n{PASS}\n-->", "no fresh-clone result"),
    (PASS.replace("PASS", "FAIL"), "not an exact PASS line"),
    (PASS.replace("PASS", "PASS expected"), "not an exact PASS line"),
    (f"{PASS}\n- {PASS.replace('PASS', 'FAIL')}", "not an exact PASS line"),
])
def test_release_needs_a_fresh_clone_pass_for_that_commit(repo, evidence, expected):
    (repo / "docs" / "release" / "evidence.md").write_text(f"# Result\n\n{evidence}\n")
    found = check.problems(repo)
    assert len(found) == 1 and found[0].startswith("Release: ") and expected in found[0]
    assert check.main(repo) == 1


def test_results_for_other_commits_do_not_matter(repo):
    with (repo / "docs" / "release" / "evidence.md").open("a") as evidence:
        evidence.write(PASS.replace("PASS", "FAIL").replace(COMMIT, OTHER) + "\n")
    assert check.problems(repo) == []


FAIL = PASS.replace("PASS", "FAIL")


@pytest.mark.parametrize("link, evidence, expected", [
    ("#target", f"# Top\n## Target\nnone\n## Other\n{PASS}", "no fresh-clone result"),
    ("#target", f"# Top\n{PASS}\n## Target\nnone", "no fresh-clone result"),
    ("#target", f"### Target\nnone\n# Higher\n{PASS}", "no fresh-clone result"),
    ("#target", f"## Before\n{FAIL}\n## Target\n{PASS}\n## After\n{FAIL}", None),
    ("#target", f"## Target\n### Child\n#### Deeper\n{PASS}\n## After\n{FAIL}", None),
    ("#target", f"## Target\n{PASS}\n### Child\n{FAIL}", "conflicts"),
    ("#target", f"## Target\n{PASS}\n```\n# comment\n```\n{FAIL}", "conflicts"),
    ("#target-1", f"## Target\n{PASS}\n## Target\nnone", "no fresh-clone result"),
    ("", f"## Target\nnone\n## Other\n{PASS}", None),
    ("", f"## Target\n{PASS}\n## Other\n{FAIL}", "conflicts"),
])
def test_release_evidence_is_read_only_from_the_linked_section(repo, link, evidence, expected):
    (repo / check.RECORD).write_text(RECORD.replace("[clone](evidence.md#result)",
                                                    f"[clone](clone.md{link})"))
    (repo / "docs" / "release" / "clone.md").write_text(evidence + "\n")
    found = check.problems(repo)
    if expected is None:
        assert found == []
    else:
        assert len(found) == 1 and found[0].startswith("Release: ") and expected in found[0]


def test_a_pending_release_stays_pending_even_with_good_evidence(repo):
    (repo / check.RECORD).write_text(RECORD.replace("| Release | Approved", "| Release | Pending"))
    assert check.problems(repo) == ["Release: status is Pending, not Approved"]


@pytest.mark.parametrize("name", check.REQUIRED_FILES)
@pytest.mark.parametrize("files", ["None", "`docs/release/evidence.md`"])
def test_required_files_do_not_depend_on_the_files_column(repo, name, files):
    (repo / check.RECORD).write_text(RECORD.replace("`LICENSE`", files))
    assert check.problems(repo) == []
    (repo / name).unlink()
    assert check.problems(repo) == [f"Required file not found: {name}"]
    assert check.main(repo) == 1


@pytest.mark.parametrize("name", check.REQUIRED_FILES)
def test_required_files_must_resolve_inside_the_repository(repo, monkeypatch, name):
    (repo / check.RECORD).write_text(RECORD.replace("`LICENSE`", "None"))
    link, outside, resolve = repo.resolve() / name, Path(check.__file__).resolve(), Path.resolve
    # Stands in for a symlink, which Windows may not let an ordinary user create.
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False:
                        outside if self == link else resolve(self, strict))
    assert link.is_file() and outside.is_file()
    assert check.problems(repo) == [f"Required file not found: {name}"]


def test_anchors_follow_github(tmp_path):
    page = tmp_path / "page.md"
    page.write_text("# 5. Data, `code_name` and [notes](x.md)\n## Same\n## Same ##\n## Same 1\n"
                    "```bash\n# comment\n```\n")
    assert set(check.sections(page)) == {
        "5-data-code_name-and-notes", "same", "same-1", "same-1-1"}


@pytest.mark.parametrize("name", ["LICENSE", "docs/release/evidence.md", check.RECORD, check.PLAN])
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
    assert any(row[1].strip() == "Release" for row in rows)  # its commit rules depend on this name
    # Incomplete is fine. A dropped row, bad column, malformed table or broken reference is not.
    assert not [line for line in found if "in the plan" in line or "cells" in line
                or "columns" in line or "no table" in line or "not found" in line]
