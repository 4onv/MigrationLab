"""Topology `solo`: one agent, one continuous conversation, no role-play.

`single` replays the multi-agent call sequence (investigate, plan, propose tests, summarise) with
one memory. `solo` is the baseline a careful engineer would build instead: the model sees the
change and the code search hits once, writes a plan, sees its dry run, sees what the runner found,
and repairs. Every model call is spent on the plan, and earlier plans and facts stay in context.
"""

import json

SYSTEM = """You are a senior engineer planning a zero-downtime database migration and deployment
as JSON that a deterministic runner executes on a disposable PostgreSQL database. You work alone
in one conversation: you propose a plan, see facts from a dry run and from the runner, and repair
the plan. Each reply is one complete plan as one JSON object, nothing else."""

HITS_CHARS = 6000
FACTS_CHARS = 14000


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
            f"{json.dumps(report, indent=1, ensure_ascii=False)[:FACTS_CHARS]}\n\n"
            "Check each write result against what both versions need while they run together. "
            "Return the complete corrected plan, or the same plan if it is already right. Say "
            "in revision_notes what you concluded from the dry run.")


def after_failure(evidence: dict, best_attempt: int, latest: int, repeated: dict | None) -> str:
    text = ("The runner EXECUTED your plan and these deterministic checks failed:\n"
            f"{json.dumps(evidence, indent=1, ensure_ascii=False)[:FACTS_CHARS]}\n\n")
    if best_attempt != latest:
        text += (f"Your attempt {best_attempt} got further than this one. Start from that plan "
                 "unless you have a reason not to.\n")
    if repeated:
        text += json.dumps(repeated, ensure_ascii=False) + "\n"
    return text + ("Find the root cause, keep every stage that no failed check implicates, and "
                   "return the complete corrected plan with revision_notes.")
