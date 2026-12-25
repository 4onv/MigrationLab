"""Whole plans under the strict checks, on the real database. The two Saleor versions are stand-ins
that write the same columns with SQL; scripts/prove_checks.py runs the real ones."""

import json
import subprocess
from pathlib import Path

import pytest

from migproto import db, staged
from migproto.config import ADMIN_EMAIL
from migproto.runlog import RunLog
from migproto.saleor_app import OpResult

from test_strict import ADD, COPY, STALE_COPY, needs_db

pytestmark = needs_db
ROOT = Path(__file__).resolve().parents[1]
GOOD = json.loads((ROOT / "proposals/scripted/plan_v2.json").read_text())


class SqlApp:
    """Knows one column, like the Saleor version it stands for."""

    def __init__(self, role, version, port, dbname, log_path):
        self.role, self.db, self.up = role, dbname, False
        self.col = "note" if role == "old" else "customer_note"

    def start(self):
        self.up = True
        with db.connect(self.db) as conn:   # signing in to the API records the time
            conn.execute("UPDATE account_user SET last_login = now() WHERE email = %s",
                         (ADMIN_EMAIL,))

    def stop(self):
        self.up = False

    def alive(self):
        return self.up

    def _do(self, sql, *params):
        try:
            with db.connect(self.db) as conn:
                row = conn.execute(sql, params).fetchone()
            return OpResult(row is not None, value=row and row[0])
        except db.psycopg.Error as exc:
            return OpResult(False, error=str(exc))

    def read_note(self, pk):
        return self._do(f"SELECT {self.col} FROM account_user WHERE id = %s", pk)

    def write_note(self, pk, note):
        return self._do(f"UPDATE account_user SET {self.col} = %s, updated_at = now() "
                        "WHERE id = %s RETURNING id", note, pk)

    def rename_customer(self, pk, name):
        return self._do("UPDATE account_user SET first_name = %s, updated_at = now() "
                        "WHERE id = %s RETURNING id", name, pk)

    def create_customer(self, email, note, include_note=True):
        cols = [r[0] for r in db.query(self.db, "SELECT column_name FROM information_schema.columns"
                " WHERE table_name = 'account_user' AND column_name NOT IN "
                "('id', 'email', 'uuid', 'note', 'customer_note', 'external_reference')")]
        names = ", ".join(cols)
        return self._do(f"INSERT INTO account_user (email, uuid, {self.col}, {names}) SELECT %s, "
                        f"gen_random_uuid(), %s, {names} FROM account_user ORDER BY id LIMIT 1 "
                        "RETURNING id", email, note)


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr(staged, "AppServer", SqlApp)
    monkeypatch.setattr(staged, "_start_state", lambda *a: None)
    monkeypatch.setattr(staged, "port_open", lambda port: False)
    monkeypatch.setattr(staged, "manage", lambda *a, **k: subprocess.CompletedProcess([], 0, "", ""))

    def go(plan, **kw):
        log = RunLog("t", root=tmp_path)
        result = staged.run(log, plan, None, scenario="rename-note", **kw)
        return result, {c["name"] for c in log.checks if c["status"] == "FAIL"}, log
    return go


def changed(**stage_sql):
    plan = json.loads(json.dumps(GOOD))
    for st in plan["stages"]:
        if st["id"] in stage_sql:
            st["sql"] = stage_sql[st["id"]]
            st.pop("repeat_until_zero_rows", None)
    return plan


def test_the_good_plan_passes_every_strict_check(run):
    result, failed, log = run(GOOD, strict=True)
    assert result["ok"] and failed == set()
    strict = {c["name"] for c in log.checks if c["name"].startswith("strict.")}
    assert {f"strict.row.{n}" for n in range(1, 13)} | {"strict.schema", "strict.other_data"} <= strict


def test_strict_checks_are_off_by_default(run):
    _, _, log = run(GOOD)
    assert not [c for c in log.checks if c["name"].startswith("strict.")]


def test_a_copy_that_puts_back_an_old_note_fails_on_row_10(run):
    keep_old = changed(backfill=[STALE_COPY])
    result, failed, _ = run(keep_old, strict=True)
    assert not result["ok"] and "strict.row.10" in failed


def test_leftovers_fail_a_plan_that_otherwise_works(run):
    drop_trigger, _, drop_column = GOOD["stages"][-1]["sql"]
    result, failed, _ = run(changed(contract=[drop_trigger, drop_column]), strict=True)
    assert not result["ok"] and failed == {"strict.schema"}


def test_touching_another_column_fails(run):
    result, failed, _ = run(changed(backfill=[
        COPY.replace("SET", "SET updated_at = now(),")]), strict=True)
    assert not result["ok"] and failed == {"strict.other_data"}


def test_a_copy_without_sync_loses_the_later_notes(run):
    _, failed, _ = run(changed(expand=[ADD], backfill=[COPY]), strict=True)
    assert {"strict.row.6", "strict.row.7", "strict.row.9"} <= failed
