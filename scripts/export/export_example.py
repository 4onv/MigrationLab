"""Copy a small, sanitized subset of a saved run into a new examples/<name>/.

Usage:
    uv run python scripts/export/export_example.py runs/<run-dir> <fixture-name> --kind <kind>

Sanitization: absolute repository and home paths are replaced, model transcripts are
reduced to per-call metadata (latency, token usage, errors) without prompts, and server
logs are not copied. Outcomes and provenance fields are copied unchanged.

The fixture name must be new: an existing fixture is never replaced. The source is validated
and scanned before anything is written (scripts/export/safe_export.py).
"""

import argparse
import json
import sys
from pathlib import Path

import safe_export
from safe_export import ExportError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT = "migproto.events/v0"   # records from before events named their contract

COPY_PATTERNS = [
    "summary.json", "events.jsonl", "evidence.json", "reproduce.sh", "plan-*.json",
    "sql/*.sql", "agents/investigator.json", "agents/planner-*.json",
    "agents/tester-propose-*.json", "agents/tester-report-*.json", "agents/search_hits.json",
    "agents/preflight-*.json",
]


def model_calls(run: Path) -> list[dict]:
    calls = []
    for path in sorted((run / "agents").glob("transcript-*.json")):
        role = path.stem.removeprefix("transcript-")
        for entry in safe_export.parse_json(safe_export.read_text(path, run), path, list):
            if not isinstance(entry, dict):
                raise ExportError(f"{path}: expected a list of JSON objects")
            calls.append({"role": role, "call_attempt": entry.get("attempt"),
                          "seconds": entry.get("seconds"), "usage": entry.get("usage"),
                          "error": entry.get("error")})
    return calls


def export(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("run", type=Path)
    p.add_argument("name", help="new directory name under examples/")
    p.add_argument("--kind", required=True)
    p.add_argument("--note", default="")
    args = p.parse_args(argv)
    run = args.run.resolve()
    examples = ROOT / "examples"
    if examples.is_symlink():
        raise ExportError(f"{examples}: is a symlink")
    out = examples / safe_export.safe_name(args.name, "fixture name")
    safe_export.check_target(out, [run], allow=("examples",))

    summary_path, events_path = run / "summary.json", run / "events.jsonl"
    summary = safe_export.parse_json(safe_export.read_text(summary_path, run), summary_path, dict)
    events = safe_export.parse_jsonl(safe_export.read_text(events_path, run), events_path)
    if not summary or not events:
        raise ExportError(f"{run}: empty summary.json or events.jsonl")
    bundle = safe_export.Bundle()
    for pattern in COPY_PATTERNS:
        for src in sorted(run.glob(pattern)):
            if not src.is_dir():
                bundle.add(src.relative_to(run).as_posix(), safe_export.read_checked(src, run))
    copied = list(bundle.files)
    calls = model_calls(run)
    if calls:
        bundle.add("agents/model_calls.json", json.dumps(calls, indent=2))
    manifest = {
        "fixture": args.name,
        "kind": args.kind,
        "contract_version": events[0].get("contract_version", DEFAULT_CONTRACT),
        "source_run_id": run.name,
        "verdict": summary.get("verdict"),
        "checks_total": summary.get("checks_total"),
        "checks_failed": summary.get("checks_failed"),
        "files": copied + (["agents/model_calls.json (derived from transcripts)"] if calls else []),
        "sha256": bundle.sha256(),
        "sanitization": [
            "absolute repo path -> <repo>, home path -> <home>",
            "model transcripts reduced to role/latency/usage/error (prompts and responses dropped)",
            "server, migration and pytest logs not copied",
        ],
        "note": args.note,
    }
    bundle.add("manifest.json", json.dumps(manifest, indent=2))
    out = safe_export.publish(out, bundle, [run], allow=("examples",))
    print(f"wrote {out} ({len(copied)} files)")
    return 0


def main(argv=None) -> int:
    return safe_export.run_cli(export, argv)


if __name__ == "__main__":
    sys.exit(main())
