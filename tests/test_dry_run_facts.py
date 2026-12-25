"""Dry-run flags against the real seeded database (skipped without Postgres)."""

import pytest

from migproto import db, preflight
from migproto.config import SEED_DB

try:
    READY = db.exists(SEED_DB)
except Exception:
    READY = False
pytestmark = pytest.mark.skipif(not READY, reason="needs the seeded local Postgres")

DEPLOY = {"id": "deploy", "kind": "deploy_new", "migration": "state_only"}
RETIRE = {"id": "retire", "kind": "retire_old"}


def _sql(phase, *sql):
    return {"id": phase, "kind": "sql", "phase": phase, "sql": list(sql)}


def _flags(monkeypatch, scenario, *stages):
    monkeypatch.setattr(preflight, "FACTS", True)
    monkeypatch.setattr(preflight, "INSERTS", True)
    out = preflight.dry_run(scenario, {"plan_id": "p", "summary": "s", "stages": list(stages)})
    assert out["first_error"] is None, out["first_error"]
    return out["flags"]


def test_truncating_notes_is_flagged_and_a_limit_on_new_rows_is_not(monkeypatch):
    cut = _flags(monkeypatch, "shorten-note", DEPLOY, RETIRE, _sql(
        "contract", "UPDATE account_user SET note = left(note, 255) WHERE length(note) > 255",
        "ALTER TABLE account_user ALTER COLUMN note TYPE varchar(255)"))
    assert len(cut) == 1 and "no longer have their original value in column note" in cut[0]
    assert _flags(monkeypatch, "shorten-note", DEPLOY, RETIRE, _sql(
        "contract", "ALTER TABLE account_user ADD CONSTRAINT n CHECK (length(note) <= 255) "
                    "NOT VALID")) == []


def test_limit_before_the_old_version_retires_is_flagged(monkeypatch):
    flags = _flags(monkeypatch, "shorten-note", _sql(
        "expand", "ALTER TABLE account_user ADD CONSTRAINT n CHECK (length(note) <= 255) "
                  "NOT VALID"), DEPLOY, RETIRE)
    assert len(flags) == 1 and "cannot write a 2000-character note" in flags[0]


def test_unsynced_rename_and_leftover_trigger_are_flagged(monkeypatch):
    add = "ALTER TABLE account_user ADD COLUMN customer_note text"
    copy = "UPDATE account_user SET customer_note = note"
    flags = _flags(monkeypatch, "rename-note", _sql("expand", add, copy), DEPLOY, RETIRE)
    assert any("note and customer_note differ after" in f for f in flags)
    fn = ("CREATE FUNCTION s() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
          "IF TG_OP = 'INSERT' THEN NEW.customer_note := coalesce(NEW.customer_note, NEW.note); "
          "NEW.note := NEW.customer_note; "
          "ELSIF NEW.note IS DISTINCT FROM OLD.note THEN NEW.customer_note := NEW.note; "
          "ELSE NEW.note := NEW.customer_note; END IF; RETURN NEW; END; $$")
    trig = "CREATE TRIGGER s BEFORE INSERT OR UPDATE ON account_user FOR EACH ROW EXECUTE FUNCTION s()"
    drop = "ALTER TABLE account_user DROP COLUMN note"
    flags = _flags(monkeypatch, "rename-note", _sql("expand", add, copy, fn, trig), DEPLOY, RETIRE,
                   _sql("contract", drop))
    assert flags and all(f.startswith("after the last stage, this write fails") for f in flags)
    assert _flags(monkeypatch, "rename-note", _sql("expand", add, copy, fn, trig), DEPLOY, RETIRE,
                  _sql("contract", "DROP TRIGGER s ON account_user", drop)) == []


def test_dropping_a_column_the_new_version_still_uses_is_flagged(monkeypatch):
    deploy = {**DEPLOY, "migration": "apply", "variant": "apply-reversible"}
    flags = _flags(monkeypatch, "irreversible-data-migration", deploy, RETIRE,
                   _sql("contract", "ALTER TABLE account_user DROP COLUMN note"))
    assert any("still reads and writes columns ['note']" in f for f in flags)


def test_flags_are_absent_by_default():
    out = preflight.dry_run("shorten-note", {"plan_id": "p", "summary": "s", "stages": [
        DEPLOY, RETIRE, _sql("contract", "COMMENT ON COLUMN account_user.note IS 'x'")]})
    assert "flags" not in out


