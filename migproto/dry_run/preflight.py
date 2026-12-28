"""Pre-execution dry run of a plan on a throwaway copy of S0, with a scripted-write probe.

A runner-side tool for the agents (never a verdict): it executes the plan's SQL stages in
order, and the deploy_new stage's Django migration, on a fresh clone of the scenario's start
state (seed template + `prepare_sql`), without application servers. It reports, per stage,
whether it executed and the first error. At two points (just before deploy_new, and just
after its migration) it runs scripted single-column UPDATEs on one existing row for each text
column the change names, inside a rolled-back transaction, and reports the value of every
named column afterwards. It does not judge those values; the planner reads them.

With MIGPROTO_DRY_RUN_INSERTS=1 it also copies that row with scripted INSERTs at the same two
points: one listing every column of the starting table (as the old version's ORM does) and, for
a rename, one listing the new column instead of the old.

With MIGPROTO_DRY_RUN_FACTS=1 (which includes the INSERTs) it also tests, on the clone, the
rules the runner's contract already states to the model, and lists every broken one in `flags`:
values lost or changed by a stage, columns that disagree while both
versions run (only when the new version stopped using the old column), required or
leftover columns, columns the new version's models use, an old-version write as long as the
longest existing value, and writes after
the last stage. The runner still decides; a clean dry run is not a pass.

With MIGPROTO_DRY_RUN_RACE=1 as well, one customer is edited and one deleted while the copy stage
runs, and the connection drops once (see dry_race.py).

With MIGPROTO_DRY_RUN_CONTRACT_WRITES=1 and the facts enabled, each move-columns contract boundary
after old-version retirement also exercises the new version's customer update.

With MIGPROTO_DRY_RUN_CUSTOMER_EVENTS=1 and facts enabled, merge-duplicates also checks a
rolled-back customer-created event after each successful SQL stage.

With MIGPROTO_DRY_RUN_MOVE_LOCKS=1 and facts enabled, move-columns also observes one bounded
customer-edit/copy lock interleaving on a second disposable clone before its selected copy stage.

With MIGPROTO_DRY_RUN_DIAGNOSE=1 the first SQL error also says what it depended on, where that can
be observed (see dry_diagnose.py).

Not covered: application servers and their ORM writes, other concurrency, the retirement
gate, and every runner check. The clone is dropped afterwards.
"""

import functools
import json
import os
import subprocess
import time

from psycopg import sql as pgsql

from ..databases.postgresql import db
from ..definitions import merge_data, merge_state, plans, scenarios
from ..runner import strict, strict_merge
from . import dry_diagnose, dry_move_locks, dry_race, failure_context
from ..core.config import PG_HOST, SEED_DB
from ..definitions.profile import EXISTING_COLUMN_KEYS
from ..apps.saleor.saleor_app import manage

NAMED_COLUMN_KEYS = (*EXISTING_COLUMN_KEYS, "new_column")
ERROR_CHARS = 600
MAX_BATCHES = 10_000
FACTS = os.environ.get("MIGPROTO_DRY_RUN_FACTS", "") == "1"
INSERTS = FACTS or os.environ.get("MIGPROTO_DRY_RUN_INSERTS", "") == "1"
RACE = os.environ.get("MIGPROTO_DRY_RUN_RACE", "") == "1"   # needs FACTS
MOVE_LOCKS = os.environ.get("MIGPROTO_DRY_RUN_MOVE_LOCKS", "") == "1"   # needs FACTS
CUSTOMER_EVENTS = os.environ.get("MIGPROTO_DRY_RUN_CUSTOMER_EVENTS", "") == "1"   # needs FACTS
CONTRACT_WRITES = os.environ.get("MIGPROTO_DRY_RUN_CONTRACT_WRITES", "") == "1"   # needs FACTS
DIAGNOSE = os.environ.get("MIGPROTO_DRY_RUN_DIAGNOSE", "") == "1"
# After the first SQL error, also try every later statement once, so that one dry run can report
# several mistakes instead of one per model call.
ALL_ERRORS = os.environ.get("MIGPROTO_DRY_RUN_ALL_ERRORS", "") == "1"
MORE_ERRORS, MORE_ERRORS_S = 6, 30
REPEAT_LIMIT_S = 60   # for one repeated stage; the copy has a few hundred customers
MIGRATE_TIMEOUT_S = 120   # a real migrate here takes seconds


def _short(text: str) -> str:
    """The part that says what is wrong: the start of a database error, the end of a traceback."""
    text = (text or "").strip()
    if len(text) <= ERROR_CHARS:
        return text
    if "Traceback (most recent call last)" in text:
        return "..." + text[-ERROR_CHARS:]
    end = ERROR_CHARS // 3   # where in which function
    return text[:ERROR_CHARS - end] + " [...] " + text[-end:]


