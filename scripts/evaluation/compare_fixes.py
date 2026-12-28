"""Whole new plan against correcting only the broken stages, on saved plans with an SQL error.

Usage: uv run python scripts/evaluation/compare_fixes.py --out <new.jsonl> --plans 10 <review folder> ...

Each way starts from the same broken plan and repeats fix and dry run until the dry run is clean or
the token limit is reached (prompt and reply tokens, as a review counts them; no fix starts past
it). Needs MIGPROTO_LLM_*, MIGPROTO_DRY_RUN_FACTS=1 and MIGPROTO_DRY_RUN_RACE=1. Clean is not PASS.
"""

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from migproto import evals, runner_api  # noqa: E402
from migproto.agents.client.budget import ReviewBudget  # noqa: E402
from migproto.agents.client.llm import LLM, LLMError  # noqa: E402
from migproto.agents.prompts import facts, roles  # noqa: E402
from migproto.agents.repair import patch  # noqa: E402

WAYS = {"whole plan": 8192, "patch": 8192, "patch, short thinking": 2048}


def broken_plans(reviews: list[Path], n: int) -> list[dict]:
    """Round-1 first drafts of the swarm that stop on an SQL error, taken in turn per review."""
    per = []
    for review in reviews:
        found = []
        for path in sorted((review / "agents").glob("swarm-1-*.json")):
            saved = json.loads(path.read_text())
            if saved["dry_run"].get("first_error"):
                found.append({"id": f"{review.name}/{path.stem}", "plan": saved["plan"]})
        per.append(found)
    out = []
    while len(out) < n and any(per):
        out += [group.pop(0) for group in per if group]
    return out[:n]


def place(plan: dict, report: dict) -> int:
    """How many stages ran before the first error; all of them when there was none."""
    first = report.get("first_error")
    ids = [s["id"] for s in plan["stages"]]
    return len(ids) if not first else ids.index(first["stage"]) if first["stage"] in ids else 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reviews", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--plans", type=int, default=10)
    p.add_argument("--tokens", type=int, default=60_000)
    p.add_argument("--at-once", type=int, default=6)
    p.add_argument("--urls", required=True, help="comma-separated url=keyfile")
    a = p.parse_args()
    if a.out.exists():
        sys.exit(f"refusing to overwrite {a.out}")
    if not (os.environ.get("MIGPROTO_DRY_RUN_FACTS") and os.environ.get("MIGPROTO_DRY_RUN_RACE")):
        sys.exit("set MIGPROTO_DRY_RUN_FACTS=1 and MIGPROTO_DRY_RUN_RACE=1")
    servers = [u.split("=", 1) for u in a.urls.split(",")]
    about = facts.for_scenario("merge-duplicates", roles.SEARCH_ROOTS)
    rules, dry_slots, lock = facts.plan_validator(about), threading.Semaphore(2), threading.Lock()

    def dry_run(plan: dict) -> dict:
        with dry_slots:
            return runner_api.dry_run("merge-duplicates", facts.runner_plan(plan))

    def one(job) -> None:
        i, case, way = job
        url, key = servers[i % len(servers)]
        llm = LLM(base_url=url, api_key=Path(key).read_text().strip(),
                  budget=ReviewBudget(max_model_calls=100, max_total_tokens=a.tokens,
                                      max_wall_seconds=3600))
        llm.thinking_budget = WAYS[way]
        plan, t0 = case["plan"], time.time()
        report = dry_run(plan)
        start, trail, steps, replies = place(plan, report), [], 0, []
        while report.get("first_error") and llm.budget.total_tokens < a.tokens:
            steps += 1
            try:
                if way == "whole plan":
                    new = roles.plan("llm", llm, {}, replies, preflight=report, previous=plan,
                                     scenario=case["scenario"], contract=about.contract,
                                     validator=rules, schema=roles.plan_schema(about.variants),
                                     code=[])
                else:
                    new = llm.chat_json(patch.SYSTEM, patch.prompt(
                        case["scenario"], about.contract, plan, report), replies,
                        validator=patch.validator(plan, rules), response_schema=patch.schema(plan))
            except LLMError as exc:
                trail.append({"unusable": str(exc)[:200]})
                if llm.budget.total_tokens >= a.tokens:
                    break
                continue
            except Exception as exc:   # the token or time limit
                trail.append({"stopped": str(exc)[:200]})
                break
            plan, report = new, dry_run(new)
            trail.append({"stages_ok": place(plan, report), "of": len(plan["stages"]),
                          "error": (report.get("first_error") or {}).get("error", "")[:200]})
        row = {"id": case["id"], "way": way, "start_ok": start, "steps": steps,
               "runs_through": not report.get("first_error"),
               "clean": not evals.dry_run_problems(report), "tokens": llm.budget.total_tokens,
               "calls": llm.budget.model_calls, "seconds": round(time.time() - t0),
               "problems_left": evals.dry_run_problems(report)[:3], "trail": trail, "plan": plan,
               "replies": [{"in": (r["usage"] or {}).get("prompt_tokens"),
                            "out": (r["usage"] or {}).get("completion_tokens"),
                            "outcome": evals.outcome(r), "error": (r["error"] or "")[:200]}
                           for r in replies]}
        with lock, a.out.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    cases = broken_plans(a.reviews, a.plans)
    texts = {}
    for case in cases:   # the same instructions the review gave, up to the contract
        run = next(r for r in a.reviews if r.name == case["id"].split("/")[0])
        if run not in texts:
            first = json.loads(next(iter(sorted((run / "agents").glob(
                "transcript-planner-1-*.json")))).read_text())[0]["messages"][-1]["content"]
            texts[run] = first.split(about.contract)[0].rstrip("\n")
        case["scenario"] = texts[run]
    jobs = [(i, c, w) for i, (c, w) in enumerate((c, w) for c in cases for w in WAYS)]
    with ThreadPoolExecutor(a.at_once) as pool:
        list(pool.map(one, jobs))


if __name__ == "__main__":
    main()
