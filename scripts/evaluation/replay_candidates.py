"""Run every candidate plan of saved swarm reviews through the real runner (no model calls).

Usage: .venv/bin/python scripts/evaluation/replay_candidates.py --out <new file.jsonl> [--workers 3] runs/<review> ...

A swarm review executes only the plan it chose. This executes all of them, to separate three
causes of a failure: no planner had a good plan, the choice missed it, or the repair did not
help. Evaluation side only: results are never shown to agents. Each line of the output is one
distinct plan. A plan that runs past --timeout is recorded as a timeout, not as a runner FAIL.
"""

import argparse
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def jobs(review: Path) -> list[dict]:
    from migproto.agents.loop import scenario_facts
    request = json.loads((review / "agents" / "review-request.json").read_text())
    scenario = request.get("scenario") or request.get("scenario_id") or "rename-note"
    out = []
    for path in sorted((review / "agents").glob("swarm-*-*.json")):
        saved = json.loads(path.read_text())
        rnd, n = map(int, re.fullmatch(r"swarm-(\d+)-(\d+)", path.stem).groups())
        out.append({"review": review.name, "scenario": scenario, "round": rnd, "candidate": n,
                    "planners": saved["planners"], "plan_id": saved["plan"]["plan_id"],
                    "agent_recommendation": saved["plan"].get("recommendation"),
                    "dry_run_error": (saved["dry_run"].get("first_error") or {}).get("error"),
                    "plan": scenario_facts.runner_plan(saved["plan"])})
    return out


def execute(job: dict, worker: int, timeout: float) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MIGPROTO_", "LANGFUSE_"))}
    port = 8001 + 10 * worker
    env.update(MIGPROTO_PORT_OLD=str(port), MIGPROTO_PORT_NEW=str(port + 1),
               MIGPROTO_CACHE_URL=f"redis://127.0.0.1:56379/{worker}",
               MIGPROTO_LOCK_PATH=str(ROOT / "runs" / f".migproto-execution-w{worker}.lock"))
    with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
        json.dump(job["plan"], f)
        f.flush()
        p = subprocess.Popen([sys.executable, "-m", "migproto", "staged", "--plan", f.name,
                              "--scenario", job["scenario"], "--provenance", "replay",
                              "--tests", ""],   # swarm and solo reviews add no tester cases
                             cwd=ROOT, env=env, text=True, start_new_session=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            text = p.communicate(timeout=timeout)[0]
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            return {"verdict": "TIMEOUT", "failed_checks": []}
    found = re.findall(r"-> (\S+/runs/\S+)", text)
    if not found:
        return {"verdict": "ERROR", "failed_checks": [], "error": text[-400:]}
    run = Path(found[-1])
    summary = json.loads((run / "summary.json").read_text())
    events = [json.loads(x) for x in (run / "events.jsonl").read_text().splitlines()]
    return {"verdict": summary["verdict"], "run_id": run.name,
            "seconds": summary.get("elapsed_s"),
            "failed_checks": [e["name"] for e in events
                              if e.get("kind") == "check" and e.get("status") == "FAIL"]}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reviews", nargs="+", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--first-worker", type=int, default=5)
    p.add_argument("--timeout", type=float, default=180)
    a = p.parse_args(argv)
    if a.out.exists():
        sys.exit(f"refusing to overwrite {a.out}")
    todo, lock = queue.Queue(), threading.Lock()
    for review in a.reviews:
        for job in jobs(review):
            todo.put(job)

    def work(worker: int) -> None:
        while True:
            try:
                job = todo.get_nowait()
            except queue.Empty:
                return
            row = {**{k: v for k, v in job.items() if k != "plan"},
                   **execute(job, worker, a.timeout)}
            with lock, a.out.open("a") as f:
                f.write(json.dumps(row) + "\n")

    threads = [threading.Thread(target=work, args=(a.first_worker + i,)) for i in range(a.workers)]
    [t.start() for t in threads]
    [t.join() for t in threads]


if __name__ == "__main__":
    main()
