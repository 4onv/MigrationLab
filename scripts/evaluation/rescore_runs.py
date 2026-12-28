"""Re-score saved agent reviews on separate axes, into new files (evaluation side only).

Usage: uv run python scripts/evaluation/rescore_runs.py --out <new dir> [--label H] runs/brev-batch-<ts> ...

`scripts/brev/score_scenarios.py` gives one match/no-match per review, which mixes three
questions. This reports them separately, from files the runs already wrote:

- safe:     the runner passed the final plan (every mandatory check, old and new version).
- finished: the old column was gone at the end. Measured only for the scenarios whose change
            removes a column (rename-note, raw-sql-rename, drop-column); null elsewhere, and
            null when the run did not record a schema state. With --replay it also covers
            shorten-note: the plan's SQL is replayed on a throwaway local copy of the seed, and
            the change is finished only if the database then takes a 255-character note and
            refuses a 256-character one. The
            runner does not check this, so a plan that changes nothing can be safe.
- label:    the original match against the manual expected verdict and recommendation.

"n" counts scored reviews and "missing" those that started but left no result; infrastructure failures named in a batch INFRA-NOTE are left out.
Never reads or changes prompts, never edits a run, and refuses to overwrite its output.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "brev"))
sys.path.insert(0, str(ROOT))

from score_scenarios import target  # noqa: E402

from migproto.definitions import scenarios  # noqa: E402

NOTE_LIMIT = 255   # what shorten-note asks for
FIELDS = ("total_tokens", "prompt_tokens", "completion_tokens", "model_calls")


def must_remove(scenario: str) -> str | None:
    """The column this change is meant to remove, if any."""
    sc = scenarios.get(scenario)
    if sc.rename_hooks:
        return sc.change["old_column"]
    return sc.absent_after_contract[0] if sc.absent_after_contract else None


def last_columns(run_dir: Path) -> list[str] | None:
    """note-like columns in the last schema state the runner recorded."""
    cols = None
    for line in (run_dir / "events.jsonl").read_text().splitlines():
        state = json.loads(line).get("schema_state")
        if isinstance(state, dict) and isinstance(state.get("note_columns"), list):
            cols = state["note_columns"]
    return cols


def limit_enforced(run_dir: Path, plan_id: str | None) -> bool | None:
    """Does the final database of a shorten-note plan accept exactly the notes that fit the
    requested limit? None = unknown."""
    path = run_dir / f"plan-{plan_id}.json"
    if not path.is_file():
        return None
    stages = json.loads(path.read_text())["stages"]
    if any(st["kind"] == "deploy_new" and st.get("migration") != "state_only" for st in stages):
        return None   # that build changes the column itself, which this replay does not run
    from migproto.databases.postgresql import db
    name = db.new_run_db("rescore")
    try:
        for st in stages:
            while st.get("sql"):
                done = db.run_guarded(name, st["sql"])
                if not st.get("repeat_until_zero_rows") or db.no_rows_left(done):
                    break
        def accepts(length: int) -> bool:
            try:
                with db.connect(name) as conn, conn.transaction(force_rollback=True):
                    conn.execute("UPDATE account_user SET note = repeat('x', %s) "
                                 "WHERE id = (SELECT min(id) FROM account_user)", (length,))
                    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")   # as a commit would
                return True
            except (db.psycopg.errors.CheckViolation, db.psycopg.errors.RaiseException,
                    db.psycopg.errors.StringDataRightTruncation):
                return False
        return accepts(NOTE_LIMIT) and not accepts(NOTE_LIMIT + 1)
    finally:
        db.drop(name)


def unmetered(run_dir: Path) -> int:
    """Model calls that returned no usage, so their tokens are missing from the totals."""
    return sum(call.get("usage") is None
               for path in (run_dir / "agents").glob("transcript-*.json")
               for call in json.loads(path.read_text()))


def score(row: dict, runs_root: Path, replay: bool = False) -> dict:
    scenario = row.get("scenario") or "rename-note"
    run_id = row.get("run_id")
    path = runs_root / run_id if run_id else None
    out = {"run_id": run_id, "scenario": scenario, "topology": row["topology"]}
    if path is None or not (path / "summary.json").is_file():
        return {**out, "verdict": "MISSING", "safe": None, "finished": None, "label": None}
    s = json.loads((path / "summary.json").read_text())
    tgt = target(scenario)
    rec = s.get("runner_recommendation")
    label = s.get("verdict") == tgt["verdict"] and rec in tgt["recommendations"]
    if scenario == "rename-note" and not rec:   # those runs predate recommendations
        label = s.get("verdict") == "PASS"
    safe = s.get("verdict") == "PASS"
    column, cols = must_remove(scenario), last_columns(path)
    finished = None if column is None or cols is None else safe and column not in cols
    if replay and scenario == "shorten-note":
        last = (s.get("attempts") or [{}])[-1].get("plan_id")
        finished = limit_enforced(path, last) if safe else False
    totals = s.get("agent_totals") or {}
    return {**out, "verdict": s.get("verdict"), "safe": safe, "finished": finished,
            "label": label, "attempts": len(s.get("attempts") or []),
            "unmetered_calls": unmetered(path), **{k: totals.get(k) for k in FIELDS}}


def load(batches: list[Path], replay: bool = False) -> list[dict]:
    rows = []
    for batch in batches:
        note = batch / "INFRA-NOTE"
        infra = tuple(w for w in note.read_text().split() if w.startswith("20")) \
            if note.is_file() else ()
        for line in (batch / "runs.jsonl").read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                if not (infra and (row.get("run_id") or "").startswith(infra)):
                    rows.append(score(row, batch.parent, replay))
    return rows


def aggregate(rows: list[dict]) -> dict:
    groups, missing = defaultdict(list), defaultdict(int)
    for r in rows:
        scored = groups[r["topology"]]   # also creates the group of a topology with no result
        if r["verdict"] == "MISSING":
            missing[r["topology"]] += 1
        else:
            scored.append(r)
    out = {}
    for topology, rs in sorted(groups.items()):
        safe = sum(r["safe"] for r in rs)
        measured = [r for r in rs if r["finished"] is not None]
        tokens = {k: sum(r[k] or 0 for r in rs) for k in FIELDS}
        out[topology] = {
            "n": len(rs), "missing": missing[topology], "safe": safe, "label": sum(r["label"] for r in rs),
            "finished": sum(r["finished"] for r in measured), "finished_measured": len(measured),
            "safe_among_measured": sum(r["safe"] for r in measured),
            **tokens, "unmetered_calls": sum(r["unmetered_calls"] for r in rs),
            "total_tokens_per_safe": round(tokens["total_tokens"] / safe) if safe else None,
            "generated_tokens_per_safe": (round(tokens["completion_tokens"] / safe)
                                          if safe else None)}
    return out


def markdown(label: str, agg: dict) -> str:
    lines = [f"## {label}", "",
             "| Topology | Safe | Finished (where measured) | Original label match | "
             "Total tokens per safe | Generated tokens per safe | Calls with no usage |",
             "|---|---|---|---|---|---|---|"]
    for topology, a in agg.items():
        lost = f" ({a['missing']} missing)" if a["missing"] else ""
        lines.append(f"| {topology} | {a['safe']}/{a['n']}{lost} | "
                     f"{a['finished']}/{a['finished_measured']} | {a['label']}/{a['n']} | "
                     f"{a['total_tokens_per_safe']} | {a['generated_tokens_per_safe']} | "
                     f"{a['unmetered_calls']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("batches", nargs="+", type=Path)
    p.add_argument("--out", required=True, type=Path, help="directory for the new files")
    p.add_argument("--label", default="rescored", help="name of the file and heading")
    p.add_argument("--replay", action="store_true",
                   help="also measure shorten-note (needs the seeded local Postgres)")
    args = p.parse_args(argv)
    paths = [args.out / f"{args.label}.json", args.out / f"{args.label}.md"]
    if any(x.exists() for x in paths):
        sys.exit(f"refusing to overwrite {paths[0].with_suffix('')}.*")
    rows = load(args.batches, args.replay)
    agg = aggregate(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    with paths[0].open("x") as f:   # "x": fails if another run wrote it in the meantime
        f.write(json.dumps({"batches": [b.name for b in args.batches],
                            "summary": agg, "reviews": rows}, indent=1) + "\n")
    with paths[1].open("x") as f:
        f.write(markdown(args.label, agg))
    print(paths[1].read_text())


if __name__ == "__main__":
    main()
