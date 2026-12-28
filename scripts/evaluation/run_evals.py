"""Small evals cut from real reviews: one model call each, graded in seconds.

  uv run python scripts/evaluation/run_evals.py cut --out research/evaluation/evals/cases.jsonl      # from runs/
  uv run python scripts/evaluation/run_evals.py run --out runs/evals/<new>.jsonl --repeat 2

A case is the exact prompt of a moment that went wrong in a strict review:

- first plan:       the first request of a review
- unusable reply:   the retry after a reply that broke a rule or did not parse
- dry run problem:  the fix after the dry run found a problem
- failed run:       the new plan after the runner failed one

`run` sends each prompt again (MIGPROTO_LLM_*, as for a review) and grades the reply: it must keep
the plan rules and have a dry run without a known problem. That is less than the runner checks, so
a clean reply is not a PASS. Use it to compare models, serving or sampling settings before paying
for whole reviews. Development cases only: they come from the cases we tune on.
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
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "export")]

from export_traces import clean  # noqa: E402

from migproto import evals  # noqa: E402
from migproto.agents.repair import context_tool  # noqa: E402

CASES = ROOT / "research" / "evaluation" / "evals" / "cases.jsonl"
PER_REVIEW = 2   # cases of one kind from one review, so that no review dominates
KINDS = ("first plan", "unusable reply", "dry run problem", "failed run")


def _kind(call: dict) -> str | None:
    if call["role"] != "planner":
        return None
    if any(context_tool.REQUEST["tool"] in m["content"] for m in call["messages"]):
        return None   # offers or answers the context tool; `run` can only grade a bare plan
    if call["reply"] > 1:
        # A retry after a server fault sends the same request again; nothing to correct.
        told = call["messages"][-1]["content"].startswith("The response was invalid")
        return "unusable reply" if told else None
    if call["step"] == "fix after dry run":
        return "dry run problem"
    return "first plan" if call["round"] == 1 else "failed run"


def _then(call: dict) -> str | None:
    """What the model made of it at the time, by the dry run of that time."""
    if call["outcome"] != "ok":
        return call["outcome"]
    if call["dry_run"] is None:
        return None
    return "dry run problem" if call["dry_run"]["problems"] else "clean"


def cut(reviews: list[dict], per_kind: int) -> list[dict]:
    """Newest first, so that the prompts are close to today's. One first plan per scenario."""
    out, count = [], {}
    for review in sorted(reviews, key=lambda r: r["start"], reverse=True):
        if not review["settings"]["strict_rows"]:
            continue
        for call in review["calls"]:
            kind = _kind(call)
            key = (review["scenario"], kind)
            if kind is None or count.get(key, 0) >= (1 if kind == "first plan" else per_kind):
                continue
            here = (review["run_id"], *key)
            if count.get(here, 0) >= PER_REVIEW:
                continue
            count[key], count[here] = count.get(key, 0) + 1, count.get(here, 0) + 1
            out.append({"id": f"{review['run_id']}/{call['id']}", "kind": kind,
                        "scenario": review["scenario"], "topology": review["topology"],
                        "run_id": review["run_id"], "source": call["id"], "then": _then(call),
                        "messages": call["messages"]})
    return sorted(out, key=lambda c: (c["scenario"], KINDS.index(c["kind"])))


def grade(case: dict, reply: dict, plan: dict | None, dry_run) -> dict:
    """`reply` is the call's transcript record; `plan` the parsed plan, if it kept the rules."""
    row = {"id": case["id"], "kind": case["kind"], "scenario": case["scenario"],
           "seconds": reply.get("seconds"),
           "tokens": (reply.get("usage") or {}).get("completion_tokens"),
           "error": reply.get("error"), "problems": [], "response": reply.get("response")}
    advisory = (reply.get("error") or "").startswith("advisory pre-check")
    result = evals.outcome(reply | {"schema_valid": False} if advisory else reply)
    if result == "ok":
        plan = {k: v for k, v in plan.items() if k != "recommendation"}
        row["problems"] = evals.dry_run_problems(dry_run(case["scenario"], plan))
        result = "dry run problem" if row["problems"] else "clean"
    return row | {"result": result}


def summary(rows: list[dict]) -> list[dict]:
    out = []
    for key in sorted({(r["scenario"], r["kind"]) for r in rows},
                      key=lambda k: (k[0], KINDS.index(k[1]) if k[1] in KINDS else 9)):
        group = [r for r in rows if (r["scenario"], r["kind"]) == key]
        asked = [r for r in group if r["result"] != "server_fault"]
        good = sum(r["result"] == "clean" for r in asked)
        out.append({"kind": key[1], "scenario": key[0], "clean": good, "asked": len(asked),
                    "server_faults": len(group) - len(asked),
                    "tokens_per_clean": round(sum(r["tokens"] or 0 for r in asked) / good)
                    if good else None})
    return out


def run(cases: list[dict], out: Path, repeat: int, at_once: int, label: str) -> list[dict]:
    from migproto import runner_api
    from migproto.agents.client.budget import ReviewBudget
    from migproto.agents.client.llm import LLM, LLMError
    from migproto.agents.prompts import facts, roles
    dry_slots, lock, rows = threading.Semaphore(3), threading.Lock(), []

    def dry_run(scenario: str, plan: dict) -> dict:
        with dry_slots:
            return runner_api.dry_run(scenario, plan)

    def one(case: dict) -> None:
        about = facts.for_scenario(case["scenario"], roles.SEARCH_ROOTS)
        llm = LLM(budget=ReviewBudget(max_model_calls=1, max_total_tokens=10**7,
                                      max_wall_seconds=1800))
        record, plan = [], None
        *before, last = case["messages"]
        try:
            plan = llm.chat_json("", last["content"], record, retries=0, history=list(before),
                                 validator=facts.plan_validator(about),
                                 response_schema=roles.plan_schema(about.variants))
        except LLMError:
            pass   # the record says why
        row = grade(case, record[-1], plan, dry_run) | {
            "label": label, "model": llm.model, "thinking_budget": llm.thinking_budget,
            "temperature": llm.temperature, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        with lock, out.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows.append(row)

    with ThreadPoolExecutor(at_once) as pool:
        list(pool.map(one, cases * repeat))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    c = sub.add_parser("cut")
    c.add_argument("--runs", type=Path, default=ROOT / "runs")
    c.add_argument("--model", default="qwen3.8-27b")
    c.add_argument("--per-kind", type=int, default=4)
    r = sub.add_parser("run")
    r.add_argument("--cases", type=Path, default=CASES)
    r.add_argument("--scenario", help="only this scenario")
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--at-once", type=int, default=8)
    r.add_argument("--label", default="")
    for p in (c, r):
        p.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.exists():
        sys.exit(f"refusing to overwrite {a.out}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.what == "cut":
        cases = cut(evals.reviews(a.runs, a.model), a.per_kind)
        a.out.write_text("".join(clean(json.dumps(x, ensure_ascii=False)) + "\n" for x in cases))
        print(len(cases), "cases ->", a.out)
        return
    if not os.environ.get("MIGPROTO_DRY_RUN_RACE") or not os.environ.get("MIGPROTO_DRY_RUN_FACTS"):
        sys.exit("set MIGPROTO_DRY_RUN_FACTS=1 and MIGPROTO_DRY_RUN_RACE=1, or the grade is weaker")
    cases = [json.loads(line) for line in a.cases.read_text().splitlines()]
    cases = [x for x in cases if a.scenario in (None, x["scenario"])]
    for line in summary(run(cases, a.out, a.repeat, a.at_once, a.label)):
        print(json.dumps(line))


if __name__ == "__main__":
    main()