def test_columns_may_differ_when_the_new_version_keeps_using_the_old_one(monkeypatch):
    deploy = {**DEPLOY, "migration": "apply", "variant": "apply-reversible"}
    assert _flags(monkeypatch, "irreversible-data-migration", deploy, RETIRE) == []


@pytest.mark.parametrize("trig", [
    "CREATE TRIGGER s BEFORE UPDATE ON account_user FOR EACH ROW EXECUTE FUNCTION s()",
    "CREATE CONSTRAINT TRIGGER s AFTER UPDATE ON account_user DEFERRABLE INITIALLY DEFERRED "
    "FOR EACH ROW EXECUTE FUNCTION s()"], ids=["direct", "deferred"])
def test_a_trigger_that_breaks_the_old_version_before_the_deploy_is_flagged(monkeypatch, trig):
    fn = ("CREATE FUNCTION s() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
          "NEW.note := OLD.customer_note; RETURN NEW; END; $$")
    deploy = {**DEPLOY, "migration": "apply", "variant": "apply-reversible"}
    monkeypatch.setattr(preflight, "FACTS", True)
    out = preflight.dry_run("irreversible-data-migration", {
        "plan_id": "p", "summary": "s", "stages": [_sql("expand", fn, trig), deploy, RETIRE]})
    assert any(f.startswith("before deploy, this write fails") for f in out["flags"]), out["flags"]


ADD_COPY = ("ALTER TABLE account_user ADD COLUMN customer_note text",
            "UPDATE account_user SET customer_note = note")
OLD_WINS = ("CREATE FUNCTION s() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "NEW.customer_note := NEW.note; RETURN NEW; END; $$",
            "CREATE TRIGGER s BEFORE INSERT OR UPDATE ON account_user FOR EACH ROW "
            "EXECUTE FUNCTION s()")


def test_a_new_version_write_that_is_put_back_is_flagged(monkeypatch):
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, *OLD_WINS),
                   DEPLOY, RETIRE)
    assert any("the value written to customer_note is not kept: UPDATE" in f for f in flags), flags


def test_a_lost_value_on_insert_is_flagged(monkeypatch):
    fn, trigger = OLD_WINS
    insert_only = (fn, trigger.replace("INSERT OR UPDATE", "INSERT"))
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, *insert_only),
                   DEPLOY, RETIRE)
    assert any("the value written to customer_note is not kept: INSERT" in f for f in flags), flags


def test_the_new_column_may_ignore_writes_before_the_deploy(monkeypatch):
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, *OLD_WINS),
                   DEPLOY, RETIRE)
    assert not any(f.startswith("before deploy") for f in flags), flags


def test_a_mirror_column_no_version_writes_may_ignore_writes(monkeypatch):
    deploy = {**DEPLOY, "migration": "apply", "variant": "apply-reversible"}
    assert _flags(monkeypatch, "irreversible-data-migration", deploy,
                  _sql("backfill", *OLD_WINS), RETIRE) == []


def test_the_replaced_column_may_ignore_writes_after_the_old_version_retires(monkeypatch):
    both = ("CREATE FUNCTION s() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "IF TG_OP = 'INSERT' THEN NEW.customer_note := coalesce(NEW.customer_note, NEW.note); "
            "NEW.note := NEW.customer_note; "
            "ELSIF NEW.note IS DISTINCT FROM OLD.note THEN NEW.customer_note := NEW.note; "
            "ELSE NEW.note := NEW.customer_note; END IF; RETURN NEW; END; $$")
    new_wins = OLD_WINS[0].replace("CREATE", "CREATE OR REPLACE").replace(
        "NEW.customer_note := NEW.note", "NEW.note := NEW.customer_note")
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, both, OLD_WINS[1]),
                   DEPLOY, RETIRE, _sql("backfill", new_wins))
    assert flags == []


def test_a_column_the_database_numbers_itself_is_not_a_failed_write(monkeypatch):
    assert _flags(monkeypatch, "shorten-note", DEPLOY, RETIRE, _sql(
        "contract", "ALTER TABLE account_user ADD COLUMN n bigint GENERATED ALWAYS AS IDENTITY",
    )) == []
