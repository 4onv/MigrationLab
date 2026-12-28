"""Strict checks for the merge-duplicates case: the rules and answers in research/scenarios/cases/merge-duplicates.md.

What the cases share is in strict.py; what a merge must leave behind is computed in merge_state.py.
Expected values are never shown to agents. All customers are synthetic.
"""

from contextlib import contextmanager
from typing import NamedTuple

from ..databases.postgresql import db
from ..definitions import merge_data, merge_state
from . import strict
from .strict import WAIT_LIMIT_S
from .traffic import DOMAIN as BIG, Traffic

TABLE = strict.TABLE
AT = "@rows.migproto.test"
GROUPS_PER = 50      # one group of duplicates for this many synthetic customers


class C(NamedTuple):
    """A customer: name in the email, note, order count (with as many orders), addresses."""
    name: str
    note: str | None = None
    orders: int = 0
    addresses: str = ""


class Row(NamedTuple):
    number: int
    start: tuple[C, ...]
    stays: int | None       # which one of them; None: the customer who signs up during the change
    end: C
    links: bool = False     # also give everyone a row behind every link (which adds one order)


ROWS = (
    Row(1, (C("Bob1", "Ring", 1),), 0, C("bob1", "Ring", 1)),
    Row(2, (C("Ann2"), C("ann2")), 1, C("ann2", None, 2), links=True),
    Row(3, (C("ANN3"), C("Ann3"), C("aNN3")), 0, C("ann3", None, 3), links=True),
    Row(4, (C("Ann4", addresses="PQ"), C("ann4", addresses="P")), 1, C("ann4", addresses="PQ")),
    Row(5, (C("Ann5", "B"), C("ann5", "A")), 1, C("ann5", "A\nB")),
    Row(6, (C("Ann6", "B"), C("ann6", ""), C("ANN6", None)), 1, C("ann6", "B")),
    Row(7, (C("Ann7", None, 3), C("ann7", None, 2)), 1, C("ann7", None, 5)),
    Row(8, (C("Ann8", None, 1), C("ann8", None, 1)), 1, C("ann8", None, 2)),   # and the new ones
    Row(9, (C("Cy9", "A", 1),), None, C("cy9", "S\nA", 1)),
    Row(10, (C("Di10", "D", 1),), 0, C("di10", "D", 1)),
    Row(11, (C("Ann11"), C("ann11", "A")), 1, C("ann11", "C")),
    Row(12, (C("Ann12", "B", 2), C("ann12", "A", 1)), 1, C("ann12", "A\nB", 5), links=True),
)


def _is(name: str) -> str:
    return f"u.email = '{name}{AT}'"


# --- the schema at the end --------------------------------------------------------------------

def _unique_lower(definition: tuple) -> bool:
    text, valid = definition
    return bool(valid) and text.startswith("CREATE UNIQUE INDEX") and text.endswith(
        (" ON public.account_user USING btree (lower((email)::text))",))


def schema_differences(before: dict, after: dict) -> list[str]:
    """What differs from the starting schema with one valid unique index on lower(email)."""
    ours = sorted(name for (kind, name), value in after.items() if kind == "index"
                  and (kind, name) not in before and _unique_lower(value))
    rest = {k: v for k, v in after.items() if k != ("index", ours[0])} if ours else after
    out = strict.differences(before, rest)
    return out if ours else [*out, "there is no valid unique index on lower(email)"]


# --- what evaluated agents may see ------------------------------------------------------------

def rules(rows: int) -> str:
    """The rules a plan is judged by, for agent prompts. Never the 12 answers."""
    return f"""The runner also checks these rules:
- At the end every group of duplicates is one customer, merged exactly as the change describes, and
  all emails are lowercase. Nothing that belonged to a deleted customer is lost, doubled or changed.
- At the end the schema is the starting one plus one valid unique index on lower(email). Everything
  temporary your plan added is gone (triggers, functions, columns, tables, indexes). DROP TABLE is
  not available, so a helper table could not be removed.
- Nothing an app saves is lost, also when it is saved while its customer is being merged: orders
  (and their count), notes, addresses. New customers can sign up at any moment through both
  versions, also with an email that differs from an existing one only in capitals.
- There are about {rows:,} customers, about {rows // GROUPS_PER:,} groups of duplicates and about {rows // 10:,}
  other customers with capitals in their email. The running versions receive requests during every
  stage. No request may fail, or wait more than {WAIT_LIMIT_S:g} second for a lock, because of the plan.
- The connection may drop once in the middle of a stage that merges customers, or of a backfill
  stage before it. The runner then runs that stage again from its first statement, and it must
  finish with nothing lost or counted twice. Each SQL string of a stage commits on its own.
"""


