"""Compatibility baseline for the Saleor side of the application boundary.

Prompt assembly uses fixed synthetic search hits and model replies. The frozen Gym file
also pins prompts with real search hits, without requiring any Saleor worktree.
"""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from gym.migration_review import tasks
from migproto.agents.prompts import facts, roles
from migproto.agents.prompts.request import (
    load_review_request,
    scenario_request,
    scenario_text,
)
from migproto.agents.topologies import single, solo
from migproto.core.runlog import RunLog
from migproto.definitions import scenarios

BASELINE_FILE = Path(__file__).resolve().parents[1] / "fixtures" / "saleor_characterization.json"
HITS = [{"ref": "saleor/account/synthetic.py:1", "context": "# Synthetic match", "line": "# Synthetic match"}]


def digest(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class Capture:
    """Capture what reaches the model boundary without calling a model."""

    def chat_json(self, system, user, transcript, *, response_schema=None, **kwargs):
        transcript.append({"system": system, "user": user, "schema": response_schema})
        return {}


def characterize_scenario(scenario_id):
    raw = scenario_request(scenario_id)
    request = load_review_request(None, "llm", scenario=scenario_id)
    description = scenario_text(request)
    sfacts = facts.for_scenario(scenario_id, roles.SEARCH_ROOTS)
    capture = Capture()
    investigation = {"findings": [{"needs_change": True, "ref": HITS[0]["ref"]}]}
    plan = {"plan_id": "synthetic", "stages": []}
    result = {"plan_id": "synthetic", "failed_checks": [{"name": "synthetic_check"}]}

    messages = {}
    for name, fn, args, kwargs in (
        ("investigator", roles.investigate, (HITS,), {"task": sfacts.investigator_task}),
        ("planner", roles.plan, (investigation,), {"contract": sfacts.contract}),
        ("planner_revision", roles.plan, (investigation,),
         {"contract": sfacts.contract, "feedback": result, "previous": plan}),
        ("tester", roles.propose_tests, (plan,),
         {} if sfacts.is_default else {
             "contract": sfacts.contract, "cases": sfacts.cases, "notes": sfacts.tester_notes,
         }),
    ):
        transcript = []
        if fn is roles.plan:
            kwargs["schema"] = roles.plan_schema(sfacts.variants)
        fn("llm", capture, *args, transcript, scenario=description, **kwargs)
        messages[name] = transcript[0]

    transcript = []
    roles.report_evidence("llm", capture, result, transcript)
    messages["tester_report"] = transcript[0]
    messages["solo"] = {
        "system": solo.SYSTEM,
        "user": solo.first(description, sfacts.contract, HITS),
        "schema": roles.plan_schema(sfacts.variants),
    }
    messages["single_system"] = single.SYSTEM
    return {
        "request": digest(raw),
        "normalized_request": digest(request),
        "scenario_text": digest(description),
        "facts": digest(asdict(sfacts)),
        "prompts": {name: digest(prompt) for name, prompt in messages.items()},
        "dynamic_gym_task": digest(tasks.build_task(scenario_id, HITS)),
    }


BASELINE = json.loads(BASELINE_FILE.read_text())


@pytest.mark.parametrize("scenario_id", BASELINE["scenarios"])
def test_saleor_requests_and_prompts(scenario_id):
    assert characterize_scenario(scenario_id) == BASELINE["scenarios"][scenario_id]


def test_saleor_gym_tasks(monkeypatch):
    frozen = tasks.TASKS_FILE.read_bytes()
    assert hashlib.sha256(frozen).hexdigest() == BASELINE["frozen_gym_file_sha256"]
    assert [task["scenario_id"] for task in tasks.load()] == sorted(BASELINE["scenarios"])
    monkeypatch.setattr(tasks, "search_hits", lambda _: HITS)
    assert {task["scenario_id"]: digest(task) for task in tasks.build_all()} == {
        sid: entry["dynamic_gym_task"] for sid, entry in BASELINE["scenarios"].items()
    }


def test_saleor_runner_observation_fields(tmp_path):
    log = RunLog("saleor-characterization", root=tmp_path)
    log.set_step("synthetic")
    log.check("synthetic_check", False, app_version="old", check_type="safety_gate", outcome="refused")
    event = log.checks[0]
    recorded = BASELINE["scripted_run"]
    assert set(recorded["common_check_fields"]) <= event.keys()
    assert event["status"] == "FAIL"
    assert event["outcome"] == "refused"
    assert event["executed_by"] == "runner"
    assert event["attempt_id"] == log.attempt_id
    assert event["step_id"] == "synthetic"
