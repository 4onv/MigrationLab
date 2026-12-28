"""Carry one finished run as one JSON document (`migproto.replay/v1`).

`export_run` reads a run directory into a document. `write_run` turns a document back into a
run directory that the existing adapter, store and UI read unchanged; `ingest_document` also
adds it to a store. Nothing here executes a plan or decides a verdict.

A document is untrusted input. It is checked twice before anything is written: types against
docs/contracts/replay-v1.schema.json, then identity, counts and references here. The checks
show that a document agrees with itself, not that the run happened.
"""

import json
import math
import re
import shutil
import sqlite3
from collections import Counter
from functools import cache
from pathlib import Path

from . import adapter, store

VERSION = "migproto.replay/v1"
SCHEMA_PATH = store.ROOT / "docs" / "contracts" / "replay-v1.schema.json"
EXAMPLES = store.ROOT / "examples"   # committed fixtures: never written, names reserved
MAX_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 100
SHOWN = 5   # schema problems named in one error

STATUS_OF = {"pass": "PASS", "fail": "FAIL", "refused": "FAIL", "error": "FAIL", "skipped": "SKIP"}
RESULT_KEYS = ("status", "outcome", "verdict", "ok")   # a claim never carries its own result


class InterchangeError(ValueError):
    """The document is malformed, contradicts itself, or cannot be imported safely."""


# ---- JSON Schema: only the keywords replay-v1.schema.json uses ----

_ANNOTATIONS = {"$schema", "$id", "$defs", "title", "description"}
_KEYWORDS = _ANNOTATIONS | {
    "$ref", "type", "const", "enum", "pattern", "minLength", "minimum", "minItems", "items",
    "required", "propertyNames", "properties", "patternProperties", "additionalProperties",
    "allOf", "if", "then"}
_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


@cache
def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _is(value, name: str) -> bool:
    if name not in ("integer", "number"):
        return isinstance(value, _TYPES[name])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return name == "number" or isinstance(value, int) or value.is_integer()


def _errors(value, rule: dict, path: str):
    """Yield one message per violation."""
    if unsupported := set(rule) - _KEYWORDS:
        raise RuntimeError(f"{SCHEMA_PATH.name} uses unsupported keywords {sorted(unsupported)}")
    if "$ref" in rule:
        yield from _errors(value, schema()["$defs"][rule["$ref"].removeprefix("#/$defs/")], path)
    if "type" in rule:
        names = [rule["type"]] if isinstance(rule["type"], str) else rule["type"]
        if not any(_is(value, name) for name in names):
            yield f"{path}: expected {' or '.join(names)}"
            return
    if "const" in rule and value != rule["const"]:
        yield f"{path}: expected {rule['const']!r}"
    if "enum" in rule and value not in rule["enum"]:
        yield f"{path}: expected one of {rule['enum']}"
    if isinstance(value, str):
        # fullmatch: a bare `$` would also accept a trailing newline.
        if "pattern" in rule and not re.fullmatch(rule["pattern"], value):
            yield f"{path}: {value[:80]!r} is not allowed here"
        if len(value) < rule.get("minLength", 0):
            yield f"{path}: must not be empty"
    elif isinstance(value, list):
        if len(value) < rule.get("minItems", 0):
            yield f"{path}: too few items"
        if "items" in rule:
            for i, item in enumerate(value):
                yield from _errors(item, rule["items"], f"{path}[{i}]")
    elif isinstance(value, dict):
        yield from _object_errors(value, rule, path)
    elif _is(value, "number") and value < rule.get("minimum", value):
        yield f"{path}: must be at least {rule['minimum']}"
    for sub in rule.get("allOf", ()):
        yield from _errors(value, sub, path)
    if "if" in rule and next(_errors(value, rule["if"], path), None) is None:
        yield from _errors(value, rule["then"], path)


def _object_errors(value: dict, rule: dict, path: str):
    for key in rule.get("required", ()):
        if key not in value:
            yield f"{path}: missing {key!r}"
    for key, item in value.items():
        here = f"{path}.{key[:80]}"
        if "propertyNames" in rule:
            yield from _errors(key, rule["propertyNames"], f"{path} key")
        subs = [s for p, s in rule.get("patternProperties", {}).items() if re.fullmatch(p, key)]
        if key in rule.get("properties", {}):
            subs.append(rule["properties"][key])
        for sub in subs:
            yield from _errors(item, sub, here)
        extra = rule.get("additionalProperties", True)
        if not subs and extra is False:
            yield f"{here}: unknown key"
        elif not subs and extra is not True:
            yield from _errors(item, extra, here)


