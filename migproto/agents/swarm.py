"""Topology `swarm`: many small, independent planners, a cheap filter, and a shared trail.

Each round has three steps, and rounds repeat until the runner passes a plan or the budget ends:

1. Explore. Several isolated planner calls run at once, each asked to look hardest at a
   different general concern (FOCUS), so their mistakes are less alike. After round 1, half of
   them repair the best executed plan and half start again from the shared trail.
2. Filter. Identical plans are merged and every distinct plan is dry-run on a throwaway copy of
   the start database (no model tokens). When the surviving plans behave differently, one
   selector call compares their dry-run facts and picks one; the majority decides if it fails.
3. Execute. Only the chosen plan goes to the runner, so a review gets the same number of runner
   executions as `single` and `roles`: what the swarm adds is choice before execution.

The trail holds facts only (dry-run results and runner checks), never a planner's opinion.
Selection never sees expected verdicts, and nothing here decides PASS or FAIL.

This module holds the parts without side effects; `loop._run_swarm` drives them.
"""

import json

from pglast.stream import RawStream

# The same general concerns for every scenario and model; no scenario facts or SQL.
FOCUS = (
    "the simplest sequence that works; question whether each stage is needed at all",
    "rows written by the OLD version while both versions are serving",
    "rows written by the NEW version while both versions are serving",
    "rows that already exist, including values that could violate the new schema",
    "newly created rows, and columns that one version does not know about",
    "undoing the deployment, and what must be true before anything is removed",
)
TRAIL_CHARS = 9000
# Version 2: half of the planners also get this, so that giving up is not everyone's first idea.
PERSIST = ("a plan that passes every stated check. Assume one exists and find it; recommend "
           "reject only if you can name a stated check that every possible plan must fail. Also "
           "look at ")

SELECT_SYSTEM = """You compare candidate database-migration plans before one of them is
executed. You see facts from a dry run, not verdicts. Reply with one JSON object only."""


def focus(index: int, persist: bool = False) -> str:
    return (PERSIST if persist and index % 2 else "") + FOCUS[index % len(FOCUS)]


def problems(report: dict) -> int:
    """Known problems in a dry run; a stage error stops the dry run, so it outweighs the rest."""
    return 1000 * bool(report.get("first_error")) + len(report.get("flags") or [])


def rank(candidates: list[dict], tried: set[str]) -> list[dict]:
    """Version 2 choice, without a model call: fewest known problems first, then plans that do
    not give up, then the behaviour most planners arrived at."""
    fresh = [c for c in candidates if c["key"] not in tried]
    votes: dict[str, int] = {}
    for c in fresh:
        b = behaviour(c["plan"], c["report"])
        votes[b] = votes.get(b, 0) + c["votes"]
    out = [dict(c, support=votes[behaviour(c["plan"], c["report"])]) for c in fresh]
    return sorted(out, key=lambda c: (problems(c["report"]),
                                      c["plan"].get("recommendation") == "reject", -c["support"]))


def _norm(sql: str) -> str:
    """Same text for the same statement. Quoted values and names keep their exact spelling."""
    try:
        return RawStream()(sql)
    except Exception:   # not readable by PostgreSQL's parser; the dry run reports why
        return sql.strip()


def fingerprint(plan: dict) -> str:
    """Equal for plans that execute the same thing: ids, names and prose are ignored."""
    return json.dumps([[st.get("kind"), st.get("phase"), st.get("migration"), st.get("variant"),
                        bool(st.get("repeat_until_zero_rows")),
                        [_norm(s) for s in st.get("sql") or []]]
                       for st in plan.get("stages", [])])


def behaviour(plan: dict, report: dict) -> str:
    """What the dry run could tell apart: stage kinds in order, failure, and which columns each
    probe write changed."""
    writes = []
    for probe in report.get("probes") or []:
        for w in probe.get("writes") or []:
            before, after = w.get("before") or {}, w.get("after") or {}
            if not isinstance(after, dict):   # "no row": the customer was deleted
                writes.append([after, bool(w.get("error"))])
                continue
            writes.append([sorted(c for c in after if after[c] != before.get(c)),
                           len(set(after.values())) == 1, bool(w.get("error"))])
    return json.dumps([[[st.get("kind"), st.get("phase"), st.get("migration"),
                         st.get("variant")] for st in plan.get("stages", [])],
                       bool(report.get("first_error")), writes])


