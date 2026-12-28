"""The bundled tickets plans through the real command: PostgreSQL, Django and both servers.

This project wrote the application, the plans and the checks. There is no second judge.
"""

import json
import socket

import pytest

from migproto import cli
from migproto.apps.tickets import ticket_checks, ticket_app
from migproto.core import config
from migproto.databases.postgresql import db
from migproto.core.runlog import RunLog

pytestmark = [pytest.mark.postgres, pytest.mark.tickets]
PLANS = config.PROPOSALS / "scripted" / "tickets-rename-memo"
CASES = {f"case.{c}" for c in ticket_checks.CASES}


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def staged(monkeypatch, tmp_path):
    """Run one bundled plan. However it ends, its databases and servers must be gone."""
    made, logs, new_run_db = [], [], db.new_run_db
    ports = {"old": _free_port(), "new": _free_port()}
    for role, port in ports.items():
        monkeypatch.setitem(config.PORTS, role, port)
    monkeypatch.setenv("MIGPROTO_LOCK_PATH", str(tmp_path / "lock"))
    monkeypatch.setattr(db, "new_run_db",
                        lambda *a, **k: made.append(new_run_db(*a, **k)) or made[-1])
    monkeypatch.setattr(cli, "RunLog",
                        lambda command: logs.append(RunLog(command, root=tmp_path)) or logs[-1])

    def go(name, *extra):
        code = cli.main(["staged", "--scenario", ticket_checks.SCENARIO_ID,
                         "--plan", str(PLANS / f"{name}.json"),
                         "--tests", str(PLANS / "tester.json"), "--provenance", "scripted", *extra])
        summary = json.loads((logs[-1].dir / "summary.json").read_text())
        return code, summary, logs[-1].checks, made
    yield go
    assert [name for name in made if db.exists(name)] == []
    for port in ports.values():
        with socket.socket() as s:
            assert s.connect_ex(("127.0.0.1", port)) != 0


def outcomes(checks, *wanted):
    return {c["name"]: c["outcome"] for c in checks if c["outcome"] in wanted}


def test_the_staged_plan_passes_with_every_mandatory_check(staged):
    code, summary, checks, made = staged("staged")
    assert (code, summary["verdict"]) == (0, "PASS")
    assert outcomes(checks, "fail", "refused", "error", "skipped") == {}
    counts = checks[-1]["observed"]["counts"]
    assert set(counts) == {*ticket_checks.MANDATORY, "new_after_contract"}
    assert min(counts.values()) > 0
    assert len(made) == 2   # the seed template and the run database


@pytest.mark.parametrize("name, expected", [
    ("immediate", {**dict.fromkeys(CASES, "fail"), "deploy_new.preservation.memo": "fail"}),
    ("copy-without-sync", dict.fromkeys(CASES, "fail")),
    ("early-contract", {"retirement_gate": "refused"}),
    ("missing-column", {"expand.columns": "fail", "expand.preservation.memo": "fail"}),
])
def test_a_bad_plan_fails_the_check_made_for_it(staged, name, expected):
    code, summary, checks, made = staged(name)
    assert (code, summary["verdict"]) == (1, "FAIL")
    # Rejected at validation, a plan would also "fail" without testing anything.
    assert outcomes(checks, "pass")["plan.schema_valid"] == "pass" and len(made) == 2
    failed = outcomes(checks, "fail", "refused", "error")
    assert expected.items() <= failed.items()
    if name == "early-contract":
        assert failed == expected


@pytest.mark.parametrize("extra", [["--strict"], ["--rows", "5"], ["--keep-db"]], ids=" ".join)
def test_an_unsupported_option_is_refused_before_a_database_exists(staged, extra):
    code, _, checks, made = staged("staged", *extra)
    assert code == 1 and [c["name"] for c in checks] == ["plan.schema_valid"] and made == []


def test_an_interrupted_run_leaves_nothing_behind(staged, monkeypatch):
    running = []

    def interrupt(server, pk, value):
        running.append(server.alive())
        raise KeyboardInterrupt
    monkeypatch.setattr(ticket_app.TicketServer, "write", interrupt)
    with pytest.raises(KeyboardInterrupt):
        staged("staged")
    assert running == [True]