# ---- Checks a schema cannot express ----

def _need(condition, message: str) -> None:
    if not condition:
        raise InterchangeError(message)


def _plain_values(doc) -> None:
    """Only finite JSON values that SQLite and UTF-8 can hold."""
    stack = [(doc, 0)]
    while stack:
        value, depth = stack.pop()
        _need(depth <= MAX_DEPTH, f"nested deeper than {MAX_DEPTH} levels")
        if isinstance(value, dict):
            _need(all(isinstance(k, str) for k in value), "object keys must be strings")
            stack += [(x, depth + 1) for pair in value.items() for x in pair]
        elif isinstance(value, list):
            stack += [(x, depth + 1) for x in value]
        elif isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise InterchangeError("text is not valid Unicode") from None
        elif isinstance(value, float):
            _need(math.isfinite(value), "numbers must be finite")
        elif isinstance(value, int):
            _need(-2**63 <= value < 2**63, "integer is out of range")
        else:
            _need(value is None, f"{type(value).__name__} is not a JSON value")


def _as_run(doc: dict) -> dict:
    """The shape `adapter.read_run` returns, so the adapter's own rules can be applied."""
    return {"run_id": doc["run_id"], "path": "", "source_kind": "fixture",
            "summary": doc["summary"], "manifest": doc["manifest"],
            "events": [{"seq": i, **e} for i, e in enumerate(doc["events"])],
            "plans": doc["plans"], "agent_files": doc["agents"], "sql_files": doc["sql"]}


def _check_identity(doc: dict, run: dict) -> None:
    recorded, manifest = doc["recorded_run_id"], doc["manifest"] or {}
    named = {doc["summary"].get("run_id"), manifest.get("source_run_id"),
             *(e.get("run_id") for e in doc["events"])} - {None}
    _need(recorded == adapter.run_meta_recorded_id(run) and named <= {recorded},
          f"records name runs {sorted(named)}, but recorded_run_id is {recorded!r}")
    for i, e in enumerate(doc["events"]):
        _need("seq" not in e, f"events[{i}]: 'seq' is reserved for the position")
        if e.get("attempt_id") is not None:
            _need(re.fullmatch(re.escape(f"{recorded}/a") + "[0-9]+", e["attempt_id"]),
                  f"events[{i}]: attempt_id belongs to another run")
    trace = doc["agents"].get("trace") or {}
    _need(trace.get("session_id") in (None, recorded, doc["run_id"]),
          "agents.trace: session_id belongs to another run")


def _check_attempts(doc: dict, derived: dict) -> dict:
    """Return the attempts by label."""
    attempts = {a["attempt"]: a for a in derived["attempts"]}
    started = [e for e in doc["events"] if e["kind"] == "attempt"]
    _need(None not in attempts and len(started) in (0, len(attempts)),
          "attempt events need distinct numbers")
    for e in started:
        _need(e.get("attempt_id") is None
              or e["attempt_id"].rsplit("/", 1)[-1] == adapter._attempt_label(e),
              f"{e['name']!r} disagrees with its attempt_id")
    for e in doc["events"]:
        if e["kind"] == "attempt_result":
            _need(adapter._attempt_label(e) in attempts, f"{e['name']!r} has a result but no start")
    return attempts


def _check_observations(derived: dict, attempts: dict) -> None:
    for o in derived["observations"]:
        raw, where = o["raw"], f"events[{o['seq']}] {o['check_name'][:80]!r}"
        if o["scope_source"] == "recorded_v1":
            _need(raw["observation_id"] == f"{raw['attempt_id']}/{raw['name']}#{o['seq']}",
                  f"{where}: observation_id does not match its attempt, name and position")
            _need(STATUS_OF[raw["outcome"]] == raw["status"],
                  f"{where}: outcome {raw['outcome']!r} contradicts status {raw['status']!r}")
        else:
            # The adapter would drop these, so refuse them instead of losing them silently.
            _need(raw.get("outcome") is None and raw.get("observation_id") is None,
                  f"{where}: has v1 fields but no v1 contract_version")
        if o["attempt"] is not None:   # unknown stays unknown
            _need(o["attempt"] in attempts, f"{where}: attempt {o['attempt']} never started")
            _need(None in (o["plan_id"], attempts[o["attempt"]]["plan_id"])
                  or o["plan_id"] == attempts[o["attempt"]]["plan_id"],
                  f"{where}: plan_id is not the plan of attempt {o['attempt']}")