def merge(candidates: list[dict]) -> list[dict]:
    """One entry per distinct plan, in order; `votes` counts the planners that proposed it."""
    out: dict[str, dict] = {}
    for c in candidates:
        key = fingerprint(c["plan"])
        if key in out:
            out[key]["votes"] += 1
            out[key]["planners"].append(c["planner"])
        else:
            out[key] = {"plan": c["plan"], "votes": 1, "planners": [c["planner"]], "key": key}
    return list(out.values())


def shortlist(candidates: list[dict], tried: set[str], limit: int = 3) -> list[dict]:
    """The best candidate of each distinct behaviour, most-supported behaviour first.

    Plans the runner already failed are out. Plans whose dry run hit an error are used only
    when nothing else is left."""
    fresh = [c for c in candidates if c["key"] not in tried]
    clean = [c for c in fresh if not c["report"].get("first_error")]
    groups: dict[str, list[dict]] = {}
    for c in clean or fresh:
        groups.setdefault(behaviour(c["plan"], c["report"]), []).append(c)
    ranked = sorted(groups.values(), key=lambda g: -sum(c["votes"] for c in g))
    return [dict(max(g, key=lambda c: c["votes"]), support=sum(c["votes"] for c in g))
            for g in ranked[:limit]]


def agreed(options: list[dict], planners: int) -> bool:
    """Every scout replied, passed the dry run and proposed the same behaviour."""
    return (len(options) == 1 and options[0]["support"] == planners
            and not options[0]["report"].get("first_error"))


def select_schema(n: int) -> dict:
    return {"name": "plan_choice", "strict": True, "schema": {
        "type": "object",
        "properties": {"reason": {"type": "string"},
                       "choice": {"type": "integer", "enum": list(range(1, n + 1))}},
        "required": ["reason", "choice"], "additionalProperties": False}}


def select_validator(n: int):
    def validate(obj: dict) -> dict:
        choice = obj.get("choice")
        if isinstance(choice, bool) or not isinstance(choice, int) or not 1 <= choice <= n:
            raise ValueError(f"choice must be an integer from 1 to {n}")
        return obj
    return validate


def select_prompt(scenario: str, contract: str, options: list[dict], trail: list[dict]) -> str:
    shown = [{"option": i, "proposed_by_planners": c["support"], "plan": _plan_view(c["plan"]),
              "dry_run": c["report"]} for i, c in enumerate(options, 1)]
    text = (f"{scenario}\n{contract}\n"
            "Pick the plan most likely to stay correct while the OLD and NEW versions both read "
            "and write. Each plan was dry-run on a throwaway copy of the starting database: SQL "
            "stages, the Django migration, and scripted single-column UPDATEs on one row (rolled "
            "back) with every named column read back. The dry run is not a verdict, and a plan "
            "proposed by more planners is not necessarily right.\n"
            f"Options:\n{json.dumps(shown, indent=1, ensure_ascii=False)}\n")
    if trail:
        text += f"\nPlans already tried in this review:\n{render_trail(trail)}\n"
    return text + '\nReply with {"reason": "...", "choice": <option number>}.'


def _plan_view(plan: dict) -> dict:
    return {"stages": [{k: st[k] for k in ("id", "kind", "phase", "migration", "variant", "sql",
                                           "repeat_until_zero_rows") if k in st}
                       for st in plan.get("stages", [])]}


def trail_entry(candidate: dict, record: dict | None = None) -> dict:
    """Facts about one plan: what it did, how its dry run went, and what the runner found."""
    report = candidate["report"]
    entry = {"plan": _plan_view(candidate["plan"]),
             "dry_run_error": report.get("first_error")}
    if "flags" in report:   # the broken rules say more, in fewer words, than every write
        entry["dry_run_problems"] = report["flags"]
    else:
        entry["dry_run_writes"] = [{"point": p.get("point"), "write": w.get("write"),
                                 "after": w.get("after"), "error": w.get("error")}
                                for p in report.get("probes") or []
                                for w in p.get("writes") or []]
    if record is None:
        entry["runner"] = "not executed"
    else:
        entry["runner"] = {k: record.get(k) for k in
                           ("halted", "halted_step", "stages_run", "failed_checks")}
    return entry


def render_trail(trail: list[dict], limit: int = TRAIL_CHARS) -> str:
    """Newest facts that fit. Executed plans are kept before unexecuted ones."""
    order = sorted(range(len(trail)),
                   key=lambda i: (trail[i]["runner"] == "not executed", -i))
    kept, size = [], 0
    for i in order:
        text = json.dumps(trail[i], ensure_ascii=False)
        if kept and size + len(text) > limit:
            continue
        kept.append(i)
        size += len(text)
    return json.dumps([trail[i] for i in sorted(kept)], indent=1, ensure_ascii=False)
