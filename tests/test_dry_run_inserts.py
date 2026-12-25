"""Dry-run INSERT probes against the real seeded database (skipped without Postgres)."""

import json

import pytest

from migproto import db, preflight
from migproto.config import SEED_DB

try:
    READY = db.exists(SEED_DB)
except Exception:
    READY = False
pytestmark = pytest.mark.skipif(not READY, reason="needs the seeded local Postgres")

CHANGE = {"table": "account_user", "old_column": "note", "new_column": "customer_note"}
ADD = "ALTER TABLE account_user ADD COLUMN customer_note text"


@pytest.fixture
def clone():
    name = db.new_run_db("insert_probe")
    yield name, preflight.table_columns(name, "account_user")
    db.drop(name)


def _probe(clone, *sql, change=CHANGE):
    name, start = clone
    if sql:
        db.run_guarded(name, list(sql))
    before = db.query(name, "SELECT count(*) FROM account_user")
    out = preflight.probe_inserts(name, change, "p", start)
    assert db.query(name, "SELECT count(*) FROM account_user") == before   # rolled back
    return out


def test_old_insert_works_on_the_starting_table(clone):
    out = _probe(clone)
    assert len(out) == 1 and "error" not in out[0], out
    assert out[0]["after"] == {"note": "preflight insert 1"}


def test_unsynced_columns_show_up_for_both_writers(clone):
    old, new = _probe(clone, ADD)
    assert old["after"] == {"note": "preflight insert 1", "customer_note": None}
    assert new["after"] == {"note": None, "customer_note": "preflight insert 2"} \
        or "null value" in new.get("error", ""), new


def test_required_column_without_default_breaks_the_old_insert(clone):
    out = _probe(clone, "ALTER TABLE account_user ADD COLUMN opt_in boolean",
                 "UPDATE account_user SET opt_in = false",
                 "ALTER TABLE account_user ALTER COLUMN opt_in SET NOT NULL",
                 change={"table": "account_user", "new_column": "opt_in"})
    assert "opt_in" in out[0]["error"] and "null value" in out[0]["error"]


def test_dropped_column_breaks_the_old_insert(clone):
    out = _probe(clone, "ALTER TABLE account_user DROP COLUMN note")
    assert len(out) == 1 and "note" in out[0]["error"]


