"""Strict checks for the rename case: the rules and answers in docs/cases/rename-note.md.

The runner (`strict=True` in staged.py) calls the observer below around every stage. It is off by default,
so verdicts recorded before it existed keep their meaning. Expected values live here and in the
approved page (a test keeps them equal) and are never shown to agents. All customers are synthetic.
"""

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

from psycopg import sql as pgsql

from . import db
from .config import ADMIN_EMAIL

GONE = object()   # the customer does not exist
POLL_S = 0.02


@dataclass(frozen=True)
class Row:
    number: int
    start: object    # `note` before the change
    end: object      # `customer_note` once it is finished


ROWS = (
    Row(1, "Ring twice", "Ring twice"),
    Row(2, None, None),
    Row(3, "", ""),
    Row(4, '日本語 "VIP" -- don\'t drop;', '日本語 "VIP" -- don\'t drop;'),
    Row(5, "x" * 2000, "x" * 2000),
    Row(6, "A", "B"),
    Row(7, "A", "D"),
    Row(8, "A", None),
    Row(9, GONE, "F"),
    Row(10, "A", "G"),
    Row(11, "A", GONE),
    Row(12, "  two spaces first", "  two spaces first"),
)


class _Race:
    waited = 0   # how many edits the SQL had to wait for


@contextmanager
def edits_during(dbname: str, edits: list[tuple[str, int]]):
    """Make each edit land while the SQL in the block runs, in a fixed order: the edit holds its
    row lock, and commits only once another session waits for it (or when the block ends)."""
    race, stop, failed = _Race(), threading.Event(), []
    held = []
    for statement, pk in edits:
        conn = db.connect(dbname, autocommit=False)
        conn.execute(statement, (pk,))
        held.append(conn)

    def release() -> None:
        try:
            with db.connect(dbname) as look:
                while held and not stop.is_set():
                    for conn in list(held):
                        if look.execute("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE "
                                        "%s = ANY(pg_blocking_pids(pid)))",
                                        (conn.info.backend_pid,)).fetchone()[0]:
                            conn.commit()
                            conn.close()
                            held.remove(conn)
                            race.waited += 1
                    time.sleep(POLL_S)
        except Exception as exc:  # noqa: BLE001 - raised again in the caller's thread
            failed.append(exc)

    thread = threading.Thread(target=release)
    thread.start()
    try:
        yield race
    finally:
        stop.set()
        thread.join()
        for conn in held:
            conn.commit()
            conn.close()
    if failed:
        raise failed[0]


# --- what the plan left behind ----------------------------------------------------------------

_CATALOG = {
    "column": """SELECT c.relname || '.' || a.attname, format_type(a.atttypid, a.atttypmod),
                        a.attnotnull, pg_get_expr(d.adbin, d.adrelid), a.attidentity::text
                 FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
                 LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
                 WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm')
                   AND a.attnum > 0 AND NOT a.attisdropped""",
    "table": """SELECT relname, relkind::text FROM pg_class WHERE relkind IN ('r','p','v','m','S')
                AND relnamespace = 'public'::regnamespace""",
    "index": """SELECT c.relname, pg_get_indexdef(i.indexrelid), i.indisvalid FROM pg_index i
                JOIN pg_class c ON c.oid = i.indexrelid
                WHERE c.relnamespace = 'public'::regnamespace""",
    "constraint": """SELECT conrelid::regclass || '.' || conname, pg_get_constraintdef(oid),
                            convalidated FROM pg_constraint
                     WHERE connamespace = 'public'::regnamespace""",
    "trigger": """SELECT tgrelid::regclass || '.' || tgname, pg_get_triggerdef(oid),
                         tgenabled::text FROM pg_trigger WHERE NOT tgisinternal""",
    "function": """SELECT p.oid::regprocedure::text, md5(p.prosrc) FROM pg_proc p
                   WHERE p.pronamespace = 'public'::regnamespace""",
    "type": """SELECT t.typname, t.typtype::text FROM pg_type t
               WHERE t.typnamespace = 'public'::regnamespace AND t.typtype IN ('d', 'e')""",
}


def catalog(dbname: str) -> dict[tuple[str, str], tuple]:
    """Everything the schema holds: (kind, name) -> definition."""
    return {(kind, row[0]): tuple(row[1:]) for kind, text in _CATALOG.items()
            for row in db.query(dbname, text)}


def schema_differences(before: dict, after: dict, table: str,
                       rename: tuple[str, str]) -> list[str]:
    """What differs from the starting schema with only this column renamed."""
    old, new = (("column", f"{table}.{c}") for c in rename)
    want = {new if key == old else key: value for key, value in before.items()}
    out = [f"{kind} {name} is missing" for kind, name in want.keys() - after.keys()]
    out += [f"{kind} {name} was left behind" for kind, name in after.keys() - want.keys()]
    out += [f"{kind} {name} changed from {want[kind, name]} to {after[kind, name]}"
            for kind, name in want.keys() & after.keys() if want[kind, name] != after[kind, name]]
    return sorted(out)


def other_values(dbname: str, table: str, skip: tuple[str, ...]) -> dict[int, str]:
    """A fingerprint of every row without the columns in `skip`."""
    return dict(db.query(dbname, pgsql.SQL(
        "SELECT id, md5((to_jsonb(t) - %s::text[])::text) FROM {} t").format(
            pgsql.Identifier(table)), (list(skip),)))


