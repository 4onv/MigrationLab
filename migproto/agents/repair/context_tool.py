"""One optional JSON-dispatched tool choice in a solo dry-run repair.

The original full-plan contract and validator still govern every proposed plan. A tool
request is a valid action, not a proposal. No provider-native tool API is required.
"""

import json

from ..topologies import solo

REQUEST = {"tool": "inspect_failed_sql", "view": "constraints_and_indexes"}
SYSTEM = solo.SYSTEM.replace("Each reply is one complete plan as one JSON object, nothing else.",
    "When a request explicitly offers the metadata tool, reply with its response wrapper. "
    "Otherwise reply with one complete plan as one JSON object, nothing else.")


def is_request(obj: dict) -> bool:
    return obj == REQUEST


def unwrap(obj: dict) -> dict:
    if not isinstance(obj, dict) or set(obj) != {"response"} or not isinstance(obj["response"], dict):
        raise ValueError("expected exactly one response object containing a complete plan or the offered tool request")
    return obj["response"]


def schema(plan_schema: dict) -> dict:
    return {"name": "solo_failure_context_choice", "strict": True, "schema": {
        "type": "object", "properties": {"response": {"anyOf": [plan_schema["schema"], {
            "type": "object", "properties": {
                "tool": {"const": REQUEST["tool"]}, "view": {"const": REQUEST["view"]}},
            "required": ["tool", "view"], "additionalProperties": False}]}},
        "required": ["response"], "additionalProperties": False}}


def offer(message: str) -> str:
    return message + ("\n\nOptional read-only tool: bounded primary/unique/foreign-key and index "
        "metadata was captured from the unambiguous public relation identified by PostgreSQL "
        "at this first SQL error, before later-error probes. No rows, expressions, trigger bodies "
        "or fixes. It may be incomplete. To inspect it, return exactly "
        '{"response":{"tool":"inspect_failed_sql","view":"constraints_and_indexes"}}. '
        'To proceed immediately, return {"response": <your complete plan>}. '
        "Only one lookup is offered in this repair; both choices use the same review budget.")


def facts_message(snapshot: dict) -> str:
    return ("Tool result inspect_failed_sql (runner catalog facts, advisory; never a verdict):\n"
            + json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
            + "\nUse these facts with the preceding dry-run feedback. The tool is now closed. "
              "Return one complete plan using the normal plan schema, without a response wrapper.")


def choose(source: str, llm, message: str, system: str, transcript: list, *, history: list,
           validator, plan_schema: dict, retry_strategy=None) -> dict:
    """`retry_strategy` takes a bare plan, as in an ordinary request."""
    asked = False

    def validate(obj):
        nonlocal asked
        inner = unwrap(obj)
        asked = is_request(inner)
        return inner if asked else validator(inner)

    def retry_wrapped(obj, error):
        try:
            inner = unwrap(obj)
        except ValueError:
            return None
        return retry_strategy(inner, error)

    kwargs = {"retry_strategy": retry_wrapped} if retry_strategy else {}
    try:
        result = llm.chat_json(system, offer(message), transcript, history=history,
                               validator=validate, response_schema=schema(plan_schema),
                               proposal_predicate=lambda obj: not is_request(obj), **kwargs)
    finally:
        if asked:
            # So evals never counts it as a plan, even when this reply overran the budget.
            transcript[-1]["context_request"] = True
    # chat_json preserves a final advisory-precheck reply without assigning validator's
    # return value. Such a reply still has the response wrapper; normalise it here.
    return unwrap(result) if set(result) == {"response"} else result


def can_offer(llm, budget) -> bool:
    """A conservative call/token gate, not a reservation or a substitute for dispatch checks."""
    if budget.max_model_calls - budget.model_calls < 2 or budget.remaining_wall() <= 0:
        return False
    # Room for two completions and two prompts of the average size so far. The client's exact
    # prompt accounting and refusal/fallback path remain authoritative, including retries.
    cap = getattr(llm, "max_completion", None) or 0
    prompt = budget.prompt_tokens // max(1, budget.model_calls)
    return budget.remaining_tokens() > 2 * (cap + prompt)
