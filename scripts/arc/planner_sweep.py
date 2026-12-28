"""Planner calls only, at several thinking limits, saved so the real runner can judge each plan.

Usage (server and tunnel up, MIGPROTO_LLM_* set as for a review):
  .venv/bin/python scripts/arc/planner_sweep.py --out runs/sweep-<ts> --thinking 2048,8192,24576 \\
      --scenarios rename-note,shorten-note --planners 6 --at-once 24
Then: scripts/evaluation/replay_candidates.py --out <file.jsonl> runs/sweep-<ts>/*

Each (scenario, thinking limit) becomes a folder in the layout of a swarm review: one
swarm-1-<n>.json per distinct plan with its dry run, and calls.json with tokens and seconds.
Prompts are those of swarm version 2, round 1. Nothing here is a review verdict.
"""

import argparse
import copy
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MIGPROTO_DRY_RUN_FACTS", "1")
os.environ.setdefault("MIGPROTO_STATE_GOAL", "1")

from migproto import runner_api  # noqa: E402
from migproto.agents import loop  # noqa: E402
from migproto.agents.client.budget import ReviewBudget  # noqa: E402
from migproto.agents.client.llm import LLM  # noqa: E402
from migproto.agents.prompts import facts, roles  # noqa: E402
from migproto.agents.prompts.request import load_review_request, scenario_text  # noqa: E402
from migproto.agents.topologies import swarm  # noqa: E402
from migproto.core.config import WORKTREES  # noqa: E402


def prompt_parts(scenario_id: str) -> dict:
    """The same planner inputs that loop._run_review builds for swarm version 2."""
    review = load_review_request(None, "llm", "swarm", scenario_id)
    sf = facts.for_scenario(scenario_id, roles.SEARCH_ROOTS)
    hits = roles.gather_hits() if sf.is_default else roles.gather_hits(
        WORKTREES[facts.old_version(scenario_id)], pattern=facts.search_regex(sf.search_terms))
    text = scenario_text(review) + runner_api.render_profile(
        runner_api.scenario_profile(scenario_id, review["change"]))
    if loop.STATE_GOAL:
        text = text.rstrip("\n") + "\n" + loop.GOAL
    parts = {"validator": facts.plan_validator(sf, lambda changes: None),
             "schema": roles.plan_schema(sf.variants), "scenario": text, "code": hits}
    if not sf.is_default:
        parts["contract"] = sf.contract
    return parts


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--scenarios", required=True)
    p.add_argument("--thinking", default="2048,8192,24576")
    p.add_argument("--planners", type=int, default=6)
    p.add_argument("--at-once", type=int, default=24)
    a = p.parse_args(argv)
    a.out.mkdir(parents=True)   # refuses to reuse a folder
    parts = {s: prompt_parts(s) for s in a.scenarios.split(",")}
    base = LLM(budget=ReviewBudget(max_model_calls=10**6, max_total_tokens=10**9,
                                   max_wall_seconds=10**6))

    def one(job):
        scenario, limit, i = job
        client, tx, t0 = copy.copy(base), [], time.monotonic()
        client.thinking_budget, client.trace_name = limit, "planner"
        try:
            plan, error = roles.plan("llm", client, None, tx, focus=swarm.focus(i, persist=True),
                                     **parts[scenario]), None
        except Exception as exc:  # noqa: BLE001 - recorded, the sweep goes on
            plan, error = None, str(exc)[:500]
        return {"scenario": scenario, "thinking": limit, "planner": i + 1, "plan": plan,
                "error": error, "seconds": round(time.monotonic() - t0, 1), "calls": [
                    {"usage": c["usage"], "seconds": c["seconds"], "error": c["error"],
                     "reasoning_chars": len(c.get("reasoning_content") or "")} for c in tx]}

    jobs = [(s, int(t), i) for t in a.thinking.split(",") for s in parts
            for i in range(a.planners)]
    with ThreadPoolExecutor(a.at_once) as pool:
        done = list(pool.map(one, jobs))
    (a.out / "calls.json").write_text(json.dumps(done, indent=1))
    groups: dict[tuple, list[dict]] = {}
    for d in done:
        groups.setdefault((d["scenario"], d["thinking"]), []).append(d)

    def save(item):
        (scenario, limit), rows = item
        agents = a.out / f"{scenario}-t{limit}" / "agents"
        agents.mkdir(parents=True)
        (agents / "review-request.json").write_text(json.dumps({"scenario": scenario}))
        for n, c in enumerate(swarm.merge([r for r in rows if r["plan"]]), 1):
            report = runner_api.dry_run(scenario, facts.runner_plan(c["plan"]))
            (agents / f"swarm-1-{n}.json").write_text(json.dumps(
                {"planners": c["planners"], "plan": c["plan"], "dry_run": report}, indent=1))

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(save, groups.items()))


if __name__ == "__main__":
    main()
