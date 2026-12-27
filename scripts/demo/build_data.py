"""Collect the demo video's facts from the recorded fixtures in examples/.

    uv run python scripts/demo/build_data.py     # writes scripts/demo/data.js

Nothing in the video is typed in by hand if a record holds it.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "examples" / "agent-repair-move-columns"
UNSAFE = ROOT / "examples" / "unsafe-rename"


def attempt(events: list[dict], number: int) -> dict:
    mine = [e for e in events if (e.get("attempt_id") or "").endswith(f"/a{number}")]
    start = next(e["t"] for e in mine if e["kind"] == "scenario")
    checks = [e for e in mine if e["kind"] == "check"]
    count: dict[str, int] = {}
    for c in checks:
        count[c["outcome"]] = count.get(c["outcome"], 0) + 1
    traffic = next(e for e in mine if e["kind"] == "strict_traffic")
    errors = next(c for c in checks if c["name"] == "strict.app_errors")["observed"]
    return {
        "seconds": round(checks[-1]["t"] - start, 1),
        "stages": [{"t": round(e["t"] - start, 1), "id": e["stage"],
                    "kind": e.get("phase") or e["stage_kind"]}
                   for e in mine if e["kind"] == "stage"],
        "checks": [{"t": round(c["t"] - start, 1), "name": c["name"], "outcome": c["outcome"]}
                   for c in checks],
        "count": count,
        "traffic": {"old": traffic["old"], "new": traffic["new"],
                    "failed": errors["failed_requests"]},
    }


def create_table(name: str) -> str:
    plan = json.loads((REVIEW / name).read_text())
    return next(s for st in plan["stages"] for s in st.get("sql", [])
                if s.startswith("CREATE TABLE"))


def main() -> None:
    events = [json.loads(line) for line in (REVIEW / "events.jsonl").read_text().splitlines()]
    calls = json.loads((REVIEW / "agents" / "model_calls.json").read_text())
    unsafe = json.loads((UNSAFE / "evidence.json").read_text())
    data = {
        "run": json.loads((REVIEW / "manifest.json").read_text())["source_run_id"],
        "a1": attempt(events, 1), "a2": attempt(events, 2),
        "dry": [json.loads((REVIEW / "agents" / f"preflight-{n}.json").read_text())
                for n in ("1", "1-2", "1-3", "2")],
        "table": [create_table("plan-a1-saleor-customer-profile.json"),
                  create_table("plan-a2-saleor-customer-profile.json")],
        "calls": len(calls), "tokens": sum(c["usage"]["total_tokens"] for c in calls),
        "wall": round(events[-1]["t"]),
        "unsafe": {k: unsafe[k].split("\n")[0] for k in
                   ("old_read_error", "old_write_error", "old_create_error")},
    }
    data["dry"] = [{"first_error": d["first_error"], "flags": d["flags"]} for d in data["dry"]]
    out = Path(__file__).with_name("data.js")
    out.write_text("window.DATA = " + json.dumps(data, indent=1) + ";\n")
    print(f"wrote {out}: {data['calls']} calls, {data['tokens']} tokens, "
          f"a1 {data['a1']['count']}, a2 {data['a2']['count']}")


if __name__ == "__main__":
    main()
