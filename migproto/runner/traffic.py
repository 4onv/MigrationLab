"""Scripted requests through both app versions while a plan runs, on synthetic customers only.

Each writer owns its customers, so the last note the app confirmed for each one is known exactly.
Waiting is measured in the database (how long a session was blocked by a lock), because the time
a request takes also depends on how busy this computer is.
"""

import os
import random
import threading
import time
from contextlib import contextmanager

from ..databases.postgresql import db
from ..core.config import SEED_DB, RUN_DB_PREFIX
from ..apps.saleor.saleor_app import OpResult

DOMAIN = "big.migproto.test"
WRITERS, READERS = 4, 4
PAUSE_S = 0.1        # between two requests of one client
SAMPLE_S = 0.05
WAL_LIMIT_MB = 256
LARGE_AT_ONCE = int(os.environ.get("MIGPROTO_LARGE_RUNS", "1"))   # needs about 200 MB each
WRITTEN_SHARE = 0.1  # of the synthetic customers
TAKE_TURNS_ABOVE = 5_000   # rows; smaller runs may overlap
START_NOTES = (None, "", " ", "  padded  ", "it's \"quoted\"; -- \\", "日本語 ✓", "line\nbreak", "y" * 500,
               "plain note")


@contextmanager
def large_run():
    """Few large runs at a time on this server (LARGE_AT_ONCE), with a small write-ahead log. The local Postgres
    keeps its data in a memory disk of about 1.8 GB, and a full disk stops the whole server."""
    with db.admin() as conn:
        while not any(conn.execute("SELECT pg_try_advisory_lock(hashtext('migproto_large_run'), %s)",
                                   (slot,)).fetchone()[0] for slot in range(LARGE_AT_ONCE)):
            time.sleep(0.2)
        size = conn.execute("SELECT setting::int FROM pg_settings WHERE name = 'max_wal_size'"
                            ).fetchone()[0]
        if size > WAL_LIMIT_MB:
            conn.execute(f"ALTER SYSTEM SET max_wal_size = '{WAL_LIMIT_MB}MB'")
            conn.execute("SELECT pg_reload_conf()")
        conn.execute("CHECKPOINT")   # lets the server reuse the log of the previous run
        yield


def big_template(rows: int) -> str:
    """The seed plus `rows` synthetic customers. Built once per seed and size."""
    oid = db.query("postgres", "SELECT oid FROM pg_database WHERE datname = %s", (SEED_DB,))[0][0]
    name = f"{RUN_DB_PREFIX}big_{oid}_{rows}"
    if db.exists(name):
        return name
    building = db.new_run_db("big_build")   # so an interrupted build is never used
    try:
        with db.connect(building) as conn:
            cols = ", ".join(r[0] for r in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = "
                "'account_user' AND column_name NOT IN ('id', 'email', 'uuid', 'note', "
                "'external_reference', 'search_vector')"))
            conn.execute(
                f"INSERT INTO account_user (email, uuid, note, {cols}) "
                f"SELECT 'c' || g || '@{DOMAIN}', gen_random_uuid(), CASE WHEN g %% 7 = 0 THEN NULL "
                f"ELSE 'synthetic note ' || g END, {cols} FROM generate_series(1, %s) g, "
                "(SELECT * FROM account_user WHERE email LIKE '%%@seed.migproto.test' "
                "ORDER BY id LIMIT 1) one", (rows,))
            conn.execute("ANALYZE account_user")
        try:
            db.create(name, building)
        except db.psycopg.errors.DuplicateDatabase:
            pass   # another worker built it at the same time
    finally:
        db.drop(building)
    return name


class LockWatch(threading.Thread):
    """The longest time any session except the plan's own was blocked by a lock."""

    def __init__(self, dbname: str):
        super().__init__(daemon=True)
        self.dbname, self.done = dbname, threading.Event()
        self.longest, self.query, self.failed = 0.0, None, None
        self.blocker, self.ended_at = None, None   # the first session in its way; clock time

    def run(self) -> None:
        try:
            with db.connect(self.dbname) as conn:
                while not self.done.wait(SAMPLE_S):
                    row = conn.execute(
                        "SELECT extract(epoch FROM clock_timestamp() - a.query_start)::float, a.query, "
                        "(SELECT string_agg(b.application_name || ' ' || b.state || ': ' || "
                        "left(b.query, 120), ' | ') FROM pg_stat_activity b "
                        "WHERE b.pid = ANY(pg_blocking_pids(a.pid))), clock_timestamp()::text "
                        "FROM pg_stat_activity a WHERE a.datname = current_database() "
                        "AND a.wait_event_type = 'Lock' AND a.application_name <> %s "
                        "ORDER BY 1 DESC LIMIT 1", (db.PLAN_APP,)).fetchone()
                    if row and row[0] > self.longest:
                        self.longest, self.query = row[0], row[1][:120]
                        self.blocker, self.ended_at = row[2], row[3]
        except Exception as exc:  # noqa: BLE001 - reported by the check
            self.failed = f"{type(exc).__name__}: {exc}"


