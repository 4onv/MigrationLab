"""Export an open dataset: seed rows, scenario catalogue, recorded Lightning reviews.

Usage: uv run python scripts/export/export_dataset.py [--runs runs] --out <new-dir>

The committed research/snapshots/dataset/ is a historical snapshot (226 reviews, 14 scenarios) and is never a valid
target. <new-dir> must be new or empty. All inputs are validated before anything is written.

Needs the local Postgres from `migproto setup` with the seed template (`migproto baseline`).
Reads run directories read-only. Writes, under <new-dir>:
  seed/account_user.jsonl      start-state rows of the table every scenario changes
  scenarios/scenarios.json     every scenario definition now in migproto/definitions/scenarios.py
  reviews/reviews.jsonl        one row per recorded Nemotron 3.5 Lightning review
  reviews/plans/<run_id>.json  the final plan of each review that saved one
  MANIFEST.json                counts and SHA-256 per file
Home and repository paths are replaced; the export fails on anything that looks like a credential.
"""

import argparse
import dataclasses
import importlib.util
import json
import re
import sys
from pathlib import Path

import safe_export
from safe_export import ExportError

from migproto.databases.postgresql import db
from migproto.core.config import SEED_DB
from migproto.definitions import scenarios

ROOT = Path(__file__).resolve().parents[2]
MODEL = "nemotron-3.5-lightning"
SEED_COLUMNS = ("id", "email", "first_name", "last_name", "note", "is_staff", "is_active")


