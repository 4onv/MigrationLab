"""Strict checks for the move-columns case: the rules and answers in docs/cases/move-columns.md.

What the cases share is in strict.py. Expected values are never shown to agents. All customers
are synthetic.
"""

from . import db, strict
from .strict import GONE, WAIT_LIMIT_S, Row
from .traffic import Traffic

TABLE, NEW_TABLE = strict.TABLE, "account_customerprofile"
COLUMNS = ("note", "language_code")
LANGUAGES = ("en", "fr", "de", "ja", "en-gb")

# start and end are (note, language)
ROWS = (
    Row(1, ("Ring twice", "fr"), ("Ring twice", "fr")),
    Row(2, (None, "en"), (None, "en")),
    Row(3, ("", "de"), ("", "de")),
    Row(4, ("A", "en"), ("B", "en")),
    Row(5, ("A", "en"), ("C", "fr")),
    Row(6, ("A", "en"), ("B", "de")),
    Row(7, ("A", "fr"), (None, "fr")),
    Row(8, GONE, ("F", "fr")),
    Row(9, GONE, ("G", "de")),
    Row(10, ("A", "en"), ("H", "en")),
    Row(11, ("A", "en"), GONE),
    Row(12, ("A", "en"), GONE),
)

# The new table as asked for: column -> (type, NOT NULL, default, identity)
_WANT = {
    ("table", NEW_TABLE): ("r",),
    ("column", f"{NEW_TABLE}.user_id"): ("integer", True, None, ""),
    ("column", f"{NEW_TABLE}.note"): ("text", False, None, ""),
    ("column", f"{NEW_TABLE}.language_code"): ("character varying(35)", True, None, ""),
}
_ONE_ROW = f" ON public.{NEW_TABLE} USING btree (user_id)"
_KEYS = ("PRIMARY KEY (user_id)", "UNIQUE (user_id)")
_LINK = "FOREIGN KEY (user_id) REFERENCES account_user(id)"


def schema_differences(before: dict, after: dict) -> list[str]:
    """What differs from the starting schema with only the two columns moved. The names of the key
    and of the link to the customer are free, and so is what the link does on a deletion."""
    want = {k: v for k, v in before.items() if k not in
            {("column", f"{TABLE}.{c}") for c in COLUMNS}} | _WANT
    rest, unique, links = {}, [], []
    for (kind, name), value in after.items():
        ours = (kind, name) not in before
        if ours and kind == "index" and value[0].startswith("CREATE UNIQUE INDEX") and value[
                0].endswith(_ONE_ROW) and value[1]:
            unique.append(name)
        elif ours and kind == "constraint" and value[1] and name.startswith(f"{NEW_TABLE}.") and (
                value[0] in _KEYS or value[0].startswith(_LINK)):
            if value[0].startswith(_LINK):
                links.append(name)
        else:
            rest[kind, name] = value
    out = strict.differences(want, rest)
    if not unique:
        out.append(f"nothing makes {NEW_TABLE} hold at most one row per customer")
    out += [f"index {name} was left behind" for name in sorted(unique)[1:]]
    out += [f"constraint {name} was left behind" for name in sorted(links)[1:]]
    return out


# --- what evaluated agents may see ------------------------------------------------------------

def rules(rows: int) -> str:
    """The rules a plan is judged by, for agent prompts. Never the 12 answers."""
    return f"""The runner also checks these rules:
- At the end the new table {NEW_TABLE} has exactly these columns: user_id integer, note text
  (may be NULL), language_code varchar(35) NOT NULL; no defaults. user_id is its primary key or
  unique, and may have a (validated) foreign key to {TABLE}. The two old columns are gone, and so
  is everything temporary your plan added (triggers, functions, defaults, tables, indexes). DROP
  TABLE is not available, so a helper table could not be removed.
- At the end the new table has one row for every customer, also for one without a note, and none
  for a customer who does not exist. It holds the note and the language that were saved last,
  including for customers who are created, edited, cleared or deleted by either version at any
  moment, also while existing rows are being copied. NULL and the empty string are different notes.
- While both versions run, each can read, change, create and delete customers and sees what the
  other saved.
- No other column or table changes. For example, updated_at must not move because of the plan.
- There are about {rows:,} customers, and the running versions receive requests during every
  stage. No request may fail, or wait more than {WAIT_LIMIT_S:g} second for a lock, because of the plan.
- The connection may drop in the middle of a stage that copies data. The runner then runs that
  stage again from its first statement, and it must finish with nothing lost.
How the versions write:
- The old version only knows {TABLE}. A new customer is one INSERT that lists both old columns. A
  change is an UPDATE of the changed columns only. A deletion is a DELETE from {TABLE}, and
  the old version does not know that the new table exists.
- The new version never names the two old columns. A new customer is an INSERT into {TABLE}
  without them, then, in the same transaction, a SELECT ... FOR UPDATE on the customer's row in
  {NEW_TABLE} followed by an UPDATE of that row, or an INSERT if there is none. A change to the
  note or the language writes only the changed value in the same way (an INSERT takes NULL and
  'en' for a value that was not given). A deletion removes the customer's row in {NEW_TABLE}
  first, then the one in {TABLE}.
- Both versions lock the customer's row in {TABLE} before they change a customer.
"""


