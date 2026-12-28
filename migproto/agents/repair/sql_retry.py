"""One statement repair for a complete solo draft with a single syntax error."""

import copy
import hashlib
import json

from ..client.llm import ValidationRetry
from ..prompts import facts

SCHEMA = {"name": "solo_sql_repair", "strict": True, "schema": {
    "type": "object", "properties": {"sql": {"type": "string"}},
    "required": ["sql"], "additionalProperties": False,
}}


def _digest(plan: dict) -> str:
    packed = json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(packed.encode("utf-8")).hexdigest()


def _matches(value, schema: dict) -> bool:
    """Check the JSON Schema keywords used by the full-plan response schema."""
    if schema.keys() - {"anyOf", "const", "enum", "type", "properties", "required",
                        "additionalProperties", "items", "minItems", "minLength", "minimum"}:
        return False
    if "anyOf" in schema:
        return len(schema) == 1 and any(_matches(value, option) for option in schema["anyOf"])
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}
    if kind is not None and (not isinstance(kind, str) or type(value) is not types.get(kind)):
        return False
    if kind == "object":
        props = schema.get("properties", {})
        return (set(schema.get("required", ())) <= value.keys()
                and all(_matches(v, props[k]) if k in props
                        else schema.get("additionalProperties", True) is True
                        for k, v in value.items()))
    if kind == "array":
        if not isinstance(schema.get("items"), dict):
            return False
        return len(value) >= schema.get("minItems", 0) and all(
            _matches(item, schema["items"]) for item in value)
    if kind == "string":
        return len(value) >= schema.get("minLength", 0)
    if kind == "integer":
        return value >= schema.get("minimum", value)
    return True


def for_plan(plan: dict, error: Exception, validator, schema: dict) -> ValidationRetry | None:
    if not isinstance(error, facts.SQLSyntaxError) or not _matches(plan, schema["schema"]):
        return None
    problems = facts.sql_syntax_errors(plan)
    first = next(problems, None)
    if (first is None or (first.stage, first.slot) != (error.stage, error.slot)
            or first.statement_count not in (None, 1) or next(problems, None) is not None):
        return None
    try:
        facts.check_sql_quoting(plan)
        facts.check_trigger_when(plan)
        facts.check_backfill_terminates(plan)
    except facts.PreCheckError:
        return None

    base = copy.deepcopy(plan)
    stage = base["stages"][error.stage]
    old_sql = stage["sql"][error.slot]
    metadata = {"draft_sha256": _digest(base), "draft_plan_id": base["plan_id"],
                "stage_id": stage["id"], "stage_index": error.stage, "sql_index": error.slot}

    def validate(reply) -> dict:
        from pglast import parser

        if (not isinstance(reply, dict) or set(reply) != {"sql"}
                or not isinstance(reply["sql"], str) or not reply["sql"].strip()
                or reply["sql"].strip() == old_sql.strip()):
            raise ValueError("SQL repair must return one changed, nonempty sql string")
        sql = reply["sql"]
        try:
            count = len(parser.parse_sql(sql))
        except parser.ParseError as exc:
            raise ValueError(f"replacement SQL does not parse: {exc}") from exc
        if count != 1:
            raise ValueError("SQL repair must contain one top-level statement")
        candidate = copy.deepcopy(base)
        candidate["stages"][error.stage]["sql"][error.slot] = sql
        expected = copy.deepcopy(candidate)
        if validator(candidate) != expected or candidate != expected:
            raise ValueError("SQL repair changed the assembled plan during validation")
        metadata["assembled_sha256"] = _digest(candidate)
        return candidate

    return ValidationRetry([
        {"role": "system", "content": "Repair one PostgreSQL syntax error. Return one JSON "
         'object with the single key "sql".'},
        {"role": "user", "content": f"{error}\n\nMigration phase: {stage['phase']}. "
         "Return one replacement PostgreSQL statement with the same intent and dependencies. "
         'If that requires changes elsewhere in the plan, return {"sql": ""}.\n\n'
         f"Statement:\n{old_sql}"},
    ], SCHEMA, validate, metadata)