def _check_claims(doc: dict, run: dict) -> None:
    own = tuple(f"{r}/" for r in (doc["recorded_run_id"], doc["run_id"]) if r)
    for i, e in enumerate(doc["events"]):
        if e["kind"] != "agent_claim":
            continue
        _need(e["provenance"] != "runner" and not any(k in e for k in RESULT_KEYS),
              f"events[{i}]: a claim is not a runner result")
        # An ID of this run that matches nothing is kept and shown as unresolved.
        for cited in [e["claim_id"], *(e.get("evidence") or [])]:
            _need(cited.startswith(own), f"events[{i}]: {cited[:120]!r} belongs to another run")
    ids = Counter(c["claim_id"] for c in adapter.claims(run))
    _need(all(n == 1 for n in ids.values()), "claim_id is used twice")


def _check_summary(doc: dict, derived: dict, attempts: dict) -> None:
    summary, manifest = doc["summary"], doc["manifest"] or {}
    checks = derived["observations"]
    failed = lambda label=None: sorted(o["check_name"] for o in checks if o["status"] == "FAIL"
                                       and label in (None, o["attempt"]))
    if summary.get("checks_total") is not None:
        _need(summary["checks_total"] == len(checks),
              f"summary counts {summary['checks_total']} checks, events hold {len(checks)}")
    if summary.get("checks_failed") is not None:
        _need(sorted(summary["checks_failed"]) == failed(),
              "summary.checks_failed does not match the failed checks")
    for a in summary.get("attempts") or []:
        label = f"a{a['attempt']}"
        _need(label in attempts, f"summary names attempt {label}, which never started")
        _need(None in (a.get("plan_id"), attempts[label]["plan_id"])
              or a["plan_id"] == attempts[label]["plan_id"],
              f"summary and events name different plans for attempt {label}")
        if a.get("failed_checks") is not None:
            _need(sorted(a["failed_checks"]) == failed(label),
                  f"summary and events disagree on the failed checks of attempt {label}")
    for e in doc["events"]:
        _need(e["kind"] != "summary" or e["verdict"] == summary["verdict"],
              "the summary event and summary name different verdicts")
    for key in ("verdict", "checks_total", "checks_failed"):
        _need(key not in manifest or manifest[key] == summary.get(key),
              f"manifest and summary disagree on {key}")
    if summary["verdict"] == "PASS":   # the verdict describes the final attempt
        _need(checks and not failed(derived["attempts"][-1]["attempt"]),
              "PASS needs recorded checks and no failure in the final attempt")
    counts = summary.get("outcome_counts")
    if counts is not None and all(o["scope_source"] == "recorded_v1" for o in checks):
        if any(isinstance(v, dict) for v in counts.values()):
            _need(all(isinstance(v, dict) for v in counts.values()),
                  "summary.outcome_counts mixes two shapes")
            stated = {(k, o): n for k, per in counts.items() for o, n in per.items() if n}
            actual = Counter((o["raw"]["attempt_id"], o["outcome"]) for o in checks)
        else:
            stated = {k: n for k, n in counts.items() if n}
            actual = Counter(o["outcome"] for o in checks)
        _need(stated == dict(actual), "summary.outcome_counts does not match the checks")


def validate(doc) -> dict:
    """Return `doc` unchanged, or raise InterchangeError."""
    _plain_values(doc)
    problems = []
    for problem in _errors(doc, schema(), "document"):
        problems.append(problem)
        if len(problems) == SHOWN:
            break
    _need(not problems, "; ".join(problems))
    run = _as_run(doc)
    _check_identity(doc, run)
    for name, plan in doc["plans"].items():
        _need(name == f"plan-{plan['plan_id']}.json", f"{name} holds another plan's plan_id")
    derived = adapter.derive(run)
    attempts = _check_attempts(doc, derived)
    _check_observations(derived, attempts)
    _check_claims(doc, run)
    _check_summary(doc, derived, attempts)
    return doc


# ---- Text and files ----

