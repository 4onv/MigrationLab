"""Score the Phase 9 frozen-draft pairs from saved review folders. Offline: no model, no database.

Usage (one --pair per frozen draft; write - for a review that has no run folder):
  uv run python scripts/evaluation/score_phase9.py \\
      --pair runs/20261227-003848-agent-loop-llm runs/<A review> runs/<B review> \\
      --pair runs/20261227-003854-agent-loop-llm runs/<A review> runs/<B review> \\
      --pair runs/20261227-003851-agent-loop-llm runs/<A review> runs/<B review> \\
      --pair runs/20261227-003900-agent-loop-llm runs/<A review> runs/<B review> \\
      [--cells runs/phase9-live] [--saleor <output of scripts/evaluation/saleor_judge.py>]

--cells holds the driver's cell folders. Every review needs its live replay.json from there.

Prints a JSON report. Exit code: 0 advance, 1 do not advance, 2 blocked or bad arguments.
The rule is preregistered in research/decisions/phase9-fixed-draft-pairs.md. Unknown stays null, and any
missing or contradictory evidence blocks the decision. Evaluation side only: never show the
output to agents. It never decides a runner verdict.
"""

import argparse
import copy
import json
import statistics
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "arc")]

import phase9 as driver  # noqa: E402
from migproto.agents.prompts import facts, roles  # noqa: E402
from migproto.agents.repair import sql_retry  # noqa: E402
from migproto.agents.client.budget import usage_details  # noqa: E402
from migproto.agents.client.llm import VALIDATION_RETRIES, parse_json  # noqa: E402

# Frozen draft (Phase 5 run, planner-1, first reply): scenario and recorded total tokens.
SELECTED = {
    "20261227-003848-agent-loop-llm": ("merge-duplicates", 16419),
    "20261227-003854-agent-loop-llm": ("merge-duplicates", 15346),
    "20261227-003851-agent-loop-llm": ("move-columns", 13482),
    "20261227-003900-agent-loop-llm": ("merge-duplicates", 14660),
}
LAUNCH_ORDER = ("AB", "BA", "BA", "AB")   # across SELECTED, in that order
OPENING = "planner-1"
OPENING_CALLS = VALIDATION_RETRIES + 1    # the frozen reply plus the retries
BUDGET = {"max_revisions": 1, "max_model_calls": 5, "max_total_tokens": 110_000,
          "max_wall_seconds": 2100}
# What agent_config must record in both arms. solo_sql_retry is the one difference.
SETTINGS = {
    "source": "llm", "topology": "solo", "model": "qwen3.8-27b",
    "revision": "Qwen/Qwen3.8-27B-FP8@c3a462cc3d38cf351f3b26cbd763469eeb74ef81",
    "serving_backend": "vllm", "serving_version": "0.27.1",
    "serving_flags": (
        "--served-model-name qwen3.8-27b --host 127.0.0.1 --port 8000 --max-model-len 131072 "
        "--max-num-seqs 32 --gpu-memory-utilization 0.90 --reasoning-parser qwen3 "
        "--enable-prefix-caching --enable-prompt-tokens-details --language-model-only "
        '--speculative-config {"method":"mtp","num_speculative_tokens":5}'),
    "prefix_caching": True, "reasoning_parser": "qwen3",
    "temperature": 1.0, "top_p": 0.95, "reasoning_enabled": True, "force_nonempty_content": True,
    "thinking_token_budget": 8192, "max_completion_tokens": 16384, "request_timeout_s": 600,
    "compact_retries": False, "history_compaction": None,
    "solo_repair_fallback": False, "solo_failure_context": False,
    "dry_run_contract_writes": False, "dry_run_customer_events": False,
    "dry_run_move_locks": False, "dry_run_diagnose": False,
    "dry_run_facts": True, "dry_run_race": True, "dry_run_all_errors": True,
    "dry_run_inserts": True, "dry_run_fixes": 2, "preflight": True,
    "strict_rows": 100_000, "schema_profile": True, "state_goal": True, "repeat_notice": True,
    "repair_stage_ids": True, "revision_base": "best", "stall_stop": 0,
}
EXIT_CODES = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 1, "ERROR": 2}
# Limits that may end a review after the opening. A request cut off in flight is a fault instead.
CLEAN_LIMITS = ("model-call budget exhausted", "token budget exhausted",
                "wall-time budget exhausted")