_RULE = {
    "row": "A group of duplicates, or a customer with capitals in the email, did not end as the "
           "change describes, or an app could not save something during the merge.",
    "schema": "The final schema must be the starting one plus one valid unique index on "
              "lower(email).",
    "merged": "Every group must be merged as the change describes, and everybody else must stay "
              "the same except for capitals in the email.",
    "lost_writes": "Notes or customers that an app had saved were lost or replaced.",
    "rerun": "A stage cut off halfway must finish when it is run again.",
}


def feedback(check: dict) -> dict:
    return strict.feedback(check, _RULE)


# --- requests while the plan runs ---------------------------------------------------------------

class MergeTraffic(Traffic):
    """The writers also sign up new customers, each with an email of its own."""

    def _write(self, app, i: int, n: int, mine: list[int], rng):
        if n % 8 != 3:
            return super()._write(app, i, n, mine, rng)
        note = f"created by client {i} at {n}"
        res = self._attempt(lambda: app.create_customer(f"Traffic-{i}-{n}@case.migproto.test", note))
        if res.ok:
            self.may_be[res.value] = [note]
        return res


# --- edits that land in the middle of the merge -------------------------------------------------

RENAME = f"UPDATE {TABLE} SET last_name = last_name WHERE id = %s"


def reached(dbname: str, removed: int, orders: int) -> bool:
    """Whether the plan has begun to merge this customer into another: fewer than the `orders` they
    are known to have still belong to them."""
    return db.query(dbname, "SELECT count(*) FROM order_order WHERE user_id = %s",
                    (removed,))[0][0] < orders


def count_order(dbname: str, customer: int) -> str | None:
    """The app's second step after an order. Returns what went wrong."""
    try:
        with db.connect(dbname) as conn:
            if conn.execute(merge_data.COUNT_ORDER, (customer,)).rowcount:
                return None
            return "the order was saved, but the customer to count it for no longer exists"
    except db.psycopg.Error as exc:
        return "the order was saved, but not counted: " + str(exc).splitlines()[0]


# --- the observer -----------------------------------------------------------------------------

