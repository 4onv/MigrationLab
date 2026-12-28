"""Strict checks: the rename case (rules and answers in research/scenarios/cases/rename-note.md), and the parts
that other cases share (strict_move.py).

The runner (`strict=True` in staged.py) calls the observer below around every stage. It is off by default,
so verdicts recorded before it existed keep their meaning. Expected values live here and in the
approved page (a test keeps them equal) and are never shown to agents. All customers are synthetic.
"""

import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg
from psycopg import sql as pgsql

from ..databases.postgresql import db
from ..core.config import ADMIN_EMAIL
from .traffic import Traffic

GONE = object()   # the customer does not exist
POLL_S = 0.02
HOLD_S = 20.0        # an edit commits after this long if the copy never waits for it
WAIT_LIMIT_S = 1.0   # rule 7. Normal requests took at most 0.27 s, a one-step copy 5.6 s (100,000 rows)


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
    def __init__(self):
        self.waited = 0                    # how many edits the SQL had to wait for
        self.refused: dict[int, str] = {}  # customer -> why the database refused the edit
        self.cut_off = False               # we closed the plan's connection
        self.rerun = False                 # the runner saw that and started the stage again
        self.rerun_error: str | None = None


@contextmanager
def edits_during(dbname: str, edits: list[tuple[str, int]], cut: bool = False,
                 hold_s: float | None = None):
    """Make each edit land while the SQL in the block runs, in a fixed order: the edit holds its
    row lock, and commits only once another session waits for it (or when the block ends).
    With `cut`, the plan's connection is closed the first time it waits. The caller then runs the
    SQL again (and sets `rerun`), and the edits still land during that second run.
    A copy may also give up at once instead of waiting. After `hold_s` (HOLD_S) it is cut off all the same,
    and the edits commit.
    An edit that the plan made impossible is recorded in `refused`: the plan's fault, not ours."""
    race, stop, failed = _Race(), threading.Event(), []
    held = {}

    def attempt(pk: int, conn, action) -> bool:
        try:
            action()
            return True
        except psycopg.Error as exc:
            conn.close()
            if db.lost(exc):
                raise
            race.refused[pk] = str(exc).splitlines()[0]
            return False

    def commit(pk: int) -> None:
        conn = held.pop(pk)
        attempt(pk, conn, conn.commit)
        conn.close()

    for statement, pk in edits:
        conn = db.connect(dbname, autocommit=False)
        if attempt(pk, conn, lambda: conn.execute(statement, (pk,))):
            held[pk] = conn

    def release() -> None:
        closed = 0   # the session that was cut off can still be listed for a moment
        until = time.monotonic() + (HOLD_S if hold_s is None else hold_s)
        try:
            with db.connect(dbname) as look:
                while held and not stop.is_set():
                    if time.monotonic() > until:
                        if cut and not race.rerun:   # it may have ended just before we closed it
                            for (pid,) in look.execute(
                                    "SELECT pid FROM pg_stat_activity WHERE datname = "
                                    "current_database() AND application_name = %s AND pid <> %s",
                                    (db.PLAN_APP, closed)).fetchall():
                                closed, race.cut_off = pid, True
                                look.execute("SELECT pg_terminate_backend(%s)", (pid,))
                        else:
                            for pk in list(held):
                                commit(pk)
                        time.sleep(POLL_S)
                        continue
                    for pk, conn in list(held.items()):
                        waiting = dict(look.execute(
                            "SELECT pid, application_name FROM pg_stat_activity WHERE "
                            "%s = ANY(pg_blocking_pids(pid)) AND pid <> %s",
                            (conn.info.backend_pid, closed)).fetchall())
                        plan = [pid for pid, name in waiting.items() if name == db.PLAN_APP]
                        if cut and plan and not race.cut_off:
                            closed, race.cut_off = plan[0], True
                            look.execute("SELECT pg_terminate_backend(%s)", (closed,))
                        elif waiting:
                            commit(pk)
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
        for pk in list(held):
            commit(pk)
    if failed:
        raise failed[0]


# --- what the plan left behind ----------------------------------------------------------------

