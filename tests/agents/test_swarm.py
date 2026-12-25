"""Topology `swarm`: merge, dry-run filter, selection, trail and budget behaviour."""

import copy
import json
import threading

import pytest

from migproto import runner_api, scenarios, staged
from migproto.agents import loop, roles, swarm
from migproto.agents.budget import ReviewBudget
from migproto.runlog import RunLog

from test_config_i import _runner  # noqa: E402  (same directory, rootdir import)
from test_prompt_isolation import (  # noqa: E402
    FORBIDDEN_PATHS, _scripted_answers, _verdict_labels)

REQUEST = {"change": {"description": "rename note"}, "agent_topology": "swarm"}


def plan(sql="ALTER TABLE account_user ADD COLUMN customer_note text", **top):
    return {"plan_id": "p", "stages": [
        {"id": "e", "kind": "sql", "phase": "expand", "sql": [sql]},
        {"id": "d", "kind": "deploy_new"}, {"id": "r", "kind": "retire_old"}], **top}


def report(error=None, synced=False):
    after = {"note": "x", "customer_note": "x" if synced else None}
    return {"stages": [], "first_error": error and {"stage": "e", "error": error}, "probes": [
        {"point": "before d", "writes": [{"write": "UPDATE ...", "after": after,
                                          "before": {"note": "a", "customer_note": None}}]}]}


class SwarmLLM:
    model, base_url, temperature, top_p = "m", "http://test/v1", 1.0, 0.95
    reasoning_enabled = force_nonempty_content = True

    def __init__(self, sql_for, choice=1, **budget):
        self.sql_for, self.choice = sql_for, choice
        self.budget = ReviewBudget(**{"max_revisions": 2, "max_model_calls": 60,
                                      "max_total_tokens": 10**6, **budget})
        self.prompts, self.lock = {}, threading.Lock()

    def __copy__(self):    # planner clones share prompts, budget and lock, like the real client
        new = object.__new__(SwarmLLM)
        new.__dict__.update(self.__dict__)
        return new

    def serving_metadata(self):
        return {}

    def chat_json(self, system, user, transcript, validator=None, response_schema=None,
                  history=None):
        name = self.trace_name
        self.budget.begin_call()
        self.budget.finish_call({"total_tokens": 10}, 0.0, valid=True)
        with self.lock:
            self.prompts[name] = user
        if name.startswith("planner"):
            _, rnd, n = name.split("-")
            return validator(copy.deepcopy(plan(self.sql_for(int(rnd), int(n)))))
        if name.startswith("selector"):
            return validator({"reason": "r", "choice": self.choice})
        return {"findings": []}


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(roles, "gather_hits", lambda *a, **k: [])
    monkeypatch.setattr(loop, "SWARM_SIZE", 4)

    def go(llm, failures, dry=lambda p: report()):
        runs, fake = _runner(failures)
        executed = []
        monkeypatch.setattr(staged, "run", lambda log, p, tests, **k: executed.append(
            (p["stages"][0]["sql"][0], tests)) or fake(log, p, tests, **k))
        dried = []
        monkeypatch.setattr(runner_api, "dry_run",
                            lambda sid, p: dried.append(p["stages"][0]["sql"][0]) or dry(p))
        log = RunLog("test", root=tmp_path)
        result = loop.run_review(log, "llm", llm=llm, request=REQUEST)
        events = [json.loads(line) for line in (log.dir / "events.jsonl").open()]
        return result, executed, dried, events
    return go


def add(col):
    return f"ALTER TABLE account_user ADD COLUMN {col} text"


def test_identical_plans_merge_and_one_plan_is_executed_per_round(setup):
    llm = SwarmLLM(lambda rnd, n: add("a") if n < 4 else add("b"))
    result, executed, dried, events = setup(llm, [0])
    assert result["verdict"] == "PASS" and len(result["attempts"]) == 1
    assert dried == [add("a"), add("b")]             # four planners, two distinct plans
    assert executed == [(add("a"), None)]            # majority; no tester cases
    assert "selector-1" not in llm.prompts           # same behaviour: nothing to choose
    assert result["agent_totals"]["model_calls"] == 5
    assert len({llm.prompts[f"planner-1-{n}"] for n in range(1, 5)}) == 4   # different focus


def test_selector_can_overrule_the_majority_on_dry_run_facts(setup):
    llm = SwarmLLM(lambda rnd, n: add("a") if n < 4 else add("b"), choice=2)
    result, executed, _, events = setup(
        llm, [0], dry=lambda p: report(synced="ADD COLUMN b" in p["stages"][0]["sql"][0]))
    assert executed[0][0] == add("b")
    assert '"proposed_by_planners": 3' in llm.prompts["selector-1"]
    chosen = [e for e in events if e["kind"] == "proposal"]
    assert chosen[0]["chosen_by"] == "selector" and chosen[0]["support"] == 1


