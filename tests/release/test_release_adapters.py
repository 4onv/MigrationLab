"""The staged path's backend operations: what it asks the database and Django for, and in what
order. Offline: connections, subprocesses, app servers and checks are all replaced.

The characterization tests patch `staged.manage` and `db.run_guarded`, so they hold with or
without the adapters in between."""

import subprocess
from types import SimpleNamespace

import pytest

from migproto.databases.postgresql import db
from migproto.core.runlog import RunLog
from migproto.definitions import scenarios
from migproto.runner import staged
from migproto.databases.postgresql.adapter import PostgresAdapter
from migproto.runner.migration_engine import DjangoMigrationEngine

RUN_DB = "migproto_run_fake"
TARGET = "0107_rename_user_note_customer_note"
EXPAND = ["ALTER TABLE account_user ADD COLUMN customer_note text NULL"]
COPY = ["UPDATE account_user SET customer_note = note WHERE customer_note IS DISTINCT FROM note"]
CONTRACT = ["ALTER TABLE account_user DROP COLUMN note"]


def sql(phase, statements, **extra):
    return {"id": phase, "kind": "sql", "phase": phase, "sql": statements, **extra}


DEPLOY = {"id": "deploy", "kind": "deploy_new"}
ROLLBACK = {"id": "rollback", "kind": "rollback_check"}
RETIRE = {"id": "retire", "kind": "retire_old"}
FULL = [sql("expand", EXPAND), sql("backfill", COPY, repeat_until_zero_rows=True),
        DEPLOY, ROLLBACK, RETIRE, sql("contract", CONTRACT)]


def plan(*stages):
    return {"plan_id": "p", "stages": list(stages)}


