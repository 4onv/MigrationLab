"""Optional: the dry run says what the first error depended on (Phase 7 controls)."""
import pytest

from test_strict import needs_db

from migproto import dry_diagnose, preflight

FUNC = ("CREATE FUNCTION public.zz_target(old_id bigint) RETURNS bigint LANGUAGE sql STABLE AS "
        "$$ SELECT m.kid FROM public.zz_map m WHERE m.vid = $1 $$")
VIEW = "CREATE MATERIALIZED VIEW public.zz_map AS SELECT id AS vid, id AS kid FROM account_user"
LOWER = "UPDATE account_user SET email = lower(email) WHERE email <> lower(email)"
# Isolates the precondition; renaming duplicates is not a valid merge.
APART = ("UPDATE account_user u SET email = u.id || '-' || u.email WHERE EXISTS (SELECT 1 FROM "
         "account_user k WHERE lower(k.email) = lower(u.email) AND k.id < u.id)")
NOTHING = "DO $$ BEGIN PERFORM 1; END $$"


def plan(*stages):
    return {"plan_id": "p", "stages": [
        *({"id": sid, "kind": "sql", "phase": "backfill", "sql": [sql]} for sid, sql in stages),
        {"id": "deploy", "kind": "deploy_new", "migration": "state_only"},
        {"id": "retire", "kind": "retire_old"}]}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(preflight, "DIAGNOSE", True)


def test_relation_text():
    made = plan(("a", "SELECT 1"), ("b", "DO $$ BEGIN EXECUTE 'create temp table if not exists x.\"zz_map\" ()'; END $$"))
    say = lambda p, failed: dry_diagnose.missing_relation(p, failed, "public.zz_map")
    assert "stage b, which runs later" in say(made, "a")
    assert "stage b, the stage that failed" in say(made, "b")
    assert "stage b, which ran earlier" in say(made, "deploy")
    # Reading, dropping, or creating a longer name is not creating it.
    for sql in ("SELECT * FROM zz_map", "DROP TABLE zz_map", "CREATE TABLE zz_map_old ()",
                "CREATE INDEX zz_map ON account_user (id)"):
        assert "no CREATE" in say(plan(("a", "SELECT 1"), ("b", sql)), "a")


@needs_db
def test_missing_relation_names_the_later_stage(on):
    report = preflight.dry_run("merge-duplicates", plan(("function", FUNC), ("relation", VIEW)))
    found, = report["first_error"]["diagnosis"]
    assert "public.zz_map" in found and "stage relation, which runs later" in found


@needs_db
def test_duplicate_email_reports_what_each_stage_changed(on):
    report = preflight.dry_run("merge-duplicates", plan(("merge", NOTHING), ("lower", LOWER)))
    found, = report["first_error"]["diagnosis"]
    assert "12 before the first stage; 12 after merge; 12 when lower failed" in found


@needs_db
@pytest.mark.parametrize("stages", [
    [("relation", VIEW), ("function", FUNC)], [("apart", APART), ("lower", LOWER)]])
def test_good_controls_get_no_diagnosis(on, stages):
    assert preflight.dry_run("merge-duplicates", plan(*stages))["first_error"] is None


@needs_db
@pytest.mark.parametrize("sql", [
    "UPDATE account_user SET nope = 1",                      # another kind of error
    "CREATE TABLE t (a int UNIQUE); INSERT INTO t VALUES (1), (1)"])   # another table's key
def test_other_errors_get_none(on, sql):
    first = preflight.dry_run("merge-duplicates", plan(("s", sql)))["first_error"]
    assert first["stage"] == "s" and "diagnosis" not in first


@needs_db
def test_off_by_default_and_changes_nothing_else(monkeypatch):
    bad = plan(("merge", NOTHING), ("lower", LOWER))
    off = preflight.dry_run("merge-duplicates", bad)
    assert "diagnosis" not in off["first_error"]
    monkeypatch.setattr(preflight, "DIAGNOSE", True)
    on = preflight.dry_run("merge-duplicates", bad)
    on["first_error"].pop("diagnosis")
    assert on == off
