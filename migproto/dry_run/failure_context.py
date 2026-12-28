"""Bounded catalog facts at a dry run's first SQL failure, never a verdict or a fix.

Only explicitly opted-in callers capture this snapshot. The planner can request its fixed
view later, after the disposable database has been dropped. No model chooses SQL or objects.
"""

import hashlib
import json

from ..databases.postgresql import db
from ..core.config import PG_HOST

VERSION = "solo-failure-context/v1"
MAX_OBJECTS, MAX_COLUMNS, MAX_BYTES = 12, 8, 4096
SCOPE = ("After the first SQL error, before later-error probes. A failed statement normally rolls "
         "back (CREATE INDEX CONCURRENTLY can leave an invalid index); earlier committed "
         "statements in this stage and earlier completed repeat batches may remain. Catalog "
         "metadata only, not an S0 profile or a verdict.")


def _columns(value, out: dict) -> list[str]:
    if len(value) > MAX_COLUMNS:
        out["truncated"] = True
    return list(value[:MAX_COLUMNS])


def capture(dbname: str, plan: dict, stage: str, exc: Exception) -> dict:
    """Never change the dry-run outcome if the optional lookup is unavailable."""
    packed = json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    out = {"version": VERSION, "status": "unavailable", "stage": stage,
           # A lone surrogate in model SQL is itself a dry-run error; hashing it must not raise.
           "plan_sha256": hashlib.sha256(packed.encode("utf-8", "surrogatepass")).hexdigest(),
           "scope": SCOPE, "truncated": False}
    diag = getattr(exc, "diag", None)
    table, schema = getattr(diag, "table_name", None), getattr(diag, "schema_name", None)
    if not table or schema != "public":
        return {**out, "reason": "no_unambiguous_public_relation"}
    try:
        db.guard_target(PG_HOST, dbname)
        with db.connect(dbname, autocommit=False) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout = '1000ms'")
            conn.execute("SET LOCAL lock_timeout = '250ms'")
            conn.execute("SET LOCAL search_path = pg_catalog")
            targets = conn.execute("""
                SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = %s AND c.relname = %s AND c.relkind IN ('r', 'p') LIMIT 2
                """, (schema, table)).fetchall()
            if len(targets) != 1:
                return {**out, "reason": "relation_unavailable"}
            oid = targets[0][0]
            constraints = conn.execute("""
                SELECT c.conname, c.contype::text, ARRAY(
                    SELECT a.attname FROM unnest(c.conkey) WITH ORDINALITY k(num, pos)
                    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.num
                    ORDER BY k.pos LIMIT 9), c.condeferrable, c.convalidated,
                    n.nspname, r.relname, ARRAY(
                    SELECT a.attname FROM unnest(c.confkey) WITH ORDINALITY k(num, pos)
                    JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = k.num
                    ORDER BY k.pos LIMIT 9)
                FROM pg_constraint c LEFT JOIN pg_class r ON r.oid = c.confrelid
                LEFT JOIN pg_namespace n ON n.oid = r.relnamespace
                WHERE c.conrelid = %s AND c.contype IN ('p', 'u', 'f')
                ORDER BY c.conname LIMIT 13
                """, (oid,)).fetchall()
            indexes = conn.execute("""
                SELECT c.relname, i.indisunique, i.indisprimary, i.indisvalid, ARRAY(
                    SELECT COALESCE(a.attname, '<expression>')
                    FROM unnest(i.indkey) WITH ORDINALITY k(num, pos)
                    LEFT JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.num
                    WHERE k.pos <= i.indnkeyatts ORDER BY k.pos LIMIT 9),
                    i.indpred IS NOT NULL
                FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                WHERE i.indrelid = %s ORDER BY c.relname LIMIT 13
                """, (oid,)).fetchall()
        out.update(status="available", relation={"schema": schema, "table": table},
                   constraints=[], indexes=[], unknown=[
                       "No index expressions or predicates, check bodies, trigger bodies, or rows.",
                       "Only this relation's primary, unique and foreign keys and indexes; no incoming keys."])
        out["truncated"] = len(constraints) > MAX_OBJECTS or len(indexes) > MAX_OBJECTS
        for name, kind, cols, deferred, valid, ref_schema, ref_table, refs in constraints[:MAX_OBJECTS]:
            entry = {"name": name, "kind": {"p": "primary", "u": "unique", "f": "foreign"}[kind],
                     "columns": _columns(cols, out), "deferrable": deferred, "validated": valid}
            if kind == "f":
                entry["references"] = {"schema": ref_schema, "table": ref_table,
                                       "columns": _columns(refs, out)}
            out["constraints"].append(entry)
        for name, unique, primary, valid, cols, partial in indexes[:MAX_OBJECTS]:
            out["indexes"].append({"name": name, "unique": unique, "primary": primary,
                                   "valid": valid, "key_columns": _columns(cols, out),
                                   "partial": partial})
        while len(json.dumps(out, ensure_ascii=False).encode()) > MAX_BYTES:
            out["truncated"] = True
            key = "indexes" if out["indexes"] else "constraints"
            if not out[key]:
                return {**{k: out[k] for k in ("version", "stage", "plan_sha256", "scope")},
                        "status": "unavailable", "reason": "metadata_too_large", "truncated": True}
            out[key].pop()
        if not out["constraints"] and not out["indexes"]:
            return {**out, "status": "unavailable", "reason": "no_key_or_index_metadata"}
        return out
    except Exception:
        return {**out, "status": "unavailable", "reason": "lookup_failed"}