def done(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class World:
    """Records every backend call. `replies` maps a manage.py argument list to its result."""

    def __init__(self):
        self.trace, self.replies, self.manage_logs = [], {}, []
        self.old_up, self.renamed = False, False
        self.rowcounts = [100, 0]
        self.sql_error = None

    def run_guarded(self, dbname, statements):
        self.trace.append(("sql", dbname, tuple(statements)))
        if self.sql_error:
            raise self.sql_error
        if statements == COPY:
            return [{"sql": COPY[0], "rowcount": self.rowcounts.pop(0)}]
        self.renamed |= statements == CONTRACT
        return [{"sql": s, "rowcount": -1} for s in statements]

    def columns(self, dbname, table):
        self.trace.append(("columns", dbname, table))
        return ["id", "customer_note"] if self.renamed else ["id", "note", "customer_note"]

    def manage(self, version, args, dbname, log_path=None):
        self.trace.append(("manage", version, tuple(args), dbname))
        self.manage_logs.append(log_path.name if log_path else None)
        return self.replies.get(tuple(args), done())


@pytest.fixture
def world(monkeypatch):
    w = World()

    class App:
        def __init__(self, role, version, port, dbname, log_path):
            self.role, self.up = role, False

        def start(self):
            self.up = True
            w.trace.append(("start", self.role))

        def stop(self):
            if self.up:
                w.trace.append(("stop", self.role))
            self.up = False

        def alive(self):
            return self.up

        def read_note(self, pk):
            return SimpleNamespace(ok=False, error="column does not exist")

    def no_connection(*a, **k):
        raise AssertionError("this test must stay offline")

    def new_run_db(label, template):
        w.trace.append(("clone", template))
        return RUN_DB

    monkeypatch.setattr(db, "connect", no_connection)
    monkeypatch.setattr(db, "new_run_db", new_run_db)
    monkeypatch.setattr(db, "drop", lambda name: w.trace.append(("drop", name)))
    monkeypatch.setattr(db, "run_guarded", w.run_guarded)
    monkeypatch.setattr(db, "columns", w.columns)
    monkeypatch.setattr(staged, "manage", w.manage)
    monkeypatch.setattr(staged, "AppServer", App)
    monkeypatch.setattr(staged, "port_open", lambda port: False)
    monkeypatch.setattr(staged, "_start_state", lambda *a: None)
    monkeypatch.setattr(staged.scope, "schema_state",
                        lambda name: {"note_columns": [], "triggers": []})
    monkeypatch.setattr(staged.time, "sleep", lambda s: None)
    monkeypatch.setattr(staged.checks.Context, "create",
                        lambda *a, **k: SimpleNamespace(expected={1: "a note"}))
    for name in ("snapshot_columns", "app_smoke", "preservation", "columns_agree", "run_case"):
        monkeypatch.setattr(staged.checks, name, lambda *a, **k: True)
    return w


@pytest.fixture
def run(world, tmp_path):
    def go(*stages, **kw):
        log = RunLog("t", root=tmp_path)
        result = staged.run(log, plan(*stages), None, scenario="rename-note", **kw)
        return result, {c["name"]: c for c in log.checks}
    return go


def migrate(target):
    return ("migrate", "account", target)


def manage_calls(world):
    return [t[2] for t in world.trace if t[0] == "manage"]


# --- characterization: true before the adapters existed, and still true ---

def test_backend_calls_of_a_whole_plan_in_order(world, run):
    result, _ = run(*FULL)
    assert result["ok"] and result["completed_all_stages"] and result["db_dropped"]
    cols = ("columns", RUN_DB, "account_user")

    def manage(*args):
        return ("manage", "new-staged", args, RUN_DB)

    assert world.trace == [
        ("clone", "migproto_seed"), ("start", "old"),
        ("sql", RUN_DB, tuple(EXPAND)), cols,
        ("sql", RUN_DB, tuple(COPY)), ("sql", RUN_DB, tuple(COPY)), cols,
        manage("sqlmigrate", "account", TARGET), manage(*migrate(TARGET)), ("start", "new"), cols,
        ("stop", "new"), manage(*migrate(scenarios.PREVIOUS_MIGRATION)),
        manage(*migrate(TARGET)), ("start", "new"),
        ("stop", "old"),
        ("sql", RUN_DB, tuple(CONTRACT)), cols,
        ("start", "old"), ("stop", "old"),   # the informational restart after the contract
        ("stop", "new"), ("drop", RUN_DB)]
    assert world.manage_logs == [None, "migrate-new-staged-p.log", "rollback-new-staged-p.log",
                                 "reapply-new-staged-p.log"]


def test_no_rollback_stage_means_no_reverse(world, run):
    assert run(*[s for s in FULL if s is not ROLLBACK])[0]["ok"]
    assert manage_calls(world) == [("sqlmigrate", "account", TARGET), migrate(TARGET)]


def test_a_failed_migrate_halts_and_cleans_up(world, run):
    world.replies[migrate(TARGET)] = done(1, stderr="boom")
    result, checks = run(*FULL)
    assert (result["halted"], result["halted_step"]) == ("django migrate failed", "deploy")
    assert checks["deploy.django_migrate"]["error"] == "boom"
    assert ("start", "new") not in world.trace
    assert world.trace[-2:] == [("stop", "old"), ("drop", RUN_DB)]


def test_an_irreversible_migration_fails_but_rolls_forward(world, run):
    world.replies[migrate(scenarios.PREVIOUS_MIGRATION)] = done(1, stderr="irreversible")
    result, checks = run(*FULL)
    assert not result["ok"]
    assert checks["rollback.migration_reversible"]["error"] == "irreversible"
    assert checks["rollback.migration_reapplied"]["status"] == "PASS"
    assert result["halted_step"] == "contract"   # an earlier failure blocks the contract
    assert ("sql", RUN_DB, tuple(CONTRACT)) not in world.trace


def test_schema_changing_sqlmigrate_fails_a_state_only_deploy(world, run):
    world.replies["sqlmigrate", "account", TARGET] = done(stdout="alter table account_user ...")
    _, checks = run(*FULL)
    assert checks["deploy.django_migration_is_state_only"]["status"] == "FAIL"


@pytest.mark.parametrize("migration", ["state_only", "apply"])
def test_a_failed_sqlmigrate_is_an_error_and_never_deploys(world, run, migration):
    world.replies["sqlmigrate", "account", TARGET] = done(1, stderr="cannot load migration")
    result, checks = run(*[{**s, "migration": migration} if s is DEPLOY else s for s in FULL])
    assert not result["ok"]
    assert (result["halted"], result["halted_step"]) == ("django sqlmigrate failed", "deploy")
    check = checks["deploy.sqlmigrate"]
    assert (check["outcome"], check["exit"]) == ("error", 1)
    assert check["error"] == "cannot load migration"
    assert "deploy.django_migration_is_state_only" not in checks
    assert manage_calls(world) == [("sqlmigrate", "account", TARGET)]
    assert ("start", "new") not in world.trace
    assert world.trace[-2:] == [("stop", "old"), ("drop", RUN_DB)]


def test_a_successful_sqlmigrate_adds_no_check(world, run):
    _, checks = run(*FULL)
    assert "deploy.sqlmigrate" not in checks
    assert checks["deploy.django_migration_is_state_only"]["outcome"] == "pass"


def test_contract_sql_never_runs_while_the_old_app_is_up(world, run):
    result, checks = run(sql("expand", EXPAND), DEPLOY, sql("contract", CONTRACT), RETIRE)
    assert checks["retirement_gate"]["status"] == "FAIL"
    assert result["halted_step"] == "contract"
    assert ("sql", RUN_DB, tuple(CONTRACT)) not in world.trace
    assert world.trace[-1] == ("drop", RUN_DB)


def test_a_lost_connection_ends_the_run_and_still_drops_the_database(world, run):
    world.sql_error = db.psycopg.OperationalError("server closed the connection")
    with pytest.raises(db.psycopg.OperationalError):
        run(*FULL)
    assert world.trace[-1] == ("drop", RUN_DB)


# --- the adapters ---

def test_the_staged_path_uses_the_injected_backend(world, run):
    calls = []

    class Database:
        def run_guarded(self, dbname, statements):
            calls.append("run_guarded")
            return [{"sql": s, "rowcount": 0} for s in statements]

        def columns(self, dbname, table):
            calls.append("columns")
            return ["id", "note", "customer_note"]

    class Migrations:
        def sqlmigrate(self, version, migration, dbname):
            calls.append("sqlmigrate")
            return done()

        def apply_migration(self, version, migration, dbname, log_path):
            calls.append("apply")
            return done()

        def reverse_to_previous(self, version, dbname, log_path):
            calls.append("reverse")
            return done()

    run(*FULL, database=Database(), migrations=Migrations())
    assert calls == ["run_guarded", "columns", "run_guarded", "columns", "sqlmigrate", "apply",
                     "columns", "reverse", "apply", "run_guarded", "columns"]
    assert not [t for t in world.trace if t[0] in ("sql", "columns", "manage")]
    assert world.trace[-1] == ("drop", RUN_DB)   # cleanup stays with the runner


@pytest.mark.parametrize(("dbname", "statement"), [
    ("migproto_seed", "SELECT 1"), ("postgres", "SELECT 1"),
    (RUN_DB, "DROP TABLE account_user")])
def test_the_postgres_adapter_keeps_both_guards(monkeypatch, dbname, statement):
    def no_connection(*a, **k):
        raise AssertionError("the guard must refuse before connecting")
    monkeypatch.setattr(db, "connect", no_connection)
    with pytest.raises(db.GuardError):
        PostgresAdapter().run_guarded(dbname, ["SELECT 1", statement])


def test_the_django_engine_only_reverses_to_its_fixed_migration(tmp_path):
    calls = []
    engine = DjangoMigrationEngine(lambda *a: calls.append(a) or done(3), "tickets", "0001_initial")
    log = tmp_path / "x.log"
    assert engine.sqlmigrate("v2", "0002_x", RUN_DB).returncode == 3
    engine.apply_migration("v2", "0002_x", RUN_DB, log)
    engine.reverse_to_previous("v2", RUN_DB, log)
    assert calls == [("v2", ["sqlmigrate", "tickets", "0002_x"], RUN_DB),
                     ("v2", ["migrate", "tickets", "0002_x"], RUN_DB, log),
                     ("v2", ["migrate", "tickets", "0001_initial"], RUN_DB, log)]
