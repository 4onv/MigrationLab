"""A lost database is an infrastructure error, never a failed plan."""

import psycopg
import pytest

from migproto.core.runlog import RunLog
from migproto.runner import staged

STAGE = {"id": "s", "sql": ["SELECT 1"]}


@pytest.mark.parametrize("lost", [
    psycopg.OperationalError("server closed the connection unexpectedly"),
    psycopg.errors.AdminShutdown("terminating connection")])
def test_a_lost_connection_ends_the_run(monkeypatch, tmp_path, lost):
    def fail(*a):
        raise lost
    monkeypatch.setattr(staged.db, "run_guarded", fail)
    with pytest.raises(psycopg.OperationalError):
        staged._exec_sql_stage(RunLog("t", root=tmp_path), "db", STAGE, "scripted")


@pytest.mark.parametrize("fault", [
    psycopg.errors.QueryCanceled("canceling statement due to statement timeout"),
    psycopg.errors.UndefinedColumn("no such column")])
def test_a_statement_the_plan_got_wrong_fails_the_stage(monkeypatch, tmp_path, fault):
    def fail(*a):
        raise fault
    monkeypatch.setattr(staged.db, "run_guarded", fail)
    log = RunLog("t", root=tmp_path)
    assert staged._exec_sql_stage(log, "db", STAGE, "scripted") == (False, [])