def _text_columns(dbname: str, table: str, names: list[str]) -> list[str]:
    rows = db.query(dbname, """
        SELECT a.attname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_type t ON t.oid = a.atttypid
        WHERE c.relname = %s AND a.attname = ANY(%s) AND a.attnum > 0
          AND NOT a.attisdropped AND t.typcategory = 'S'
        """, (table, names))
    present = {r[0] for r in rows}
    return [n for n in names if n in present]


def _primary_key(dbname: str, table: str) -> str | None:
    rows = db.query(dbname, """
        SELECT a.attname FROM pg_index ix JOIN pg_class c ON c.oid = ix.indrelid
        JOIN pg_attribute a ON a.attrelid = ix.indrelid AND a.attnum = ANY(ix.indkey)
        WHERE c.relname = %s AND ix.indisprimary
        """, (table,))
    return rows[0][0] if len(rows) == 1 else None


def probe(dbname: str, change: dict, point: str) -> dict:
    """Scripted UPDATEs on one row, one per named text column, each rolled back."""
    table = change.get("table")
    names = list(dict.fromkeys(change[k] for k in NAMED_COLUMN_KEYS if change.get(k)))
    cols = _text_columns(dbname, table, names)
    pk = _primary_key(dbname, table)
    out = {"point": point, "table": table, "columns_present": cols, "writes": []}
    # One column has nothing to compare with, but the write itself can still fail (a trigger).
    if len(cols) < (1 if FACTS else 2) or pk is None:
        out["skipped"] = f"fewer than {'one' if FACTS else 'two'} of the named text columns exist here"
        return out
    t, p = pgsql.Identifier(table), pgsql.Identifier(pk)
    select = pgsql.SQL("SELECT {} FROM {} WHERE {} = %s").format(
        pgsql.SQL(", ").join(map(pgsql.Identifier, cols)), t, p)
    with db.connect(dbname) as conn:
        conn.execute("SET statement_timeout = '20s'")
        row_id = conn.execute(pgsql.SQL("SELECT {} FROM {} ORDER BY {} LIMIT 1").format(
            p, t, p)).fetchone()
        if row_id is None:
            out["skipped"] = "table has no rows"
            return out
        row_id = row_id[0]
        for i, col in enumerate(cols, 1):
            value = f"preflight probe {i}"
            stmt = f"UPDATE {table} SET {col} = '{value}' WHERE {pk} = <first row>"
            entry = {"write": stmt, **({"column": col, "written": {col: value}} if FACTS else {})}
            try:
                with conn.transaction(force_rollback=True):
                    before = dict(zip(cols, conn.execute(select, (row_id,)).fetchone()))
                    conn.execute(pgsql.SQL("UPDATE {} SET {} = %s WHERE {} = %s").format(
                        t, pgsql.Identifier(col), p), (value, row_id))
                    if FACTS:   # fire deferred triggers now; the rollback would skip them
                        conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
                    after = dict(zip(cols, conn.execute(select, (row_id,)).fetchone()))
                entry["before"] = {k: _clip(v) for k, v in before.items()}
                entry["after"] = {k: _clip(v) for k, v in after.items()}
            except Exception as exc:
                entry["error"] = _short(str(exc))
            out["writes"].append(entry)
    return out


def table_columns(dbname: str, table: str) -> list[dict]:
    """Insertable columns: name, type, nullability, and whether a unique index covers them."""
    rows = db.query(dbname, """
        SELECT a.attname, t.typname, t.typcategory, a.attnotnull,
               EXISTS (SELECT 1 FROM pg_index ix WHERE ix.indrelid = a.attrelid
                       AND ix.indisunique AND a.attnum = ANY(ix.indkey))
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_type t ON t.oid = a.atttypid
        WHERE c.relname = %s AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
          AND a.attidentity <> 'a'   -- GENERATED ALWAYS AS IDENTITY: only the database fills it
        ORDER BY a.attnum""", (table,))
    return [dict(zip(("name", "type", "category", "not_null", "unique"), r)) for r in rows]


