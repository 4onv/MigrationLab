"""Second judge: Saleor's own tests on the database a plan leaves behind.

This follows Saleor's CI job `test-migrations-compatibility.yml` (migrate, then run the old
version's tests on that database), with a staged plan in place of the bare migration:

- the old version's tests run on the database as it is just before `retire_old`, which is when
  both versions serve;
- the new version's tests run on the database after the last stage.

Some scenarios change the app without changing Saleor's tests, so a few tests fail with no plan
at all. Those come from a baseline run of the same version on a clean schema and are ignored.

What it cannot see: the database starts empty and one version runs at a time, so lost or changed
rows and writes that never reach the other version pass here. The runner checks those. This judge
never changes a runner verdict, and its results are never shown to agents.
"""

import json
import os
import re
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from ...databases.postgresql import db
from ...core.config import RUN_DB_PREFIX, RUNS, VENV_PY, WORKTREES
from ...definitions import plans, scenarios
from .saleor_app import saleor_env
from .scope import worktree_head

PATHS = ("saleor/account", "saleor/graphql/account")   # every scenario changes account_user
BASELINES = RUNS / "saleor-baselines"
MAX_BATCHES = 10_000
TEST_TIMEOUT_S = 1800
MIGRATE_TIMEOUT_S = 900
SHOWN = 20   # failing tests listed per version


class JudgeError(RuntimeError):
    """The tests could not be run properly. Never counts as a pass or a fail."""


class PlanFailed(Exception):
    """The plan itself did not execute."""


def _env(dbname: str, cache: int) -> dict:
    env = saleor_env(dbname)
    env.update(DJANGO_SETTINGS_MODULE="saleor.tests.settings", PYTEST_DB_URL=db.url(dbname),
               CACHE_URL=f"redis://127.0.0.1:56379/{cache}")
    env.pop("PYTEST_ADDOPTS", None)
    return env


