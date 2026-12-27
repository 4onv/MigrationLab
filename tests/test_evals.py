"""Reading saved reviews and scoring them. Synthetic run folders only."""
import json

import pytest

from migproto import evals

PLAN = {"plan_id": "p1", "stages": []}
OTHER = {"plan_id": "p2", "stages": []}


def call(valid=True, error=None, finish="stop", seconds=10.0, out=100, attempt=0, response="{}"):
    return {"attempt": attempt, "messages": [{"role": "user", "content": "plan it"}],
            "response": response, "reasoning_content": "thinking", "seconds": seconds,
            "usage": {"prompt_tokens": 50, "completion_tokens": out, "total_tokens": 50 + out},
            "finish_reason": finish, "error": error, "schema_valid": valid}


def write(tmp_path, files, events, summary=None, run_id="20261225-000000-agent-loop-llm"):
    run = tmp_path / run_id
    (run / "agents").mkdir(parents=True)
    for name, data in files.items():
        (run / "agents" / name).write_text(json.dumps(data))
    base = {"timestamp": "2026-12-25T10:00:00.000+00:00", "t": 0.0}
    config = {"kind": "agent_config", "model": "qwen3.8-27b", "topology": "solo",
              "scenario": "rename-note", "preflight": True}
    (run / "events.jsonl").write_text(
        "\n".join(json.dumps(base | e) for e in [config, *events]) + "\n")
    if summary:
        (run / "summary.json").write_text(json.dumps(summary))
    return run


def result(n, ok, failed=(), halted=None):
    return {"attempt": n, "plan_id": f"p{n}", "ok": ok, "halted": halted,
            "failed_checks": list(failed)}


@pytest.mark.parametrize("enabled", [None, False, True])
def test_review_preserves_opt_in_settings(tmp_path, enabled):
    run = write(tmp_path, {}, [])
    config_path = run / "events.jsonl"
    config = json.loads(config_path.read_text())
    keys = ("solo_repair_fallback", "dry_run_contract_writes", "dry_run_customer_events", "dry_run_move_locks",
            "dry_run_diagnose")
    if enabled is not None:
        config.update(dict.fromkeys(keys, enabled))
        config_path.write_text(json.dumps(config) + "\n")
    settings = evals.read_review(run)["settings"]
    assert {key: settings[key] for key in keys} == dict.fromkeys(keys, enabled)


def solo_run(tmp_path):
    error = {"first_error": {"stage": "s", "error": 'column "x" does not exist'}, "flags": []}
    return write(tmp_path, {
        "transcript-planner-1.json": [
            call(False, "stage 's', sql[0]: PostgreSQL syntax error: near LIMIT"),
            call() | {"messages": [{"role": "assistant", "content": "{}"}, {
                "role": "user", "content": "The response was invalid (near LIMIT)."}]}],
        "planner-1.json": PLAN,
        "preflight-1.json": error,
        "transcript-planner-1-preflight.json": [call()],
        "planner-1-preflight.json": OTHER,
        "preflight-1-2.json": {"first_error": None, "flags": []},
        "transcript-planner-2.json": [call()],
        "planner-2.json": PLAN,
        "preflight-2.json": {"first_error": None, "flags": []},
    }, [{"kind": "attempt", "name": "attempt 1", "t": 40.0, "plan_id": "p2"},
        {"kind": "attempt_result", "name": "attempt 1", "t": 50.0, "status": "FAIL",
         "failed": ["strict.row.10"]},
        {"kind": "attempt", "name": "attempt 2", "t": 60.0, "plan_id": "p1"},
        {"kind": "attempt_result", "name": "attempt 2", "t": 70.0, "status": "PASS",
         "failed": []}],
        {"verdict": "PASS", "scenario": "rename-note", "topology": "solo",
         "model": "qwen3.8-27b", "elapsed_s": 70.0,
         "attempts": [result(1, False, ["strict.row.10"]), result(2, True)],
         "agent_totals": {"total_tokens": 600, "model_calls": 4}})