def probe_inserts(dbname: str, change: dict, point: str, start: list[dict],
                  listing: str = "every column of the starting table") -> list[dict]:
    """Copy one row the way each application version would insert it, rolled back afterwards.
    `start` holds the columns of the starting table, which is what the old version lists."""
    table = change.get("table")
    pk = _primary_key(dbname, table)
    if not table or pk is None or not start:
        return []
    names = list(dict.fromkeys(change[k] for k in NAMED_COLUMN_KEYS if change.get(k)))
    old, new = change.get("old_column"), change.get("new_column")
    text = _text_columns(dbname, table, names)
    writers = [(listing, start)]
    if old in text and new in text and new not in {c["name"] for c in start}:
        swapped = [dict(c, name=new) if c["name"] == old else c for c in start]
        writers.append((f"the same columns with {new} instead of {old}", swapped))
    out = []
    t, p = pgsql.Identifier(table), pgsql.Identifier(pk)
    for label, cols in writers:
        cols = [c for c in cols if c["name"] != pk]
        exprs, value = [], f"preflight insert {len(out) + 1}"
        source = {c["name"]: (old if c["name"] == new and new not in {s["name"] for s in start}
                              else c["name"]) for c in cols}
        present = {c["name"] for c in table_columns(dbname, table)}
        for c in cols:
            if c["name"] in names and c["category"] == "S":
                exprs.append(pgsql.Literal(value))
            elif c["unique"] and c["category"] == "S":
                exprs.append(pgsql.SQL("left('preflight-' || md5(random()::text), 40)"))
            elif c["unique"] and c["type"] == "uuid":
                exprs.append(pgsql.SQL("gen_random_uuid()"))
            elif (c["unique"] and not c["not_null"]) or source[c["name"]] not in present:
                exprs.append(pgsql.SQL("NULL"))
            else:
                exprs.append(pgsql.Identifier(source[c["name"]]))
        entry = {"write": f"INSERT INTO {table} listing {label}, copied from the first row"
                          + (f", with named text columns set to '{value}'" if names else "")}
        if FACTS:
            entry["written"] = {c["name"]: value for c in cols
                                if c["name"] in names and c["category"] == "S"}
        try:
            with db.connect(dbname) as conn, conn.transaction(force_rollback=True):
                conn.execute("SET LOCAL statement_timeout = '20s'")
                new_pk = conn.execute(pgsql.SQL(
                    "INSERT INTO {t} ({cols}) SELECT {exprs} FROM {t} ORDER BY {p} LIMIT 1 "
                    "RETURNING {p}").format(
                        t=t, p=p, exprs=pgsql.SQL(", ").join(exprs),
                        cols=pgsql.SQL(", ").join(pgsql.Identifier(c["name"]) for c in cols)
                    )).fetchone()
                if FACTS:
                    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
                shown = [n for n in names if n in present]
                if new_pk and shown:
                    row = conn.execute(pgsql.SQL("SELECT {} FROM {} WHERE {} = %s").format(
                        pgsql.SQL(", ").join(map(pgsql.Identifier, shown)), t, p),
                        new_pk).fetchone()
                    entry["after"] = {k: _clip(v if v is None or isinstance(v, (int, bool))
                                               else str(v)) for k, v in zip(shown, row)}
        except Exception as exc:
            # The primary message only: DETAIL prints the whole row and hides the cause.
            diag = getattr(exc, "diag", None)
            entry["error"] = _short(getattr(diag, "message_primary", None) or str(exc))
        out.append(entry)
    return out


def probe_customer_event(dbname: str) -> dict:
    """One account-created event, including nullable fields, checked before rollback."""
    entry = {"write": "INSERT account_created event for an active nonstaff customer without duplicates",
             "column": "user_id"}
    try:
        db.guard_target(PG_HOST, dbname)
        with db.connect(dbname) as conn, conn.transaction(force_rollback=True):
            conn.execute("SET LOCAL statement_timeout = '20s'")
            customer_sql = ("SELECT u.id FROM account_user u WHERE u.is_active AND NOT u.is_staff "
                            "AND NOT EXISTS (SELECT 1 FROM account_user other WHERE other.id <> u.id "
                            "AND lower(other.email) = lower(u.email)) ORDER BY u.id LIMIT 1")
            db.guard_sql(customer_sql)
            customer = conn.execute(customer_sql).fetchone()
            if customer is None:
                entry["error"] = ("no active nonstaff customer without duplicates available "
                                  "for the event probe")
                return entry
            insert = ("INSERT INTO account_customerevent "
                      "(date, type, parameters, user_id, order_id, app_id) "
                      "VALUES (now(), 'account_created', '{}'::jsonb, %s, NULL, NULL) RETURNING id")
            db.guard_sql(insert)
            returned = conn.execute(insert, (customer[0],)).fetchall()
            if len(returned) != 1:
                entry["error"] = "customer event INSERT did not return exactly one row"
                return entry
            conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
            read = ("SELECT user_id, type, parameters, order_id, app_id "
                    "FROM account_customerevent WHERE id = %s")
            db.guard_sql(read)
            persisted = conn.execute(read, returned[0]).fetchone()
            entry["customer"] = customer[0]
            entry["persisted"] = persisted == (customer[0], "account_created", {}, None, None)
            if not entry["persisted"]:
                entry["error"] = "customer event INSERT did not preserve the expected row"
    except Exception as exc:
        entry["error"] = _short(str(exc))
    return entry


