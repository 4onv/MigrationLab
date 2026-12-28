"""When does a run prove a check? (scripts/evaluation/prove_checks.py)"""

import importlib.util
import json
from pathlib import Path

import pytest

from migproto.definitions import plans
from migproto.runner import strict

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("prove_checks", ROOT / "scripts/evaluation/prove_checks.py")
prove = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prove)


def rows(**status):
    return [{"name": k.replace("__", "."), "status": v} for k, v in status.items()]


@pytest.mark.parametrize("expected, code, checks, proven", [
    (None, 0, rows(strict__row__1="PASS"), True),
    (None, 1, rows(strict__row__1="FAIL"), False),
    (None, 0, rows(strict__row__1="SKIP"), False),            # a good plan must be checked fully
    ("strict.row.6", 1, rows(strict__row__6="FAIL"), True),
    ("strict.row.6", 1, rows(strict__row__7="FAIL"), False),  # failed for another reason
    ("strict.row.6", 2, rows(strict__row__6="FAIL"), False),  # the runner broke
    ("strict.row.6", 1, rows(strict__row__6="FAIL", stage__copy__executes="FAIL"), False),  # SQL error
    ("stage.copy.executes", 1, rows(stage__copy__executes="FAIL"), True),   # the point of the plan
])
def test_when_a_run_proves_a_check(expected, code, checks, proven):
    assert prove.proves(expected, code, checks) is proven


@pytest.mark.parametrize("name, bad", [("rename-note", 7), ("move-columns", 9),
                                       ("merge-duplicates", 9)])
def test_there_is_a_valid_plan_for_every_bad_plan_on_the_page(name, bad):
    case = prove.CASES[name]
    page = (ROOT / f"research/scenarios/cases/{name}.md").read_text().split("## Bad plans")[1].split("\n## ")[0]
    named = [line for line in page.splitlines()
             if line.startswith("| ") and not line.startswith("| -")][1:]
    assert len(named) == len(case.bad) == bad
    assert len(case.good) == 2
    for plan_name in [*case.bad, *case.good]:
        plan = plans.load(case.folder / f"{plan_name}.json")
        plans.validate_plan(plan)
        assert strict.copy_stage(plan)
