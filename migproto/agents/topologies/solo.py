"""Topology `solo`: one agent, one continuous conversation, no role-play.

`single` replays the multi-agent call sequence (investigate, plan, propose tests, summarise) with
one memory. `solo` is the baseline a careful engineer would build instead: the model sees the
change and the code search hits once, writes a plan, sees its dry run, sees what the runner found,
and repairs. Optional compaction keeps the best and latest executions and the current draft.
"""

import json

from ..prompts.roles import EVIDENCE_CHARS, dry_run_text

SYSTEM = """You are a senior engineer planning a zero-downtime database migration and deployment
as JSON that a deterministic runner executes on a disposable PostgreSQL database. You work alone
in one conversation: you propose a plan, see facts from a dry run and from the runner, and repair
the plan. Each reply is one complete plan as one JSON object, nothing else."""

HITS_CHARS = 6000
POLICY = "solo-best-latest-draft/v1"


def compact(initial: str, executions: list[dict], best: dict | None,
            draft: dict | None) -> tuple[list[dict], dict]:
    """Rebuild the prefix from validated plans. The caller appends the current feedback."""
    messages = [{"role": "system", "content": SYSTEM}]
    if executions or draft is not None:
        messages.append({"role": "user", "content": initial})
    kept = []

    def add_plan(plan: dict) -> None:
        messages.append({"role": "assistant",
                         "content": json.dumps(plan, ensure_ascii=False, separators=(",", ":"))})

    for entry in executions:
        if entry is not best and entry is not executions[-1]:
            continue
        kept.append(entry["record"]["attempt"])
        add_plan(entry["plan"])
        # On a revision the latest feedback is the new user message. During
        # a dry-run repair it belongs before the draft it helped produce.
        if entry is not executions[-1] or draft is not None:
            messages.append({"role": "user", "content": entry["feedback"]})
    if draft is not None:
        add_plan(draft)
    return messages, {"policy": POLICY, "kept_attempts": kept,
                      "draft_plan_id": draft["plan_id"] if draft is not None else None}


def first(scenario: str, contract: str, hits: list[dict]) -> str:
    code = json.dumps([{k: h.get(k) for k in ("ref", "line")} for h in hits],
                      ensure_ascii=False)[:HITS_CHARS]
    return (f"{scenario}\n{contract}\n"
            "Code in the OLD version that mentions the affected names (search hits):\n"
            f"{code}\n\nBefore answering, trace what each version reads and writes after every "
            "stage. Propose the plan.")


def after_dry_run(report: dict) -> str:
    return ("Your plan was dry-run on a throwaway copy of the starting database: SQL stages in "
            "order, the deploy_new Django migration, and scripted writes that were rolled back, "
            "with every named column read back. This is not the runner's verdict and covers none "
            "of its checks.\n"
            f"{dry_run_text(report)}\n\n"
            "Check each write result against what both versions need while they run together. "
            "Return the complete corrected plan, or the same plan if it is already right. Say "
            "in revision_notes what you concluded from the dry run.")


def after_failure(evidence: dict, best_attempt: int, latest: int, repeated: dict | None) -> str:
    text = ("The runner EXECUTED your plan and these deterministic checks failed:\n"
            f"{json.dumps(evidence, indent=1, ensure_ascii=False)[:EVIDENCE_CHARS]}\n\n")
    if best_attempt != latest:
        text += (f"Your attempt {best_attempt} got further than this one. Start from that plan "
                 "unless you have a reason not to.\n")
    if repeated:
        text += json.dumps(repeated, ensure_ascii=False) + "\n"
    return text + ("Find the root cause, keep every stage that no failed check implicates, and "
                   "return the complete corrected plan with revision_notes.")