def _load(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _usage(record: dict) -> dict | None:
    """Reported tokens of one call; None when missing or inconsistent, never zero."""
    usage = record.get("usage")
    if not isinstance(usage, dict):
        return None
    prompt, completion, total = (usage.get(k) for k in (
        "prompt_tokens", "completion_tokens", "total_tokens"))
    if any(type(n) is not int or n < 0 for n in (prompt, completion, total)):
        return None
    if not prompt or prompt + completion != total:
        return None
    return {"prompt": prompt, "completion": completion, "total": total,
            "cached": usage_details(usage)[0]}


@dataclass
class Source:
    """One selected Phase 5 draft, checked against its own run folder."""
    run_id: str
    scenario: str
    frozen: dict           # the recorded first opening reply
    later: list[dict]      # the source's own retries: history, never a live control
    draft: dict
    error: Exception
    schema: dict
    request: dict
    transcript_sha256: str

    def fingerprint(self) -> dict:
        """What the driver must have recorded for this draft, derived here from the source run."""
        return {"reply_sha256": driver._sha(self.frozen["response"]),
                "messages_sha256": driver._sha(self.frozen["messages"]),
                "transcript_sha256": self.transcript_sha256,
                "request_sha256": driver._sha(self.request),
                "schema_sha256": driver._sha(self.schema), "code_sha256": driver.code_sha256()}

    def validate(self, plan: dict) -> dict:
        """The controller's opening validator, including every pre-check."""
        sfacts = facts.for_scenario(self.scenario, roles.SEARCH_ROOTS)
        return facts.plan_validator(sfacts, lambda changes: None)(plan)

    def retry(self):
        """The controller's own one-statement repair for this draft."""
        sfacts = facts.for_scenario(self.scenario, roles.SEARCH_ROOTS)
        return sql_retry.for_plan(copy.deepcopy(self.draft), self.error,
                                  facts.plan_validator(sfacts), self.schema)


def load_source(run: Path) -> Source:
    run_id = run.resolve().name
    if run_id not in SELECTED:
        raise ValueError(f"{run_id} is not one of the four selected Phase 5 drafts")
    scenario, tokens = SELECTED[run_id]
    summary = _load(run / "summary.json")
    transcript = run / "agents" / f"transcript-{OPENING}.json"
    records, request = _load(transcript), _load(run / "agents" / "review-request.json")
    if not isinstance(request, dict):
        raise ValueError(f"{run_id}: the review request is missing")
    if (not isinstance(summary, dict) or summary.get("run_id") != run_id
            or summary.get("scenario") != scenario):
        raise ValueError(f"{run_id}: summary.json is missing or names another run or scenario")
    if not isinstance(records, list) or not records:
        raise ValueError(f"{run_id}: the opening transcript is missing")
    frozen = records[0]
    if (_usage(frozen) or {}).get("total") != tokens or frozen.get("finish_reason") != "stop":
        raise ValueError(f"{run_id}: the first reply is not the preregistered one")
    draft = parse_json(frozen["response"])
    sfacts = facts.for_scenario(scenario, roles.SEARCH_ROOTS)
    source = Source(run_id, scenario, frozen, records[1:], draft, ValueError("no error"),
                    roles.plan_schema(sfacts.variants), request,
                    driver._sha(transcript.read_bytes()))
    try:
        source.validate(copy.deepcopy(draft))
    except ValueError as exc:
        source.error = exc
    if source.retry() is None:
        raise ValueError(f"{run_id}: the draft is not eligible for the one-statement retry")
    return source


def _same_reply(record: dict, frozen: dict) -> bool:
    keys = ("attempt", "messages", "response", "finish_reason", "error", "schema_valid")
    return (all(record.get(k) == frozen.get(k) for k in keys)
            and _usage(record) == _usage(frozen))


def _replays(record: dict, plan, source: Source) -> bool:
    """Does the accepted reply still give the recorded plan and pass every guard?"""
    try:
        if "sql_retry" in record:
            return source.retry().validate(json.loads(record["response"])) == plan
        return source.validate(parse_json(record["response"])) == plan
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def score_opening(records: list[dict], plan, arm: str, source: Source,
                  problems: list[str]) -> dict:
    """The opening request after the frozen reply: strict validity and tokens spent."""
    out = dict.fromkeys(("complete", "valid", "tokens", "new_calls", "cutoffs", "seconds",
                         "errors"))
    if not records or not _same_reply(records[0], source.frozen):
        problems.append("the first opening reply is missing or is not the source's frozen reply")
        return out
    if ([r.get("attempt") for r in records] != list(range(len(records)))
            or len(records) > OPENING_CALLS):
        problems.append("the opening transcript is not one request with its retries")
        return out
    new, last = records[1:], records[-1]
    used = [_usage(r) for r in new]
    accepted = last.get("schema_valid") is True
    out.update(
        new_calls=len(new), cutoffs=sum(r.get("finish_reason") == "length" for r in new),
        seconds=round(sum(r.get("seconds") or 0 for r in new), 3),
        errors=[r.get("error") for r in new],
        tokens=sum(u["total"] for u in used) if new and all(used) else None,
        complete=bool(new) and (plan is not None if accepted else len(records) == OPENING_CALLS))
    if not out["complete"]:
        problems.append("the opening request stopped before a plan or its last allowed retry")
    if any(r.get("response") and r["response"] == old.get("response")
           for r in new for old in source.later):
        problems.append("a new reply repeats the source run's historical retry")

    repairs = [i for i, r in enumerate(records) if "sql_retry" in r]
    if repairs != ([1] if arm == "B" and new else []):
        problems.append(f"arm {arm} used the one-statement retry at replies {repairs}")
    elif repairs:
        recorded = records[1]["sql_retry"] or {}
        if any(recorded.get(k) != v for k, v in source.retry().metadata.items()):
            problems.append("the one-statement retry targeted another draft or statement")

    if out["complete"]:
        # An advisory pre-check failure on the last retry is accepted by the controller with
        # schema_valid true and an error note. That is not a valid repair here.
        out["valid"] = accepted and last.get("error") is None
        if out["valid"] and not _replays(last, plan, source):
            problems.append("the accepted plan does not replay from its recorded reply")
            out["valid"] = None
    return out


def _events(run: Path, problems: list[str]) -> list[dict]:
    try:
        return [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()]
    except (OSError, ValueError):
        problems.append("events.jsonl is missing or unreadable")
        return []


def _transcripts(run: Path, problems: list[str]) -> dict[str, list[dict]]:
    out = {}
    for path in sorted((run / "agents").glob("transcript-*.json")):
        records = _load(path)
        if isinstance(records, list) and all(isinstance(r, dict) for r in records):
            out[path.stem.removeprefix("transcript-")] = records
        else:
            problems.append(f"{path.name} is unreadable")
    return out


def _check_config(config: dict, arm: str, source: Source, problems: list[str]) -> None:
    want = SETTINGS | {"solo_sql_retry": arm == "B", "scenario": source.scenario}
    budget = config.get("budget") or {}
    for found, expected in ((config, want), (budget, BUDGET)):
        for key, value in expected.items():
            if key not in found:
                problems.append(f"setting {key} was not recorded")
            elif found[key] != value:
                problems.append(f"setting {key} is {found[key]!r}, expected {value!r}")


def _check_totals(calls: list[tuple], totals: dict, problems: list[str]) -> None:
    """Every call must be metered and the review's own totals must agree with the calls."""
    for name, n, record in calls:
        if (record.get("error") or "").startswith(("request failed", "HTTP ")):
            problems.append(f"{name} reply {n}: the request failed ({record['error'][:120]})")
        elif _usage(record) is None:
            problems.append(f"{name} reply {n}: token usage is missing or inconsistent")
    used = [_usage(r) for _, _, r in calls]
    if all(used):
        want = {"model_calls": len(calls), "unmetered_calls": 0,
                **{f"{k}_tokens": sum(u[k] for u in used)
                   for k in ("prompt", "completion", "total")}}
        wrong = [k for k, v in want.items() if totals.get(k) != v]
        if wrong:
            problems.append(f"the summary disagrees with the transcripts on {', '.join(wrong)}")


def _time(value) -> datetime | None:
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else None


def _check_calls(sidecar: dict, transcripts: dict, arm: str, source: Source,
                 problems: list[str]) -> None:
    """One replayed opening, then only fresh calls, each matching one recorded reply."""
    calls = sidecar.get("calls") or []
    if [c.get("provenance") for c in calls] != ["frozen"] + ["live"] * (len(calls) - 1):
        problems.append("the driver's calls are not one replayed reply followed by fresh calls")
        return
    if len(calls) < 2:
        problems.append("the driver sent no fresh call")
        return
    if calls[0].get("usage") != source.frozen["usage"]:
        problems.append("the driver charged other usage for the replayed reply")
    if calls[1].get("schema") != ("solo_sql_repair" if arm == "B" else "migration_plan"):
        problems.append(f"the driver's first fresh call is not arm {arm}'s retry")

    def key(messages_sha256, usage):   # missing usage stays None here; _check_totals reports it
        return messages_sha256, json.dumps(usage, sort_keys=True)

    sent = Counter(key(c.get("messages_sha256"), c.get("usage")) for c in calls)
    recorded = Counter(key(driver._sha(r.get("messages")), r.get("usage"))
                       for rs in transcripts.values() for r in rs)
    if sent != recorded:
        problems.append("the driver's calls do not match the recorded replies")


def _check_launch(launch: dict, arm: str, created, problems: list[str]) -> None:
    settings = launch.get("settings") or {}
    want = driver.COMMON | {"MIGPROTO_SOLO_SQL_RETRY": str(int(arm == "B"))}
    if wrong := sorted(k for k, v in want.items() if settings.get(k) != v):
        problems.append(f"the driver launched with other settings: {', '.join(wrong)}")
    times = [_time(t) for t in (launch.get("started_at"), created, launch.get("finished_at"))]
    if None in times or times != sorted(times):
        problems.append("the launch, configuration and finish times are missing or out of order")


def check_driver(run: Path, events: list[dict], transcripts: dict, verdict, cells: Path, arm: str,
                 source: Source, problems: list[str]) -> dict | None:
    """The driver's own record of this review: it must be this cell's live replay, without faults.
    Returns what the eight reviews are compared on, or None without a record."""
    source_id = source.run_id.split("-")[1]
    n = driver.CELLS.index((arm, source_id)) + 1
    cell, run_id = driver.cell_name(n), run.resolve().name
    sidecar = _load(cells / cell / "replay.json")
    if not isinstance(sidecar, dict):
        problems.append(f"the driver record {cell}/replay.json is missing or unreadable")
        return None
    if sidecar.get("mode") != "live":
        problems.append(f"the driver record is {sidecar.get('mode')!r}, not live")
    if sidecar.get("refused") is not None:
        problems.append("the driver refused a request in this review")
    if verdict in EXIT_CODES and sidecar.get("exit_code") != EXIT_CODES[verdict]:
        problems.append("the driver's exit code is missing or contradicts the verdict")
    want = {"cell": cell, "arm": arm, "source_run": source.run_id, "source_reply": 0, "run": run_id}
    if wrong := [k for k, v in want.items() if sidecar.get(k) != v]:
        problems.append(f"the driver record names another {', '.join(wrong)}")
    recorded = sidecar.get("fingerprint") or {}
    if wrong := [k for k, v in source.fingerprint().items() if recorded.get(k) != v]:
        problems.append(f"the driver's fingerprint differs on {', '.join(wrong)}")
    request = _load(run / "agents" / "review-request.json")
    if request != source.request | {"request_id": f"phase9-{arm}-{source_id}"}:
        problems.append("the review ran another request than this cell's")

    played = [e for e in events if e.get("kind") == "frozen_opening"]
    want = {"provenance": "replay", "run_id": run_id, "source_run": source.run_id, "arm": arm,
            "reply_sha256": driver._sha(source.frozen["response"]), "usage": source.frozen["usage"]}
    if len(played) != 1 or any(played[0].get(k) != v for k, v in want.items()):
        problems.append("events.jsonl does not record exactly this draft's frozen_opening")

    _check_calls(sidecar, transcripts, arm, source, problems)
    if sidecar.get("opening_prompt_count") != "checked":
        problems.append("the server did not confirm the opening prompt's token count")
    faults = sidecar.get("faults")
    if faults != []:
        problems.append(f"the driver recorded request faults: {faults}" if faults else
                        "the driver recorded no fault list")
    launch = sidecar.get("launch") or {}
    created = next((e.get("timestamp") for e in events if e.get("kind") == "agent_config"), None)
    _check_launch(launch, arm, created, problems)
    return {"n": n, "cell": cell, **driver.shared(sidecar),
            **{k: launch.get(k) for k in ("started_at", "finished_at", "scorer_sha256")}}


def check_batch(pairs: list[dict]) -> list[str]:
    """What no single review can show: one setup, the fixed order and the configured concurrency.
    Reviews without a record already block the decision."""
    cells = sorted((p[arm]["driver"] for p in pairs for arm in "AB" if p[arm]["driver"]),
                   key=lambda c: c["n"])
    out = []
    for key in driver.SHARED:
        values = {json.dumps(c[key]) for c in cells}
        if "null" in values or len(values) > 1:
            out.append(f"the reviews do not all record the same {key}")
    spans = [(_time(c["started_at"]), _time(c["finished_at"])) for c in cells]
    if any(None in span for span in spans):
        return out   # already reported for that review
    starts = [start for start, _ in spans]
    if any(a >= b for a, b in zip(starts, starts[1:])):
        out.append("the reviews were not launched in the preregistered order")
    limit = min((c["concurrency"] for c in cells if type(c["concurrency"]) is int), default=0)
    most = max((sum(a <= start < b for a, b in spans) for start in starts), default=0)
    if most > limit:
        out.append(f"{most} reviews overlapped, above the configured concurrency of {limit}")
    return out


def _saleor(verdict, row: dict | None) -> tuple[str, bool | None]:
    """(Saleor result, joint pass). Saleor's tests run only on strict runner passes."""
    if verdict != "PASS":
        return "not run (no strict pass)", False if verdict in ("FAIL", "INCOMPLETE",
                                                                "ERROR") else None
    result = (row or {}).get("saleor")
    result = result.get("verdict") if isinstance(result, dict) else None
    if result is None or row.get("runner_verdict") != "PASS":
        return "unknown", None
    return result, {"pass": True, "fail": False}.get(result)


def score_review(run: Path | None, arm: str, source: Source, saleor: dict, cells: Path) -> dict:
    problems: list[str] = []
    out = {"arm": arm, "run_id": run.resolve().name if run else None, "started": None,
           "server": None, "problems": problems, "driver": None, "opening": None, "review": None}
    if run is None or not run.is_dir():
        problems.append("the review has no run folder")
        return out
    events, transcripts = _events(run, problems), _transcripts(run, problems)
    summary = _load(run / "summary.json")
    if not isinstance(summary, dict):
        problems.append("summary.json is missing or unreadable")
        summary = {}
    config = next((e for e in events if e.get("kind") == "agent_config"), {})
    if {config.get("run_id"), summary.get("run_id")} != {out["run_id"]}:
        problems.append("the folder name, agent_config and summary do not name the same run")
    _check_config(config, arm, source, problems)
    out["started"] = config.get("timestamp")
    out["server"] = [config.get(k) for k in ("base_url", "hardware", "driver")]

    records = transcripts.get(OPENING) or []
    out["opening"] = opening = score_opening(
        records, _load(run / "agents" / f"{OPENING}.json"), arm, source, problems)

    calls = [(name, n, r) for name, rs in transcripts.items() for n, r in enumerate(rs, 1)]
    totals = summary.get("agent_totals") or {}
    _check_totals(calls, totals, problems)
    verdict = summary.get("verdict")
    accepted = bool(records) and records[-1].get("schema_valid") is True
    if verdict not in ("PASS", "FAIL", "INCOMPLETE", "ERROR"):
        problems.append("the review has no final verdict")
    elif verdict == "ERROR" and (accepted or not opening["complete"]):
        # Three unusable replies also end in ERROR. That is an outcome, not a fault.
        problems.append("the review ended in ERROR for a reason other than invalid replies")
    elif verdict in ("PASS", "FAIL") and not accepted:
        problems.append(f"the review ended in {verdict} without an accepted opening plan")
    elif verdict == "INCOMPLETE" and not str(totals.get("exhausted_reason")).startswith(CLEAN_LIMITS):
        problems.append("the review is INCOMPLETE without a recorded call, token or time limit")
    out["driver"] = check_driver(run, events, transcripts, verdict, cells, arm, source, problems)

    judged, joint = _saleor(verdict, saleor.get(out["run_id"]))
    cached = (totals.get("cached_prompt_tokens")
              if totals.get("cached_reported_calls") == totals.get("model_calls") else None)
    out["review"] = {
        "runner_verdict": verdict, "saleor": judged, "joint_pass": joint,
        "reason": summary.get("reason") or summary.get("error"),
        "attempts": [{k: a.get(k) for k in ("attempt", "plan_id", "ok", "halted",
                                            "failed_checks")}
                     for a in summary.get("attempts") or []],
        "outcome_counts": summary.get("outcome_counts"),
        "model_calls": totals.get("model_calls"), "prompt_tokens": totals.get("prompt_tokens"),
        "cached_prompt_tokens": cached, "completion_tokens": totals.get("completion_tokens"),
        "total_tokens": totals.get("total_tokens"), "wall_seconds": totals.get("wall_seconds"),
        "model_seconds": totals.get("model_seconds"),
        "exhausted_reason": totals.get("exhausted_reason"),
        "cutoffs": sum(r.get("finish_reason") == "length" for _, _, r in calls),
        "reply_errors": [{"request": name, "reply": n, "error": r["error"]}
                         for name, n, r in calls if r.get("error")],
        # Opportunities are complete replies with a SQL syntax error, eligible or not.
        "sql_syntax_failures": sum("PostgreSQL syntax error" in (r.get("error") or "")
                                   and r.get("finish_reason") != "length" for _, _, r in calls),
        "sql_retries": [{"request": name, "reply": n, "accepted": r.get("schema_valid") is True}
                        for name, n, r in calls if "sql_retry" in r],
        "dry_runs": [{k: e.get(k) for k in ("attempt", "plan_id", "first_error", "problems")}
                     for e in events if e.get("kind") == "tool" and e.get("name") == "preflight"],
    }
    return out


def score_pair(source: Source, a: Path | None, b: Path | None, saleor: dict, cells: Path) -> dict:
    arms = {arm: score_review(run, arm, source, saleor, cells)
            for arm, run in (("A", a), ("B", b))}
    one, two = arms["A"]["opening"], arms["B"]["opening"]
    usable = not arms["A"]["problems"] and not arms["B"]["problems"]
    change = delta = None
    if usable:
        delta = two["tokens"] - one["tokens"]
        change = {(False, True): "gained", (True, False): "lost"}.get(
            (one["valid"], two["valid"]), "same")
    return {"source": source.run_id, "scenario": source.scenario,
            "frozen_tokens": _usage(source.frozen)["total"],
            "historical_frozen_seconds": source.frozen.get("seconds"),
            "usable": usable, "validity_change": change, "opening_token_delta_b_minus_a": delta,
            **arms}


def decide(pairs: list[dict]) -> dict:
    blockers = [f"no pair was given for {s}" for s in SELECTED
                if s not in {p["source"] for p in pairs}]
    blockers += [f"{p['source']} {arm}: {text}" for p in pairs for arm in "AB"
                 for text in p[arm]["problems"]]
    blockers += check_batch(pairs)
    if blockers:
        return {"decision": "blocked", "blockers": blockers, "criteria": None,
                "median_opening_token_delta": None}
    changes = [p["validity_change"] for p in pairs]
    median = statistics.median(p["opening_token_delta_b_minus_a"] for p in pairs)
    criteria = {"no_draft_lost_validity": "lost" not in changes,
                "at_least_one_draft_gained_validity": "gained" in changes,
                "median_token_delta_below_zero": median < 0}
    return {"decision": "advance" if all(criteria.values()) else "do_not_advance",
            "blockers": [], "criteria": criteria, "median_opening_token_delta": median}


def notes(pairs: list[dict]) -> list[str]:
    """Protocol points the saved reviews can only suggest. Check them in the driver's records."""
    out = []
    by_source = {p["source"]: p for p in pairs}
    planned = [(s, arm) for s, order in zip(SELECTED, LAUNCH_ORDER) for arm in order]
    started = [by_source[s][arm]["started"] if s in by_source else None for s, arm in planned]
    if None in started:
        out.append("launch order unknown: a review has no recorded start")
    elif started != sorted(started) or len(set(started)) != len(started):
        out.append("recorded starts do not follow the preregistered launch order")
    servers = {json.dumps(p[arm]["server"]) for p in pairs for arm in "AB" if p[arm]["server"]}
    if len(servers) > 1:
        out.append(f"reviews recorded {len(servers)} different endpoint, GPU or driver values")
    launched = {p[arm]["driver"]["scorer_sha256"] for p in pairs for arm in "AB" if p[arm]["driver"]}
    if launched - {driver._sha(Path(__file__).read_bytes())}:
        out.append("this scorer changed after a review was launched")
    return out


def check_mapping(pairs: list[tuple[Path, Path | None, Path | None]]) -> None:
    sources = [s.resolve().name for s, _, _ in pairs]
    live = [r.resolve().name for _, a, b in pairs for r in (a, b) if r]
    if len(set(sources)) != len(sources):
        raise ValueError("a frozen draft was given twice")
    if len(set(live)) != len(live):
        raise ValueError("a review was given twice")
    if old := set(live) & set(SELECTED):
        raise ValueError(f"historical Phase 5 runs cannot be live reviews: {sorted(old)}")


def report(pairs: list[tuple[Path, Path | None, Path | None]], saleor: dict, cells: Path) -> dict:
    check_mapping(pairs)
    scored = [score_pair(load_source(s), a, b, saleor, cells) for s, a, b in pairs]
    return {"protocol": "research/decisions/phase9-fixed-draft-pairs.md", **decide(scored),
            "notes": notes(scored), "pairs": scored}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pair", action="append", nargs=3, required=True,
                   metavar=("SOURCE", "A_RUN", "B_RUN"))
    p.add_argument("--cells", type=Path, default=driver.RUNS / "phase9-live",
                   help="the driver's cell folders (default: runs/phase9-live)")
    p.add_argument("--saleor", type=Path, help="JSON lines written by scripts/evaluation/saleor_judge.py")
    a = p.parse_args(argv)
    pairs = [(Path(s), *(None if r == "-" else Path(r) for r in runs)) for s, *runs in a.pair]
    try:
        rows = ([json.loads(line) for line in a.saleor.read_text().splitlines()]
                if a.saleor else [])
        result = report(pairs, {r["review"]: r for r in rows if "review" in r}, a.cells)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return {"advance": 0, "do_not_advance": 1}.get(result["decision"], 2)


if __name__ == "__main__":
    sys.exit(main())
