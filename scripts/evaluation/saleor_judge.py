"""Judge plans with Saleor's own tests (see migproto/apps/saleor/saleor_tests.py). No model calls.

Usage:
  uv run python scripts/evaluation/saleor_judge.py --out <new file.jsonl> runs/<review> ...
  uv run python scripts/evaluation/saleor_judge.py --out <new file.jsonl> --plan rename-note=plan.json ...

For a review it judges the last plan the runner executed, next to the runner's verdict, which
stays as it was. A review without an executed plan is recorded as such. About 2 minutes for a bad
plan and 4 for a good one, plus one-time baselines. Evaluation side only: never show the output
to agents. Do not run it beside a review batch that uses the same worker numbers.
"""

import argparse
import json
import queue
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from migproto.apps.saleor import saleor_tests  # noqa: E402
from migproto.definitions import scenarios  # noqa: E402


def review_job(run: Path) -> dict:
    summary = json.loads((run / "summary.json").read_text())
    # A crashed review has no scenario in its summary.
    request = run / "agents" / "review-request.json"
    asked = json.loads(request.read_text()).get("scenario") if request.exists() else None
    job = {"review": run.name, "scenario": summary.get("scenario") or asked or "rename-note",
           "topology": summary.get("topology"), "runner_verdict": summary["verdict"]}
    attempts = summary.get("attempts") or []
    if attempts:
        path = run / f"plan-{attempts[-1]['plan_id']}.json"
        job["plan"] = json.loads(path.read_text())
    return job


def plan_job(text: str) -> dict:
    scenario, _, path = text.partition("=")
    return {"plan_file": path, "scenario": scenarios.get(scenario).id,
            "plan": json.loads(Path(path).read_text())}


def run(jobs: list[dict], workers: int, first_worker: int, done) -> None:
    """Calls done(row) for each job, from worker threads."""
    def drain(todo: queue.Queue, work) -> None:
        def loop(cache: int) -> None:
            while True:
                try:
                    item = todo.get_nowait()
                except queue.Empty:
                    return
                work(item, cache)
        threads = [threading.Thread(target=loop, args=(first_worker + i,)) for i in range(workers)]
        [t.start() for t in threads]
        [t.join() for t in threads]

    ready = [j for j in jobs if "plan" in j]
    # Shared templates and baselines first, so that workers do not build the same one twice.
    # An error here comes back as each affected plan's own verdict.
    wanted: dict[tuple, str] = {}
    for sid in {j["scenario"] for j in ready}:
        sc = scenarios.get(sid)
        new = (sc.variants.get("apply") or next(iter(sc.variants.values()))).version
        wanted.setdefault(("old", sc.old_version), sid)
        wanted.setdefault(("new", new), sid)
    for old in sorted({scenarios.get(j["scenario"]).old_version for j in ready}):
        saleor_tests.template(old, first_worker)
    todo: queue.Queue = queue.Queue()
    for (which, _), sid in wanted.items():
        todo.put((sid, which))

    def prepare(item, cache):
        try:
            saleor_tests.baseline(*item, cache)
        except Exception as exc:
            print(f"baseline {item}: {exc}", file=sys.stderr)
    drain(todo, prepare)

    def judge(job, cache):
        row = {k: v for k, v in job.items() if k != "plan"}
        t0 = time.monotonic()
        if "plan" in job:
            try:
                row["saleor"] = saleor_tests.judge(job["scenario"], job["plan"], cache)
            except Exception as exc:   # every plan gets a row, and the worker goes on
                row["saleor"] = {"verdict": "error", "reason": f"{type(exc).__name__}: {exc}"}
            if "runner_verdict" in job:
                row["both"] = saleor_tests.both(job["runner_verdict"], row["saleor"]["verdict"])
        else:
            row["saleor"] = {"verdict": "error", "reason": "the review executed no plan"}
            row["both"] = job["runner_verdict"] if job["runner_verdict"] != "PASS" else "ERROR"
        row["seconds"] = round(time.monotonic() - t0, 1)
        done(row)
    todo = queue.Queue()
    [todo.put(j) for j in jobs]
    drain(todo, judge)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reviews", nargs="*", type=Path)
    p.add_argument("--plan", action="append", default=[], metavar="SCENARIO=FILE")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--first-worker", type=int, default=8, help="also the Redis database number")
    a = p.parse_args(argv)
    if a.out.exists():
        sys.exit(f"refusing to overwrite {a.out}")
    jobs = [review_job(r) for r in a.reviews] + [plan_job(t) for t in a.plan]
    if not jobs:
        sys.exit("nothing to judge")
    if not 1 <= a.first_worker <= a.first_worker + a.workers - 1 <= 15:
        sys.exit("workers must stay within Redis databases 1 to 15")
    lock = threading.Lock()

    def done(row: dict) -> None:
        with lock, a.out.open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(row.get("review") or row.get("plan_file"), row["saleor"]["verdict"],
              row["saleor"].get("reason") or "", flush=True)
    run(jobs, a.workers, a.first_worker, done)


if __name__ == "__main__":
    main()