def _copy_customer(dbname: str) -> pgsql.Composed:
    """INSERT that copies the first customer the way the new version of a move writes one: without
    the two old columns."""
    names, exprs = [], []
    for c in table_columns(dbname, "account_user"):
        if c["name"] in ("id", "note", "language_code"):
            continue
        names.append(pgsql.Identifier(c["name"]))
        if c["unique"] and c["type"] == "uuid":
            exprs.append(pgsql.SQL("gen_random_uuid()"))
        elif c["unique"] and c["not_null"]:
            exprs.append(pgsql.SQL("left('preflight-' || md5(random()::text), 40)"))
        else:
            exprs.append(pgsql.SQL("NULL") if c["unique"] else names[-1])
    comma = pgsql.SQL(", ").join
    return pgsql.SQL("INSERT INTO account_user ({}) SELECT {} FROM account_user ORDER BY id LIMIT 1 "
                     "RETURNING id").format(comma(names), comma(exprs))


def probe_moved(dbname: str, table: str, point: str, old_runs: bool, *,
                touch_user: bool = False, update_only: bool = False) -> tuple[list, list[str]]:
    """One customer changed, created and deleted the way each version does it, when `note` and
    `language_code` move to `table`. Each write is rolled back. Returns the writes and the flags."""
    t = pgsql.Identifier(table)
    values = ("preflight moved", "fr")
    upsert = pgsql.SQL("INSERT INTO {t} (user_id, note, language_code) VALUES (%(id)s, %(note)s, "
                       "%(lang)s)").format(t=t)
    change = pgsql.SQL("UPDATE {} SET note = %(note)s, language_code = %(lang)s "
                       "WHERE user_id = %(id)s").format(t)
    old_values = "SELECT note, language_code FROM account_user WHERE id = %(id)s"
    new_values = pgsql.SQL("SELECT note, language_code FROM {} WHERE user_id = %(id)s").format(t)

    def save(conn, args):   # the new version: UPDATE its row, or INSERT if there is none
        if not conn.execute(change, args).rowcount:
            conn.execute(upsert, args)

    def new_change(conn, args):
        if touch_user:
            # A customer save updates the base row before writing its profile.
            conn.execute("UPDATE account_user SET updated_at = clock_timestamp() WHERE id = %(id)s",
                         args)
        save(conn, args)

    def old_change(conn, args):
        conn.execute("UPDATE account_user SET note = %(note)s WHERE id = %(id)s", args)
        conn.execute("UPDATE account_user SET language_code = %(lang)s WHERE id = %(id)s", args)

    def new_create(conn, args):
        args["id"] = conn.execute(_copy_customer(dbname)).fetchone()[0]
        save(conn, args)

    def old_delete(conn, args):
        conn.execute("DELETE FROM account_user WHERE id = %(id)s", args)

    def new_delete(conn, args):
        conn.execute(pgsql.SQL("DELETE FROM {} WHERE user_id = %(id)s").format(t), args)
        old_delete(conn, args)

    todo = [("the new version changes note and language_code", new_change, new_values, values)]
    if not update_only:
        todo += [("the new version creates a customer", new_create, new_values, values),
                 ("the new version deletes a customer", new_delete, new_values, None)]
    if old_runs:
        todo += [("the new version changes note and language_code", save, old_values, values),
                 ("the new version creates a customer", new_create, old_values, values),
                 ("the old version changes note and language_code", old_change, new_values, values),
                 ("the old version deletes a customer", old_delete, new_values, None)]
    writes, flags = [], []
    for label, write, read, want in todo:
        where = "account_user" if read is old_values else table
        entry = {"write": f"{label} (then read {where})"}
        try:
            with db.connect(dbname) as conn, conn.transaction(force_rollback=True):
                conn.execute("SET LOCAL statement_timeout = '20s'")
                args = {"id": conn.execute("SELECT max(id) FROM account_user").fetchone()[0],
                        "note": values[0], "lang": values[1]}
                write(conn, args)
                conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
                got = conn.execute(read, args).fetchone()
            entry["after"] = (dict(zip(("note", "language_code"), map(_clip, got))) if got
                              else "no row")
            if got != want:
                flags.append(f"{point}, when {label}, {where} then holds {entry['after']}, not "
                             + (str(dict(zip(("note", "language_code"), want))) if want
                                else "no row"))
        except Exception as exc:
            diag = getattr(exc, "diag", None)
            entry["error"] = _short(getattr(diag, "message_primary", None) or str(exc))
            flag = f"{point}, this fails: {label} ({entry['error']})"
            if flag not in flags:
                flags.append(flag)
        writes.append(entry)
    return writes, flags