def _unique(pairs: list) -> dict:
    out = dict(pairs)
    _need(len(out) == len(pairs), "an object repeats a key")
    return out


def _no_constant(name: str):
    raise InterchangeError(f"{name} is not JSON")


def loads(text: str | bytes) -> dict:
    """Parse and validate a document."""
    try:
        data = text.encode("utf-8") if isinstance(text, str) else text
        _need(len(data) <= MAX_BYTES, f"document is larger than {MAX_BYTES} bytes")
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                         parse_constant=_no_constant)
    except InterchangeError:
        raise
    except (ValueError, RecursionError) as exc:
        raise InterchangeError(f"not readable JSON: {exc}") from None
    return validate(doc)


def dumps(doc: dict) -> str:
    return json.dumps(validate(doc), indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def export_run(run_dir) -> dict:
    """Read one finished run directory. Text is copied as recorded, not sanitized."""
    try:
        run = adapter.read_run(run_dir)
    except (OSError, ValueError) as exc:
        raise InterchangeError(f"cannot read the run: {exc}") from exc
    _need(run["summary"] is not None, "the run has no summary.json, so it is not finished")
    _need([e["seq"] for e in run["events"]] == list(range(len(run["events"]))),
          "events.jsonl has blank lines or its own 'seq' keys")
    return validate({
        "schema_version": VERSION,
        "run_id": run["run_id"],
        "recorded_run_id": adapter.run_meta_recorded_id(run),
        "summary": run["summary"],
        "manifest": run["manifest"],
        "events": [{k: v for k, v in e.items() if k != "seq"} for e in run["events"]],
        "plans": run["plans"],
        "sql": run["sql_files"],
        # Transcripts hold full prompts and replies. The adapter does not read them either.
        "agents": {k: v for k, v in run["agent_files"].items() if not k.startswith("transcript-")},
    })


def write_run(doc: dict, root) -> Path:
    """Write `<root>/examples/<run_id>/` and return it. Never replaces an existing run.

    The adapter labels runs under a directory named `examples` as fixtures, and evidence
    retrieval for agents skips fixtures. An imported run therefore never reaches a prompt.
    """
    validate(doc)
    base = Path(root) / "examples"
    _need(base.resolve() != EXAMPLES.resolve(), "refusing to write into the committed examples")
    _need(not (EXAMPLES / doc["run_id"]).exists(),
          f"{doc['run_id']!r} is the name of a committed example")
    base.mkdir(parents=True, exist_ok=True)
    target = base / doc["run_id"]
    try:
        target.mkdir()
    except FileExistsError:
        raise InterchangeError(f"{target} already exists") from None
    try:
        # ASCII escapes: the adapter splits lines on every Unicode line break.
        files = {f"agents/{name}.json": json.dumps(body, indent=2)
                 for name, body in doc["agents"].items()}
        files |= {f"sql/{name}": text for name, text in doc["sql"].items()}
        files |= {name: json.dumps(body, indent=2) for name, body in doc["plans"].items()}
        if doc["manifest"] is not None:
            files["manifest.json"] = json.dumps(doc["manifest"], indent=2)
        files["events.jsonl"] = "".join(json.dumps(e) + "\n" for e in doc["events"])
        files["summary.json"] = json.dumps(doc["summary"], indent=2)   # last: marks it finished
        for name, text in files.items():
            path = target / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        _need(export_run(target) == doc, "the document does not survive a round trip")
    except BaseException:
        shutil.rmtree(target)   # created above by this call
        raise
    return target


def ingest_document(conn: sqlite3.Connection, doc: dict, root) -> str:
    """Write the run under `root` and add it to the store. Returns its run_id.

    The store ignores rows whose key it already has, so an overlapping document would mix two
    runs. Any overlap is refused before anything is written.
    """
    run = _as_run(validate(doc))
    keys = [("runs", "run_id", doc["run_id"])]
    keys += [("observations", "observation_id", o["observation_id"])
             for o in adapter.derive(run)["observations"]]
    keys += [("claims", "claim_id", c["claim_id"]) for c in adapter.claims(run)]
    for table, column, value in keys:
        _need(conn.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (value,)).fetchone() is None,
              f"the store already has {column} {value[:160]!r}")
    target = write_run(doc, root)
    try:
        return store.ingest(conn, target)
    except BaseException:
        shutil.rmtree(target)   # created above by this call
        raise
