"""Show saved agent reviews as a local page, and optionally send them to Langfuse.

  uv run python scripts/export/export_traces.py                 # runs/traces/index.html
  uv run python scripts/export/export_traces.py --langfuse      # also upload finished reviews

Reads runs/*-agent-loop-llm*/ and never writes into them. The page opens straight from disk.

--langfuse sends prompts, replies and reasoning to the project named by LANGFUSE_* in the
environment or .env. Local paths are replaced first, and the upload stops if the user name, the
host name or a key is still in the text. Uploaded reviews are listed in
runs/traces/uploaded.json and are not sent twice. Traces and scores are a viewer: the runner's
events.jsonl and summary.json stay the evidence.
"""

import argparse
import getpass
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from migproto import evals  # noqa: E402

NOTES = ROOT / "research" / "evaluation" / "evals" / "not-counted.json"
PAGE = ROOT / "scripts" / "export" / "traces_page.html"
LIMIT = 3_000_000   # bytes per request


def _hash(text: str, chars: int) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:chars]


def trace_id(run_id: str) -> str:
    return _hash(run_id, 32)


def _span(review: dict, key: str, name: str, start: float, end: float, fields: dict) -> dict:
    trace = {
        "langfuse.environment": "arc", "session.id": review["run_id"],
        "langfuse.trace.name": f"{review['scenario']} / {review['topology']}",
        "langfuse.trace.tags": [f"scenario:{review['scenario']}",
                                f"topology:{review['topology']}",
                                f"verdict:{review['verdict'] or 'unfinished'}",
                                "counted" if review.get("counted", True) else "not-counted"]}

    def value(v):
        if isinstance(v, bool):
            return {"boolValue": v}
        if isinstance(v, int):
            return {"intValue": str(v)}
        if isinstance(v, float):
            return {"doubleValue": v}
        if isinstance(v, list) and all(isinstance(x, str) for x in v):
            return {"arrayValue": {"values": [{"stringValue": x} for x in v]}}
        return {"stringValue": v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}

    fields = {f"langfuse.observation.{k}": v for k, v in fields.items() if v is not None}
    return {"traceId": trace_id(review["run_id"]), "spanId": _hash(f"{review['run_id']}/{key}", 16),
            "name": name, "kind": 1, "startTimeUnixNano": str(int(start * 1e9)),
            "endTimeUnixNano": str(int(max(end, start) * 1e9)),
            "attributes": [{"key": k, "value": value(v)} for k, v in (trace | fields).items()]}


def spans(review: dict) -> list[dict]:
    """The review, then its calls, dry runs and executed plans in time order."""
    root = _span(review, "review", f"{review['scenario']} / {review['topology']}",
                 review["start"], review["end"], {
        "type": "agent", "input": json.dumps({"run_id": review["run_id"], **review["settings"]}),
        "output": json.dumps({"verdict": review["verdict"], "reason": review["reason"],
                              "scores": evals.score(review)}),
        "level": "DEFAULT" if review["verdict"] == "PASS" else "WARNING",
        "status_message": review["reason"] or review.get("note"),
        "metadata.run_id": review["run_id"]})
    out = []
    for c in review["calls"]:
        who = f"{c['role']} {c['planner']}" if c["planner"] else c["role"]
        name = f"round {c['round']}: {who}, {c['step']}" + (
            f", reply {c['reply']}" if c["reply"] > 1 else "")
        out.append(_span(review, c["id"], name, c["start"], c["end"], {
            "type": "generation", "model.name": review["model"],
            "input": json.dumps(c["messages"], ensure_ascii=False),
            "output": json.dumps({"reply": c["response"], "thinking": c["reasoning"]},
                                 ensure_ascii=False),
            "usage_details": json.dumps({"input": c["prompt_tokens"],
                                         "output": c["completion_tokens"]})
            if c["prompt_tokens"] is not None else None,
            "level": {"ok": "DEFAULT", "server_fault": "ERROR"}.get(c["outcome"], "WARNING"),
            "status_message": c["error"], "metadata.outcome": c["outcome"],
            "metadata.round": c["round"], "metadata.step": c["step"],
            "metadata.finish_reason": c["finish_reason"]}))
        if c["dry_run"]:
            problems = c["dry_run"]["problems"]
            out.append(_span(review, c["id"] + "/dry-run", f"round {c['round']}: dry run of {who}",
                             c["end"], c["end"], {
                "type": "tool", "input": c["request"],
                "output": json.dumps({"problems": problems}, ensure_ascii=False),
                "level": "WARNING" if problems else "DEFAULT",
                "status_message": problems[0][:500] if problems else None,
                "metadata.problems": len(problems)}))
    for a in review["attempts"]:
        out.append(_span(review, f"run-{a['attempt']}", f"round {a['attempt']}: runner",
                         a["start"], a["end"], {
            "type": "tool", "input": a["plan_id"] or "",
            "output": json.dumps({k: a[k] for k in ("ok", "failed_checks", "halted")}),
            "level": "DEFAULT" if a["ok"] else "WARNING",
            "status_message": a["halted"] or ", ".join(a["failed_checks"])[:500] or None}))
    out = sorted(out, key=lambda s: int(s["startTimeUnixNano"]))
    return [root] + [s | {"parentSpanId": root["spanId"]} for s in out]


