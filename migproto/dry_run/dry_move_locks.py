"""One advisory move-copy lock interleaving, isolated from the ordinary dry run."""

import threading
import time
import uuid

from psycopg import sql as pgsql

from ..databases.postgresql import db
from ..core.config import PG_HOST, RUN_DB_PREFIX

WAIT_S = 3.0
RUN_S = 10.0
POLL_S = 0.02


def _execute(conn, statement, params=None):
    db.guard_sql(statement)
    return conn.execute(statement, params)


def _clone(source, target):
    """Never terminate a source session: an occupied or racing template is inconclusive."""
    db.guard_target(PG_HOST, source)
    db.guard_target(PG_HOST, target)
    with db.admin() as conn:
        conn.execute("SET statement_timeout = '2s'")
        locked = conn.execute(
            "SELECT pg_try_advisory_lock(hashtext('migproto_template_clone'))").fetchone()[0]
        if not locked:
            raise RuntimeError("clone lock is busy")
        if conn.execute("SELECT 1 FROM pg_stat_activity WHERE datname = %s LIMIT 1",
                        (source,)).fetchone():
            raise RuntimeError("source dry-run database has active sessions")
        conn.execute(pgsql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
            pgsql.Identifier(target), pgsql.Identifier(source)))


def _settings(conn):
    conn.execute("SET LOCAL statement_timeout = '8s'")
    conn.execute("SET LOCAL lock_timeout = '5s'")


def probe(source: str, stage: dict) -> dict:
    """Execute one unchanged SQL pass against an old-version edit; never assert safety."""
    result = {"stage": stage["id"], "status": "inconclusive", "blocker_observed": False,
              "participants": {}}
    target = f"{RUN_DB_PREFIX}move_locks_{uuid.uuid4().hex[:8]}"
    connections, threads = [], []
    created = False
    try:
        # Explicit control/settings statements could break rollback or bounded execution.
        # This is a probe limitation, not an additional restriction on migration plans.
        from pglast import parser
        for statement in stage["sql"]:
            db.guard_sql(statement)
            if any(type(raw.stmt).__name__ in {"TransactionStmt", "VariableSetStmt"}
                   for raw in parser.parse_sql(statement)):
                result["reason"] = "transaction or session control is not exercised by this probe"
                return result
        _clone(source, target)
        created = True
        for _ in range(3):
            connections.append(db.connect(target))
        editor, copy, observer = connections
        observer.execute("SET statement_timeout = '1s'")
        row = _execute(observer, "SELECT id FROM account_user WHERE is_active AND NOT is_staff "
                       "ORDER BY id LIMIT 1").fetchone()
        if row is None:
            result["reason"] = "no active nonstaff customer"
            return result
        result["customer"] = row[0]
        editor.execute("BEGIN")
        _settings(editor)
        _execute(editor, "SELECT id FROM account_user WHERE id = %s FOR NO KEY UPDATE", row)
        pids = {"editor": editor.info.backend_pid, "copy": copy.info.backend_pid}

        def run_copy():
            try:
                with copy.transaction(force_rollback=True):
                    _settings(copy)
                    for statement in stage["sql"]:
                        _execute(copy, statement)
                result["participants"]["copy"] = {"outcome": "completed"}
            except Exception as exc:
                result["participants"]["copy"] = {
                    "outcome": "error", "sqlstate": getattr(exc, "sqlstate", None),
                    "error": str(exc)[:600]}

        def run_editor():
            try:
                changed = _execute(editor, "UPDATE account_user SET note = %s WHERE id = %s",
                                   ("move lock-order probe", row[0])).rowcount
                result["participants"]["editor"] = (
                    {"outcome": "completed"} if changed == 1 else
                    {"outcome": "error", "error": "customer edit did not update exactly one row"})
            except Exception as exc:
                result["participants"]["editor"] = {
                    "outcome": "error", "sqlstate": getattr(exc, "sqlstate", None),
                    "error": str(exc)[:600]}
            finally:
                try:
                    editor.rollback()
                except Exception as exc:
                    result["participants"].setdefault("editor", {"outcome": "error"})[
                        "rollback_error"] = str(exc)[:600]

        deadline = time.monotonic() + RUN_S
        worker = threading.Thread(target=run_copy, daemon=True, name="migproto-move-lock-copy")
        threads.append(worker)
        worker.start()
        until = min(deadline, time.monotonic() + WAIT_S)
        while worker.is_alive() and time.monotonic() < until:
            blockers = observer.execute("SELECT pg_blocking_pids(%s)", (pids["copy"],)).fetchone()[0]
            if pids["editor"] in blockers:
                result["blocker_observed"] = True
                result["blocked_side"] = "copy"
                result["blocker_side"] = "editor"
                break
            time.sleep(POLL_S)
        if result["blocker_observed"]:
            writer = threading.Thread(target=run_editor, daemon=True, name="migproto-move-lock-editor")
            threads.append(writer)
            writer.start()
        else:
            editor.rollback()
        while any(t.is_alive() for t in threads) and time.monotonic() < deadline:
            time.sleep(POLL_S)
        if any(t.is_alive() for t in threads):
            result["reason"] = "overall probe deadline reached"
            with db.admin() as cancel:
                cancel.execute("SET statement_timeout = '1s'")
                cancel.execute("SELECT pg_cancel_backend(pid) FROM pg_stat_activity "
                               "WHERE datname = %s AND pid = ANY(%s)",
                               (target, list(pids.values())))
        for thread in threads:
            thread.join(timeout=1)
        deadlocks = [side for side, outcome in result["participants"].items()
                     if outcome.get("sqlstate") == "40P01"]
        if deadlocks and result["blocker_observed"]:
            result.update(status="deadlock", deadlock_sides=deadlocks)
        elif result["blocker_observed"] and not result.get("reason") and all(
                result["participants"].get(side, {}).get("outcome") == "completed"
                and not result["participants"].get(side, {}).get("rollback_error")
                for side in ("editor", "copy")):
            result["status"] = "observed_order_completed"
        elif not result.get("reason"):
            if any(p.get("outcome") == "error" or p.get("rollback_error")
                   for p in result["participants"].values()):
                result["reason"] = "participant error; see side and SQLSTATE (interleaving inconclusive)"
            else:
                result["reason"] = "copy did not wait on the selected customer; interleaving not exercised"
    except Exception as exc:
        result["reason"] = str(exc)[:600]
        result["sqlstate"] = getattr(exc, "sqlstate", None)
    finally:
        # Release workers server-side before closing their in-use connections. Cleanup never
        # targets a source session or a PID that has moved outside our owned database.
        cleanup_errors = []
        if created:
            with db.admin() as cleanup:
                cleanup.execute("SET statement_timeout = '2s'")
                try:
                    cleanup.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                                    "WHERE datname = %s", (target,))
                except Exception as exc:
                    cleanup_errors.append(str(exc))
                finally:
                    try:
                        cleanup.execute(pgsql.SQL("DROP DATABASE {}").format(
                            pgsql.Identifier(target)))
                    except Exception as exc:
                        cleanup_errors.append(str(exc))
        for thread in threads:
            thread.join(timeout=2)
        if any(thread.is_alive() for thread in threads):
            cleanup_errors.append("participant did not finish after owned-clone termination")
        else:
            for conn in connections:
                try:
                    conn.close()
                except Exception as exc:
                    cleanup_errors.append(str(exc))
        if cleanup_errors:
            raise RuntimeError("move lock probe cleanup failed: " + "; ".join(cleanup_errors))
    return result
