"""Fixing only the stages an error is about. No model, no database."""
import json

import pytest

from migproto.agents.repair import patch

PLAN = {"plan_id": "p", "recommendation": "staged_rollout", "stages": [
    {"id": "a", "kind": "sql", "phase": "expand", "sql": ["SELECT 1", "SELEC 2"]},
    {"id": "d", "kind": "deploy_new", "migration": "state_only"},
    {"id": "c", "kind": "sql", "phase": "contract", "sql": ["SELECT 3"]}]}
REPORT = {"first_error": {"stage": "a", "error": 'syntax error near "SELEC"'}, "flags": [],
          "stages": [], "probes": []}


def test_only_the_named_stages_change():
    new = patch.apply(PLAN, {"why": "typo", "changes": [{"stage": "a", "sql": ["SELECT 1", "SELECT 2"]}]})
    assert new["stages"][0]["sql"] == ["SELECT 1", "SELECT 2"]
    assert new["stages"][1:] == PLAN["stages"][1:]
    assert PLAN["stages"][0]["sql"][1] == "SELEC 2"          # the old plan is untouched
    assert new["revision_notes"] == "typo"


@pytest.mark.parametrize("changes", [
    [], [{"stage": "nope", "sql": ["SELECT 1"]}], [{"stage": "d", "sql": ["SELECT 1"]}],
    [{"stage": "a", "sql": ["SELECT 1", "SELEC 2"]}]])
def test_a_reply_that_changes_nothing_or_no_sql_stage_is_refused(changes):
    with pytest.raises(ValueError):
        patch.apply(PLAN, {"why": "", "changes": changes})


def test_the_reply_can_only_name_sql_stages():
    schema = patch.schema(PLAN)["schema"]
    assert schema["properties"]["changes"]["items"]["properties"]["stage"]["enum"] == ["a", "c"]


def test_the_prompt_shows_the_plan_and_the_error_first():
    text = patch.prompt("SCENARIO", "CONTRACT", PLAN, REPORT)
    assert text.startswith("SCENARIO\nCONTRACT")
    assert "SELEC 2" in text and json.dumps(REPORT["first_error"]["error"]) in text


def test_the_patched_plan_must_keep_every_plan_rule():
    def rules(plan):
        if len(plan["stages"][0]["sql"]) > 1:
            raise ValueError("too long")
        return plan
    check = patch.validator(PLAN, rules)
    with pytest.raises(ValueError, match="too long"):
        check({"why": "", "changes": [{"stage": "a", "sql": ["X", "Y"]}]})
    assert check({"why": "", "changes": [{"stage": "a", "sql": ["X"]}]})["stages"][0]["sql"] == ["X"]