class Observer(strict.Observer):
    rows = ROWS
    skip = ("note",)
    traffic_type = MergeTraffic

    def _start_rows(self) -> None:
        self.group: dict[int, list[int]] = {}
        self.placed = 0            # orders saved for the customer of row 8 during the change
        size = db.query(self.dbname, f"SELECT count(*) FROM {TABLE} WHERE email LIKE %s",
                        (f"%@{BIG}",))[0][0]
        todo = [merge_data.customers([(c.name + AT, c.note) for r in self.rows for c in r.start])]
        for row in self.rows:
            for c in row.start:
                todo += merge_data.orders(_is(c.name), c.orders) if c.orders else []
                todo += merge_data.everything(_is(c.name)) if row.links else []
                for place in c.addresses:
                    todo += merge_data.addresses(_is(c.name), f"{place} Street of row {row.number}")
        todo += merge_data.many_groups(size // GROUPS_PER)
        # A tenth of the others have capitals in their email.
        todo.append(f"UPDATE {TABLE} SET email = 'C' || substr(email, 2) WHERE email LIKE '%0@{BIG}'")
        with db.connect(self.dbname) as conn:
            conn.execute(f"ALTER TABLE {TABLE} SET (autovacuum_enabled = false)")   # see traffic.py
            for sql in todo:
                conn.execute(sql)
            conn.execute("ANALYZE")
            ids = dict(conn.execute(f"SELECT email, id FROM {TABLE} WHERE email LIKE %s",
                                    ("%" + AT,)).fetchall())
        for row in self.rows:
            self.group[row.number] = [ids[c.name + AT] for c in row.start]
            if row.stays is not None:
                self.pks[row.number] = self.group[row.number][row.stays]
        # Row 9: somebody signs up in the old version before the plan starts.
        made = self.ctx.servers["old"].create_customer(f"cy9{AT}", "S")
        if made.ok:
            self.pks[9] = made.value
            self.group[9].append(made.value)
        else:
            self.problems[9] = f"old create: {made.error}"
        self.state = merge_state.snapshot(self.dbname)

    def _reached(self) -> bool:
        return reached(self.dbname, self.group[8][0], self.rows[7].start[0].orders + self.placed)

    @contextmanager
    def during(self, stage: dict):
        """Every stage up to and including the one that merges: an order of a duplicate is being
        saved meanwhile, and another duplicate is edited. The merge is cut off once."""
        if self._reached():
            yield None
            return
        ordering, edited = self.group[8][0], self.group[12][0]
        cut = stage["phase"] != "expand"
        with strict.edits_during(self.dbname, [(merge_data.NEW_ORDER, ordering), (RENAME, edited)],
                                 cut) as race:
            yield race
        if ordering in race.refused:
            self.problems[8] = f"an order saved during {stage['id']}: {race.refused[ordering]}"
        else:
            self.placed += 1
            problem = count_order(self.dbname, ordering)
            if problem:
                self.problems[8] = f"an order saved during {stage['id']}: {problem}"
        if edited in race.refused:
            self.problems[12] = f"an edit during {stage['id']}: {race.refused[edited]}"
        self.log.event("strict_race", stage=stage["id"], waited=race.waited, cut_off=race.rerun,
                       msg="an order and an edit that landed while this stage ran")
        if race.rerun:
            self.log.check("strict.rerun", race.rerun_error is None, app_version="database",
                           expected={"error": None}, observed={"error": race.rerun_error})
        elif cut and self._reached():
            self.log.skip("strict.rerun", "the merge ended before it could be cut off",
                          app_version="database")

    def before_retire(self) -> None:
        self._play(self.ctx.servers["old"], self.ctx.servers["new"])
        self.played = True

    def _play(self, old, new) -> None:
        res = old.write_note(self.pks[11], "C")
        if not res.ok:
            self.problems[11] = f"old write: {res.error}"
        self._sign_up(old)
        self._sign_up(new)

    def _sign_up(self, app) -> None:
        """Row 10: the same email in other capitals. The clear answer is "already used". Only the
        old version may accept it, and only while the stored email still has capitals."""
        capitals = db.query(self.dbname, f"SELECT 1 FROM {TABLE} WHERE email = %s", (f"Di10{AT}",))
        res = app.create_customer(f"DI10{AT}", None)
        if res.ok:
            if capitals and app.role == "old":
                # From here on it is a group like any other: the new customer is lowercase.
                self.state.customers[res.value] = merge_state.snapshot(self.dbname).customers[res.value]
                self.pks[10] = res.value
                self.group[10].append(res.value)
            else:
                self.problems[10] = f"{app.role} sign-up created a second customer"
        elif "UNIQUE" not in res.error or (res.raw or {}).get("errors"):
            self.problems[10] = f"{app.role} sign-up: {res.error}"

    # --- the end ---

    def finish(self, completed: bool) -> None:
        self.close()   # before the last look at the data: the clients are still writing
        if self.played:
            self.found = merge_state.snapshot(self.dbname)
            self.wrong = merge_state.differences(
                merge_state.expected(self.state), self.found,
                {self.pks[11], *self.group[8]})   # their own values are in ROWS
        super().finish(completed)

    def _end(self, row: Row) -> tuple[int | None, C]:
        if row.number == 8:
            total = row.end.orders + self.placed
            return self.pks[8], row.end._replace(orders=total)
        return self.pks.get(row.number), row.end

    def _rows(self, found) -> None:
        for row in self.rows:
            pk, end = self._end(row)
            members = {*self.group[row.number], pk}
            got = self._customer(pk, row.number)
            problems = [self.problems[row.number]] if row.number in self.problems else []
            problems += [text for who, text in self.wrong if who in members]
            left = sorted(members & self.found.customers.keys() - {pk})
            if left:
                problems.append(f"customers {left} still exist")
            # NULL and "" are the same answer only where nobody in the group had a note.
            same = got and got._replace(note=got.note or None) == end._replace(note=end.note or None)
            self.log.check(f"strict.row.{row.number}", bool(same) and not problems,
                           app_version="database", expected=end._asdict(),
                           observed=got._asdict() if got else {"customer": "no customer"},
                           error="; ".join(merge_state.summary(problems)) or None)

    def _customer(self, pk: int | None, number: int) -> C | None:
        c = self.found.customers.get(pk)
        if c is None:
            return None
        owned = db.query(self.dbname, "SELECT count(*) FROM order_order WHERE user_id = %s", (pk,))[0][0]
        streets = "".join(sorted(r[0][0] for r in db.query(
            self.dbname, "SELECT a.street_address_1 FROM account_address a JOIN "
            "account_user_addresses x ON x.address_id = a.id WHERE x.user_id = %s AND "
            "a.street_address_1 LIKE %s", (pk, f"%Street of row {number}"))))
        name = c.email.removesuffix(AT)
        # The count and the orders themselves must agree; show the one that is wrong.
        return C(name, c.note, c.orders if owned == c.orders else -owned, streets)

    def _final(self) -> dict:
        return {pk: c.note for pk, c in self.found.customers.items()}

    def _differences(self) -> list[str]:
        return schema_differences(self.before, strict.catalog(self.dbname))

    def _other_data(self, touched: set) -> None:
        mine = {pk for pks in self.group.values() for pk in pks}
        # Customers an app was asked to change: only the email is still known.
        wrong = [(who, text) for who, text in self.wrong if who not in mine and (
            who not in touched or "not lowercase" in text or "still exists" in text
            or "is gone" in text)]
        self.log.check("strict.merged", not wrong, app_version="database",
                       expected={"differences": 0},
                       observed={"differences": len(wrong), "examples": merge_state.summary([t for _, t in wrong])})
