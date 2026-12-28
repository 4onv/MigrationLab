"""The recorded application in replay: shown as recorded, unknown when absent, never pooled.

Synthetic run folders only.
"""

import json
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from migproto.memory import adapter, query, store
from migproto.ui import server

APP_JS = Path(server.__file__).parent / "static" / "app.js"
TICKETS = "20261227-100001-staged"
SALEOR = "20261227-100002-staged"
OLD = "20261227-100003-staged"


def write_run(root, run_id, *, event_app=None, summary_app=None, scenario="rename-note",
              verdict="PASS", **summary):
    path = root / run_id
    path.mkdir(parents=True)
    event = {"kind": "scenario", "scenario": scenario, "title": "a title"}
    if event_app is not None:
        event["app_id"] = event_app
    check = {"kind": "check", "name": "case.old_create_new_read", "status": "FAIL"}
    (path / "events.jsonl").write_text(json.dumps(event) + "\n" + json.dumps(check) + "\n")
    body = {"run_id": run_id, "command": "staged", "verdict": verdict, "scenario": scenario,
            **summary}
    if summary_app is not None:
        body["app_id"] = summary_app
    (path / "summary.json").write_text(json.dumps(body))
    return path


@pytest.fixture
def root(tmp_path):
    write_run(tmp_path, TICKETS, event_app="tickets", summary_app="tickets",
              scenario="tickets-rename-memo")
    write_run(tmp_path, SALEOR, event_app="saleor")   # Saleor summaries carry no app_id
    write_run(tmp_path, OLD)
    return tmp_path


@pytest.fixture
def conn(root):
    conn = store.connect(":memory:")
    store.ingest_all(conn, sources=(root,))
    return conn


@pytest.mark.parametrize("event_app, summary_app, expected", [
    ("tickets", "tickets", "tickets"), ("saleor", None, "saleor"), (None, "tickets", "tickets"),
    (None, None, None), ("saleor", "tickets", None), (7, None, None)])
def test_only_the_recorded_application_counts(tmp_path, event_app, summary_app, expected):
    # The scenario name alone says "tickets"; that must not fill in a missing app_id.
    path = write_run(tmp_path, "run", event_app=event_app, summary_app=summary_app,
                     scenario="tickets-rename-memo")
    assert adapter.load(path)["meta"]["app_id"] == expected


def test_run_detail_and_library_agree(conn):
    expected = {TICKETS: "tickets", SALEOR: "saleor", OLD: None}
    assert {r["run_id"]: r["app_id"] for r in query.list_runs(conn)} == expected
    assert {run: query.run_detail(conn, run)["meta"]["app_id"] for run in expected} == expected


def test_a_run_stored_before_the_field_existed_still_shows_it(conn):
    conn.execute("UPDATE runs SET meta_json = json_remove(meta_json, '$.app_id')")
    assert query.run_detail(conn, TICKETS)["meta"]["app_id"] == "tickets"
    assert query.run_detail(conn, SALEOR)["meta"]["app_id"] == "saleor"
    assert query.run_detail(conn, OLD)["meta"]["app_id"] is None
    assert {r["run_id"]: r["app_id"] for r in query.list_runs(conn)}[TICKETS] == "tickets"


def test_ticket_failures_are_not_described_with_saleor_words(conn):
    def title(run):
        return query.run_detail(conn, run)["attempts"][0]["failures"][0]["title"]
    assert title(TICKETS) == "A ticket created by the old app did not work in the new app"
    assert title(OLD) == "A customer created by the old app did not work in the new app"


def test_tickets_stay_out_of_activities(conn):
    activities = query.scenario_activity_overview(conn)["activities"]
    assert [a["scenario"] for a in activities] == ["rename-note"]
    assert {r["run_id"] for r in activities[0]["runs"]} == {SALEOR, OLD}