class Traffic:
    def __init__(self, dbname: str, servers: dict, seed: int = 0):
        self.servers = servers
        rng = random.Random(seed)   # another seed: other customers, other notes, other requests
        everyone = [r[0] for r in db.query(
            dbname, "SELECT id FROM account_user WHERE email LIKE %s ORDER BY id", (f"%@{DOMAIN}",))]
        chosen = [(pk, rng.choice(START_NOTES)) for pk in
                  rng.sample(everyone, max(WRITERS, int(len(everyone) * WRITTEN_SHARE)))]
        # Only every other one gets a new note: an UPDATE moves the row to the end of the table, and
        # a long copy must also meet these customers early on.
        varied, kept = chosen[::2], [pk for pk, _ in chosen[1::2]]
        with db.connect(dbname) as conn:
            # An ALTER TABLE that meets the background clean-up waits 1 s, and all requests queue
            # behind it. Whether they meet is luck, so it must not decide a verdict.
            conn.execute("ALTER TABLE account_user SET (autovacuum_enabled = false)")
            conn.execute("UPDATE account_user u SET note = v.note FROM "
                         "unnest(%s::bigint[], %s::text[]) v(id, note) WHERE u.id = v.id",
                         ([pk for pk, _ in varied], [note for _, note in varied]))
            chosen = varied + conn.execute("SELECT id, note FROM account_user WHERE id = ANY(%s) "
                                           "ORDER BY id", (kept,)).fetchall()
            rng.shuffle(chosen)
            start = self._start_values(conn, chosen, rng)
        self.seed = seed
        self.start_notes = {"seed": seed, "users": [pk for pk, _ in chosen[:20]],
                            "notes": [note for _, note in chosen[:100]]}
        self.may_be = {pk: [value] for pk, value in start.items()}   # what it may be at the end
        self.users = [pk for pk, _ in chosen]
        self.kept = self.users   # the ones no client deletes
        self.errors: list[str] = []
        self.used = {"old": 0, "new": 0}
        self.slowest = 0.0
        self._on: set[str] = set()
        self._busy = {"old": 0, "new": 0}
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self.watch = LockWatch(dbname)
        self._threads = [threading.Thread(target=self._client, args=(i,), daemon=True)
                         for i in range(WRITERS + READERS)]

    def _start_values(self, conn, chosen: list, rng) -> dict:
        """What the clients' customers hold before the change."""
        return dict(chosen)

    def _attempt(self, request) -> OpResult:
        try:
            return request()
        except Exception as exc:  # noqa: BLE001 - a dropped connection is a failed request
            return OpResult(False, error=f"{type(exc).__name__}: {exc}")

    def _saved(self, pk: int, ok: bool, change) -> None:
        """A failed write may or may not have been stored."""
        before = self.may_be[pk]
        after = [change(v) for v in before]
        self.may_be[pk] = list(dict.fromkeys(after if ok else [*before, *after]))

    def _note(self, value, note):
        """`value` after its note was saved."""
        return note

    def _write(self, app, i: int, n: int, mine: list[int], rng) -> OpResult:
        """The next change of writer `i`."""
        pk, note = mine[n % len(mine)], None if n % 10 == 9 else f"client {i} note {n}"
        res = self._attempt(lambda: app.write_note(pk, note))
        self._saved(pk, res.ok, lambda value: self._note(value, note))
        return res

    def start(self) -> None:
        self.watch.start()
        for t in self._threads:
            t.start()

    def on(self, role: str) -> None:
        with self._cond:
            self._on.add(role)

    def off(self, role: str) -> None:
        """No new requests to this version; returns when the running ones are finished."""
        with self._cond:
            self._on.discard(role)
            self._cond.wait_for(lambda: self._busy[role] == 0, timeout=90)

    def stop(self) -> None:
        self._stop.set()
        for t in [*self._threads, self.watch]:
            if t is self.watch:
                self.watch.done.set()
            if t.ident:
                t.join()

    def _client(self, i: int) -> None:
        rng = random.Random(f"{self.seed}/{i}")
        mine = self.kept[i::WRITERS] if i < WRITERS else self.kept
        n = 0
        while not self._stop.wait(PAUSE_S):
            with self._cond:
                if not self._on:
                    continue
                role = rng.choice(sorted(self._on))
                self._busy[role] += 1
            t0 = time.monotonic()
            app = self.servers[role]
            if i < WRITERS:
                res = self._write(app, i, n, mine, rng)
            else:
                pk = rng.choice(mine)
                res = self._attempt(lambda: app.read_note(pk))
            with self._cond:
                if not res.ok:
                    self.errors.append(f"{role} {'write' if i < WRITERS else 'read'}: {res.error}")
                self.used[role] += 1
                self.slowest = max(self.slowest, time.monotonic() - t0)
                self._busy[role] -= 1
                self._cond.notify_all()
            n += 1