def test_every_way_a_call_can_go_wrong_has_one_plain_name():
    kinds = [
        (call(), "ok"),
        (call(False, "stage 's', sql[1]: PostgreSQL syntax error: syntax error at end"),
         "sql_does_not_parse"),
        (call(False, "stage s: sql must be 1..20 non-empty strings"), "over_size_limit"),
        (call(False, "stages must be a list of 1..12"), "over_size_limit"),
        (call(False, r"stage s: statement matches denylist pattern '\bDROP'"),
         "blocked_statement"),
        (call(False, "stage 's', sql[1]: this repeat_until_zero_rows backfill never reaches 0"),
         "endless_backfill"),
        (call(False, "plan must contain exactly one retire_old stage"), "breaks_plan_rule"),
        (call(False, "empty message.content", "length"), "ran_out_of_tokens"),
        (call(False, "Expecting ',' delimiter: line 20", "length"), "ran_out_of_tokens"),
        (call(False, "Expecting ',' delimiter: line 20"), "not_json"),
        (call(False, "request failed: HTTPConnectionPool(...)", None), "server_fault"),
        (call(False, "HTTP 500: Internal server error", None), "server_fault"),
        (call(True, "advisory pre-check not met on the final retry: stage 's'"),
         "ok"),
    ]
    assert [evals.outcome(c) for c, _ in kinds] == [k for _, k in kinds]


def test_a_review_lists_its_calls_in_order_with_the_dry_run_of_each_plan(tmp_path):
    review = evals.read_review(solo_run(tmp_path))
    assert [(c["role"], c["round"], c["step"]) for c in review["calls"]] == [
        ("planner", 1, "plan"), ("planner", 1, "plan"),
        ("planner", 1, "fix after dry run"), ("planner", 2, "plan")]
    assert [c["outcome"] for c in review["calls"]] == ["sql_does_not_parse", "ok", "ok", "ok"]
    # Only the reply that became the plan has a dry run.
    assert [c["dry_run"] and c["dry_run"]["problems"] for c in review["calls"]] == [
        None, ['column "x" does not exist'], [], []]


def test_a_swarm_call_is_matched_to_its_dry_run_by_the_plan(tmp_path):
    run = write(tmp_path, {
        "transcript-planner-1-1.json": [call()], "planner-1-1.json": PLAN,
        "transcript-planner-1-2.json": [call()], "planner-1-2.json": OTHER,
        "transcript-planner-1-2-repair-2.json": [call()], "planner-1-2-repair-2.json": PLAN,
        "swarm-1-1.json": {"planners": [1], "plan": PLAN,
                           "dry_run": {"first_error": None, "flags": ["leftover trigger"]}},
        "swarm-1-2.json": {"planners": [2], "plan": OTHER,
                           "dry_run": {"first_error": None, "flags": []}},
    }, [])
    calls = {(c["planner"], c["step"]): c for c in evals.read_review(run)["calls"]}
    assert calls[1, "plan"]["dry_run"]["problems"] == ["leftover trigger"]
    assert calls[2, "plan"]["dry_run"]["problems"] == []
    assert calls[2, "fix after dry run"]["dry_run"]["problems"] == ["leftover trigger"]


def test_an_unfinished_review_is_unfinished_not_failed(tmp_path):
    review = evals.read_review(write(tmp_path, {"transcript-planner-1.json": [call()]}, []))
    assert review["verdict"] is None
    assert evals.score(review)["passed"] is None


def test_scores_of_a_review(tmp_path):
    got = evals.score(evals.read_review(solo_run(tmp_path)))
    assert got["passed"] is True
    assert got["first_plan_passed"] is False
    assert got["plans_run"] == 2
    assert got["usable_first_replies"] == 2 / 3   # 3 requests, one needed a second reply
    assert got["clean_first_plans"] == 0.0        # round 1's plan, before any fix
    assert got["dry_run_missed"] == 1             # plan 1 ran clean, then failed the runner
    assert got["server_faults"] == 0
    assert got["ran_out_of_tokens"] == 0


def test_server_faults_are_not_held_against_the_model(tmp_path):
    run = write(tmp_path, {"transcript-planner-1.json": [
        call(False, "HTTP 500: x", None), call()], "planner-1.json": PLAN}, [])
    got = evals.score(evals.read_review(run))
    assert got["server_faults"] == 1
    assert got["usable_first_replies"] == 1.0


def test_unknown_stays_unknown(tmp_path):
    got = evals.score(evals.read_review(write(tmp_path, {}, [])))
    assert got["usable_first_replies"] is None
    assert got["clean_first_plans"] is None
    assert got["dry_run_missed"] is None


def test_runner_failures_get_plain_names():
    assert evals.failure_kinds(["stage.backfill.executes", "strict.rerun", "strict.row.4",
                                "strict.row.5", "case.old_smoke", "x.preservation.note",
                                "strict.lost_writes", "strict.longest_wait",
                                "stage.drop.preconditions", "retirement_gate"]) == [
        "SQL failed while running", "Stage is not safe to run twice",
        "A customer ended with wrong data", "An app operation failed",
        "Data not copied or not kept", "A customer's write was lost",
        "Customers waited too long", "Removed something too early"]
