"""Correct the stages an SQL error is about, instead of writing the whole plan again.

A dry run stops at the first SQL error. A whole new plan costs about 14,000 tokens and can break
stages that worked. Here the reply holds only the changed SQL stages; the rest of the plan is kept
word for word, and the result passes the same plan rules as any plan. Stages cannot be added,
removed or reordered this way: a plan that needs that gets a whole new plan.
"""

import copy
import json

from ..prompts.roles import dry_run_text

SYSTEM = """You correct SQL in a database-migration plan that a deterministic runner executes on a
disposable PostgreSQL database. Reply with one JSON object only."""


def _sql_stages(plan: dict) -> list[str]:
    return [s["id"] for s in plan["stages"] if s.get("kind") == "sql"]


def prompt(scenario: str, contract: str, plan: dict, report: dict) -> str:
    return (f"{scenario}\n{contract}\n"
            "This plan was dry-run on a throwaway copy of the starting database, and an SQL "
            "statement failed. The dry run stops at the first error, so later statements were not "
            "tried yet.\n"
            f"Plan:\n{json.dumps(plan, indent=1, ensure_ascii=False)}\n\n"
            f"Dry run:\n{dry_run_text(report)}\n\n"
            "Do not write the plan again. Return only the SQL stages you change, each with its "
            "complete new list of SQL strings; every other stage stays as it is. The mistake can "
            "be in an earlier stage than the one that failed, for example in a function it calls. "
            "Look for the same mistake, and for other mistakes of this kind, in every statement "
            "that has not run yet, and correct those too.\n"
            'Reply with {"why": "...", "changes": [{"stage": "<stage id>", "sql": ["..."]}]}.')


def schema(plan: dict) -> dict:
    return {"name": "plan_patch", "strict": True, "schema": {
        "type": "object",
        "properties": {
            "why": {"type": "string"},
            "changes": {"type": "array", "minItems": 1, "items": {
                "type": "object",
                "properties": {"stage": {"type": "string", "enum": _sql_stages(plan)},
                               "sql": {"type": "array", "minItems": 1,
                                       "items": {"type": "string"}}},
                "required": ["stage", "sql"], "additionalProperties": False}}},
        "required": ["why", "changes"], "additionalProperties": False}}


def apply(plan: dict, reply: dict) -> dict:
    new = copy.deepcopy(plan)
    stages = {s["id"]: s for s in new["stages"] if s.get("kind") == "sql"}
    for change in reply.get("changes") or []:
        if change.get("stage") not in stages:
            raise ValueError(f"{change.get('stage')!r} is not an SQL stage of the plan; "
                             f"the SQL stages are {list(stages)}")
        stages[change["stage"]]["sql"] = change["sql"]
    if new["stages"] == plan["stages"]:
        raise ValueError("the reply changes nothing in the plan")
    new["revision_notes"] = reply.get("why") or ""
    return new


def validator(plan: dict, rules):
    """For the model client: the reply becomes the complete corrected plan, or an error."""
    return lambda reply: rules(apply(plan, reply))
