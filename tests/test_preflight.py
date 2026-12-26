"""Dry run and write probe on a throwaway S0 copy (needs local Postgres and the Saleor venv)."""

import json

import pytest

from migproto import db, preflight
from migproto.config import PROPOSALS


def _available():
    try:
        db.query("postgres", "SELECT 1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _available(), reason="needs local Postgres")


def _writes(report, point):
    return next(p for p in report["probes"] if p["point"] == point)["writes"]


def test_staged_plan_syncs_both_directions_after_deploy():
    plan = json.loads((PROPOSALS / "scripted" / "plan_v2.json").read_text())
    report = preflight.dry_run("rename-note", plan)
    assert report["first_error"] is None
    for w in _writes(report, "after deploy_new migration"):
        assert len(set(w["after"].values())) == 1


def test_one_way_sync_is_visible_and_bad_sql_stops_the_dry_run():
    v1 = json.loads((PROPOSALS / "scripted" / "plan_v1.json").read_text())
    report = preflight.dry_run("rename-note", v1)
    assert any(len(set(w["after"].values())) == 2
               for w in _writes(report, "after deploy_new migration"))
    bad = json.loads(json.dumps(v1))
    bad["stages"][0]["sql"] = ["ALTER TABLE account_user ADD COLUMN customer_note nosuchtype"]
    report = preflight.dry_run("rename-note", bad)
    assert report["first_error"]["stage"] == bad["stages"][0]["id"]
    assert "nosuchtype" in report["first_error"]["error"]
    assert len(report["stages"]) == 1


def test_hanging_migration_is_a_plan_error_and_never_ends_the_review(monkeypatch):
    # Seen in a real review: a trigger without WHERE rewrites every row for every migrated row.
    monkeypatch.setattr(preflight, "MIGRATE_TIMEOUT_S", 8)
    plan = {"plan_id": "hang", "summary": "s", "stages": [
        {"id": "expand-trigger", "kind": "sql", "phase": "expand", "description": "d", "sql": [
            "CREATE FUNCTION slow_sync() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "PERFORM pg_sleep(1); RETURN NEW; END; $$",
            "CREATE TRIGGER slow_sync BEFORE UPDATE ON account_user "
            "FOR EACH ROW EXECUTE FUNCTION slow_sync()"]},
        {"id": "deploy_new", "kind": "deploy_new", "migration": "apply", "description": "d"},
        {"id": "retire_old", "kind": "retire_old", "description": "d"}]}
    made, new_run_db = [], db.new_run_db
    monkeypatch.setattr(db, "new_run_db", lambda label: made.append(new_run_db(label)) or made[-1])
    report = preflight.dry_run("irreversible-data-migration", plan)
    assert report["first_error"] == {"stage": "deploy_new", "error":
                                     "django migrate did not finish within 8 s and was stopped"}
    assert len(made) == 1 and not db.exists(made[0])   # the stuck session did not block cleanup


@pytest.mark.parametrize("contract_writes", [False, True])
def test_move_probes_between_column_drop_and_trigger_cleanup(monkeypatch, contract_writes):
    monkeypatch.setattr(preflight, "FACTS", True)
    monkeypatch.setattr(preflight, "RACE", False)
    monkeypatch.setattr(preflight, "CONTRACT_WRITES", contract_writes)
    plan = {"plan_id": "split-contract", "stages": [
        {"id": "expand", "kind": "sql", "phase": "expand", "sql": [
            "CREATE TABLE account_customerprofile (user_id integer PRIMARY KEY, "
            "note text, language_code varchar(35) NOT NULL)",
            "INSERT INTO account_customerprofile SELECT id, note, language_code FROM account_user",
            "CREATE FUNCTION check_old_note() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "PERFORM NEW.note; RETURN NEW; END; $$",
            "CREATE TRIGGER check_old_note BEFORE UPDATE ON account_user "
            "FOR EACH ROW EXECUTE FUNCTION check_old_note()"]},
        {"id": "deploy", "kind": "deploy_new", "migration": "state_only"},
        {"id": "retire", "kind": "retire_old"},
        {"id": "drop-columns", "kind": "sql", "phase": "contract", "sql": [
            "ALTER TABLE account_user DROP COLUMN note, DROP COLUMN language_code"]},
        {"id": "drop-trigger", "kind": "sql", "phase": "contract", "sql": [
            "DROP TRIGGER check_old_note ON account_user", "DROP FUNCTION check_old_note()"]},
    ]}

    report = preflight.dry_run("move-columns", plan)

    assert report["first_error"] is None
    intermediate = [p for p in report["probes"] if p["point"] == "after drop-columns"]
    if contract_writes:
        assert len(intermediate) == 1
        writes = intermediate[0]["writes"]
        assert len(writes) == 1
        assert 'record "new" has no field "note"' in writes[0]["error"]
    else:
        assert not intermediate
    assert any("after drop-columns, this fails:" in flag for flag in report["flags"]) == contract_writes
    final_writes = _writes(report, "after the last stage")
    profile_update = next(w for w in final_writes if "changes note and language_code" in w["write"])
    assert profile_update["after"] == {"note": "preflight moved", "language_code": "fr"}


@pytest.mark.parametrize("contract_writes", [False, True])
def test_move_probe_finds_a_stale_trigger_left_after_the_last_contract_stage(
        monkeypatch, contract_writes):
    monkeypatch.setattr(preflight, "FACTS", True)
    monkeypatch.setattr(preflight, "RACE", False)
    monkeypatch.setattr(preflight, "CONTRACT_WRITES", contract_writes)
    plan = {"plan_id": "stale-trigger", "stages": [
        {"id": "expand", "kind": "sql", "phase": "expand", "sql": [
            "CREATE TABLE account_customerprofile (user_id integer PRIMARY KEY, "
            "note text, language_code varchar(35) NOT NULL)",
            "INSERT INTO account_customerprofile SELECT id, note, language_code FROM account_user",
            "CREATE FUNCTION check_old_note() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "PERFORM NEW.note; RETURN NEW; END; $$",
            "CREATE TRIGGER check_old_note BEFORE UPDATE ON account_user "
            "FOR EACH ROW EXECUTE FUNCTION check_old_note()"]},
        {"id": "deploy", "kind": "deploy_new", "migration": "state_only"},
        {"id": "retire", "kind": "retire_old"},
        {"id": "drop-columns", "kind": "sql", "phase": "contract", "sql": [
            "ALTER TABLE account_user DROP COLUMN note, DROP COLUMN language_code"]},
    ]}

    report = preflight.dry_run("move-columns", plan)

    assert report["first_error"] is None
    stale = [f for f in report["flags"] if 'record "new" has no field "note"' in f]
    assert len(stale) == contract_writes
    assert all(f.startswith("after the last stage, this fails:") for f in stale)