def _clip(value):
    return value[:80] + "..." if isinstance(value, str) and len(value) > 80 else value


@functools.lru_cache(maxsize=None)
def model_columns(version: str, table: str, dbname: str = SEED_DB) -> frozenset[str]:
    """Columns this application version's Django models read and write in `table` (no query)."""
    code = ("import json; from django.apps import apps; print('COLUMNS=' + json.dumps(sorted("
            "{f.column for m in apps.get_models(include_auto_created=True) "
            f"if m._meta.db_table == {table!r} for f in m._meta.concrete_fields}})))")
    out = manage(version, ["shell", "-c", code], dbname, timeout=MIGRATE_TIMEOUT_S)
    line = next((x for x in out.stdout.splitlines() if x.startswith("COLUMNS=")), None)
    return frozenset(json.loads(line[8:]) if line else ())


class _Facts:
    """Rules from the runner's contract, tested on the clone. Collects plain-text flags."""

    def __init__(self, dbname: str, sc):
        self.dbname, self.sc, self.flags = dbname, sc, []
        self.table = sc.change.get("table")
        self.pk = _primary_key(dbname, self.table) if self.table else None
        self.deployed = self.retired = False
        self.replaced = False   # the new version no longer uses the old column
        self.old, self.new = sc.change.get("old_column"), sc.change.get("new_column")
        cols = self._columns()
        self.start = {c: self._values(c) for c in {*sc.preserve[:1], *sc.unchanged} if c in cols}
        texts = [v for v in self.start.get(self.old, {}).values() if isinstance(v, str)]
        self.longest = max(map(len, texts), default=0)
        if sc.merges:
            self.merge = merge_state.snapshot(dbname)
            for pk in (pk for g in merge_state.groups(self.merge.customers) for pk in g):
                self.start["note"].pop(pk)   # their notes change; `merged` looks at them
            self.catalog = strict.catalog(dbname)

    def changed(self, race) -> None:
        """Customers changed on purpose no longer have their original value."""
        if self.sc.merges:
            return   # `merged` knows about them
        for values in self.start.values():
            values.pop(race.edited, None)
            values.pop(race.deleted, None)

    def _columns(self) -> set[str]:
        return {c["name"] for c in table_columns(self.dbname, self.table)} if self.pk else set()

    def _values(self, col: str) -> dict:
        return dict(db.query(self.dbname, pgsql.SQL("SELECT {}, {} FROM {}").format(
            *map(pgsql.Identifier, (self.pk, col, self.table)))))

    def _kept(self, sid: str, col: str, want: dict) -> None:
        now = self._values(col)
        bad = sum(pk not in now or now[pk] != v for pk, v in want.items())
        if bad:
            self.flags.append(f"after stage {sid}, {bad} of {len(want)} existing rows no longer "
                              f"have their original value in column {col}")

    def after_stage(self, sid: str, phase: str) -> None:
        if not self.pk:
            return
        cols, sc = self._columns(), self.sc
        base = self.start.get(sc.preserve[0]) if sc.preserve else None
        for col in sc.preserve if base else ():
            # A copy column may still be empty right after an expand stage.
            if col in cols and (col == sc.preserve[0] or phase != "expand"):
                self._kept(sid, col, base)
        for col in sc.unchanged:
            if col in cols and col in self.start:
                self._kept(sid, col, self.start[col])
        if phase in sc.not_null_phases:
            for col in sc.not_null:
                nulls = sum(v is None for v in self._values(col).values()) if col in cols else 0
                if nulls:
                    self.flags.append(f"after stage {sid}, {nulls} rows have NULL in {col}")
        if sc.moved_to and phase != "expand":
            self._moved(sid, cols)
        if phase == "contract":
            gone = [c for c in sc.present_after_contract if c not in cols]
            left = [c for c in sc.absent_after_contract if c in cols]
            if sc.rename_hooks and self.old in cols:
                left.append(self.old)
            if gone:
                self.flags.append(f"after contract stage {sid}, columns {gone} are missing")
            if left:
                self.flags.append(f"after contract stage {sid}, columns {left} still exist")

    def sign_up(self, point: str) -> None:
        """The old version, just before it stops: someone signs up with the email of an existing
        customer in lowercase. It only finds an exact match, and otherwise saves a new customer."""
        if not self.sc.merges:
            return
        email = next(c.email for pk, c in sorted(self.merge.customers.items())
                     if c.email.startswith("Single"))
        if not db.query(self.dbname, "SELECT 1 FROM account_user WHERE email = %s", (email.lower(),)):
            try:
                with db.connect(self.dbname) as conn:
                    conn.execute(merge_data.customers([(email.lower(), None)]))
                now = merge_state.snapshot(self.dbname).customers
                self.merge.customers.update({pk: c for pk, c in now.items() if c.email == email.lower()})
            except db.psycopg.Error as exc:
                self.flags.append(f"{point}, the old version cannot sign up a customer whose email "
                                  "differs from an existing one only in capitals: "
                                  + str(exc).splitlines()[0])

    def merged(self, race) -> None:
        """After the last stage: every group merged as the change says, and nothing left over."""
        if not self.sc.merges:
            return
        want = merge_state.expected(self.merge)
        if race and race.placed:
            c = want.customers[race.keeper]
            want.customers[race.keeper] = c._replace(orders=c.orders + race.placed)
        # The new orders are extra rows; the count says whether they are all there.
        got = merge_state.snapshot(self.dbname)
        found = [text for _, text in merge_state.differences(want, got)
                 if not (race and text == f"order_order has an extra row for customer {race.keeper}")]
        if found:
            self.flags.append(f"after the last stage, {len(found)} things are not as the change "
                              "asks: " + "; ".join(merge_state.summary(found, 24)))
        self.flags += [f"after the last stage: {x}" for x in
                       strict_merge.schema_differences(self.catalog, strict.catalog(self.dbname))]

    def _moved(self, sid: str, cols: set[str]) -> None:
        t = pgsql.Identifier(self.sc.moved_to)
        both = {"note", "language_code"} <= cols
        differ = (" OR (u.note, u.language_code) IS DISTINCT FROM (p.note, p.language_code)"
                  if both else "")
        try:
            bad, extra = db.query(self.dbname, pgsql.SQL(
                "SELECT (SELECT count(*) FROM account_user u LEFT JOIN {t} p ON p.user_id = u.id "
                "WHERE p.user_id IS NULL" + differ + "), (SELECT count(*) FROM {t} p WHERE NOT "
                "EXISTS (SELECT 1 FROM account_user u WHERE u.id = p.user_id))").format(t=t))[0]
        except db.psycopg.errors.ProgrammingError as exc:
            self.flags.append(f"after stage {sid}, {self.sc.moved_to} cannot be read: "
                              + str(exc).splitlines()[0])
            return
        if bad:
            self.flags.append(f"after stage {sid}, {bad} customers have no row"
                              + (" or other values" if both else "") + f" in {self.sc.moved_to}")
        if extra:
            self.flags.append(f"after stage {sid}, {extra} rows in {self.sc.moved_to} belong to "
                              "no customer")

    def moved_probe(self, found: dict, point: str, *, touch_user: bool = False,
                    update_only: bool = False) -> None:
        if self.sc.moved_to and self.pk and self.deployed:
            if not table_columns(self.dbname, self.sc.moved_to):
                return   # `models` says so
            writes, flags = probe_moved(self.dbname, self.sc.moved_to, point, not self.retired,
                                        touch_user=touch_user, update_only=update_only)
            found["writes"] += writes
            self.flags += flags

    def models(self, version: str, point: str) -> None:
        """Columns the new version's code uses that the table does not have at this point."""
        missing = sorted(model_columns(version, self.table) - self._columns()) if self.pk else []
        if missing:
            self.flags.append(f"{point}, the new version still reads and writes columns {missing}, "
                              "which the table does not have")
        if self.sc.moved_to:
            have = {c["name"] for c in table_columns(self.dbname, self.sc.moved_to)}
            missing = sorted(model_columns(version, self.sc.moved_to) - have)
            if missing:
                self.flags.append(f"{point}, the new version reads and writes columns {missing} of "
                                  f"{self.sc.moved_to}, which are not there")

    def after_probe(self, found: dict, point: str) -> None:
        """`found` is one probe: failed writes, written values that were not kept, and named
        columns that disagree afterwards."""
        for w in found.get("writes") or []:
            if w.get("error"):
                if self.deployed or w.get("column") != self.new:
                    self.flags.append(f"{point}, this write fails: {w['write']} ({w['error']})")
                continue
            after = w.get("after") or {}
            for col, value in (w.get("written") or {}).items():
                # Only a column that a running version writes has to keep the value.
                unused = (not (self.deployed and self.replaced) if col == self.new
                          else self.retired and self.replaced)
                if not unused and after.get(col) != value:
                    self.flags.append(f"{point}, the value written to {col} is not kept: "
                                      f"{w['write']}")
            if self.replaced and not self.retired:
                if {self.old, self.new} <= set(after) and after[self.old] != after[self.new]:
                    self.flags.append(f"{point}, {self.old} and {self.new} differ after: "
                                      f"{w['write']}")

    def long_write(self, point: str) -> None:
        if not self.longest or not self.pk or self.old not in self._columns():
            return
        t, c, p = map(pgsql.Identifier, (self.table, self.old, self.pk))
        try:
            with db.connect(self.dbname) as conn, conn.transaction(force_rollback=True):
                conn.execute("SET LOCAL statement_timeout = '20s'")
                conn.execute(pgsql.SQL("UPDATE {} SET {} = %s WHERE {} = (SELECT min({}) FROM {})")
                             .format(t, c, p, p, t), ("x" * self.longest,))
                conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
        except Exception as exc:
            diag = getattr(exc, "diag", None)
            self.flags.append(f"{point}, the old version cannot write a {self.longest}-character "
                              f"{self.old} (the longest existing value): "
                              + _short(getattr(diag, "message_primary", None) or str(exc)))


