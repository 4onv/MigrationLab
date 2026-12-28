"""Dry run and write probe on a throwaway S0 copy (needs local Postgres and the Saleor venv)."""

import json

import pytest

from migproto.databases.postgresql import db
from migproto.core.config import PROPOSALS
from migproto.dry_run import preflight


def _writes(report, point):
    return next(p for p in report["probes"] if p["point"] == point)["writes"]


@pytest.mark.seed
@pytest.mark.saleor
def test_staged_plan_syncs_both_directions_after_deploy():
    plan = json.loads((PROPOSALS / "scripted" / "plan_v2.json").read_text())
    report = preflight.dry_run("rename-note", plan)
    assert report["first_error"] is None
    for w in _writes(report, "after deploy_new migration"):
        assert len(set(w["after"].values())) == 1


@pytest.mark.seed
@pytest.mark.saleor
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


@pytest.mark.seed
@pytest.mark.saleor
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


@pytest.mark.seed
@pytest.mark.saleor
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


@pytest.mark.seed
@pytest.mark.saleor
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


@pytest.mark.seed
@pytest.mark.parametrize("mode", ["valid", "drop", "delete"])
def test_customer_event_probe_checks_returned_and_persisted_row_and_rolls_back(mode):
    name = db.new_run_db("event_probe")
    try:
        before = db.query(name, "SELECT count(*) FROM account_customerevent")
        if mode != "valid":
            body = ("RETURN NULL;" if mode == "drop" else
                    "DELETE FROM account_customerevent WHERE id = NEW.id; RETURN NEW;")
            timing = "BEFORE" if mode == "drop" else "AFTER"
            db.run_guarded(name, [
                "CREATE FUNCTION event_probe_control() RETURNS trigger LANGUAGE plpgsql AS $$ "
                f"BEGIN {body} END $$",
                f"CREATE TRIGGER event_probe_control {timing} INSERT ON account_customerevent "
                "FOR EACH ROW EXECUTE FUNCTION event_probe_control()"])
        found = preflight.probe_customer_event(name)
        assert bool(found.get("error")) == (mode != "valid")
        if mode == "valid":
            assert found["persisted"] is True
        if mode == "drop":
            assert "return exactly one row" in found["error"]
        if mode == "delete":
            assert "preserve the expected row" in found["error"]
        assert db.query(name, "SELECT count(*) FROM account_customerevent") == before
    finally:
        db.drop(name)


@pytest.mark.seed
@pytest.mark.parametrize("enabled,facts", [(False, True), (True, False), (True, True)])
def test_customer_event_advisory_precedes_later_sql_failure(monkeypatch, enabled, facts):
    monkeypatch.setattr(preflight, "CUSTOMER_EVENTS", enabled)
    monkeypatch.setattr(preflight, "FACTS", facts)
    monkeypatch.setattr(preflight, "RACE", False)
    plan = {"plan_id": "event-control", "summary": "s", "stages": [
        {"id": "install-event-control", "kind": "sql", "phase": "expand", "description": "d",
         "sql": ["CREATE FUNCTION event_drop_control() RETURNS trigger LANGUAGE plpgsql AS $$ "
                 "BEGIN RETURN NULL; END $$",
                 "CREATE TRIGGER event_drop_control BEFORE INSERT ON account_customerevent "
                 "FOR EACH ROW EXECUTE FUNCTION event_drop_control()"]},
        {"id": "later-error", "kind": "sql", "phase": "backfill", "description": "d",
         "sql": ["SELECT missing_event_probe_function()"]},
        {"id": "deploy", "kind": "deploy_new", "migration": "state_only", "description": "d"},
        {"id": "retire", "kind": "retire_old", "description": "d"}]}
    report = preflight.dry_run("merge-duplicates", plan)
    assert report["first_error"]["stage"] == "later-error"
    event_probes = [p for p in report["probes"] if p["point"] == "after install-event-control"]
    assert bool(event_probes) == (enabled and facts)
    flags = [f for f in report.get("flags", []) if "customer event INSERT" in f]
    assert bool(flags) == (enabled and facts)
    if flags:
        assert "after install-event-control" in flags[0]


def test_customer_event_probe_refuses_template_before_connecting(monkeypatch):
    def unexpected_connect(name):
        pytest.fail("must guard the target before connecting")
    monkeypatch.setattr(db, "connect", unexpected_connect)
    found = preflight.probe_customer_event("migproto_seed")
    assert "disposable" in found["error"]


@pytest.mark.seed
def test_customer_event_probe_skips_staff_and_case_insensitive_duplicates():
    from migproto.definitions import merge_data
    name = db.new_run_db("event_selection")
    try:
        db.run_guarded(name, [
            "UPDATE account_user SET is_staff = true",
            merge_data.customers([("Phase4Duplicate@probe.test", None),
                                  ("phase4duplicate@probe.test", None),
                                  ("phase4single@probe.test", None)]),
            "UPDATE account_user SET is_staff = false, is_active = true "
            "WHERE email IN ('Phase4Duplicate@probe.test', 'phase4duplicate@probe.test', "
            "'phase4single@probe.test')"])
        found = preflight.probe_customer_event(name)
        expected = db.query(name, "SELECT id FROM account_user WHERE email = 'phase4single@probe.test'")[0][0]
        assert found.get("error") is None
        assert found["customer"] == expected
        assert found["persisted"] is True
    finally:
        db.drop(name)