def changed_rows(before: dict, after: dict, touched: set) -> list[int]:
    """Rows that differ or disappeared, except the ones an app was asked to change."""
    return sorted(pk for pk in before if pk not in touched and after.get(pk) != before[pk])


# --- the observer -----------------------------------------------------------------------------

OLD, NEW, TABLE = "note", "customer_note", "account_user"


class Observer:
    """Plays the 12 rows into one run and records the strict checks. `ctx` is checks.Context; its
    expected notes are kept up to date, so the runner's own checks see these edits too."""

    def __init__(self, log, ctx, plan: dict):
        self.log, self.ctx, self.dbname = log, ctx, ctx.dbname
        self.pks: dict[int, int] = {}
        self.problems: dict[int, str] = {}   # row -> an app request that failed
        self.played = False
        self.copy = copy_stage(plan)
        for row in ROWS:
            if row.start is GONE:
                continue
            self.pks[row.number] = pk = ctx.fresh_seed_user()
            with db.connect(self.dbname) as conn:
                conn.execute(f"UPDATE {TABLE} SET {OLD} = %s WHERE id = %s", (row.start, pk))
            ctx.expected[pk] = row.start
        self.pool = set(ctx._free_seed)   # customers other checks may still hand to an app
        # The checks sign in as this user, and the app records the time of a login.
        self.admin = {r[0] for r in db.query(
            self.dbname, f"SELECT id FROM {TABLE} WHERE email = %s", (ADMIN_EMAIL,))}
        self.before = catalog(self.dbname)
        self.values = other_values(self.dbname, TABLE, (OLD, NEW))

    @contextmanager
    def during(self, stage: dict):
        if stage["id"] != self.copy:
            yield
            return
        with self._races() as race:
            yield
        self.log.event("strict_race", stage=stage["id"], waited=race.waited,
                       msg="edits that landed while the copy was running")

    @contextmanager
    def _races(self):
        edited, deleted = self.pks[10], self.pks[11]
        with edits_during(self.dbname, [
                (f"UPDATE {TABLE} SET {OLD} = 'G' WHERE id = %s", edited),
                (f"DELETE FROM {TABLE} WHERE id = %s", deleted)]) as race:
            yield race
        self.ctx.expected[edited] = "G"
        self.ctx.expected.pop(deleted)
        self.copy = None   # done; a repeated stage id cannot trigger it again

    def before_retire(self) -> None:
        """The last moment both versions run: the edits of rows 6 to 9 and 12, through the apps."""
        old, new = self.ctx.servers["old"], self.ctx.servers["new"]
        if self.copy:   # the plan copies nothing before this point
            with self._races():
                pass
        self._write(6, old, "B")
        self._write(7, new, "C")
        self._write(7, old, "D")
        self._write(8, old, "E")
        self._write(8, new, None)
        made = old.create_customer("strict-row-9@case.migproto.test", "F")
        if made.ok:
            self.pks[9] = made.value
            self.ctx.expected[made.value] = "F"
        else:
            self.problems[9] = f"old create: {made.error}"
        saved = old.rename_customer(self.pks[12], "Renamed")
        if not saved.ok:
            self.problems[12] = f"old save: {saved.error}"
        self.played = True

    def _write(self, number: int, app, note: str | None) -> None:
        pk = self.pks[number]
        res = app.write_note(pk, note)
        if res.ok:
            self.ctx.expected[pk] = note
        else:
            self.problems[number] = f"{app.role} write: {res.error}"

    def finish(self, completed: bool) -> None:
        if not self.played:
            self.log.skip("strict.rows", "the plan never reached the end of the rollout",
                          app_version="database")
            return
        has_new = NEW in db.columns(self.dbname, TABLE)
        now = dict(db.query(self.dbname, f"SELECT id, {NEW} FROM {TABLE}")) if has_new else {}
        for row in ROWS:
            pk = self.pks.get(row.number)
            got = now.get(pk, GONE) if has_new else f"there is no column {NEW}"
            problem = self.problems.get(row.number)
            self.log.check(f"strict.row.{row.number}", got == row.end and not problem,
                           app_version="database", expected={"note": _shown(row.end)},
                           observed={"note": _shown(got)}, error=problem)
        if not completed:
            self.log.skip("strict.schema", "the plan did not finish", app_version="database")
            return
        found = schema_differences(self.before, catalog(self.dbname), TABLE, (OLD, NEW))
        self.log.check("strict.schema", not found, app_version="database",
                       expected={"differences": []}, observed={"differences": found[:20]})
        touched = set(self.pks.values()) | (self.pool - set(self.ctx._free_seed)) | self.admin
        rows = changed_rows(self.values, other_values(self.dbname, TABLE, (OLD, NEW)), touched)
        self.log.check("strict.other_data", not rows, app_version="database",
                       expected={"changed_rows": 0},
                       observed={"changed_rows": len(rows), "examples": rows[:5]})


def _shown(value) -> object:
    if value is GONE:
        return "no customer"
    return value[:80] + "..." if isinstance(value, str) and len(value) > 80 else value


def copy_stage(plan: dict) -> str | None:
    """The stage in which existing notes are most likely copied, before the old version stops."""
    kinds = [s["kind"] for s in plan["stages"]]
    sql = [s for s in plan["stages"][:kinds.index("retire_old")] if s["kind"] == "sql"]
    chosen = [s for s in sql if s["phase"] == "backfill"][:1] or sql[-1:]
    return chosen[0]["id"] if chosen else None
