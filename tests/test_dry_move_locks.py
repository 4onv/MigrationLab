"""Independent lock-order mechanisms on disposable local PostgreSQL databases."""
import threading
import time

import pytest

from migproto import db, dry_move_locks, preflight


def available():
    try:
        db.query("postgres", "SELECT 1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not available(), reason="needs local Postgres")


EXPAND = [
    "CREATE TABLE account_customerprofile (user_id integer PRIMARY KEY REFERENCES account_user(id), "
    "note text, language_code varchar(35))",
    "CREATE FUNCTION lock_control_sync() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
    "IF pg_trigger_depth() > 1 THEN RETURN NEW; END IF; "
    "IF TG_TABLE_NAME = 'account_user' THEN "
    "INSERT INTO account_customerprofile VALUES (NEW.id, NEW.note, NEW.language_code) "
    "ON CONFLICT (user_id) DO UPDATE SET note = EXCLUDED.note; "
    "ELSE UPDATE account_user SET note = NEW.note WHERE id = NEW.user_id; END IF; RETURN NEW; END $$",
    "CREATE TRIGGER lock_control_user AFTER UPDATE ON account_user FOR EACH ROW "
    "EXECUTE FUNCTION lock_control_sync()",
    "CREATE TRIGGER lock_control_profile AFTER INSERT OR UPDATE ON account_customerprofile "
    "FOR EACH ROW EXECUTE FUNCTION lock_control_sync()",
]


def stage(order):
    query = ("INSERT INTO account_customerprofile (user_id, note, language_code) "
             "SELECT id, note, language_code FROM account_user ORDER BY id LIMIT 1 ")
    if order == "good":
        query += "FOR UPDATE "
    if order == "none":
        query = "UPDATE account_customerprofile SET note = note WHERE false"
    else:
        query += "ON CONFLICT (user_id) DO NOTHING"
    return {"id": "copy", "kind": "sql", "phase": "backfill", "description": "control", "sql": [query]}


@pytest.mark.parametrize("order", ["bad", "good", "none"])
def test_lock_probe_classifies_actual_interleaving_and_preserves_source(order):
    name = db.new_run_db("lock_control")
    try:
        # Make the first row eligible, matching the bounded independent SQL control.
        db.run_guarded(name, ["UPDATE account_user SET is_staff = false, is_active = true "
                              "WHERE id = (SELECT min(id) FROM account_user)", *EXPAND])
        before = db.query(name, "SELECT id, note FROM account_user ORDER BY id")
        result = dry_move_locks.probe(name, stage(order))
        assert db.query(name, "SELECT id, note FROM account_user ORDER BY id") == before
        assert db.query(name, "SELECT count(*) FROM account_customerprofile") == [(0,)]
        assert db.query("postgres", "SELECT datname FROM pg_database WHERE datname LIKE 'migproto_run_move_locks_%'") == []
        if order == "bad":
            assert result["status"] == "deadlock", result
            assert result["blocker_observed"]
            assert any(p.get("sqlstate") == "40P01" for p in result["participants"].values())
        elif order == "good":
            assert result["status"] == "observed_order_completed", result
            assert result["blocker_observed"]
        else:
            assert result["status"] == "inconclusive", result
            assert not result["blocker_observed"]
    finally:
        db.drop(name)


def test_busy_source_is_inconclusive_and_its_connection_survives():
    name = db.new_run_db("lock_busy")
    try:
        with db.connect(name) as conn:
            result = dry_move_locks.probe(name, stage("bad"))
            assert result["status"] == "inconclusive"
            assert "active sessions" in result["reason"]
            assert conn.execute("SELECT 1").fetchone() == (1,)
    finally:
        db.drop(name)


@pytest.mark.parametrize("enabled,facts", [(False, True), (True, False), (True, True)])
def test_move_lock_probe_gate_and_stage_feedback(monkeypatch, enabled, facts):
    monkeypatch.setattr(preflight, "MOVE_LOCKS", enabled)
    monkeypatch.setattr(preflight, "FACTS", facts)
    monkeypatch.setattr(preflight, "RACE", False)
    monkeypatch.setattr(preflight, "probe", lambda *args: {"point": args[-1], "writes": []})
    monkeypatch.setattr(preflight, "INSERTS", False)
    calls = []
    def observed(name, st):
        calls.append(st["id"])
        return {"stage": st["id"], "status": "deadlock", "blocker_observed": True,
                "participants": {"copy": {"sqlstate": "40P01"}}}
    monkeypatch.setattr(dry_move_locks, "probe", observed)
    plan = {"plan_id": "gate", "summary": "s", "stages": [
        {"id": "expand", "kind": "sql", "phase": "expand", "description": "d", "sql": EXPAND},
        stage("bad"),
        {"id": "later", "kind": "sql", "phase": "contract", "description": "d",
         "sql": ["SELECT lock_control_missing_function()"]},
        {"id": "deploy", "kind": "deploy_new", "migration": "state_only", "description": "d"},
        {"id": "retire", "kind": "retire_old", "description": "d"}]}
    report = preflight.dry_run("move-columns", plan)
    assert report["first_error"]["stage"] == "later", report
    assert calls == (["copy"] if enabled and facts else [])
    assert bool([f for f in report.get("flags", []) if "deadlock (40P01)" in f]) == (enabled and facts)


def test_lock_timeout_is_not_a_deadlock(monkeypatch):
    original = dry_move_locks._settings
    def short_lock(conn):
        original(conn)
        conn.execute("SET LOCAL lock_timeout = '100ms'")
    monkeypatch.setattr(dry_move_locks, "_settings", short_lock)
    name = db.new_run_db("lock_timeout")
    try:
        db.run_guarded(name, ["UPDATE account_user SET is_staff = false, is_active = true "
                              "WHERE id = (SELECT min(id) FROM account_user)", *EXPAND])
        result = dry_move_locks.probe(name, stage("bad"))
        assert result["status"] == "inconclusive", result
        assert any(p.get("sqlstate") == "55P03" for p in result["participants"].values())
        assert not any(p.get("sqlstate") == "40P01" for p in result["participants"].values())
        assert_cleaned()
    finally:
        db.drop(name)


def assert_cleaned():
    assert not [t for t in threading.enumerate() if t.name.startswith("migproto-move-lock-")]
    assert db.query("postgres", "SELECT datname FROM pg_database "
                    "WHERE datname LIKE 'migproto_run_move_locks_%'") == []
    assert db.query("postgres", "SELECT pid FROM pg_stat_activity "
                    "WHERE datname LIKE 'migproto_run_move_locks_%'") == []


def test_watchdog_cancels_only_owned_clone_and_joins_threads(monkeypatch):
    monkeypatch.setattr(dry_move_locks, "RUN_S", 0.15)
    name = db.new_run_db("lock_watchdog")
    try:
        started = time.monotonic()
        result = dry_move_locks.probe(name, {"id": "slow", "sql": ["SELECT pg_sleep(20)"]})
        assert time.monotonic() - started < 5
        assert result["status"] == "inconclusive", result
        assert result["reason"] == "overall probe deadline reached"
        assert any(p.get("sqlstate") == "57014" for p in result["participants"].values())
        assert db.query(name, "SELECT 1") == [(1,)]
        assert_cleaned()
    finally:
        db.drop(name)


def test_sqlstate_without_observed_lock_order_is_not_a_deadlock_result():
    name = db.new_run_db("lock_other_error")
    try:
        result = dry_move_locks.probe(name, {"id": "other-error", "sql": [
            "DO $$ BEGIN RAISE EXCEPTION 'control error' USING ERRCODE = '40P01'; END $$"]})
        assert result["status"] == "inconclusive", result
        assert not result["blocker_observed"]
        assert result["participants"]["copy"]["sqlstate"] == "40P01"
        assert "participant error" in result["reason"]
        assert_cleaned()
    finally:
        db.drop(name)


def test_suppressed_customer_edit_is_not_completed_order():
    name = db.new_run_db("lock_suppressed")
    try:
        db.run_guarded(name, ["UPDATE account_user SET is_staff = false, is_active = true "
                              "WHERE id = (SELECT min(id) FROM account_user)", *EXPAND,
            "CREATE FUNCTION lock_suppress() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RETURN NULL; END $$",
            "CREATE TRIGGER lock_suppress BEFORE UPDATE ON account_user "
            "FOR EACH ROW EXECUTE FUNCTION lock_suppress()"])
        result = dry_move_locks.probe(name, stage("good"))
        assert result["status"] == "inconclusive", result
        assert result["participants"]["editor"]["outcome"] == "error"
        assert "exactly one row" in result["participants"]["editor"]["error"]
        assert_cleaned()
    finally:
        db.drop(name)
