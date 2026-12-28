"""The second judge's decisions, with Saleor's test runs and the database replaced by fakes."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from migproto.apps.saleor import saleor_tests as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "evaluation"))
import saleor_judge  # noqa: E402

PLAN = {"plan_id": "p", "summary": "s", "stages": [
    {"id": "add", "kind": "sql", "phase": "expand", "sql": ["ALTER TABLE account_user ADD x int"]},
    {"id": "deploy", "kind": "deploy_new"},
    {"id": "retire", "kind": "retire_old"},
    {"id": "drop", "kind": "sql", "phase": "contract",
     "sql": ["ALTER TABLE account_user DROP COLUMN note"]}]}


@pytest.fixture
def world(monkeypatch):
    """Records what happened in order; `fails[version]` are the tests that fail."""
    w = SimpleNamespace(log=[], fails={}, base={"old": [], "new": []}, dbs=set(), migrate=None)

    def new_db(label, template=None):
        w.dbs.add(label)
        return label

    def run_tests(version, dbname, cache):
        w.log.append(f"test {version}")
        failed = w.fails.get(version, [])
        if isinstance(failed, Exception):
            raise failed
        return {"tests": 10, "failed": failed}

    monkeypatch.setattr(st, "_new_db", new_db)
    monkeypatch.setattr(st, "_start", lambda sc, label, cache: new_db(label))
    monkeypatch.setattr(st, "baseline", lambda sid, which, cache: {"failed": w.base[which]})
    monkeypatch.setattr(st, "run_tests", run_tests)
    monkeypatch.setattr(st, "_migrate", lambda version, *a: w.log.append(f"migrate {version}")
                        or w.migrate)
    monkeypatch.setattr(st.db, "drop", w.dbs.discard)
    monkeypatch.setattr(st.db, "run_guarded", lambda name, sql: w.log.append(sql[0].split()[-2])
                        or [{"rowcount": 0}])
    return w


def test_old_version_is_tested_before_it_retires_and_the_new_one_at_the_end(world):
    out = st.judge("rename-note", PLAN)
    assert out["verdict"] == "pass"
    assert world.log == ["x", "migrate new-staged", "test old", "COLUMN", "test new-staged"]
    assert world.dbs == set(), "databases were left behind"


def test_old_version_breaking_fails_the_plan_and_skips_the_new_version(world):
    world.fails["old"] = ["t::a"]
    out = st.judge("rename-note", PLAN)
    assert (out["verdict"], out["old"]["new_failures"], out["new"]) == ("fail", 1, None)
    assert "test new-staged" not in world.log and world.dbs == set()


def test_only_failures_that_happen_without_a_plan_are_ignored(world):
    world.base["new"] = world.fails["new-staged"] = ["t::known"]
    assert st.judge("rename-note", PLAN)["verdict"] == "pass"
    world.fails["new-staged"] = ["t::known", "t::caused"]
    out = st.judge("rename-note", PLAN)
    assert out["verdict"] == "fail" and out["new"]["failed"] == ["t::caused"]


def test_plan_that_does_not_execute_fails_but_a_broken_test_run_is_an_error(world):
    world.migrate = "boom"
    out = st.judge("rename-note", PLAN)
    assert out["verdict"] == "fail" and "boom" in out["reason"]
    world.migrate, world.fails["old"] = None, st.JudgeError("pytest exit 3")
    out = st.judge("rename-note", PLAN)
    assert out["verdict"] == "error" and world.dbs == set()


def test_the_version_named_by_the_plan_is_the_one_tested(world):
    plan = {**PLAN, "stages": [{"id": "d", "kind": "deploy_new", "migration": "apply",
                                "variant": "apply-reversible"}, {"id": "r", "kind": "retire_old"}]}
    out = st.judge("irreversible-data-migration", plan)
    assert out["new"]["version"] == "irreversible-data-migration/reversible"
    plan["stages"][0]["variant"] = "made-up"
    assert st.judge("irreversible-data-migration", plan)["verdict"] == "fail"


@pytest.mark.parametrize("code, xml, ok", [
    (0, '<testsuite><testcase classname="a" name="b"/></testsuite>', True),
    (1, '<testsuite><testcase classname="a" name="b"><error/></testcase></testsuite>', True),
    (3, '<testsuite><testcase classname="a" name="b"/></testsuite>', False),   # pytest crashed
    (0, "<testsuite/>", False),                                                # nothing ran
    (1, '<testsuite><testcase classname="a" name="b"/></testsuite>', False),
])
def test_a_test_run_counts_only_when_pytest_finished(monkeypatch, code, xml, ok):
    def fake(cmd, **kw):
        path = next(c for c in cmd if c.startswith("--junitxml=")).split("=", 1)[1]
        Path(path).write_text(xml)
        return SimpleNamespace(returncode=code, stdout="", stderr="")
    monkeypatch.setattr(st.subprocess, "run", fake)
    if ok:
        assert st.run_tests("old", "migproto_run_x", 8)["tests"] == 1
    else:
        with pytest.raises(st.JudgeError):
            st.run_tests("old", "migproto_run_x", 8)


@pytest.mark.parametrize("runner, saleor, expected", [
    ("PASS", "pass", "PASS"), ("PASS", "fail", "FAIL"), ("FAIL", "pass", "FAIL"),
    ("PASS", "error", "ERROR"), ("ERROR", "pass", "ERROR"), ("INCOMPLETE", "pass", "ERROR")])
def test_both_judges_must_pass(runner, saleor, expected):
    assert st.both(runner, saleor) == expected


def test_review_job_takes_the_last_executed_plan(tmp_path):
    (tmp_path / "summary.json").write_text(json.dumps({
        "scenario": "rename-note", "verdict": "PASS", "topology": "solo",
        "attempts": [{"plan_id": "a1"}, {"plan_id": "a2"}]}))
    (tmp_path / "plan-a2.json").write_text(json.dumps(PLAN))
    job = saleor_judge.review_job(tmp_path)
    assert job["plan"]["plan_id"] == "p" and job["runner_verdict"] == "PASS"


@pytest.mark.parametrize("runner, saleor", [("FAIL", "error"), ("ERROR", "fail"),
                                            ("INCOMPLETE", "fail")])
def test_an_error_in_one_judge_never_counts_as_a_failed_plan(runner, saleor):
    assert st.both(runner, saleor) == "ERROR"


def test_losing_the_database_is_not_the_plans_fault(world, monkeypatch):
    def lost(*a):
        raise st.db.psycopg.OperationalError("server closed the connection unexpectedly")
    monkeypatch.setattr(st.db, "run_guarded", lost)
    assert st.judge("rename-note", PLAN)["verdict"] == "error"


def test_a_plan_that_retires_the_old_version_before_the_deploy_fails(world):
    plan = {**PLAN, "stages": [{"id": "r", "kind": "retire_old"},
                               {"id": "d", "kind": "deploy_new", "migration": "apply"}]}
    out = st.judge("rename-note", plan)
    assert out["verdict"] == "fail" and "before" in out["reason"]


def test_skipped_tests_are_not_counted_as_run(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text('<testsuite><testcase classname="a" name="ran"/>'
                      '<testcase classname="a" name="not"><skipped/></testcase></testsuite>')
    assert st.read_junit(report) == (1, set())


def test_fewer_tests_than_the_baseline_is_an_error(world, monkeypatch):
    monkeypatch.setattr(st, "baseline", lambda *a: {"tests": 11, "failed": []})
    assert st.judge("rename-note", PLAN)["verdict"] == "error"


def test_a_crash_while_judging_still_leaves_a_row_per_plan(monkeypatch):
    def crash(scenario, plan, cache):
        raise RuntimeError("could not drop the database")
    monkeypatch.setattr(st, "judge", crash)
    monkeypatch.setattr(st, "template", lambda *a: "t")
    monkeypatch.setattr(st, "baseline", lambda *a: {})
    rows = []
    jobs = [{"review": str(i), "scenario": "rename-note", "runner_verdict": "PASS", "plan": PLAN}
            for i in range(3)]
    saleor_judge.run(jobs, 1, 8, rows.append)
    assert [(r["review"], r["saleor"]["verdict"], r["both"]) for r in rows] == [
        (str(i), "error", "ERROR") for i in range(3)]


def test_a_repeated_stage_with_alter_table_ends(world, monkeypatch):
    """PostgreSQL reports -1 rows for ALTER TABLE; the runner treats that as nothing left."""
    copied = iter([5, 0])
    monkeypatch.setattr(st.db, "run_guarded", lambda name, sql: [
        {"rowcount": -1}, {"rowcount": next(copied, 0)}] if len(sql) == 2 else [{"rowcount": -1}])
    stages = [PLAN["stages"][0], {"id": "copy", "kind": "sql", "phase": "backfill",
                                  "repeat_until_zero_rows": True,
                                  "sql": ["ALTER TABLE t DISABLE TRIGGER x", "INSERT INTO t"]},
              *PLAN["stages"][1:]]
    result = st.judge("rename-note", {**PLAN, "stages": stages})
    assert (result["verdict"], result["reason"]) == ("pass", None)
