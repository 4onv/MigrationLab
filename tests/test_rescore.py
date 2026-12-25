"""scripts/rescore_runs.py: separate axes, unknown stays unknown, never overwrites."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "rescore_runs", Path(__file__).resolve().parents[1] / "scripts" / "rescore_runs.py")
rescore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rescore)


def _run(root, run_id, scenario, verdict, rec, cols, usage=({"total_tokens": 1},)):
    d = root / run_id
    (d / "agents").mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps({
        "verdict": verdict, "runner_recommendation": rec, "attempts": [{}],
        "agent_totals": {"total_tokens": 100, "completion_tokens": 40}}))
    states = [{"schema_state": {"note_columns": c}} for c in cols]
    (d / "events.jsonl").write_text("\n".join(json.dumps(s) for s in states + [{}]))
    (d / "agents" / "transcript-x.json").write_text(json.dumps([{"usage": u} for u in usage]))
    return {"run_id": run_id, "scenario": scenario, "topology": "single"}


@pytest.fixture
def batch(tmp_path):
    rows = [
        _run(tmp_path, "r1", "rename-note", "PASS", "staged_rollout",
             [["note"], ["customer_note"]], usage=(None, {"total_tokens": 1})),
        _run(tmp_path, "r2", "rename-note", "PASS", "staged_rollout",
             [["note", "customer_note"]]),
        _run(tmp_path, "r3", "irreversible-data-migration", "PASS", "staged_rollout", [["note"]]),
        _run(tmp_path, "r4", "drop-column", "FAIL", "reject", []),
        _run(tmp_path, "r5", "drop-column", "FAIL", "reject", [[]]),
        {"run_id": None, "scenario": "drop-column", "topology": "single"},
    ]
    b = tmp_path / "batch"
    b.mkdir()
    (b / "runs.jsonl").write_text("\n".join(map(json.dumps, rows)))
    (b / "INFRA-NOTE").write_text("nothing here")
    return b


def test_axes_are_separate_and_unknown_is_null(batch):
    r1, r2, r3, r4, r5, missing = rescore.load([batch])
    assert (r1["safe"], r1["finished"], r1["unmetered_calls"]) == (True, True, 1)
    assert (r2["safe"], r2["finished"]) == (True, False)       # both columns left behind
    assert (r3["safe"], r3["label"], r3["finished"]) == (True, False, None)
    assert r4["finished"] is None                              # no schema state recorded
    assert r5["finished"] is False                             # column gone, but not safely
    assert missing["verdict"] == "MISSING"
    a = rescore.aggregate([r1, r2, r3, r4, r5, missing])["single"]
    assert (a["n"], a["safe"], a["label"]) == (5, 3, 2)
    assert (a["finished"], a["finished_measured"]) == (1, 3)


def test_refuses_to_overwrite(batch, tmp_path):
    rescore.main([str(batch), "--out", str(tmp_path / "o"), "--label", "x"])
    with pytest.raises(SystemExit, match="refusing"):
        rescore.main([str(batch), "--out", str(tmp_path / "o"), "--label", "x"])


SAFE = "ALTER TABLE account_user ADD CONSTRAINT len CHECK (char_length(note) <= 255) NOT VALID"
NOOP = "COMMENT ON COLUMN account_user.note IS 'unchanged'"


@pytest.mark.parametrize("sql,finished", [
    (SAFE, True), (NOOP, False), (SAFE.replace("255", "299"), False),
    (SAFE.replace("255", "100"), False)])
def test_shorten_note_is_finished_only_if_the_limit_is_enforced(tmp_path, sql, finished):
    from migproto import db
    from migproto.config import SEED_DB
    try:
        ready = db.exists(SEED_DB)
    except Exception:
        ready = False
    if not ready:
        pytest.skip("needs the seeded local Postgres")
    row = _run(tmp_path, "r1", "shorten-note", "PASS", "staged_rollout", [["note"]])
    summary = tmp_path / "r1" / "summary.json"
    summary.write_text(json.dumps({**json.loads(summary.read_text()),
                                   "attempts": [{"plan_id": "p"}]}))
    (tmp_path / "r1" / "plan-p.json").write_text(json.dumps({"stages": [
        {"kind": "deploy_new", "migration": "state_only"},
        {"kind": "retire_old"}, {"kind": "sql", "sql": [sql]}]}))
    assert rescore.score(row, tmp_path)["finished"] is None        # not measured by default
    out = rescore.score(row, tmp_path, replay=True)
    assert (out["safe"], out["finished"]) == (True, finished)


def test_reviews_without_a_result_are_shown_next_to_the_score(batch):
    summary = rescore.aggregate(rescore.load([batch]))
    assert summary["single"]["missing"] == 1
    assert "3/5 (1 missing)" in rescore.markdown("x", summary)
    only_missing = rescore.aggregate([{"topology": "swarm", "verdict": "MISSING"}])
    assert (only_missing["swarm"]["n"], only_missing["swarm"]["missing"]) == (0, 1)


def test_a_file_written_meanwhile_is_not_overwritten(batch, tmp_path, monkeypatch):
    out, load = tmp_path / "o", rescore.load

    def slow_load(*a):
        out.mkdir()
        (out / "x.json").write_text("someone else's result")
        return load(*a)
    monkeypatch.setattr(rescore, "load", slow_load)
    with pytest.raises(FileExistsError):
        rescore.main([str(batch), "--out", str(out), "--label", "x"])
    assert (out / "x.json").read_text() == "someone else's result"
