"""Read saved agent reviews and score them, for people. Never decides a verdict.

A review folder already holds every model call (`agents/transcript-*.json`), every dry run and
every runner result. This puts them in one structure and derives scores from them. Nothing here
is shown to agents, and nothing here writes into a review folder.

Unknown stays unknown: a score that the saved files cannot answer is None.
"""

import datetime as dt
import json
import re
from pathlib import Path

OUTCOMES = {   # one plain name for each way a reply can turn out
    "ok": "Usable plan",
    "context_request": "Asked for context",   # valid, but not a plan
    "sql_does_not_parse": "SQL does not parse",
    "over_size_limit": "Over the size limit",
    "breaks_plan_rule": "Breaks a plan rule",
    "blocked_statement": "Blocked statement",
    "endless_backfill": "Backfill never ends",
    "ran_out_of_tokens": "Ran out of tokens",
    "not_json": "Not valid JSON",
    "server_fault": "Server fault",
}
SCORES = {   # name: (what it asks, "higher"/"lower" is better, or None)
    "passed": ("Did the runner pass the final plan?", "higher"),
    "first_plan_passed": ("Did the first plan the runner executed pass?", "higher"),
    "plans_run": ("How many plans the runner executed", "lower"),
    "usable_first_replies": ("Share of requests whose first reply was a usable plan", "higher"),
    "context_lookups": ("Failure-context lookups the runner answered (unknown when not enabled)",
                        None),
    "clean_first_plans": ("Share of first-round plans with a clean dry run, before any fix",
                          "higher"),
    "dry_run_missed": ("Executed plans with a clean dry run that the runner then failed",
                       "lower"),
    "ran_out_of_tokens": ("Replies cut off by the token limit", "lower"),
    "server_faults": ("Calls lost to the server, not the model", "lower"),
    "total_tokens": ("Tokens used", "lower"),
    "minutes": ("Minutes from start to verdict", "lower"),
}
ROLE = re.compile(r"(?P<role>[a-z]+)(?:-(?P<round>\d+))?(?:-(?P<planner>\d+))?"
                  r"(?P<fix>-(?:preflight|repair)(?:-(?P<nth>\d+))?)?$")


def outcome(call: dict) -> str:
    """Why this reply was or was not usable. Server faults are kept apart from the model's."""
    if call.get("schema_valid"):
        return "context_request" if call.get("context_request") else "ok"
    error = call.get("error") or ""
    if error.startswith(("request failed", "HTTP ")):
        return "server_fault"
    if call.get("finish_reason") == "length":
        return "ran_out_of_tokens"
    for text, name in (("syntax error", "sql_does_not_parse"),
                       ("must be 1..", "over_size_limit"), ("list of 1..", "over_size_limit"),
                       ("denylist", "blocked_statement"),
                       ("never reaches 0", "endless_backfill"),
                       ("delimiter", "not_json"), ("Expecting", "not_json"),
                       ("Unterminated", "not_json"), ("Extra data", "not_json")):
        if text in error:
            return name
    return "breaks_plan_rule"


def dry_run_problems(report: dict) -> list[str]:
    first = report.get("first_error")
    out = [first["error"] if isinstance(first, dict) else str(first)] if first else []
    return out + [f if isinstance(f, str) else json.dumps(f) for f in report.get("flags") or []]


