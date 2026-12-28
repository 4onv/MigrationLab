"""Reviews under the strict checks: agents are told the rules, never the answers."""

import json

import pytest

from migproto.runner import staged, strict
from migproto.agents import loop
from migproto.agents.prompts import roles
from migproto.core.runlog import RunLog

from test_prompt_isolation import CapturingLLM


@pytest.fixture
def review(monkeypatch, tmp_path):
    monkeypatch.setattr(roles, "gather_hits", lambda *a, **k: [
        {"ref": "saleor/account/models.py:1", "line": "x", "context": "x = 1"}])
    monkeypatch.setattr(loop.runner_api, "dry_run", lambda *a: {"probes": [], "stages": [], "first_error": None})
    seen = []

    def fake_run(log, plan, tests, provenance, keep_db=False, scenario=None, **strict_args):
        seen.append(strict_args)
        log.check("strict.row.10", False, expected={"note": "SECRET-G"},
                  observed={"note": "SECRET-A"})
        log.check("strict.longest_wait", False, expected={"seconds_at_most": 1.0},
                  observed={"seconds": 5.4, "by": "UPDATE everything"})
        return {"ok": False, "plan_id": plan["plan_id"], "halted": None, "stages": [],
                "failed_checks": [], "recommendation": "reject"}
    monkeypatch.setattr(staged, "run", fake_run)

    def go(topology="solo", scenario="rename-note"):
        llm = CapturingLLM("state_only")
        log = RunLog("t", root=tmp_path)
        result = loop.run_review(log, "llm", llm=llm, topology=topology, scenario=scenario)
        return result, "\n".join(map(str, llm.calls)), seen, log
    return go


@pytest.mark.parametrize("topology", ["solo", "swarm"])
def test_agents_learn_the_rules_and_what_broke_but_no_answers(review, monkeypatch, topology):
    monkeypatch.setattr(loop, "STRICT", True)
    monkeypatch.setattr(loop, "STRICT_ROWS", 1234)
    result, prompts, seen, log = review(topology)
    # The stand-in model always returns the same plan, which the swarm does not execute twice.
    assert len(result["attempts"]) == (2 if topology == "solo" else 1), result["reason"]
    assert seen[0] == {"strict": True, "rows": 1234, "seed": 0}
    assert strict.rules(1234) in prompts and "1,234" in prompts
    assert "UPDATE everything" in prompts and "5.4" in prompts
    assert "SECRET" not in prompts
    config = [json.loads(line) for line in (log.dir / "events.jsonl").read_text().splitlines()
              if '"agent_config"' in line][0]
    assert config["strict_rows"] == 1234


def test_reviews_are_unchanged_without_the_setting(review):
    _, prompts, seen, _ = review()
    assert seen[0] == {} and strict.rules(100_000) not in prompts


def test_a_case_without_strict_checks_is_refused(review, monkeypatch):
    monkeypatch.setattr(loop, "STRICT", True)
    result, _, seen, _ = review(scenario="drop-column")
    assert result["verdict"] == "ERROR" and "strict" in result["reason"] and not seen


def test_the_rules_text_holds_none_of_the_answers():
    text = strict.rules(100_000)
    for row in strict.ROWS:
        for value in (row.start, row.end):
            if isinstance(value, str) and len(value) > 1:
                assert value not in text
    assert text.count("trigger") == 1   # only as an example of what must be removed


def test_every_strict_check_has_feedback():
    for name in [f"strict.row.{r.number}" for r in strict.ROWS] + [
            "strict.schema", "strict.other_data", "strict.longest_wait", "strict.app_errors",
            "strict.lost_writes", "strict.rerun"]:
        shown = strict.feedback({"name": name, "expected": {"x": "ANSWER"}, "observed": {"y": 1}})
        assert shown["rule"] and "ANSWER" not in json.dumps(shown)
