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

Not covered: application servers and their ORM writes, concurrency, the retirement
gate, and every runner check. The clone is dropped afterwards.
"""

import os
import subprocess

from psycopg import sql as pgsql

from . import db, plans, scenarios
from .profile import EXISTING_COLUMN_KEYS
from .saleor_app import manage

NAMED_COLUMN_KEYS = (*EXISTING_COLUMN_KEYS, "new_column")
ERROR_CHARS = 600
MAX_BATCHES = 10_000
INSERTS = os.environ.get("MIGPROTO_DRY_RUN_INSERTS", "") == "1"
MIGRATE_TIMEOUT_S = 120   # a real migrate here takes seconds


def _short(text: str) -> str:
    text = (text or "").strip()
    return text if len(text) <= ERROR_CHARS else "..." + text[-ERROR_CHARS:]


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
    if len(cols) < 2 or pk is None:
        out["skipped"] = "fewer than two of the named text columns exist here"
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
            entry = {"write": stmt}
            try:
                with conn.transaction(force_rollback=True):
                    before = dict(zip(cols, conn.execute(select, (row_id,)).fetchone()))
                    conn.execute(pgsql.SQL("UPDATE {} SET {} = %s WHERE {} = %s").format(
                        t, pgsql.Identifier(col), p), (value, row_id))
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
        ORDER BY a.attnum""", (table,))
    return [dict(zip(("name", "type", "category", "not_null", "unique"), r)) for r in rows]


def probe_inserts(dbname: str, change: dict, point: str, start: list[dict]) -> list[dict]:
    """Copy one row the way each application version would insert it, rolled back afterwards.
    `start` holds the columns of the starting table, which is what the old version lists."""
    table = change.get("table")
    pk = _primary_key(dbname, table)
    if not table or pk is None or not start:
        return []
    names = list(dict.fromkeys(change[k] for k in NAMED_COLUMN_KEYS if change.get(k)))
    old, new = change.get("old_column"), change.get("new_column")
    text = _text_columns(dbname, table, names)
    writers = [("every column of the starting table", start)]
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
        try:
            with db.connect(dbname) as conn, conn.transaction(force_rollback=True):
                conn.execute("SET LOCAL statement_timeout = '20s'")
                new_pk = conn.execute(pgsql.SQL(
                    "INSERT INTO {t} ({cols}) SELECT {exprs} FROM {t} ORDER BY {p} LIMIT 1 "
                    "RETURNING {p}").format(
                        t=t, p=p, exprs=pgsql.SQL(", ").join(exprs),
                        cols=pgsql.SQL(", ").join(pgsql.Identifier(c["name"]) for c in cols)
                    )).fetchone()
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


def _clip(value):
    return value[:80] + "..." if isinstance(value, str) and len(value) > 80 else value


def dry_run(scenario_id: str, plan: dict) -> dict:
    """Dry run of `plan` on a throwaway S0 clone. Never raises for plan problems."""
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

        def probes(point: str) -> dict:
            found = probe(dbname, sc.change, point)
            if INSERTS:
                found["writes"] += probe_inserts(dbname, sc.change, point, start)
            return found

        for st in plan["stages"]:
            sid, kind = st["id"], st["kind"]
            entry = {"stage": sid, "kind": kind, "phase": st.get("phase")}
            report["stages"].append(entry)
            if kind == "sql":
                try:
                    if st.get("repeat_until_zero_rows"):
                        for i in range(MAX_BATCHES):
                            batch = db.run_guarded(dbname, st["sql"])
                            if all(r["rowcount"] == 0 for r in batch):
                                break
                        else:
                            raise RuntimeError(f"did not converge in {MAX_BATCHES} batches")
                        entry["batches"] = i + 1
                    else:
                        db.run_guarded(dbname, st["sql"])
                    entry["result"] = "executed"
                except Exception as exc:
                    entry.update(result="error", error=_short(str(exc)))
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
                if mig is None:
                    entry.update(result="error", error="django migrate did not finish within "
                                 f"{MIGRATE_TIMEOUT_S} s and was stopped")
                elif mig.returncode == 0:
                    entry["result"] = "django migrate exit 0"
                    report["probes"].append(probes(f"after {sid} migration"))
                else:
                    entry.update(result="error", error=_short(mig.stderr or mig.stdout))
            else:
                entry["result"] = "not simulated (application stage)"
            if entry.get("result") == "error":
                report["first_error"] = {"stage": sid, "error": entry["error"]}
                break
    finally:
        db.drop(dbname)
    return report
