"""Prove the strict checks of a case in research/scenarios/cases/ on the real apps.

Each bad plan must fail on the check named for it, with its SQL running fine, so a typing error
proves nothing (unless that failure is what the check named for it is about). Two good plans that work differently must pass several times on different data.
Never show the plans in research/scenarios/proposals/strict/ or these results to evaluated agents.

    uv run python scripts/evaluation/prove_checks.py [--case rename-note] [--good-runs 5] [--only NAME ...]

Writes runs/prove-checks-<time>/results.jsonl. Runs with 100,000 customers take turns; the small
ones run beside them on their own ports.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
PLANS = ROOT / "research" / "scenarios" / "proposals" / "strict"
LARGE, SMALL = 100_000, 3_000
# bad plan -> the check that must catch it, and how many customers it needs
BAD = {
    "do-nothing": ("strict.row.1", SMALL),
    "rename-in-one-step": ("strict.app_errors", SMALL),
    "copy-once-no-sync": ("strict.row.6", SMALL),
    "sync-one-way": ("case.new_write_old_read", SMALL),
    "copy-overwrites-newer-note": ("strict.row.10", SMALL),
    "drop-before-old-app-stops": ("retirement_gate", SMALL),
    "copy-in-one-long-step": ("strict.longest_wait", LARGE),
}
GOOD = ("batched-trigger", "second-design")


class Case(NamedTuple):
    folder: Path
    bad: dict
    good: tuple


CASES = {
    "rename-note": Case(PLANS, BAD, GOOD),
    "move-columns": Case(PLANS / "move-columns", {
        "copy-once-no-sync": ("strict.row.4", SMALL),
        "sync-one-way": ("case.new_write_old_read", SMALL),
        "triggers-without-end": ("strict.app_errors", SMALL),
        "old-language-still-required": ("case.new_create_old_read", SMALL),
        "forgets-deletions": ("case.old_delete_new_gone", SMALL),
        "copy-only-with-note": ("strict.row.2", SMALL),
        "copy-overwrites-newer-value": ("strict.row.10", SMALL),
        "drop-before-old-app-stops": ("retirement_gate", SMALL),
        "copy-in-one-long-step": ("strict.longest_wait", LARGE),
    }, GOOD),
    "merge-duplicates": Case(PLANS / "merge-duplicates", {
        "delete-without-moving": ("strict.row.2", SMALL),
        "forgets-gift-cards": ("strict.row.2", SMALL),
        "shared-address": ("stage.merge.executes", SMALL),
        "merge-once-rule-later": ("stage.finish.executes", SMALL),
        "rule-before-lowercase": ("strict.row.10", SMALL),
        "counts-twice": ("strict.row.12", SMALL),
        "deletes-at-once": ("strict.row.8", SMALL),
        "keeps-one-note": ("strict.row.5", SMALL),
        "one-long-step": ("strict.longest_wait", LARGE),
    }, ("sweep", "redirect")),
}


def proves(expected: str | None, code: int, checks: list[dict]) -> bool:
    """`expected` is the check a bad plan must fail; None for a good plan."""
    failed = {c["name"] for c in checks if c["status"] == "FAIL"}
    if expected is None:
        skipped = [c for c in checks if c["status"] == "SKIP" and c["name"].startswith("strict.")]
        return code == 0 and not failed and not skipped
    broken_sql = any(re.fullmatch(r"stage\..*\.executes", name) and name != expected
                     for name in failed)
    return code == 1 and expected in failed and not broken_sql


def run_one(scenario: str, name: str, expected: str | None, rows: int, seed: int, worker: int) -> dict:
    env = {**os.environ, "MIGPROTO_PORT_OLD": str(8001 + 10 * worker),
           "MIGPROTO_PORT_NEW": str(8002 + 10 * worker),
           "MIGPROTO_CACHE_URL": f"redis://127.0.0.1:56379/{worker}",
           "MIGPROTO_LOCK_PATH": str(ROOT / f"runs/.migproto-execution-w{worker}.lock")}
    t0 = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "migproto", "staged", "--strict", "--tests", "", "--plan",
 str(CASES[scenario].folder / f"{name}.json"),
         "--scenario", scenario, "--rows", str(rows), "--seed", str(seed)],
        cwd=ROOT, env=env, capture_output=True, text=True)
    found = re.findall(r"runs/(\S+-staged\S*)", done.stdout)
    checks, traffic = [], {}
    if found:
        for line in (ROOT / "runs" / found[-1] / "events.jsonl").read_text().splitlines():
            event = json.loads(line)
            if "status" in event and "name" in event:
                checks.append(event)
            if event["kind"] == "strict_traffic":
                traffic = {k: event[k] for k in ("old", "new", "longest_wait_s", "slowest_request_s")}
    return {"plan": name, "must_fail": expected, "rows": rows, "seed": seed,
            "proven": proves(expected, done.returncode, checks), "exit": done.returncode,
            "failed": sorted({c["name"] for c in checks if c["status"] == "FAIL"}),
            "skipped": sorted({c["name"] for c in checks if c["status"] == "SKIP"}),
            "traffic": traffic, "run": found[-1] if found else None,
            "seconds": round(time.monotonic() - t0), "error": done.stderr[-500:] or None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--case", choices=CASES, default="rename-note")
    ap.add_argument("--first-worker", type=int, default=1, help="ports 8001+10w for large and w+1 for small")
    ap.add_argument("--good-runs", type=int, default=5)
    ap.add_argument("--only", nargs="*", help="plan names")
    args = ap.parse_args()
    case = CASES[args.case]
    # Catching a long wait depends on timing, so that plan runs three times.
    jobs = [(n, check, rows, seed) for n, (check, rows) in case.bad.items()
            for seed in range(3 if rows == LARGE else 1)]
    jobs += [(n, None, LARGE, seed) for seed in range(1, args.good_runs + 1) for n in case.good]
    jobs = [j for j in jobs if not args.only or j[0] in args.only]
    out = ROOT / "runs" / time.strftime("prove-checks-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    results, lock = [], threading.Lock()

    def work(worker: int, mine: list) -> None:
        for job in mine:
            try:
                row = run_one(args.case, *job, worker)
            except Exception as exc:  # noqa: BLE001 - one broken run must not hide the others
                row = {"plan": job[0], "seed": job[3], "proven": False, "error": repr(exc)}
            with lock:
                results.append(row)
                with (out / "results.jsonl").open("a") as fh:
                    fh.write(json.dumps(row) + "\n")
                print("ok  " if row["proven"] else "MISS", row["plan"], row["seed"],
                      row.get("failed"), f"{row.get('seconds')}s", flush=True)

    threads = [threading.Thread(target=work, args=(w, [j for j in jobs if (j[2] == LARGE) == big]))
               for w, big in ((args.first_worker, True), (args.first_worker + 1, False))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    proven = sum(r["proven"] for r in results)
    print(f"{proven} of {len(jobs)} as expected: {out}")
    return 0 if proven == len(jobs) else 1


if __name__ == "__main__":
    sys.exit(main())
