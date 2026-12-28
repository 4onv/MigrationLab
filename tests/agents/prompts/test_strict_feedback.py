"""Failed strict checks are explained in the words of the case under review."""

import pytest

from migproto.agents import loop

RULES = {"rename-note": "only the column renamed", "move-columns": "only the two columns moved",
         "merge-duplicates": "one valid unique index"}


@pytest.mark.parametrize("scenario, text", RULES.items())
def test_the_rule_of_this_case_is_named(scenario, text):
    check = {"name": "strict.schema", "observation_id": "o1", "outcome": "fail"}
    out = loop._evidence({"scenario": scenario}, [check])["failed_checks"][0]
    assert text in out["rule"]


def test_every_check_of_the_merge_has_a_rule():
    for name in ("row.8", "schema", "merged", "longest_wait", "app_errors", "lost_writes", "rerun"):
        check = {"name": f"strict.{name}", "outcome": "fail"}
        assert loop._evidence({"scenario": "merge-duplicates"}, [check])["failed_checks"][0]["rule"]