def scores(review: dict) -> list[dict]:
    out = []
    for name, value in evals.score(review).items():
        if value is None:
            continue
        kind = "BOOLEAN" if isinstance(value, bool) else "NUMERIC"
        out.append({"id": _hash(f"{review['run_id']}/{name}", 32), "name": name,
                    "traceId": trace_id(review["run_id"]), "dataType": kind,
                    "value": float(value), "environment": "arc",
                    "comment": evals.SCORES[name][0]})
    return out


def clean(text: str) -> str:
    return text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "~")


def refuse_private(text: str, words: list[str]) -> None:
    low = text.lower()
    if any(w and w.lower() in low for w in words):
        raise SystemExit("not uploaded: a private word (name, host or key) is still in a trace")


def batches(items: list[dict], limit: int = LIMIT):
    group, size = [], 0
    for item in items:
        n = len(json.dumps(item))
        if group and size + n > limit:
            yield group
            group, size = [], 0
        group.append(item)
        size += n
    if group:
        yield group


def settings() -> dict:
    env = {}
    if (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.startswith("LANGFUSE_"):
                env[key] = value.strip().strip("\"'")
    env.update({k: v for k, v in os.environ.items() if k.startswith("LANGFUSE_")})
    if not (env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY")):
        raise SystemExit("LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are not set")
    return env


def upload(reviews: list[dict], ledger: Path, limit: int | None = None) -> None:
    env = settings()
    base = env.get("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")
    auth = (env["LANGFUSE_PUBLIC_KEY"], env["LANGFUSE_SECRET_KEY"])
    done = json.loads(ledger.read_text()) if ledger.exists() else {}
    project = requests.get(f"{base}/api/public/projects", auth=auth, timeout=30).json()
    project = project["data"][0]["id"]
    private = [getpass.getuser(), os.uname().nodename, *auth]
    todo = []
    for r in reviews:   # check everything before anything leaves
        if r["run_id"] in done or r["verdict"] is None and not r.get("note"):
            continue
        body = json.loads(clean(json.dumps(spans(r), ensure_ascii=False)))
        marks = json.loads(clean(json.dumps(scores(r), ensure_ascii=False)))
        refuse_private(json.dumps([body, marks], ensure_ascii=False), private)
        todo.append((r["run_id"], body, marks))
    for run_id, body, marks in todo[:limit]:
        for group in batches(body):
            answer = requests.post(
                f"{base}/api/public/otel/v1/traces", auth=auth, timeout=60,
                headers={"x-langfuse-ingestion-version": "4"},
                json={"resourceSpans": [{"scopeSpans": [{"spans": group}]}]})
            answer.raise_for_status()
        with ThreadPoolExecutor(4) as pool:
            for answer in pool.map(lambda m: requests.post(
                    f"{base}/api/public/scores", auth=auth, json=m, timeout=30), marks):
                answer.raise_for_status()
        done[run_id] = f"{base}/project/{project}/traces/{trace_id(run_id)}"
        ledger.write_text(json.dumps(done, indent=1) + "\n")
        print("sent", run_id, len(body), "spans", len(marks), "scores")


def write_page(reviews: list[dict], out: Path, links: dict) -> None:
    (out / "calls").mkdir(parents=True, exist_ok=True)
    index = []
    for r in reviews:
        light = [{k: v for k, v in c.items() if k not in ("messages", "response", "reasoning")}
                 for c in r["calls"]]
        text = {c["id"]: {k: c[k] for k in ("messages", "response", "reasoning")}
                for c in r["calls"]}
        (out / "calls" / f"{r['run_id']}.js").write_text(
            f"CALLS[{json.dumps(r['run_id'])}]={_script(text)};\n")
        index.append({k: v for k, v in r.items() if k != "calls"} | {
            "calls": light, "scores": evals.score(r), "link": links.get(r["run_id"])})
    data = {"reviews": index, "outcomes": evals.OUTCOMES, "scores": evals.SCORES}
    (out / "index.html").write_text(PAGE.read_text().replace("/*DATA*/null", _script(data)))


def _script(data) -> str:
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=Path, default=ROOT / "runs")
    ap.add_argument("--model", default="qwen3.8-27b")
    ap.add_argument("--langfuse", action="store_true", help="upload the reviews not yet sent")
    ap.add_argument("--limit", type=int, help="upload at most this many reviews")
    a = ap.parse_args()
    notes = json.loads(NOTES.read_text()) if NOTES.exists() else {}
    reviews = [r | {"counted": r["run_id"] not in notes and r["verdict"] is not None,
                    "note": notes.get(r["run_id"])}
               for r in evals.reviews(a.runs, a.model)]
    out = a.runs / "traces"
    out.mkdir(exist_ok=True)
    ledger = out / "uploaded.json"
    if a.langfuse:
        upload(reviews, ledger, a.limit)
    write_page(reviews, out, json.loads(ledger.read_text()) if ledger.exists() else {})
    print(f"{len(reviews)} reviews, {sum(len(r['calls']) for r in reviews)} calls -> "
          f"{out / 'index.html'}")


if __name__ == "__main__":
    main()