def _score_target():
    spec = importlib.util.spec_from_file_location("score", ROOT / "scripts/brev/score_scenarios.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.target


def seed_rows() -> list[tuple]:
    cols = ", ".join(SEED_COLUMNS)
    with db.connect(SEED_DB) as conn:
        return conn.execute(f"SELECT {cols} FROM account_user ORDER BY id").fetchall()


def export_seed(bundle: safe_export.Bundle) -> int:
    rows = seed_rows()
    bundle.add("seed/account_user.jsonl", "".join(
        json.dumps(dict(zip(SEED_COLUMNS, r, strict=True)), ensure_ascii=False) + "\n"
        for r in rows))
    return len(rows)


def export_scenarios(bundle: safe_export.Bundle) -> int:
    items = [dataclasses.asdict(s) for s in scenarios.SCENARIOS.values()]
    bundle.add("scenarios/scenarios.json", json.dumps(items, indent=1, ensure_ascii=False) + "\n")
    return len(items)


# Batches whose CONFIG-NOTE is missing or does not name the configuration; mapping from
# research/results/results.md (configuration A settings, H second half, I, scenario sweeps 1-2).
BATCH_LABELS = {
    "brev-batch-20261017-184356": "A", "brev-batch-20261017-185514": "A",
    "brev-batch-20261017-191348": "A", "brev-batch-20261017-204405": "SWEEP-1",
    "brev-batch-20261017-212229": "SWEEP-2", "brev-batch-20261018-013233": "H",
    "brev-batch-20261018-082105": "I",
}


def _batches(runs: Path) -> dict[str, dict]:
    """run_id -> {batch_id, configuration, infrastructure} from supervisor batch records."""
    out = {}
    for b in sorted(runs.glob("brev-batch-*")):
        note, infra = (safe_export.read_text(b / name, runs) if (b / name).is_file() else ""
                       for name in ("CONFIG-NOTE", "INFRA-NOTE"))
        m = re.search(r"\bconfiguration\s+([A-Z0-9_-]+)\b", note, re.IGNORECASE)
        path = b / "runs.jsonl"
        if not path.is_file():
            continue
        for rec in safe_export.parse_jsonl(safe_export.read_text(path, runs), path):
            rid = rec.get("run_id")
            if rid:
                safe_export.safe_name(rid, f"{path}: run_id")
                label = BATCH_LABELS.get(b.name) or (m.group(1).upper() if m else "SMOKE")
                out[rid] = {"batch_id": b.name, "configuration": label,
                            "_topology": rec.get("topology"), "_scenario": rec.get("scenario"),
                            "batch_index": rec.get("n"), "infrastructure_failure": rid in infra}
    return out


def export_reviews(runs: Path, bundle: safe_export.Bundle) -> int:
    target = _score_target()
    batches = _batches(runs)
    lines = []
    for summary in sorted(runs.glob("*-agent-loop-llm/summary.json")):
        s = safe_export.parse_json(safe_export.read_text(summary, runs), summary, dict)
        run_id = safe_export.safe_name(s.get("run_id") or summary.parent.name,
                                       f"{summary}: run_id")
        # Every Brev batch served Lightning; a review that failed before its first model
        # call (e.g. a port clash) has no model in summary.json but still counts.
        if s.get("model") != MODEL and run_id not in batches:
            continue
        batch = dict(batches.get(run_id, {"batch_id": None, "configuration": None,
                                          "batch_index": None, "infrastructure_failure": False}))
        topology = s.get("topology") or batch.get("_topology")
        scenario = s.get("scenario") or batch.get("_scenario") or "rename-note"
        batch.pop("_topology", None)
        batch.pop("_scenario", None)
        safe_export.safe_name(scenario, f"{summary}: scenario")
        try:
            tgt = target(scenario)
        except (OSError, ValueError, KeyError) as e:
            raise ExportError(f"{summary}: no usable expected outcome for {scenario!r}") from e
        rec = s.get("runner_recommendation")
        matched = s.get("verdict") == tgt["verdict"] and rec in tgt["recommendations"]
        if scenario == "rename-note" and not rec:   # rename runs predate recommendations
            matched = s.get("verdict") == "PASS"
        attempts = s.get("attempts") or []
        totals = s.get("agent_totals") or {}
        if (not isinstance(attempts, list) or not all(isinstance(a, dict) for a in attempts)
                or not isinstance(totals, dict)):
            raise ExportError(f"{summary}: malformed attempts or agent_totals")
        final_plan = None
        if attempts and attempts[-1].get("plan_id"):
            plan_id = safe_export.safe_name(attempts[-1]["plan_id"], f"{summary}: plan_id")
            p = summary.parent / f"plan-{plan_id}.json"
            if p.is_file():
                final_plan = f"plans/{run_id}.json"
                bundle.add(f"reviews/{final_plan}", safe_export.read_checked(p, runs))
        row = {
            "run_id": run_id, "scenario": scenario, "topology": topology,
            "model": s.get("model") or MODEL, **batch,
            "verdict": s.get("verdict"), "reason": s.get("reason"),
            "runner_recommendation": rec, "agent_recommendation": s.get("recommendation"),
            "expected": tgt, "matches_expected": matched,
            "attempts": [{"attempt": a.get("attempt"), "plan_id": a.get("plan_id"),
                          "ok": a.get("ok"), "halted": a.get("halted"),
                          "failed_checks": a.get("failed_checks") or []} for a in attempts],
            "checks_total": s.get("checks_total"), "checks_failed": s.get("checks_failed"),
            "budget": {k: totals.get(k) for k in ("max_revisions", "max_model_calls",
                                                   "max_total_tokens", "max_wall_seconds")},
            "usage": {k: totals.get(k) for k in ("model_calls", "prompt_tokens",
                                                  "completion_tokens", "total_tokens",
                                                  "model_seconds", "wall_seconds",
                                                  "exhausted_reason")},
            "final_plan": final_plan,
        }
        lines.append(json.dumps(row, ensure_ascii=False) + "\n")
    bundle.add("reviews/reviews.jsonl", "".join(lines))
    return len(lines)


def export(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=str(ROOT / "runs"))
    ap.add_argument("--out", required=True, help="new or empty directory outside research/snapshots/dataset/")
    args = ap.parse_args(argv)
    runs = Path(args.runs).resolve()
    safe_export.check_target(args.out, [runs])
    bundle = safe_export.Bundle()
    reviews = export_reviews(runs, bundle)
    if not reviews:
        raise ExportError(f"{runs}: no Lightning reviews found")
    # The database is read last, so a bad source is refused without touching it.
    counts = {"seed_rows": export_seed(bundle), "scenarios": export_scenarios(bundle),
              "reviews": reviews}
    if not all(counts.values()):
        raise ExportError(f"empty input: {counts}")
    bundle.add("MANIFEST.json", json.dumps({"counts": counts, "sha256": bundle.sha256()}, indent=1)
               + "\n")
    safe_export.publish(args.out, bundle, [runs])
    print(json.dumps(counts))
    return 0


def main(argv=None) -> int:
    return safe_export.run_cli(export, argv)


if __name__ == "__main__":
    sys.exit(main())
