"""Counting what the dry run catches, misses and wrongly flags."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "evaluation"))
from dry_run_accuracy import read_verdicts, tally  # noqa: E402


def test_tally_separates_misses_from_false_alarms_and_unjudged_plans():
    rows = [{"verdict": v, "problems": p} for v, p in
            [("FAIL", 2), ("FAIL", 0), ("PASS", 0), ("PASS", 1), ("TIMEOUT", 0), ("ERROR", 0)]]
    assert tally(rows) == {"bad": 2, "bad_flagged": 1, "bad_missed": 1,
                           "good": 2, "good_flagged": 1, "not_judged": 2}


def test_verdicts_of_two_rounds_of_one_review_are_kept_apart(tmp_path):
    path = tmp_path / "replay.jsonl"
    path.write_text("".join(json.dumps({"review": "r", "round": n, "candidate": 1, "verdict": v}) + "\n"
                            for n, v in [(1, "FAIL"), (2, "PASS")]))
    assert read_verdicts([path]) == {("r", 1, 1): "FAIL", ("r", 2, 1): "PASS"}