def _migrate(version: str, dbname: str, cache: int, *target: str) -> str | None:
    """None when it worked, else the end of the error."""
    try:
        p = subprocess.run([str(VENV_PY), "manage.py", "migrate", *target],
                           cwd=WORKTREES[version], env=_env(dbname, cache), capture_output=True,
                           text=True, timeout=MIGRATE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return f"migrate ran longer than {MIGRATE_TIMEOUT_S} s"
    return None if p.returncode == 0 else (p.stderr or p.stdout)[-600:]


def read_junit(path: Path) -> tuple[int, set[str]]:
    """(number of tests that ran, names that failed or errored). Skipped tests did not run."""
    names, bad = set(), set()
    for case in ET.parse(path).getroot().iter("testcase"):
        if case.find("skipped") is not None:
            continue
        name = f"{case.get('classname')}::{case.get('name')}"
        names.add(name)
        if case.find("failure") is not None or case.find("error") is not None:
            bad.add(name)
    return len(names), bad


def run_tests(version: str, dbname: str, cache: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="saleor-tests-") as tmp:
        report = Path(tmp) / "junit.xml"
        try:
            p = subprocess.run(
                [str(VENV_PY), "-m", "pytest", "-n", "0", "--reuse-db", "-q", "--tb=no",
                 f"--junitxml={report}", "-o", f"cache_dir={tmp}/cache", *PATHS],
                cwd=WORKTREES[version], env=_env(dbname, cache), capture_output=True, text=True,
                timeout=TEST_TIMEOUT_S)
        except subprocess.TimeoutExpired as exc:
            raise JudgeError(f"{version}: tests ran longer than {TEST_TIMEOUT_S} s") from exc
        # 0: all passed, 1: some failed. Anything else means pytest itself broke, and the tests
        # it did run may all have passed.
        if p.returncode not in (0, 1) or not report.exists():
            raise JudgeError(f"{version}: pytest exit {p.returncode}: "
                             f"{(p.stdout + p.stderr)[-400:]}")
        count, bad = read_junit(report)
    if not count or (p.returncode == 1) != bool(bad):
        raise JudgeError(f"{version}: pytest exit {p.returncode} but {count} tests, "
                         f"{len(bad)} failing in its report")
    return {"tests": count, "failed": sorted(bad)}


def _new_db(label: str, template: str | None = None) -> str:
    name = f"{RUN_DB_PREFIX}saleor_{label}_{uuid.uuid4().hex[:8]}"
    db.create(name, template)
    return name


def template(old_version: str, cache: int) -> str:
    """Empty database with the old version's schema. Built once per version."""
    safe = re.sub(r"\W", "_", old_version).lower()
    name = f"{RUN_DB_PREFIX}saleor_tmpl_{safe}_{worktree_head(old_version)[:8]}"
    if not db.exists(name):
        building = _new_db("build")   # so an interrupted build is never used as a template
        try:
            error = _migrate(old_version, building, cache)
            if error:
                raise JudgeError(f"{old_version}: clean migrate failed: {error}")
            db.create(name, building)
        finally:
            db.drop(building)
    return name


def _start(sc: scenarios.Scenario, label: str, cache: int) -> str:
    name = _new_db(label, template(sc.old_version, cache))
    if sc.prepare_sql:
        db.run_guarded(name, list(sc.prepare_sql))
    return name


def baseline(scenario_id: str, which: str, cache: int) -> dict:
    """Tests that fail for this version with no plan involved. Saved per commit."""
    sc = scenarios.get(scenario_id)
    variant = sc.variants.get("apply") or next(iter(sc.variants.values()))
    version = sc.old_version if which == "old" else variant.version
    saved = BASELINES / (f"{which}-{re.sub(r'[^\w.-]', '_', version)}-"
                         f"{worktree_head(version)[:12]}.json")
    if saved.exists():
        return json.loads(saved.read_text())
    name = _start(sc, "base", cache)
    try:
        if which == "new":
            error = _migrate(version, name, cache, scenarios.APP_LABEL, variant.migration)
            if error:
                raise JudgeError(f"{version}: its own migration failed: {error}")
        out = {"version": version, **run_tests(version, name, cache)}
    finally:
        db.drop(name)
    BASELINES.mkdir(parents=True, exist_ok=True)
    part = saved.with_suffix(f".{uuid.uuid4().hex[:6]}.part")
    part.write_text(json.dumps(out, indent=1))
    os.replace(part, saved)
    return out


def _apply(stage: dict, dbname: str, variant: scenarios.Variant, cache: int) -> None:
    kind = stage["kind"]
    target = (scenarios.APP_LABEL, variant.migration)
    try:
        if kind == "sql":
            for _ in range(MAX_BATCHES if stage.get("repeat_until_zero_rows") else 1):
                rows = db.run_guarded(dbname, stage["sql"])
                if db.no_rows_left(rows):
                    break
            else:
                if stage.get("repeat_until_zero_rows"):
                    raise PlanFailed(f"stage {stage['id']}: did not converge")
        elif kind == "deploy_new":
            error = _migrate(variant.version, dbname, cache, *target)
            if error:
                raise PlanFailed(f"stage {stage['id']}: {error}")
        elif kind == "rollback_check":
            # Whether it can be undone is the runner's check; here only the schema matters.
            if _migrate(variant.version, dbname, cache, scenarios.APP_LABEL,
                        scenarios.PREVIOUS_MIGRATION) is None:
                error = _migrate(variant.version, dbname, cache, *target)
                if error:
                    raise PlanFailed(f"stage {stage['id']}: {error}")
    except PlanFailed:
        raise
    except Exception as exc:
        if db.lost(exc):
            raise JudgeError(f"stage {stage['id']}: {exc}") from exc
        raise PlanFailed(f"stage {stage['id']}: {exc}") from exc


def _compare(version: str, dbname: str, base: dict, cache: int, removed: tuple = ()) -> dict:
    got = run_tests(version, dbname, cache)
    if got["tests"] < base.get("tests", 0):
        raise JudgeError(f"{version}: only {got['tests']} of {base['tests']} tests ran")
    new = sorted(set(got["failed"]) - set(base["failed"]))
    exempt = [n for n in new if n.split("::")[-1].split("[")[0] in removed]
    new = [n for n in new if n not in exempt]
    out = {"version": version, "tests": got["tests"], "new_failures": len(new),
           "failed": new[:SHOWN], "ignored_baseline_failures": len(base["failed"])}
    return {**out, "exempt": {"tests": list(removed), "failed": len(exempt)}} if removed else out


def judge(scenario_id: str, plan: dict, cache: int = 8) -> dict:
    """{"verdict": "pass" | "fail" | "error", "old": ..., "new": ..., "reason": ...}.

    The new version is not tested when the old one already failed."""
    sc = scenarios.get(scenario_id)
    out: dict = {"scenario": sc.id, "plan_id": plan.get("plan_id"), "paths": list(PATHS),
                 "old": None, "new": None, "reason": None}
    dbname = tested = None
    try:
        plans.validate_plan(plan)
        try:
            variant = sc.variant(plans.deploy_variant(plan))
        except KeyError as exc:
            raise PlanFailed(exc.args[0]) from exc
        kinds = [s["kind"] for s in plan["stages"]]
        cut = kinds.index("retire_old")
        if cut < kinds.index("deploy_new"):
            raise PlanFailed("the old version is retired before the new one is deployed")
        base = {w: baseline(sc.id, w, cache) for w in ("old", "new")}
        dbname = _start(sc, "plan", cache)
        for stage in plan["stages"][:cut]:
            _apply(stage, dbname, variant, cache)
        tested = _new_db("old", dbname)   # tests may leave rows behind
        out["old"] = _compare(sc.old_version, tested, base["old"], cache,
                              sc.removed_tests)
        if out["old"]["new_failures"]:
            return {**out, "verdict": "fail", "reason": "old version breaks while both run"}
        for stage in plan["stages"][cut:]:
            _apply(stage, dbname, variant, cache)
        out["new"] = _compare(variant.version, dbname, base["new"], cache, sc.removed_tests)
        failed = out["new"]["new_failures"]
        return {**out, "verdict": "fail" if failed else "pass",
                "reason": "new version breaks at the end" if failed else None}
    except (PlanFailed, plans.PlanError) as exc:
        return {**out, "verdict": "fail", "reason": f"plan did not execute: {exc}"[:800]}
    except Exception as exc:
        return {**out, "verdict": "error", "reason": f"{type(exc).__name__}: {exc}"[:800]}
    finally:
        for name in (dbname, tested):
            if name:
                db.drop(name)


def both(runner_verdict: str, saleor_verdict: str) -> str:
    """PASS only if both judges pass. An error in either is never a pass or a fail."""
    verdicts = {runner_verdict.upper(), saleor_verdict.upper()}
    if not verdicts <= {"PASS", "FAIL"}:
        return "ERROR"
    return "PASS" if verdicts == {"PASS"} else "FAIL"
