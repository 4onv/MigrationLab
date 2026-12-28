"""What the merge-duplicates case must leave behind, computed from the database before the merge.

Used by the strict checks and by the dry run. The rules are the ones the agents are told
(research/scenarios/cases/merge-duplicates.md): this module holds no answers of its own.
"""

import re
from collections import Counter, defaultdict
from typing import NamedTuple

from psycopg import sql as pgsql

from ..databases.postgresql import db

TABLE = "account_user"
LINKS = """
    SELECT c.conrelid::regclass::text, a.attname FROM pg_constraint c
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
    WHERE c.contype = 'f' AND c.confrelid = 'account_user'::regclass ORDER BY 1, 2"""
# Tables where one customer may have the same thing only once: table -> what the customer has.
PAIRS = {"account_user_addresses": "address_id", "account_user_groups": "group_id",
         "account_user_user_permissions": "permission_id",
         "attribute_assigneduserattributevalue": "value_id"}


class Customer(NamedTuple):
    email: str
    note: str | None
    orders: int
    rest: str                # fingerprint of the other columns
    updated: object          # None: may have moved


class State(NamedTuple):
    customers: dict[int, Customer]
    links: dict[str, dict]   # table -> {row id: (((column, customer), ...), other columns)}
    pairs: dict[str, dict]   # table -> {(thing, customer): how often}


def links(dbname: str) -> dict[str, list[str]]:
    """table -> its columns that point to a customer."""
    out = defaultdict(list)
    for table, column in db.query(dbname, LINKS):
        out[table].append(column)
    return dict(out)


def snapshot(dbname: str) -> State:
    with db.connect(dbname, autocommit=False) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")   # apps may be writing
        customers = {r[0]: Customer(*r[1:]) for r in conn.execute(
            "SELECT id, email, note, number_of_orders, md5((to_jsonb(t) - ARRAY['email', 'note', "
            "'number_of_orders', 'updated_at'])::text), updated_at FROM account_user t")}
        rows, pairs = {}, {}
        found = defaultdict(list)
        for table, column in conn.execute(LINKS).fetchall():
            found[table].append(column)
        for table, columns in found.items():
            t = pgsql.Identifier(table)
            if table in PAIRS:
                pairs[table] = dict(Counter(conn.execute(pgsql.SQL("SELECT {}, {} FROM {}").format(
                    pgsql.Identifier(PAIRS[table]), pgsql.Identifier(columns[0]), t)).fetchall()))
                continue
            pk = conn.execute(
                "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid "
                "AND a.attnum = i.indkey[0] WHERE i.indisprimary AND i.indrelid = %s::regclass",
                (table,)).fetchone()[0]
            rows[table] = {r[0]: (tuple(zip(columns, r[2:])), r[1]) for r in conn.execute(
                pgsql.SQL("SELECT {}, md5((to_jsonb(t) - %s::text[])::text), {} FROM {} t").format(
                    pgsql.Identifier(pk), pgsql.SQL(", ").join(map(pgsql.Identifier, columns)), t),
                (columns,))}
    return State(customers, rows, pairs)


def groups(customers: dict[int, Customer]) -> list[list[int]]:
    """Duplicates, the one who stays first, then by id."""
    same = defaultdict(list)
    for pk, c in customers.items():
        same[c.email.lower()].append(pk)
    return [sorted(pks, key=lambda pk: (customers[pk].email != customers[pk].email.lower(), pk))
            for pks in same.values() if len(pks) > 1]


def stays(customers: dict[int, Customer]) -> dict[int, int]:
    """Removed customer -> the one who stays."""
    return {pk: g[0] for g in groups(customers) for pk in g[1:]}


def expected(before: State) -> State:
    customers = {pk: c._replace(email=c.email.lower()) for pk, c in before.customers.items()}
    for first, *others in groups(before.customers):
        members = [customers[first], *(customers.pop(pk) for pk in others)]
        customers[first] = members[0]._replace(
            note="\n".join(c.note for c in members if c.note) or members[0].note or None,
            orders=sum(c.orders for c in members), updated=None)
    to = stays(before.customers)
    return State(
        customers,
        {t: {pk: (tuple((c, to.get(u, u)) for c, u in cols), rest)
             for pk, (cols, rest) in rows.items()} for t, rows in before.links.items()},
        {t: {(thing, to.get(u, u)): 1 for thing, u in have} for t, have in before.pairs.items()})


def summary(texts: list[str], most: int = 8) -> list[str]:
    """One example of each kind of problem, with how often it occurs."""
    kinds = defaultdict(list)
    for text in texts:
        kinds[re.sub(r"\d+|None", "N", text)].append(text)
    return [f"{same[0]} ({len(same)} like this)" if len(same) > 1 else same[0]
            for same in sorted(kinds.values(), key=len, reverse=True)[:most]]


def differences(want: State, got: State, touched: set[int] = frozenset()) -> list[tuple]:
    """(customer or None, what is wrong). `touched` customers were changed by an app on purpose:
    their own values and new rows are judged elsewhere. A new row is wrong only for a merged customer."""
    out = []
    merged = {pk for pk, c in want.customers.items() if c.updated is None}
    for pk, c in got.customers.items():
        if c.email != c.email.lower():
            out.append((pk, f"the email of customer {pk} is not lowercase"))
    seen = Counter(c.email.lower() for c in got.customers.values())
    for pk, c in got.customers.items():
        if seen[c.email.lower()] > 1:
            out.append((pk, f"customer {pk} still exists beside another one with the same email"))
    for pk, c in want.customers.items():
        now = got.customers.get(pk)
        if now is None:
            out.append((pk, f"customer {pk} is gone"))
        elif pk not in touched:
            if now.email.lower() != c.email:
                out.append((pk, f"customer {pk} has another email"))
            if (now.note or None) != (c.note or None) if pk in merged else now.note != c.note:
                out.append((pk, f"the note of customer {pk} is wrong"))
            if now.orders != c.orders:
                out.append((pk, f"the order count of customer {pk} is wrong"))
            if now.rest != c.rest:
                out.append((pk, f"other details of customer {pk} changed"))
            if c.updated is not None and now.updated != c.updated:
                out.append((pk, f"updated_at of customer {pk} changed"))
    for table, rows in want.links.items():
        have = got.links.get(table, {})
        for row, (cols, rest) in rows.items():
            now = have.get(row)
            who = next((u for _, u in cols if u in merged), next((u for _, u in cols if u), None))
            if now is None:
                out.append((who, f"a row of {table} is gone (customer {who})"))
            elif now[0] != cols:
                bad = [f"{c} is {n}" for (c, u), (_, n) in zip(cols, now[0]) if n != u]
                out.append((who, f"a row of {table} belongs to the wrong customer: " + ", ".join(bad)))
            elif now[1] != rest and who in merged:
                out.append((who, f"other columns of a row of {table} changed"))
        out += [(u, f"{table} has an extra row for customer {u}") for row, (cols, _) in have.items()
                if row not in rows for _, u in cols if u in merged and u not in touched]
    for table, rows in want.pairs.items():
        have = got.pairs.get(table, {})
        out += [(u, f"customer {u} lost a row of {table}") for thing, u in rows.keys() - have.keys()]
        out += [(u, f"{table} has an extra row for customer {u}") for (thing, u), n in have.items()
                if u in merged and u not in touched and ((thing, u) not in rows or n > 1)]
    return out