def test_plans_with_dry_run_errors_are_not_executed_while_a_clean_one_exists(setup):
    llm = SwarmLLM(lambda rnd, n: add("a") if n < 4 else add("b"))
    _, executed, _, _ = setup(
        llm, [0], dry=lambda p: report("boom" if "COLUMN a" in p["stages"][0]["sql"][0]
                                       else None))
    assert executed[0][0] == add("b")


def test_failed_round_leaves_a_trail_and_a_failed_plan_is_not_repeated(setup):
    llm = SwarmLLM(lambda rnd, n: add("a") if n < 4 else add(f"b{rnd}"))
    result, executed, _, _ = setup(llm, [2, 0])
    assert [sql for sql, _ in executed] == [add("a"), add("b2")]
    repair, restart = llm.prompts["planner-2-1"], llm.prompts["planner-2-2"]
    assert "EXECUTED and FAILED" in repair and "EXECUTED and FAILED" not in restart
    assert "case.0" in restart and "not executed" in restart
    assert "Other plans already tried" not in llm.prompts["planner-1-1"]


def test_sharing_off_is_an_independent_control(setup, monkeypatch):
    monkeypatch.setattr(loop, "SWARM_SHARE", False)
    llm = SwarmLLM(lambda rnd, n: add("a") if n < 4 else add(f"b{rnd}"), choice=2)
    _, executed, _, _ = setup(
        llm, [1, 0], dry=lambda p: report(synced="COLUMN b" in p["stages"][0]["sql"][0]))
    assert executed[0][0] == add("a")
    assert not [k for k in llm.prompts if k.startswith("selector")]
    assert not [u for u in llm.prompts.values() if "Other plans already tried" in u]


def test_executions_never_exceed_the_shared_revision_budget(setup):
    llm = SwarmLLM(lambda rnd, n: add(f"c{rnd}_{n}"))
    result, executed, _, _ = setup(llm, [1, 1, 1])
    assert result["verdict"] == "FAIL" and len(executed) == 3    # max_revisions + 1


def test_round_shrinks_to_the_remaining_call_budget(setup):
    llm = SwarmLLM(lambda rnd, n: add(f"c{rnd}_{n}"), max_model_calls=8)
    _, _, _, events = setup(llm, [1, 0])
    assert [e["planners"] for e in events if e["kind"] == "swarm_round"] == [4, 2]


def test_trail_is_bounded_and_keeps_executed_plans_first():
    c = {"plan": plan("SELECT " + "x" * 3000), "report": report()}
    trail = [swarm.trail_entry(c, {"failed_checks": ["kept"]})] + [swarm.trail_entry(c)] * 9
    text = swarm.render_trail(trail, limit=8000)
    assert "kept" in text and len(json.loads(text)) == 2


def test_fingerprint_ignores_names_but_not_sql():
    a, b = plan(), plan()
    b["plan_id"], b["stages"][0]["id"], b["stages"][0]["description"] = "q", "z", "words"
    assert swarm.fingerprint(a) == swarm.fingerprint(b)
    assert swarm.fingerprint(a) != swarm.fingerprint(plan("ALTER TABLE account_user DROP note"))


@pytest.mark.parametrize("scenario_id", sorted(scenarios.SCENARIOS))
def test_swarm_prompts_contain_no_answers(monkeypatch, tmp_path, scenario_id):
    """Same rule as test_prompt_isolation, for the planner, trail and selector prompts."""
    monkeypatch.setattr(roles, "gather_hits", lambda *a, **k: [])
    monkeypatch.setattr(loop, "SWARM_SIZE", 3)
    sc = scenarios.get(scenario_id)
    migration = "state_only" if "state_only" in sc.variants else "apply"

    class LLM(SwarmLLM):
        def __copy__(self):
            new = object.__new__(LLM)
            new.__dict__.update(self.__dict__)
            return new

        def chat_json(self, system, user, transcript, validator=None, **k):
            if not self.trace_name.startswith("planner"):
                return super().chat_json(system, user, transcript, validator)
            self.budget.begin_call()
            with self.lock:
                self.prompts[self.trace_name] = system + user
            p = plan(f"COMMENT ON TABLE account_user IS '{self.trace_name}'")
            p["stages"][1]["migration"] = migration
            return validator(p)

    monkeypatch.setattr(runner_api, "dry_run", lambda sid, p: report(
        synced=p["stages"][0]["sql"][0].endswith("-1'")))
    monkeypatch.setattr(staged, "run", _runner([1, 1, 1], recommendation="reject")[1])
    llm = LLM(None)
    result = loop.run_review(RunLog("t", root=tmp_path), "llm", llm=llm, topology="swarm",
                             scenario=scenario_id)
    assert len(result["attempts"]) == 3 and "selector-2" in llm.prompts, result["reason"]
    rendered = "\n".join(llm.prompts.values())
    for needle in [*FORBIDDEN_PATHS, *_scripted_answers(), *_verdict_labels()]:
        assert needle not in rendered, needle[:80]