def _json(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def _dry_run(agents: Path, name: str, m: dict) -> dict | None:
    """The dry run of the plan this request ended with."""
    if m["planner"]:   # several planners: identical plans were merged, so match on the plan
        plan = _json(agents / f"{name}.json")
        for path in sorted(agents.glob(f"swarm-{m['round']}-*.json")):
            saved = json.loads(path.read_text())
            if plan is not None and saved["plan"] == plan:
                return saved["dry_run"]
        return None
    # One planner: preflight-1 looks at planner-1, preflight-1-2 at its first fix, and so on.
    nth = 1 if not m["fix"] else int(m["nth"] or 1) + 1
    return _json(agents / f"preflight-{m['round']}{f'-{nth}' if nth > 1 else ''}.json")


def _calls(run: Path) -> list[dict]:
    out, agents = [], run / "agents"
    for path in agents.glob("transcript-*.json"):
        name = path.stem.removeprefix("transcript-")
        m = ROLE.match(name)
        m = m.groupdict() if m else dict.fromkeys(("round", "planner", "fix", "nth")) | {
            "role": name}
        replies = json.loads(path.read_text())
        report = _dry_run(agents, name, m) if m["role"] == "planner" else None
        # The file is written when its last reply arrives. Earlier replies are placed by their
        # length, so their times leave out the short pauses between them.
        end = path.stat().st_mtime
        for i, reply in reversed(list(enumerate(replies))):
            seconds = reply.get("seconds") or 0.0
            usage = reply.get("usage") or {}
            last = i == len(replies) - 1
            out.append({
                "id": f"{name}#{i + 1}", "request": name, "reply": i + 1, "role": m["role"],
                "round": int(m["round"] or 1),
                "planner": int(m["planner"]) if m["planner"] else None,
                "step": "fix after dry run" if m["fix"] else {
                    "planner": "plan", "selector": "choose"}.get(m["role"], m["role"]),
                "start": end - seconds, "end": end, "seconds": seconds,
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "finish_reason": reply.get("finish_reason"), "outcome": outcome(reply),
                "error": reply.get("error") or None,
                "dry_run": {"problems": dry_run_problems(report)}
                if last and report is not None and reply.get("schema_valid") else None,
                "messages": reply.get("messages") or [], "response": reply.get("response") or "",
                "reasoning": reply.get("reasoning_content") or "",
            })
            end -= seconds
    return sorted(out, key=lambda c: (c["start"], c["request"], c["reply"]))


def _time(text: str) -> float:
    return dt.datetime.fromisoformat(text).timestamp()


def _app_id(events: list[dict], summary: dict):
    """The recorded application, None when unknown. Any value other than Saleor wins."""
    found = [e.get("app_id") for e in events if e["kind"] in ("agent_config", "scenario")]
    found = [v for v in (*found, summary.get("app_id")) if v is not None]
    return next((v for v in found if v != "saleor"), found[0] if found else None)


def read_review(run: Path) -> dict:
    events = [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()]
    summary = _json(run / "summary.json") or {}
    config = next((e for e in events if e["kind"] == "agent_config"), {})
    totals = summary.get("agent_totals") or {}
    halted = {a["attempt"]: a.get("halted") for a in summary.get("attempts") or []}
    attempts = []
    for e in events:
        if e["kind"] not in ("attempt", "attempt_result"):
            continue
        n = int(e["name"].split()[-1])
        if e["kind"] == "attempt":
            attempts.append({"attempt": n, "plan_id": e.get("plan_id"), "ok": None,
                             "start": _time(e["timestamp"]), "end": _time(e["timestamp"]),
                             "failed_checks": [], "kinds": [], "halted": halted.get(n)})
        elif attempts and attempts[-1]["attempt"] == n:
            attempts[-1].update(ok=e["status"] == "PASS", end=_time(e["timestamp"]),
                                failed_checks=e.get("failed") or [],
                                kinds=failure_kinds(e.get("failed") or []))
    return {
        "run_id": run.name, "app_id": _app_id(events, summary), "model": config.get("model"),
        "topology": config.get("topology"),
        "scenario": summary.get("scenario") or config.get("scenario") or "rename-note",
        "verdict": summary.get("verdict"), "reason": summary.get("reason"),
        "start": _time(events[0]["timestamp"]), "end": _time(events[-1]["timestamp"]),
        "total_tokens": totals.get("total_tokens"), "elapsed_s": summary.get("elapsed_s"),
        "settings": {k: config.get(k) for k in (
            "thinking_token_budget", "max_completion_tokens", "compact_retries", "history_compaction",
            "swarm_version", "swarm_size", "strict_rows",
            "dry_run_facts", "dry_run_fixes", "dry_run_contract_writes", "dry_run_customer_events", "dry_run_move_locks", "dry_run_diagnose",
            "solo_repair_fallback", "solo_sql_retry",
            "solo_failure_context", "solo_failure_context_version",
            "schema_profile", "state_goal", "repeat_notice",
            "temperature", "serving_version", "serving_flags")},
        "context_lookups": sum(e["kind"] == "tool" and e.get("name") == "inspect_failed_sql"
                               for e in events) if config.get("solo_failure_context") else None,
        "attempts": attempts, "calls": _calls(run),
    }


def _share(values: list[bool]) -> float | None:
    return sum(values) / len(values) if values else None


def score(review: dict) -> dict:
    if review.get("app_id") not in (None, "saleor"):   # None: recorded before app_id existed
        raise ValueError(f"{review.get('run_id')}: application {review['app_id']!r} "
                         "cannot be scored as a Saleor review")
    calls, attempts = review["calls"], review["attempts"]
    ours = [c for c in calls if c["outcome"] != "server_fault"]
    first = {}
    for c in ours:
        if c["outcome"] == "context_request":
            continue
        if c["request"] not in first or c["reply"] < first[c["request"]]["reply"]:
            first[c["request"]] = c
    done = review["verdict"] in ("PASS", "FAIL", "INCOMPLETE")
    usable = [c["outcome"] == "ok" for c in first.values()]
    if done:
        # A lookup with no reply of any kind after it (the budget refused the follow-up) is a
        # request that never got its plan. A server fault after it is still not the model's.
        last = {c["request"]: c for c in sorted(calls, key=lambda c: c["reply"])}
        usable += [False for name, c in last.items()
                   if c["outcome"] == "context_request" and name not in first]
    checked = [c for c in calls if c["dry_run"]]
    ran = [a for a in attempts if a["ok"] is not None]
    missed = None
    if ran and checked:
        missed = 0
        for a in ran:   # a round with a clean plan always runs a clean one
            clean = any(not c["dry_run"]["problems"] for c in checked
                        if c["round"] == a["attempt"])
            missed += clean and not a["ok"]
    return {
        "passed": review["verdict"] == "PASS" if done else None,
        "first_plan_passed": ran[0]["ok"] if ran else None,
        "plans_run": len(ran) if done else None,
        "usable_first_replies": _share(usable),
        "context_lookups": review["context_lookups"],
        "clean_first_plans": _share([not c["dry_run"]["problems"] for c in checked
                                     if c["round"] == 1 and c["step"] == "plan"]),
        "dry_run_missed": missed,
        "ran_out_of_tokens": sum(c["outcome"] == "ran_out_of_tokens" for c in calls),
        "server_faults": len(calls) - len(ours),
        "total_tokens": review["total_tokens"],
        "minutes": round(review["elapsed_s"] / 60, 1) if review["elapsed_s"] else None,
    }


def reviews(root: Path, model: str) -> list[dict]:
    """Every saved Saleor review of `model` that made at least one call, oldest first."""
    out = []
    for path in sorted(root.glob("*-agent-loop-llm*/events.jsonl")):
        head = path.open().readline()
        if f'"model": "{model}"' in head and any(
                (path.parent / "agents").glob("transcript-*.json")):
            review = read_review(path.parent)
            if review["app_id"] in (None, "saleor"):
                out.append(review)
    return out


FAILURES = (
    (".executes", "SQL failed while running"), ("strict.rerun", "Stage is not safe to run twice"),
    ("strict.row.", "A customer ended with wrong data"),
    ("strict.lost_writes", "A customer's write was lost"),
    ("strict.longest_wait", "Customers waited too long"),
    ("retirement_gate", "Removed something too early"),
    (".preconditions", ""),   # refused only because something before it failed
    ("case.", "An app operation failed"),
    (".preservation.", "Data not copied or not kept"), (".moved", "Data not copied or not kept"),
    ("agree", "Data not copied or not kept"), ("strict.leftover", "Something was left behind"),
)


def failure_kinds(checks: list[str]) -> list[str]:
    """Plain names for failed runner checks, each once, in order."""
    out = []
    for check in checks:
        name = next((plain for text, plain in FAILURES if text in check), "Another check failed")
        if name and name not in out:
            out.append(name)
    return out
