"""The synthetic duplicate customers of the merge-duplicates case (needs local Postgres)."""

import pytest

from migproto.databases.postgresql import db
from migproto.definitions import merge_data

pytestmark = pytest.mark.seed

STAFF_ONLY = {("account_user_groups", "user_id"), ("account_user_user_permissions", "user_id"),
              ("account_staffnotificationrecipient", "user_id")}


@pytest.fixture(scope="module")
def seeded():
    name = db.new_run_db("mergedata")
    try:
        for sql in merge_data.seed_groups():
            db.run_guarded(name, [sql])
        yield name
    finally:
        db.drop(name)


def links(name):
    return [tuple(r) for r in db.query(name, """
        SELECT c.conrelid::regclass::text, a.attname FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
        WHERE c.contype = 'f' AND c.confrelid = 'account_user'::regclass""")]


def test_every_customer_link_has_a_row_of_a_duplicate(seeded):
    found = links(seeded)
    assert len(found) == 24
    empty = {(t, c) for t, c in found if not db.query(
        seeded, f'SELECT 1 FROM {t} x JOIN account_user u ON u.id = x."{c}" '
                "WHERE u.email LIKE %s LIMIT 1", ("%@" + merge_data.DOMAIN,))}
    assert empty == STAFF_ONLY


def test_groups_of_two_and_three_and_singles_with_capitals(seeded):
    sizes = [r[0] for r in db.query(
        seeded, "SELECT count(*) FROM account_user WHERE email LIKE %s GROUP BY lower(email)",
        ("%@" + merge_data.DOMAIN,))]
    assert {n: sizes.count(n) for n in set(sizes)} == {1: 6, 2: 9, 3: 3}


def test_order_counts_match_the_orders(seeded):
    assert db.query(seeded, """
        SELECT u.email, u.number_of_orders, count(o.id) FROM account_user u
        LEFT JOIN order_order o ON o.user_id = u.id WHERE u.email LIKE %s
        GROUP BY u.id HAVING u.number_of_orders <> count(o.id)""",
        ("%@" + merge_data.DOMAIN,)) == []


def test_two_orders_never_get_the_same_number(seeded):
    # A random number clashed once and ended a review. The same seed repeats the clash.
    with db.connect(seeded) as conn:
        user = conn.execute("SELECT id FROM account_user ORDER BY id LIMIT 1").fetchone()[0]
        for _ in range(2):
            conn.execute("SELECT setseed(0.5)")
            conn.execute(merge_data.NEW_ORDER, (user,))