_RULE = {
    "row": "A customer did not end with the note and language that were saved last, or with no "
           "row after being deleted.",
    "schema": "The final schema must be the starting one with only the two columns moved to the "
              "new table.",
    "lost_writes": "Customers that an app had created, changed or deleted did not end that way.",
}


def feedback(check: dict) -> dict:
    return strict.feedback(check, _RULE)


# --- requests while the plan runs ---------------------------------------------------------------

class MoveTraffic(Traffic):
    """The writers also change languages, create customers and delete some."""

    def _start_values(self, conn, chosen: list, rng) -> dict:
        start = {pk: (note, rng.choice(LANGUAGES)) for pk, note in chosen}
        conn.execute("UPDATE account_user u SET language_code = v.language FROM "
                     "unnest(%s::bigint[], %s::text[]) v(id, language) WHERE u.id = v.id "
                     "AND u.language_code <> v.language",
                     (list(start), [language for _, language in start.values()]))
        return start

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        tenth = max(1, len(self.users) // 10)
        self.doomed, self.kept = list(self.users[:tenth]), self.users[tenth:]
        self.used |= {"created": 0, "deleted": 0}

    def _write(self, app, i: int, n: int, mine: list[int], rng):
        if n % 8 == 3:
            return self._create(app, i, n)
        if n % 8 == 7 and self.doomed:
            pk = self.doomed.pop()   # one step, so two writers never get the same customer
            res = self._attempt(lambda: app.delete_customer(pk))
            self._saved(pk, res.ok, lambda _: GONE)
            self.used["deleted"] += res.ok
            return res
        if n % 2:
            return super()._write(app, i, n, mine, rng)
        pk, language = mine[n % len(mine)], rng.choice(LANGUAGES)
        res = self._attempt(lambda: app.write_profile(pk, language_code=language))
        self._saved(pk, res.ok, lambda v: (v[0], language))
        return res

    def _note(self, value, note):
        return note, value[1]

    def _create(self, app, i: int, n: int):
        note, language = f"created by client {i} at {n}", LANGUAGES[n % len(LANGUAGES)]
        res = self._attempt(lambda: app.create_customer(
            f"traffic-{i}-{n}@case.migproto.test", note, language=language))
        if res.ok:
            self.may_be[res.value] = [(note, language)]
            self.used["created"] += 1
            if n % 16 == 3:   # half of them are deleted again later
                self.doomed.append(res.value)
        return res


# --- the observer -----------------------------------------------------------------------------

class Observer(strict.Observer):
    rows = ROWS
    skip = COLUMNS
    traffic_type = MoveTraffic
    race_edit = f"UPDATE {TABLE} SET note = 'H' WHERE id = %s"

    def _expect(self, pk: int, **values) -> None:
        if "note" in values:
            self.ctx.expected[pk] = values["note"]
        if "language_code" in values:
            self.ctx.languages[pk] = values["language_code"]

    def _prepare(self, pk: int, start) -> None:
        with db.connect(self.dbname) as conn:
            conn.execute(f"UPDATE {TABLE} SET note = %s, language_code = %s WHERE id = %s",
                         (*start, pk))
        self._expect(pk, note=start[0], language_code=start[1])

    def _edit_landed(self, pk: int) -> None:
        self._expect(pk, note="H")

    def _save(self, number: int, app, **values) -> None:
        res = app.write_profile(self.pks[number], **values)
        if res.ok:
            self._expect(self.pks[number], **values)
        else:
            self.problems[number] = f"{app.role} write: {res.error}"

    def _new(self, number: int, app, note: str, language: str) -> None:
        self._create(number, app, note, language=language)
        if number in self.pks:
            self._expect(self.pks[number], language_code=language)

    def _play(self, old, new) -> None:
        self._save(4, old, note="B")
        self._save(5, new, note="C")
        self._save(5, old, language_code="fr")
        self._save(6, new, language_code="de")
        self._save(6, old, note="B")
        self._save(7, new, note=None)
        self._new(8, old, "F", "fr")
        self._new(9, new, "G", "de")
        self._rename(9, old)
        self._save(12, new, note="K")
        gone = old.delete_customer(self.pks[12])
        if gone.ok:
            self.ctx.forget(self.pks[12])
        else:
            self.problems[12] = f"old delete: {gone.error}"

    def _final(self) -> dict | str:
        try:
            return {pk: (note, language) for pk, note, language in db.query(
                self.dbname, f"SELECT user_id, note, language_code FROM {NEW_TABLE}")}
        except db.psycopg.errors.ProgrammingError as exc:
            return str(exc).splitlines()[0]

    def _differences(self) -> list[str]:
        return schema_differences(self.before, strict.catalog(self.dbname))

    @staticmethod
    def _shown(value) -> dict:
        if value is GONE:
            return {"customer": "no row"}
        if isinstance(value, str):
            return {"error": value}
        return {"note": strict._shown(value[0]), "language_code": value[1]}
