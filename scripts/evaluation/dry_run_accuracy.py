"""Compare the dry run with the real runner on saved swarm plans (no model calls).

Usage: uv run python scripts/evaluation/dry_run_accuracy.py --replay <replay.jsonl> --out <new.jsonl> <review folder> ...

--replay is the output of scripts/evaluation/replay_candidates.py for the same folders; repeat it for more
files. Reruns today's dry run on every plan and counts the bad plans it misses and the good plans
it wrongly flags. Evaluation side only: never show the output to agents.
"""

import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "evaluation")]


def tally(rows: list[dict]) -> dict:
    bad = [r for r in rows if r["verdict"] == "FAIL"]
    good = [r for r in rows if r["verdict"] == "PASS"]
    return {"bad": len(bad), "bad_flagged": sum(r["problems"] > 0 for r in bad),
            "bad_missed": sum(r["problems"] == 0 for r in bad),
            "good": len(good), "good_flagged": sum(r["problems"] > 0 for r in good),
            "not_judged": len(rows) - len(bad) - len(good)}


def key(row: dict) -> tuple:
    """A review can have several rounds, each numbering its plans from 1."""
    return row["review"], row["round"], row["candidate"]


def read_verdicts(paths) -> dict:
    return {key(r): r["verdict"] for path in paths for r in
            map(json.loads, Path(path).read_text().splitlines())}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reviews", nargs="+", type=Path)
    p.add_argument("--replay", action="append", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args(argv)
    if a.out.exists():
        sys.exit(f"refusing to overwrite {a.out}")
    os.environ["MIGPROTO_DRY_RUN_FACTS"] = "1"   # read when migproto.dry_run.preflight is imported
    from migproto import runner_api
    from migproto.agents.topologies import swarm
    from replay_candidates import jobs

    verdicts = read_verdicts(a.replay)
    todo = [j for review in a.reviews for j in jobs(review)]
    missing = [key(j) for j in todo if key(j) not in verdicts]
    if missing:
        sys.exit(f"no runner verdict for {missing[:3]} ({len(missing)} plans)")
    rows, lock = [], threading.Lock()

    def check(job: dict) -> None:
        report = runner_api.dry_run(job["scenario"], job["plan"])
        row = {"review": job["review"], "round": job["round"], "candidate": job["candidate"],
               "scenario": job["scenario"],
               "verdict": verdicts[key(job)],
               "problems": swarm.problems(report), "flags": report.get("flags"),
               "first_error": report["first_error"]}
        with lock, a.out.open("a") as f:
            rows.append(row)
            f.write(json.dumps(row) + "\n")

    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(check, todo))
    print(json.dumps(tally(rows)))


if __name__ == "__main__":
    main()