def _run_sql(dbname: str, stage: dict) -> int | None:
    """Runs one SQL stage; returns the number of batches of a repeated one."""
    if not stage.get("repeat_until_zero_rows"):
        db.run_guarded(dbname, stage["sql"])
        return None
    end = time.monotonic() + REPEAT_LIMIT_S
    for i in range(MAX_BATCHES):
        if db.no_rows_left(db.run_guarded(dbname, stage["sql"])):
            return i + 1
        if time.monotonic() > end:
            raise RuntimeError(f"still changing rows after {REPEAT_LIMIT_S} s and {i + 1} batches, "
                               "on a copy with only a few hundred customers")
    raise RuntimeError(f"did not converge in {MAX_BATCHES} batches")


def _more_errors(dbname: str, plan: dict, failed: str, first: str) -> list[dict]:
    """Statements of the failed stage and of the SQL stages after it that fail too. Each runs once,
    on its own, so an error can also be a consequence of an earlier one."""
    out, seen, on, end = [], {first}, False, time.monotonic() + MORE_ERRORS_S
    for st in plan["stages"]:
        on = on or st["id"] == failed
        if on and st["kind"] == "deploy_new" and st.get("migration", "state_only") != "state_only":
            break   # later statements need columns that this deployment would have made
        for n, sql in enumerate(st.get("sql") or [] if on else [], 1):
            if len(out) == MORE_ERRORS or time.monotonic() > end:
                return out
            try:
                db.run_guarded(dbname, [sql], timeout_s=5)
            except Exception as exc:
                text = _short(str(exc))
                again = isinstance(exc, (db.psycopg.errors.DuplicateObject,
                                         db.psycopg.errors.DuplicateTable,
                                         db.psycopg.errors.DuplicateColumn,
                                         db.psycopg.errors.DuplicateFunction))
                if not again and text not in seen:
                    seen.add(text)
                    out.append({"stage": st["id"], "statement": n, "error": text})
    return out


