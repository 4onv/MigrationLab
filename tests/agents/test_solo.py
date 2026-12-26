"""Topology `solo` (one conversation) and scout waves of `swarm`."""

import json

import pytest

from migproto import runner_api, staged
from migproto.agents import loop, roles, solo
from migproto.agents.budget import ReviewBudget
from migproto.runlog import RunLog

from test_config_i import _plan, _runner  # noqa: E402
from test_swarm import SwarmLLM, add, report, setup  # noqa: E402, F401


class SoloLLM:
    model, base_url, temperature, top_p = "m", "http://test/v1", 1.0, 0.95
    reasoning_enabled = force_nonempty_content = True

    def __init__(self):
        self.budget = ReviewBudget(max_revisions=2, max_model_calls=20, max_total_tokens=10**6)
        self.calls = []

    def serving_metadata(self):
        return {}

    def chat_json(self, system, user, transcript, validator=None, response_schema=None,
                  history=None):
        self.budget.begin_call()
        self.budget.finish_call({"total_tokens": 10}, 0.0, valid=True)
        history += [{"role": "user", "content": user}]
        self.calls.append((self.trace_name, [m["content"] for m in history]))
        history += [{"role": "assistant", "content": f"reply {len(self.calls)}"}]
        return validator(_plan(f"p{len(self.calls)}"))


@pytest.mark.parametrize("probes,calls", [
    (True, ["planner-1", "planner-1-preflight", "planner-2", "planner-2-preflight"]),
    (False, ["planner-1", "planner-2"]),       # nothing to report: no extra call
    ("clean", ["planner-1", "planner-2"]),     # rules were tested and none is broken
    ("flag", ["planner-1", "planner-1-preflight", "planner-2", "planner-2-preflight"]),
])
def test_solo_is_one_growing_conversation(monkeypatch, tmp_path, probes, calls):
    monkeypatch.setattr(roles, "gather_hits", lambda *a, **k: [
        {"ref": "models.py:1", "line": "note = 1", "context": "c"}])
    reports = {True: report(), False: {"stages": [], "probes": [], "first_error": None},
               "clean": {**report(), "flags": []}, "flag": {**report(), "flags": ["note lost"]}}
    monkeypatch.setattr(runner_api, "dry_run", lambda *a: reports[probes])
    runs, fake = _runner([2, 0])
    monkeypatch.setattr(staged, "run", fake)
    llm = SoloLLM()
    log = RunLog("t", root=tmp_path)
    result = loop.run_review(log, "llm", llm=llm, request={
        "change": {"description": "rename note"}, "agent_topology": "solo"})
    assert result["verdict"] == "PASS" and len(runs) == 2
    assert [name for name, _ in llm.calls] == calls        # no investigator or tester calls
    last = llm.calls[-1][1]
    assert "models.py:1" in last[0] and "reply 1" in last  # earlier turns stay in context
    assert any("case.0" in m for m in last)
    config = next(e for e in map(json.loads, (log.dir / "events.jsonl").open())
                  if e["kind"] == "agent_config")
    assert config["topology"] == "solo" and config["preflight"] is True


def test_agreeing_scouts_save_the_rest_of_the_round(setup, monkeypatch):  # noqa: F811
    monkeypatch.setattr(loop, "SWARM_SCOUTS", 2)
    llm = SwarmLLM(lambda rnd, n: add("a"))
    result, executed, dried, _ = setup(llm, [0])
    assert result["verdict"] == "PASS" and executed == [(add("a"), None)]
    assert sorted(k for k in llm.prompts if k.startswith("planner")) == [
        "planner-1-1", "planner-1-2"]
    assert dried == [add("a")]


@pytest.mark.parametrize("dry", [
    lambda p: report(synced="COLUMN c1_1 " in p["stages"][0]["sql"][0]),     # disagree
    lambda p: report("boom" if "c1_1" in p["stages"][0]["sql"][0] else None),  # one fails
])
def test_disagreeing_scouts_call_the_rest_and_reuse_dry_runs(setup, monkeypatch, dry):  # noqa: F811
    monkeypatch.setattr(loop, "SWARM_SCOUTS", 2)
    llm = SwarmLLM(lambda rnd, n: add(f"c{rnd}_{n}"))
    _, _, dried, events = setup(llm, [0], dry=dry)
    assert len([k for k in llm.prompts if k.startswith("planner")]) == 4
    assert len(dried) == 4                                  # each distinct plan only once
    assert [e["agreed"] for e in events if e["kind"] == "swarm_scouts"] == [False]


def test_solo_sees_as_much_evidence_as_the_swarm():
    long = {"stages": [{"id": "s" * 40_000}], "probes": [], "first_error": None,
            "flags": ["note lost"]}
    assert "note lost" in solo.after_dry_run(long)
    evidence = {"stages": "s" * 20_000, "failed_checks": ["the last fact"]}
    assert "the last fact" in solo.after_failure(evidence, 1, 1, None)


@pytest.mark.parametrize("fix_limit, flags", [
    (0, []),
    (1, [["one"], ["still broken"]]),
    (2, [["one"], ["two"], []]),
    (3, [["one"], ["two"], []]),
], ids=["disabled", "last-fix-still-broken", "last-fix-clean", "stops-early"])
def test_solo_checks_its_fixes_as_often_as_allowed(monkeypatch, tmp_path, fix_limit, flags):
    monkeypatch.setattr(loop, "DRY_RUN_FIXES", fix_limit)
    monkeypatch.setattr(roles, "gather_hits", lambda *a, **k: [])
    todo = [{**report(), "flags": issues} for issues in flags]
    runs, fake = _runner([0])
    preflighted = []

    def dry_run(scenario, plan):
        assert not runs
        preflighted.append(plan["plan_id"])
        return todo.pop(0)

    monkeypatch.setattr(runner_api, "dry_run", dry_run)
    monkeypatch.setattr(staged, "run", fake)
    llm = SoloLLM()
    log = RunLog("t", root=tmp_path)
    result = loop.run_review(log, "llm", llm=llm, request={
        "change": {"description": "rename note"}, "agent_topology": "solo"})
    expected_calls = ["planner-1", "planner-1-preflight", "planner-1-preflight-2"]
    assert [name for name, _ in llm.calls] == expected_calls[:max(1, len(flags))]
    assert preflighted == [f"a1-p{i}" for i in range(1, len(flags) + 1)]
    assert runs == [f"a1-p{len(llm.calls)}"] and result["verdict"] == "PASS"
    expected_logs = ["preflight-1.json", "preflight-1-2.json", "preflight-1-3.json"]
    assert {p.name for p in (log.dir / "agents").glob("preflight-*.json")} == set(
        expected_logs[:len(flags)])