def test_another_application_is_never_paired_or_scored(tmp_path):
    # The worst case: it claims a Saleor scenario inside a real batch.
    ids = [f"20261227-11000{n}-agent-loop-llm" for n in range(3)]
    for run_id, app, topology in zip(ids, (None, "tickets", None), ("roles", "single", "single")):
        write_run(tmp_path, run_id, summary_app=app, topology=topology)
    batch = tmp_path / "brev-batch-20261227-110000"
    batch.mkdir()
    (batch / "CONFIG-NOTE").write_text("CONFIGURATION B synthetic")

    def rows(*chosen):
        (batch / "runs.jsonl").write_text("".join(json.dumps(
            {"n": n, "run_id": ids[i], "scenario": "rename-note", "topology": topology}) + "\n"
            for n, (i, topology) in enumerate(chosen, 1)))

    labels = tmp_path / "labels"
    labels.mkdir()
    (labels / "rename-note.json").write_text(json.dumps(
        {"plans": {"p": {"verdict": "PASS", "recommendation": "staged_rollout"}}}))
    rows((0, "roles"), (1, "single"))
    assert server.counterpart(tmp_path, ids[0])["counterparts"] == []
    assert server.counterpart(tmp_path, ids[1])["reason"] == server.NOT_COMPARED
    setups = query.topology_comparison(tmp_path)["configurations"][0]["setups"]
    assert (setups["roles"]["reviews"], setups["single"]["reviews"]) == (1, 0)
    detail = {r["run_id"]: r for r in query.batch_detail(
        tmp_path, batch.name, expected_root=labels)["runs"]}
    assert detail[ids[1]]["app_id"] == "tickets"
    assert detail[ids[0]]["expected"] is not None   # control: a label exists for this scenario
    assert detail[ids[1]]["expected"] is None and detail[ids[1]]["matches_expected"] is None

    rows((0, "roles"), (2, "single"))   # control: the same pair with no app_id still matches
    assert [c["run_id"] for c in server.counterpart(tmp_path, ids[0])["counterparts"]] == [ids[2]]


def test_api_shows_the_application_and_the_picker_does_not_offer_tickets(root, conn):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        conn, threading.Lock(), runs_root=root))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def get(path):
        with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}{path}") as r:
            return json.loads(r.read())
    try:
        assert get(f"/api/run?id={TICKETS}")["meta"]["app_id"] == "tickets"
        assert get(f"/api/run?id={OLD}")["meta"]["app_id"] is None
        assert get(f"/api/runs/{TICKETS}/counterpart")["reason"] == server.NOT_COMPARED
        assert "tickets" not in json.dumps(get("/api/scenarios")).lower()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_live_review_refuses_the_tickets_scenario():
    from migproto.agents.prompts import request
    with pytest.raises(ValueError, match="tickets-rename-memo"):
        request.load_review_request(None, "llm", "solo", "tickets-rename-memo")


def test_the_page_escapes_the_application_and_claims_no_second_judge():
    source = APP_JS.read_text(encoding="utf-8")
    assert "Old Saleor + New Saleor" not in source
    assert "${esc(appStack(run))}" in source
    if not (node := shutil.which("node")):
        return   # the assertions below need a JavaScript engine; the ones above always run
    helpers = "\n".join(re.search(pattern, source, re.S | re.M).group() for pattern in (
        r"^const esc = .*?\]\)\);$", r"^const unknown = .*?;$", r"^const val = .*?;$",
        r"^const APP_NAMES = .*?^}$"))
    cases = [{"app_id": "tickets", "verdict": "PASS"}, {"app_id": "tickets", "verdict": "FAIL"},
             {"app_id": "saleor", "verdict": "PASS"}, {"verdict": "PASS"},
             {"app_id": "<img src=x>", "verdict": "FAIL"}]
    script = (f"{helpers}\nconsole.log(JSON.stringify({json.dumps(cases)}.map((meta) => "
              "[appBadges({meta}), appStack({meta})])))")
    out = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True,
                                    check=True).stdout)
    (passed, stack), (failed, _), (saleor, saleor_stack), (old, old_stack), (hostile, _) = out
    assert "application: Tickets" in passed and "Runner PASS, no second judge" in passed
    assert stack == "Old Tickets + New Tickets + PostgreSQL"
    assert "PASS" not in failed and "no second judge" in failed
    assert "application: Saleor" in saleor and "judge" not in saleor
    assert saleor_stack == "Old Saleor + New Saleor + PostgreSQL"
    assert "unknown" in old and "Saleor" not in old + old_stack and "judge" not in old
    assert "<img" not in hostile and "&lt;img" in hostile