def dry_run(scenario_id: str, plan: dict, *, failure_context_sink: list[dict] | None = None) -> dict:
    """Dry run of `plan` on a throwaway S0 clone. Never raises for plan problems.
    `failure_context_sink` receives catalog facts at the first SQL error; the report never does."""
    sc = scenarios.get(scenario_id)
    report = {"stages": [], "probes": [], "first_error": None}
    try:
        plans.validate_plan(plan)
        variant = sc.variant(plans.deploy_variant(plan))
    except (plans.PlanError, KeyError, StopIteration) as exc:
        report["first_error"] = {"stage": None, "error": _short(str(exc))}
        return report
    dbname = db.new_run_db("preflight")
    try:
        if sc.prepare_sql:
            db.run_guarded(dbname, list(sc.prepare_sql))
        start = table_columns(dbname, sc.change.get("table")) if INSERTS else []
        facts = _Facts(dbname, sc) if FACTS else None
        lock_stage = strict.copy_stage(plan) if facts and MOVE_LOCKS and sc.moved_to else None
        race = dry_race.for_plan(dbname, sc, plan) if FACTS and RACE else None

        diagnosis = dry_diagnose.Diagnosis(dbname, sc, plan) if DIAGNOSE else None
        why = []

        def probes(point: str) -> dict:
            found = probe(dbname, sc.change, point)
            if INSERTS:
                found["writes"] += probe_inserts(dbname, sc.change, point, start)
            if facts:
                facts.after_probe(found, point)
                facts.moved_probe(found, point)
            return found

        for index, st in enumerate(plan["stages"]):
            sid, kind = st["id"], st["kind"]
            entry = {"stage": sid, "kind": kind, "phase": st.get("phase")}
            report["stages"].append(entry)
            if kind == "sql":
                if lock_stage is not None and sid == lock_stage and not facts.retired:
                    observed = dry_move_locks.probe(dbname, st)
                    entry["move_locks"] = observed
                    if observed["status"] == "deadlock":
                        facts.flags.append(f"stage {sid}: deadlock (40P01) during a customer edit "
                                           "and the unchanged copy SQL; the copy waited on the "
                                           "customer lock before the edit continued")
                try:
                    if race and race.wants(st):
                        batches = race.run(lambda st=st: _run_sql(dbname, st))
                        facts.changed(race)
                    else:
                        batches = _run_sql(dbname, st)
                    if batches:
                        entry["batches"] = batches
                    entry["result"] = "executed"
                except Exception as exc:
                    entry.update(result="error", error=_short(str(exc)))
                    why = diagnosis.explain(sid, exc) if diagnosis else []
                    if failure_context_sink is not None:
                        failure_context_sink.append(failure_context.capture(dbname, plan, sid, exc))
                if diagnosis and entry["result"] == "executed":
                    diagnosis.after(sid)
            elif kind == "deploy_new":
                report["probes"].append(probes(f"before {sid}"))
                try:
                    mig = manage(variant.version, ["migrate", scenarios.APP_LABEL,
                                                   variant.migration], dbname,
                                 timeout=MIGRATE_TIMEOUT_S)
                except subprocess.TimeoutExpired:
                    # A plan problem (for example a trigger that rewrites the whole table for
                    # every row), so it is a dry-run error and never ends the review.
                    mig = None
                if facts:
                    facts.deployed = True
                    facts.replaced = (sc.change.get("old_column") not in
                                      model_columns(variant.version, sc.change.get("table")))
                if mig is None:
                    entry.update(result="error", error="django migrate did not finish within "
                                 f"{MIGRATE_TIMEOUT_S} s and was stopped")
                elif mig.returncode == 0:
                    entry["result"] = "django migrate exit 0"
                    report["probes"].append(probes(f"after {sid} migration"))
                    if facts:
                        facts.long_write(f"after {sid} migration")
                        facts.models(variant.version, f"after {sid} migration")
                else:
                    entry.update(result="error", error=_short(mig.stderr or mig.stdout))
            else:
                entry["result"] = "not simulated (application stage)"
                if facts and kind == "retire_old":
                    facts.sign_up(f"before {sid}")
                    facts.retired = True
            if entry.get("result") == "error":
                report["first_error"] = {"stage": sid, "error": entry["error"],
                                         **({"diagnosis": why} if why else {})}
                if ALL_ERRORS and kind == "sql":
                    report["more_errors"] = _more_errors(dbname, plan, sid, entry["error"])
                break
            if facts and kind in ("sql", "deploy_new"):
                facts.after_stage(sid, st.get("phase") or "deploy")
                if CUSTOMER_EVENTS and sc.merges and kind == "sql":
                    point = f"after {sid}"
                    found = {"point": point, "writes": [probe_customer_event(dbname)]}
                    facts.after_probe(found, point)
                    report["probes"].append(found)
                if race and sid == race.stage:
                    facts.flags += race.problems()
                if (CONTRACT_WRITES and sc.moved_to and facts.deployed and facts.retired and
                        kind == "sql" and st["phase"] == "contract" and
                        index < len(plan["stages"]) - 1):
                    point = f"after {sid}"
                    found = {"point": point, "writes": []}
                    facts.moved_probe(found, point, touch_user=True, update_only=True)
                    if found["writes"]:
                        report["probes"].append(found)
        if facts and facts.retired and not report["first_error"]:
            # The new version keeps writing after the last stage, with the table as it is now.
            found = probe(dbname, sc.change, "after the last stage")
            found["writes"] += probe_inserts(dbname, sc.change, "after the last stage",
                                             table_columns(dbname, sc.change.get("table")),
                                             "every column the table has now")
            found.pop("skipped", None)
            facts.after_probe(found, "after the last stage")
            last_stage = plan["stages"][-1]
            facts.moved_probe(found, "after the last stage",
                              touch_user=(CONTRACT_WRITES and facts.deployed and
                                          last_stage.get("phase") == "contract"))
            facts.models(variant.version, "after the last stage")
            facts.merged(race)
            report["probes"].append(found)
        if facts:
            report["flags"] = facts.flags
        if race:
            report["race"] = {"stage": race.stage, "interrupted": race.interrupted,
                              "msg": race.MSG}
    finally:
        db.drop(dbname)
    return report
