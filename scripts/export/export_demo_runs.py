"""Export the recorded Nemotron 3.5 Lightning runs and Brev batch records for the hosted UI.

Usage:
    uv run python scripts/export/export_demo_runs.py [--src runs] --out <new-dir>

Writes <new-dir>/ and <new-dir>.tar.xz beside it. The directory must be new or empty, the archive
must not exist, and both must be outside the committed snapshots, so research/snapshots/demo/runs.tar.xz (which
render.yaml unpacks at build time) is never replaced. Name the directory `runs` if the archive is
meant to succeed that one. File modification times are kept, because the UI calls a batch without
a DONE line "running" until its supervisor.log has been quiet for 45 minutes.

Copies only what the review UI reads. Runs: summary, events, plans, SQL and the agents' JSON
outputs. Batches: supervisor.log, runs.jsonl, CONFIG-NOTE, INFRA-NOTE, STOP, request files.
Left out: model transcripts (full prompts), Langfuse trace links, server and migration logs,
per-run supervisor output, serving env files, environment dumps and vLLM logs. Only runs whose
provenance is agent:nemotron-3.5-lightning are copied, so local stand-in, scripted and
development-model runs never appear next to the Lightning results. Home and repository paths
are replaced; the export fails, before writing, if anything that looks like a credential remains.
"""

import argparse
import hashlib
import re
import sys
from pathlib import Path

import safe_export
from safe_export import ExportError

ROOT = Path(__file__).resolve().parents[2]
PROVENANCE = "agent:nemotron-3.5-lightning"
RUN_FILES = ["summary.json", "events.jsonl", "request.json", "plan-*.json", "sql/*.sql",
             "agents/*.json"]
AGENT_EXCLUDE = re.compile(r"(transcript-.*|trace)\.json\Z")
BATCH_FILES = ["supervisor.log", "runs.jsonl", "CONFIG-NOTE", "INFRA-NOTE", "STOP",
               "request*.json"]


def lightning(run: Path) -> bool:
    path = run / "summary.json"
    if not path.exists() and not path.is_symlink():
        return False    # the run never finished
    summary = safe_export.parse_json(safe_export.read_text(path, run), path, dict)
    return summary.get("provenance") == PROVENANCE


def export(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(ROOT / "runs"))
    ap.add_argument("--out", required=True,
                    help="new or empty directory; <out>.tar.xz must not exist")
    args = ap.parse_args(argv)
    src = Path(args.src).resolve()
    safe_export.check_target(args.out, [src], archive=True)
    bundle = safe_export.Bundle()
    runs = batches = 0
    for d in sorted(p for p in src.iterdir() if p.is_dir()):
        if d.name.startswith("brev-batch-"):
            patterns = BATCH_FILES
            batches += 1
        elif lightning(d):
            patterns = RUN_FILES
            runs += 1
        else:
            continue
        for pattern in patterns:
            for f in sorted(d.glob(pattern)):
                if f.is_dir() or AGENT_EXCLUDE.search(f.name):
                    continue
                # A log may hold stray bytes; everything else must be valid text.
                errors = "replace" if f.suffix == ".log" else "strict"
                text = safe_export.read_checked(f, src, errors)
                bundle.add(f.relative_to(src).as_posix(), text, f.stat().st_mtime_ns)
    if not runs:
        raise ExportError(f"{src}: no Lightning runs found")
    out = safe_export.publish(args.out, bundle, [src], archive=True)
    archive = safe_export.archive_path(out)
    print(f"exported {runs} Lightning runs and {batches} batches to {out} and {archive}")
    print(f"sha256 {hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}")
    return 0


def main(argv=None) -> int:
    return safe_export.run_cli(export, argv)


if __name__ == "__main__":
    sys.exit(main())