_CATALOG = {
    "schema": """SELECT nspname FROM pg_namespace WHERE nspname !~ '^pg_'
                 AND nspname <> 'information_schema'""",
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
    return differences({new if key == old else key: value for key, value in before.items()}, after)


def differences(want: dict, after: dict) -> list[str]:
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


# --- what evaluated agents may see ------------------------------------------------------------

def rules(rows: int) -> str:
    """The rules a plan is judged by, for agent prompts. Never the 12 answers."""
    return f"""The runner also checks these rules:
- At the end the new column has the type of the old one, may be NULL and has no default. The old
  column is gone, and so is everything temporary your plan added (triggers, functions, tables,
  indexes). DROP TABLE is not available, so a helper table could not be removed.
- Every customer ends with the note that was saved last, including customers who are created,
  edited, cleared or deleted at any moment, also while existing rows are being copied. NULL and
  the empty string are different notes.
- No other column or table changes. For example, updated_at must not move because of the plan.
- The table has about {rows:,} customers, and the running versions receive requests during
  every stage. No request may fail, or wait more than {WAIT_LIMIT_S:g} second for a lock, because of the plan.
- The connection may drop in the middle of a stage that copies data. The runner then runs that
  stage again from its first statement, and it must finish with nothing lost.
"""


_RULE = {
    "row": "A customer did not end with the note that was saved last.",
    "schema": "The final schema must be the starting one with only the column renamed.",
    "other_data": "Other columns of existing customers must not change.",
    "longest_wait": f"No request may wait more than {WAIT_LIMIT_S:g} second for a lock.",
    "app_errors": "No request may fail while the plan runs.",
    "lost_writes": "Notes that an app had saved were lost or replaced by older ones.",
    "rerun": "A copy stage cut off halfway must finish when it is run again.",
}


def feedback(check: dict, rule: dict | None = None) -> dict:
    """A failed strict check as an agent sees it: the rule and what happened, not the answer."""
    kind = check["name"].split(".")[1]
    out = {k: check[k] for k in ("name", "observation_id", "outcome", "error") if check.get(k)}
    out["rule"] = {**_RULE, **(rule or {})}[kind]
    if kind != "row" and check.get("observed"):
        out["observed"] = check["observed"]
    return out


# --- the observer -----------------------------------------------------------------------------

OLD, NEW, TABLE = "note", "customer_note", "account_user"


def for_scenario(sc):
    """The module with this scenario's strict checks (rules, feedback, Observer), or None."""
    from . import strict_merge, strict_move
    return (sys.modules[__name__] if sc.rename_hooks else strict_move if sc.moved_to
            else strict_merge if sc.merges else None)


class Observer:
    """Plays the 12 rows into one run and records the strict checks. `ctx` is checks.Context; its
    expected notes are kept up to date, so the runner's own checks see these edits too.
    The methods under "this case" are what another case replaces."""

    rows = ROWS
    skip = (OLD, NEW)      # columns of TABLE that the change itself may touch
    traffic_type = Traffic

    # --- this case ---

    def _prepare(self, pk: int, start) -> None:
        with db.connect(self.dbname) as conn:
            conn.execute(f"UPDATE {TABLE} SET {OLD} = %s WHERE id = %s", (start, pk))
        self.ctx.expected[pk] = start

    def _edit_landed(self, pk: int) -> None:
        """The forced edit of row 10 was stored."""
        self.ctx.expected[pk] = "G"

    race_edit = f"UPDATE {TABLE} SET {OLD} = 'G' WHERE id = %s"

    def _play(self, old, new) -> None:
        self._write(6, old, "B")
        self._write(7, new, "C")
        self._write(7, old, "D")
        self._write(8, old, "E")
        self._write(8, new, None)
        self._create(9, old, "F")
        self._rename(12, old)

    def _final(self) -> dict | str:
        """What the new version sees for every customer, or why it sees nothing."""
        if NEW not in db.columns(self.dbname, TABLE):
            return f"there is no column {NEW}"
        return dict(db.query(self.dbname, f"SELECT id, {NEW} FROM {TABLE}"))

    def _differences(self) -> list[str]:
        return schema_differences(self.before, catalog(self.dbname), TABLE, (OLD, NEW))

    @staticmethod
    def _shown(value) -> dict:
        return {"note": _shown(value)}

    # --- every case ---

    def __init__(self, log, ctx, plan: dict, rows: int = 0, seed: int = 0):
        self.log, self.ctx, self.dbname = log, ctx, ctx.dbname
        self.pks: dict[int, int] = {}
        self.problems: dict[int, str] = {}   # row -> an app request that failed
        self.played = False
        self.copy = copy_stage(plan)
        self.traffic = self.traffic_type(ctx.dbname, ctx.servers, seed) if rows else None
        self._start_rows()
        self.pool = set(ctx._free_seed)   # customers other checks may still hand to an app
        # The checks sign in as this user, and the app records the time of a login.
        self.admin = {r[0] for r in db.query(
            self.dbname, f"SELECT id FROM {TABLE} WHERE email = %s", (ADMIN_EMAIL,))}
        self.before = catalog(self.dbname)
        self.values = other_values(self.dbname, TABLE, self.skip)
        if self.traffic:
            for pk in self.traffic.users:   # their notes are judged by strict.lost_writes
                ctx.forget(pk)
            self.traffic.start()
            self.app("old", True)

    def _start_rows(self) -> None:
        for row in self.rows:
            if row.start is GONE:
                continue
            self.pks[row.number] = pk = self.ctx.fresh_seed_user()
            self._prepare(pk, row.start)

    def app(self, role: str, running: bool) -> None:
        """Called after a version starts and before it stops."""
        if self.traffic:
            (self.traffic.on if running else self.traffic.off)(role)

    def close(self) -> None:
        if self.traffic:
            self.traffic.stop()

    @contextmanager
    def during(self, stage: dict):
        """Around one SQL stage. The copy is cut off once and must work when it is run again."""
        if stage["id"] != self.copy:
            yield None
            return
        with self._races(cut=True) as race:
            yield race
        self.log.event("strict_race", stage=stage["id"], waited=race.waited, cut_off=race.rerun,
                       msg="edits that landed while the copy was running")
        if race.rerun:
            self.log.check("strict.rerun", race.rerun_error is None, app_version="database",
                           expected={"error": None}, observed={"error": race.rerun_error})
        else:
            self.log.skip("strict.rerun", "the copy ended before it could be cut off",
                          app_version="database")

    @contextmanager
    def _races(self, cut: bool = False):
        edited, deleted = self.pks[10], self.pks[11]
        with edits_during(self.dbname, [
                (self.race_edit, edited),
                (f"DELETE FROM {TABLE} WHERE id = %s", deleted)], cut) as race:
            yield race
        for number, pk in ((10, edited), (11, deleted)):
            if pk in race.refused:
                self.problems[number] = f"edit during the copy: {race.refused[pk]}"
        if edited not in race.refused:
            self._edit_landed(edited)
        if deleted not in race.refused:
            self.ctx.forget(deleted)
        self.copy = None   # done; a repeated stage id cannot trigger it again

    def before_retire(self) -> None:
        """The last moment both versions run: the edits of the other rows, through the apps."""
        if self.copy:   # the plan copies nothing before this point
            with self._races():
                pass
        self._play(self.ctx.servers["old"], self.ctx.servers["new"])
        self.played = True

    def _create(self, number: int, app, note: str | None, **language) -> None:
        made = app.create_customer(f"strict-row-{number}@case.migproto.test", note, **language)
        if made.ok:
            self.pks[number] = made.value
            self.ctx.expected[made.value] = note
        else:
            self.problems[number] = f"{app.role} create: {made.error}"

    def _rename(self, number: int, app) -> None:
        """Saves the customer without mentioning what the case is about."""
        if number not in self.pks:   # it could not be created
            return
        saved = app.rename_customer(self.pks[number], "Renamed")
        if not saved.ok:
            self.problems[number] = f"{app.role} save: {saved.error}"

    def _write(self, number: int, app, note: str | None) -> None:
        pk = self.pks[number]
        res = app.write_note(pk, note)
        if res.ok:
            self.ctx.expected[pk] = note
        else:
            self.problems[number] = f"{app.role} write: {res.error}"

    def _traffic_checks(self, now: dict | None) -> None:
        t = self.traffic
        self.log.event("strict_traffic", **t.used, start=t.start_notes, slowest_request_s=round(t.slowest, 2),
                       longest_wait_s=round(t.watch.longest, 2), msg="scripted requests")
        self.log.check("strict.longest_wait",
                       t.watch.longest <= WAIT_LIMIT_S and not t.watch.failed,
                       app_version="database", expected={"seconds_at_most": WAIT_LIMIT_S},
                       observed={"seconds": round(t.watch.longest, 2), "blocked": t.watch.query,
                                 "by": t.watch.blocker, "at": t.watch.ended_at},
                       error=t.watch.failed)
        self.log.check("strict.app_errors", not t.errors, app_version="both",
                       expected={"failed_requests": 0},
                       observed={"failed_requests": len(t.errors), "examples": t.errors[:3]})
        if now is None:
            self.log.skip("strict.lost_writes", "the plan never reached the end of the rollout",
                          app_version="database")
            return
        lost = [pk for pk, notes in t.may_be.items() if now.get(pk, GONE) not in notes]
        self.log.check("strict.lost_writes", not lost, app_version="database",
                       expected={"lost": 0}, observed={"lost": len(lost), "of": len(t.may_be),
                                                       "examples": lost[:5]})

    def _rows(self, found) -> None:
        now = {} if isinstance(found, str) else found
        for row in self.rows:
            pk = self.pks.get(row.number)
            got = found if isinstance(found, str) else now.get(pk, GONE)
            problem = self.problems.get(row.number)
            self.log.check(f"strict.row.{row.number}", got == row.end and not problem,
                           app_version="database", expected=self._shown(row.end),
                           observed=self._shown(got), error=problem)

    def finish(self, completed: bool) -> None:
        self.close()
        if not self.played:
            self.log.skip("strict.rows", "the plan never reached the end of the rollout",
                          app_version="database")
            if self.traffic:
                self._traffic_checks(None)
            return
        found = self._final()
        now = {} if isinstance(found, str) else found
        self._rows(found)
        if self.traffic:
            self._traffic_checks(now)
        if not completed:
            self.log.skip("strict.schema", "the plan did not finish", app_version="database")
            return
        found = self._differences()
        self.log.check("strict.schema", not found, app_version="database",
                       expected={"differences": []}, observed={"differences": found[:20]})
        touched = set(self.pks.values()) | (self.pool - set(self.ctx._free_seed)) | self.admin
        if self.traffic:
            touched |= set(self.traffic.users)
        self._other_data(touched)

    def _other_data(self, touched: set) -> None:
        """Everything the change must leave alone, except customers an app was asked to change."""
        rows = changed_rows(self.values, other_values(self.dbname, TABLE, self.skip), touched)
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
