"""plan_id becomes part of artifact file names, so it is checked before anything is written."""
import json
import re

import pytest

from migproto import cli, runner_api
from migproto.databases.postgresql import db
from migproto.core.config import PROPOSALS, ROOT
from migproto.core.runlog import RunLog
from migproto.definitions import plans, scenarios
from migproto.runner import staged

LIMIT = plans.MAX_PLAN_ID_BYTES

INVALID = {
    "missing_value": None,
    "number": 7,
    "list": ["a"],
    "empty": "",
    "blank": " \u00a0 ",
    "dot": ".",
    "dot_dot": "..",
    "slash": "a/b",
    "traversal": "x/../../../escaped",
    "absolute": "/tmp/escaped",
    "backslash": "a\\b",
    "nul": "a\x00b",
    "newline": "a\nb",
    "trailing_newline": "abc\n",
    "delete": "a\x7fb",
    "c1_control": "a\x85b",
    "lone_surrogate": "a\ud800b",
    "too_long": "a" * (LIMIT + 1),
    "too_long_in_bytes": "é" * (LIMIT // 2) + "a",
}
VALID = ["scripted-v1", "a2-a2-rename-note-002", "v1.2.3", "..a", "a..b", ".hidden", "snake_case",
         "Rename note", "umbenennung-für-notiz", "移行-計画", "a" * LIMIT, "é" * (LIMIT // 2)]


def _plan(plan_id):
    plan = json.loads((PROPOSALS / "scripted" / "plan_v2.json").read_text())
    return plan | {"plan_id": plan_id}


def _files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


@pytest.fixture
def no_database(monkeypatch):
    def reached(*args, **kwargs):
        raise AssertionError("the database was reached before plan_id was rejected")
    for name in ("connect", "create", "new_run_db"):
        monkeypatch.setattr(db, name, reached)
    monkeypatch.setattr(staged, "_execute", reached)


@pytest.mark.parametrize("plan_id", INVALID.values(), ids=INVALID)
def test_invalid_plan_id_is_rejected_without_repeating_it(plan_id):
    with pytest.raises(plans.PlanError, match="^plan_id must") as err:
        plans.validate_plan(_plan(plan_id))
    message = str(err.value)
    message.encode("utf-8")
    if isinstance(plan_id, str) and len(plan_id) > 2:
        assert plan_id not in message and repr(plan_id) not in message


@pytest.mark.parametrize("plan_id", VALID, ids=range(len(VALID)))
def test_valid_plan_id_is_accepted_unchanged(plan_id):
    plan = _plan(plan_id)
    assert plans.validate_plan(plan) is plan and plan["plan_id"] == plan_id


@pytest.mark.parametrize("entry", ["staged", "runner_api"])
@pytest.mark.parametrize("plan_id", INVALID.values(), ids=INVALID)
def test_rejected_before_any_artifact_or_database(entry, plan_id, tmp_path, monkeypatch,
                                                  no_database):
    monkeypatch.setenv("MIGPROTO_LOCK_PATH", str(tmp_path / "exec.lock"))
    log = RunLog("unit", root=tmp_path / "outer" / "runs")
    if entry == "staged":
        result = staged.run(log, _plan(plan_id), None)
        assert result["ok"] is False and result["run_db"] is None
        assert result["halted_step"] == "validate"
        assert result["plan_id"] is None
    else:
        report = runner_api.execute_plan(_plan(plan_id), run_context=runner_api.RunContext(log))
        assert report.verdict == "refused" and report.database["run_db"] is None
        assert set(report.artifacts) == {"run_dir", "events"}
        assert report.plan_id is None
    [check] = log.checks
    assert check["name"] == "plan.schema_valid" and check["outcome"] == "refused"
    assert check["error"].startswith("plan_id must")
    events = f"outer/runs/{log.run_id}/events.jsonl"
    assert [f for f in _files(tmp_path) if f != "exec.lock"] == [events]


@pytest.mark.parametrize("plan_id, expected", [("bad\ud800id", None), (37, None),
                                               ("valid-id", "valid-id")])
def test_cli_serializes_the_refusal(plan_id, expected, tmp_path, monkeypatch, no_database):
    monkeypatch.setenv("MIGPROTO_LOCK_PATH", str(tmp_path / "exec.lock"))
    log = RunLog("staged", root=tmp_path / "runs")
    monkeypatch.setattr(cli, "RunLog", lambda command: log)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"plan_id": plan_id, "stages": []}))
    assert cli.main(["staged", "--plan", str(plan)]) == 1
    summary = json.loads((log.dir / "summary.json").read_text())
    assert (summary["runner_verdict"], summary["plan_id"]) == ("refused", expected)


@pytest.mark.parametrize("plan_id", ["Name_20-v2.Test", "A" * LIMIT, "Rename note",
                                     "umbenennung-für-notiz", "issue?#@:%", "移行-計画"])
def test_runner_clones_with_a_safe_database_name(plan_id, tmp_path, monkeypatch):
    names = []

    class ReachedClone(Exception):
        pass

    def create(name, template):
        names.append(name)
        raise ReachedClone

    monkeypatch.setattr(db, "create", create)
    for attempt in (1, 2):
        log = RunLog(f"unit-{attempt}", root=tmp_path)
        with pytest.raises(ReachedClone):
            staged.run(log, _plan(plan_id), None)
        assert json.loads((log.dir / f"plan-{plan_id}.json").read_text())["plan_id"] == plan_id

    label, suffix = names[0].rsplit("_", 1)
    assert names[1].rsplit("_", 1)[0] == label
    assert names[0] != names[1] and re.fullmatch(r"[0-9a-f]{8}", suffix)
    assert len(names[0]) <= 63 and re.fullmatch(r"[a-z0-9._-]+", names[0])
    if re.fullmatch(r"[A-Za-z0-9._-]+", plan_id):
        assert label == f"migproto_run_{('staged_' + plan_id).lower()[:30]}"
    else:
        assert re.fullmatch(r"migproto_run_staged_[0-9a-f]{23}", label)


def test_longest_plan_id_fits_every_migration_log_name():
    versions = {*scenarios.variant_versions(),
                *(v.version for v in scenarios.get_staged("tickets-rename-memo").variants.values())}
    for version in versions:
        name = f"reapply-{scenarios.file_safe(version)}-{'a' * LIMIT}.log"
        assert len(name.encode()) <= 255, version


def test_checked_in_plan_ids_stay_valid():
    found = {}

    def walk(value, path):
        if isinstance(value, dict):
            if "plan_id" in value and "stages" in value:
                found.setdefault(repr(value["plan_id"]), (value["plan_id"], path))
            value = list(value.values())
        if isinstance(value, list):
            for item in value:
                walk(item, path)

    for folder in (PROPOSALS, ROOT / "examples", ROOT / "tests" / "fixtures"):
        for path in folder.rglob("*.json"):
            walk(json.loads(path.read_text()), path)
    ids = {plan_id for plan_id, _ in found.values()}
    assert {"scripted-v1", "scripted-v2", "negative-contract-before-retire"} <= ids
    for plan_id, path in found.values():
        try:
            plans.validate_plan_id(plan_id)
        except plans.PlanError as exc:
            pytest.fail(f"{path}: {exc}")
