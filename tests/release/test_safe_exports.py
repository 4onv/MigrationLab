"""The export scripts refuse bad input and never change a file that already exists.

Synthetic data only, inside tmp_path. No Postgres: the dataset's seed query is replaced.
"""
import hashlib
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "export"
sys.path.insert(0, str(SCRIPTS))

import export_dataset  # noqa: E402
import export_demo_runs  # noqa: E402
import export_example  # noqa: E402
import safe_export  # noqa: E402

RUN = "20260101-000000-agent-loop-llm"
KEY = "sk-" + "a1B2c3D4e5F6"      # split so that repository scanners do not flag this file


def put(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
    return path


def snapshot(root: Path) -> dict:
    """Every path below root with its content hash, so leftovers and edits both show."""
    def state(p):
        if p.is_symlink():
            return "link " + os.readlink(p)
        return "dir" if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
    return {str(p.relative_to(root)): state(p) for p in root.rglob("*")}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A fake repository with committed snapshots and one valid run."""
    repo = tmp_path / "repo"
    put(repo / "examples/old/manifest.json", "old example")
    put(repo / "research/snapshots/dataset/reviews/reviews.jsonl", "old dataset")
    put(repo / "research/snapshots/demo/runs.tar.xz", "old archive")
    run = repo / "runs" / RUN
    put(run / "summary.json", {
        "run_id": RUN, "verdict": "PASS", "model": export_dataset.MODEL, "checks_total": 3,
        "provenance": export_demo_runs.PROVENANCE, "attempts": [{"attempt": 1, "plan_id": "a1"}]})
    put(run / "events.jsonl", '{"contract_version": "v1"}\n{"n": 2}\n')
    put(run / "plan-a1.json", {"path": f"{repo}/x", "home": "/home/someone/y"})
    put(run / "sql/plan-a1.sql", "SELECT 1;\n")
    put(run / "agents/transcript-planner.json",
        [{"attempt": 1, "prompt": "SECRET PROMPT", "error": f"failed in {repo}/z"}])
    put(repo / "runs/brev-batch-1/runs.jsonl", {"run_id": RUN, "topology": "solo", "n": 1})
    (repo / "runs/brev-batch-1/supervisor.log").write_bytes(b"ok \xff\n")
    for module in (safe_export, export_example, export_demo_runs):
        monkeypatch.setattr(module, "ROOT", repo)
    monkeypatch.setattr(export_dataset, "seed_rows",
                        lambda: [(1, "a@example.com", "A", "B", None, False, True)])
    return repo


def call(kind: str, repo: Path, out: Path) -> int:
    """Run one exporter. `out` is honoured by all but the example exporter, which uses its name."""
    runs = repo / "runs"
    if kind == "example":
        return export_example.main([str(runs / RUN), out.name, "--kind", "test"])
    if kind == "demo":
        return export_demo_runs.main(["--src", str(runs), "--out", str(out)])
    return export_dataset.main(["--runs", str(runs), "--out", str(out)])


def where(kind: str, repo: Path) -> Path:
    return repo / "examples" / "new" if kind == "example" else repo.parent / "new"


KINDS = pytest.mark.parametrize("kind", ["example", "demo", "dataset"])


def refused(kind, repo, out=None):
    before = snapshot(repo.parent)
    assert call(kind, repo, out or where(kind, repo)) == 1
    assert snapshot(repo.parent) == before


# --- valid exports --------------------------------------------------------------------------

@KINDS
@pytest.mark.parametrize("empty_dir_exists", [False, True])
def test_valid_export_changes_nothing_else(kind, empty_dir_exists, world):
    out = where(kind, world)
    if empty_dir_exists:
        out.mkdir()
    before = snapshot(world.parent)
    assert call(kind, world, out) == 0
    after = snapshot(world.parent)
    assert {k: after[k] for k in before} == before
    created = {k for k in set(after) - set(before)}
    base = str(out.relative_to(world.parent))
    assert all(k == base or k.startswith(base + "/") or k == base + ".tar.xz" for k in created)
    text = "".join(p.read_text() for p in out.rglob("*") if p.is_file())
    assert str(world) not in text and "/home/" not in text and "SECRET PROMPT" not in text


@pytest.mark.parametrize("kind, manifest", [("example", "manifest.json"),
                                            ("dataset", "MANIFEST.json")])
def test_manifest_checksums_match_the_files(kind, manifest, world):
    out = where(kind, world)
    assert call(kind, world, out) == 0
    files = {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in out.rglob("*") if p.is_file()}
    del files[manifest]
    assert json.loads((out / manifest).read_text())["sha256"] == files


def test_dataset_counts_and_row(world):
    out = where("dataset", world)
    assert call("dataset", world, out) == 0
    counts = json.loads((out / "MANIFEST.json").read_text())["counts"]
    assert counts == {"seed_rows": 1, "scenarios": len(export_dataset.scenarios.SCENARIOS),
                      "reviews": 1}
    row = json.loads((out / "reviews/reviews.jsonl").read_text())
    assert (row["batch_id"], row["final_plan"]) == ("brev-batch-1", f"plans/{RUN}.json")
    assert row["matches_expected"] is True


def test_demo_archive_matches_and_names_nobody(world):
    out = where("demo", world)
    log = world / "runs/brev-batch-1/supervisor.log"
    os.utime(log, (1_700_000_000, 1_700_000_000))
    assert call("demo", world, out) == 0
    assert (out / "brev-batch-1/supervisor.log").stat().st_mtime == 1_700_000_000
    with tarfile.open(out.parent / "new.tar.xz") as tar:
        members = tar.getmembers()
        packed = {m.name: tar.extractfile(m).read() for m in members if m.isfile()}
    assert {(m.uid, m.gid, m.uname, m.gname) for m in members} == {(0, 0, "", "")}
    assert packed == {f"new/{p.relative_to(out)}": p.read_bytes()
                      for p in out.rglob("*") if p.is_file()}


# --- bad sources ----------------------------------------------------------------------------

@KINDS
def test_no_reviews(kind, world):
    (world / "runs" / RUN / "summary.json").unlink()
    refused(kind, world)


@KINDS
@pytest.mark.parametrize("name, text", [("summary.json", "{"), ("summary.json", "[]"),
                                        ("plan-a1.json", "{")])
def test_malformed_input(kind, name, text, world):
    put(world / "runs" / RUN / name, text)
    refused(kind, world)


@pytest.mark.parametrize("kind", ["demo", "dataset"])
def test_malformed_batch_record(kind, world):
    put(world / "runs/brev-batch-1/runs.jsonl", "{broken\n")
    refused(kind, world)


@KINDS
def test_planted_credential(kind, world, capsys):
    put(world / "runs" / RUN / "plan-a1.json", {"key": KEY})
    refused(kind, world)
    assert KEY not in capsys.readouterr().err      # named by pattern, never printed


def test_credential_in_a_model_call_error(world):
    put(world / "runs" / RUN / "agents/transcript-planner.json", [{"error": f"401 for {KEY}"}])
    refused("example", world)


@KINDS
def test_source_symlink_is_not_followed(kind, world):
    outside = put(world.parent / "outside.json", {"private": 1})
    plan = world / "runs" / RUN / "plan-a1.json"
    plan.unlink()
    plan.symlink_to(outside)
    refused(kind, world)


@pytest.mark.parametrize("field, value", [("run_id", "../../../escaped"), ("scenario", "../x"),
                                          ("attempts", [{"plan_id": "../../x"}]),
                                          ("attempts", ["text"])])
def test_dataset_rejects_escaping_or_malformed_fields(field, value, world):
    path = world / "runs" / RUN / "summary.json"
    put(path, json.loads(path.read_text()) | {field: value})
    refused("dataset", world)


def test_dataset_empty_seed(world, monkeypatch):
    monkeypatch.setattr(export_dataset, "seed_rows", list)
    refused("dataset", world)


# --- bad targets ----------------------------------------------------------------------------

@KINDS
def test_nonempty_target(kind, world):
    out = where(kind, world)
    put(out / "keep.txt", "keep")
    refused(kind, world, out)


@KINDS
@pytest.mark.parametrize("dangling", [False, True])
def test_target_is_a_symlink(kind, dangling, world):
    real = world.parent / "real"
    if not dangling:
        real.mkdir()
    where(kind, world).symlink_to(real, target_is_directory=True)
    refused(kind, world)


@pytest.mark.parametrize("name", ["../dataset", "a/b", "..", ".", "", "/tmp/x", ".hidden", "old"])
def test_example_name_stays_a_new_child_of_examples(name, world):
    before = snapshot(world.parent)
    assert export_example.main([str(world / "runs" / RUN), name, "--kind", "test"]) == 1
    assert snapshot(world.parent) == before


@pytest.mark.parametrize("kind", ["demo", "dataset"])
@pytest.mark.parametrize("rel", ["research", "research/snapshots/dataset/new", "research/snapshots/demo/runs", "examples/new",
                                 "runs/new", ".", "../repo/new", "missing/new"])
def test_protected_targets(kind, rel, world):
    refused(kind, world, Path(f"{world}/{rel}"))


@pytest.mark.parametrize("kind", ["demo", "dataset"])
def test_symlinked_parent_into_a_snapshot(kind, world):
    link = world.parent / "link"
    link.symlink_to(world / "research/snapshots/dataset", target_is_directory=True)
    refused(kind, world, link / "new")


@pytest.mark.parametrize("make", [lambda p: p.write_text("keep"),
                                  lambda p: p.symlink_to("nowhere")])
def test_existing_archive_is_kept(make, world):
    make(world.parent / "new.tar.xz")
    refused("demo", world)


def test_archive_name_keeps_the_whole_directory_name(world):
    put(world.parent / "runs.tar.xz", "keep")
    before = snapshot(world.parent)
    assert call("demo", world, world.parent / "runs.v2") == 0
    assert (world.parent / "runs.v2.tar.xz").is_file()
    assert snapshot(world.parent)["runs.tar.xz"] == before["runs.tar.xz"]


@pytest.mark.parametrize("kind", ["demo", "dataset"])
def test_out_is_required(kind, world):
    module = export_demo_runs if kind == "demo" else export_dataset
    before = snapshot(world.parent)
    with pytest.raises(SystemExit):
        module.main([])
    assert snapshot(world.parent) == before


# --- interruptions and races ------------------------------------------------------------------

@KINDS
@pytest.mark.parametrize("step", ["_verify", "rename"])
def test_interruption_leaves_no_trace(kind, step, world, monkeypatch):
    def interrupt(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(safe_export.os if step == "rename" else safe_export, step, interrupt)
    before = snapshot(world.parent)
    with pytest.raises(KeyboardInterrupt):
        call(kind, world, where(kind, world))
    monkeypatch.undo()
    assert snapshot(world.parent) == before


@KINDS
def test_target_filled_during_the_build_is_kept(kind, world, monkeypatch):
    out, rename = where(kind, world), os.rename

    def race(src, dst):
        put(out / "theirs.txt", "theirs")
        rename(src, dst)
    before = snapshot(world.parent)
    monkeypatch.setattr(safe_export.os, "rename", race)
    assert call(kind, world, out) == 1
    base = str(out.relative_to(world.parent))
    after = snapshot(world.parent)
    assert set(after) - set(before) == {base, base + "/theirs.txt"}
    assert {k: after[k] for k in before} == before


def test_archive_created_during_the_build_is_kept(world, monkeypatch):
    pack, theirs = safe_export._pack, world.parent / "new.tar.xz"

    def race(*args):
        pack(*args)
        theirs.write_text("theirs")
    monkeypatch.setattr(safe_export, "_pack", race)
    assert call("demo", world, where("demo", world)) == 1
    assert theirs.read_text() == "theirs" and not where("demo", world).exists()


# --- helper -----------------------------------------------------------------------------------

@pytest.mark.parametrize("rel", ["../x", "/x", "a/../../x", ""])
def test_bundle_rejects_unsafe_paths(rel):
    with pytest.raises(safe_export.ExportError):
        safe_export.Bundle().add(rel, "x")


def test_bundle_rejects_duplicates():
    bundle = safe_export.Bundle()
    bundle.add("a", "x")
    with pytest.raises(safe_export.ExportError):
        bundle.add("a", "y")


@pytest.mark.parametrize("text", [
    "sk-" + "ant-api03-" + "abcdefghij12", "ghp_" + "a" * 36, "AKIA" + "A1" * 8,
    "postgresql://admin:" + "hunter2@db/x", "-----BEGIN RSA " + "PRIVATE KEY-----",
    "/Users/someone/x"])
def test_patterns_match(text):
    assert safe_export.findings(text)


@pytest.mark.parametrize("text", ["postgresql://saleor:saleor@localhost/x", "/users/42",
                                  "task-0123456789ab", "a@example.com"])
def test_patterns_ignore_known_harmless_text(text):
    assert safe_export.findings(text) == []


def test_scan_reads_archives_and_reports_gaps(tmp_path):
    put(tmp_path / "src/clean.txt", "clean")
    put(tmp_path / "src/leak.txt", KEY)
    (tmp_path / "src/image.png").write_bytes(b"\x89PNG\xff")
    (tmp_path / "src/link").symlink_to("clean.txt")
    with tarfile.open(tmp_path / "a.tar.xz", "w:xz") as tar:
        tar.add(tmp_path / "src", arcname="src")
    before = snapshot(tmp_path)
    for top in (tmp_path / "src", tmp_path / "a.tar.xz"):
        report = safe_export.scan([top])
        assert report["scanned"] == 2 and len(report["unscanned"]) == 2
        assert [hit for _, hit in report["findings"]] == ["sk- key"]
    assert snapshot(tmp_path) == before


def test_read_text_refuses_symlinked_components(tmp_path):
    base = tmp_path / "base"
    put(base / "real/sub/a.txt", "in")
    put(tmp_path / "outside/sub/a.txt", "out")
    (base / "inside").symlink_to("real", target_is_directory=True)
    (base / "escape").symlink_to(tmp_path / "outside", target_is_directory=True)
    assert safe_export.read_text(base / "real/sub/a.txt", base) == "in"
    for path in (base / "inside/sub/a.txt", base / "escape/sub/a.txt",
                 base / "real/../real/sub/a.txt", tmp_path / "outside/sub/a.txt"):
        with pytest.raises(safe_export.ExportError):
            safe_export.read_text(path, base)


def test_scan_never_traverses_a_symlink(tmp_path):
    put(tmp_path / "real/sub/leak.txt", KEY)
    (tmp_path / "link").symlink_to("real", target_is_directory=True)
    (tmp_path / "dangling").symlink_to("nowhere")
    (tmp_path / "top").mkdir()
    (tmp_path / "top/nested").symlink_to(tmp_path / "real", target_is_directory=True)
    for top, gap in (("link", "link"), ("link/sub", "link/sub"), ("dangling", "dangling"),
                     ("top", "top/nested")):
        report = safe_export.scan([tmp_path / top])
        assert (report["scanned"], report["findings"]) == (0, [])
        assert [name for name, _ in report["unscanned"]] == [str(tmp_path / gap)]
        assert "symlink" in report["unscanned"][0][1]


def test_scan_reports_missing_input_and_continues(tmp_path, capsys):
    clean = put(tmp_path / "clean.txt", "clean")
    assert safe_export.main([str(tmp_path / "missing"), str(clean)]) == 1
    out = capsys.readouterr().out
    assert f"UNSCANNED missing (FileNotFoundError): {tmp_path / 'missing'}" in out
    assert "1 files scanned, 0 findings, 1 unscanned" in out


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_scan_reports_inaccessible_inputs_and_continues(tmp_path):
    put(tmp_path / "src/clean.txt", "clean")
    locked = [put(tmp_path / "src/locked.txt", KEY), put(tmp_path / "src/dir/a.txt", KEY).parent]
    for path in locked:
        path.chmod(0)
    try:
        report = safe_export.scan([tmp_path / "src", *locked, locked[1] / "a.txt"])
    finally:
        for path in locked:
            path.chmod(0o700)
    assert (report["scanned"], report["findings"]) == (1, [])
    assert sorted(name for name, _ in report["unscanned"]) == sorted(
        [str(p) for p in locked] * 2 + [str(locked[1] / "a.txt")])


def test_scan_reports_a_truncated_archive(tmp_path):
    (tmp_path / "noise").write_bytes(os.urandom(100_000))
    archive = tmp_path / "a.tar.xz"
    with tarfile.open(archive, "w:xz") as tar:
        tar.add(tmp_path / "noise", arcname="noise")
    archive.write_bytes(archive.read_bytes()[:50_000])
    assert str(archive) in [name for name, _ in safe_export.scan([archive])["unscanned"]]


@pytest.mark.parametrize("script", ["safe_export", "export_example", "export_demo_runs",
                                    "export_dataset"])
def test_cli_starts_from_another_directory(script, tmp_path):
    done = subprocess.run([sys.executable, SCRIPTS / f"{script}.py", "--help"], cwd=tmp_path,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
