"""What a merge must leave behind (needs local Postgres)."""

import pytest

from migproto.databases.postgresql import db
from migproto.definitions import merge_data, merge_state

AT = "@rows.test"
MERGE = """DO $$ DECLARE g record; l record; k int; BEGIN
FOR g IN SELECT array_agg(id ORDER BY (email = lower(email)) DESC, id) ids FROM account_user
         GROUP BY lower(email) HAVING count(*) > 1 LOOP
  k := g.ids[1];
  UPDATE account_user SET number_of_orders = (SELECT sum(number_of_orders) FROM account_user WHERE id = ANY(g.ids)),
    note = (SELECT string_agg(nullif(note, ''), E'\\n' ORDER BY array_position(g.ids, id)) FROM account_user WHERE id = ANY(g.ids))
    WHERE id = k;
  DELETE FROM account_user_addresses a WHERE user_id = ANY(g.ids) AND EXISTS (SELECT 1 FROM account_user_addresses b
    WHERE b.address_id = a.address_id AND b.user_id = ANY(g.ids) AND array_position(g.ids, b.user_id) < array_position(g.ids, a.user_id));
  DELETE FROM attribute_assigneduserattributevalue a WHERE user_id = ANY(g.ids) AND EXISTS (SELECT 1 FROM attribute_assigneduserattributevalue b
    WHERE b.value_id = a.value_id AND b.user_id = ANY(g.ids) AND array_position(g.ids, b.user_id) < array_position(g.ids, a.user_id));
  FOR l IN SELECT c.conrelid::regclass t, a.attname col FROM pg_constraint c JOIN pg_attribute a
      ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] WHERE c.contype = 'f' AND c.confrelid = 'account_user'::regclass LOOP
    EXECUTE format('UPDATE %s SET %I = $1 WHERE %I = ANY($2)', l.t, l.col, l.col) USING k, g.ids;
  END LOOP;
  DELETE FROM account_user WHERE id = ANY(g.ids) AND id <> k;
END LOOP;
UPDATE account_user SET email = lower(email) WHERE email <> lower(email); END $$"""


@pytest.fixture
def name():
    name = db.new_run_db("mergestate")
    try:
        for sql in merge_data.seed_groups():
            db.run_guarded(name, [sql])
        yield name
    finally:
        db.drop(name)


def found(name, before, **kw):
    return [text for _, text in merge_state.differences(
        merge_state.expected(before), merge_state.snapshot(name), **kw)]


def group(name, email):
    return [r[0] for r in db.query(name, "SELECT id FROM account_user WHERE lower(email) = %s "
                                   "ORDER BY id", (email + "@" + merge_data.DOMAIN,))]


@pytest.mark.seed
def test_a_correct_merge_has_no_differences(name):
    before = merge_state.snapshot(name)
    db.run_guarded(name, [MERGE])
    assert found(name, before) == []


@pytest.mark.seed
def test_an_unmerged_database_differs(name):
    before = merge_state.snapshot(name)
    assert any("still exists" in x for x in found(name, before))
    assert any("lowercase" in x for x in found(name, before))


def test_expected_customer_of_a_group():
    c = merge_state.Customer
    want = merge_state.expected(merge_state.State({
        1: c("Ann@x", "B", 2, "r1", "u"), 2: c("ann@x", "A", 3, "r2", "u"),
        3: c("BOB@x", "", 1, "r3", "u"), 4: c("Bob@x", None, 0, "r4", "u"),
        5: c("Cy@x", "", 1, "r5", "u")}, {"o": {9: ((("user_id", 1),), "r")}}, {"p": {(7, 1): 1, (7, 2): 1}}))
    assert want.customers[2] == c("ann@x", "A\nB", 5, "r2", None)
    assert want.customers[3].email == "bob@x" and want.customers[3].orders == 1
    assert not want.customers[3].note
    assert want.customers[5] == c("cy@x", "", 1, "r5", "u")
    assert set(want.customers) == {2, 3, 5}
    assert want.links == {"o": {9: ((("user_id", 2),), "r")}} and want.pairs == {"p": {(7, 2): 1}}


@pytest.mark.seed
@pytest.mark.parametrize("damage, text", [
    ("DELETE FROM giftcard_giftcard WHERE assigned_to_id = {k}", "giftcard_giftcard"),
    ("UPDATE giftcard_giftcard SET created_by_id = NULL WHERE created_by_id = {k}", "giftcard_giftcard"),
    ("DELETE FROM account_user_addresses WHERE user_id = {k}", "account_user_addresses"),
    ("UPDATE account_user SET number_of_orders = number_of_orders + 1 WHERE id = {k}", "order count"),
    ("UPDATE account_user SET note = 'first note 1' WHERE id = {k}", "note"),
    ("UPDATE account_user SET first_name = 'other' WHERE id = {k}", "other details"),
    ("UPDATE account_user SET updated_at = now() WHERE email LIKE 'single1@%'", "updated_at"),
    ("INSERT INTO account_customernote (date, content, is_public, customer_id) VALUES (now(), 'x', false, {k})",
     "account_customernote"),
])
def test_damage_is_found(name, damage, text):
    before = merge_state.snapshot(name)
    k = max(group(name, "twin1"))
    db.run_guarded(name, [MERGE, damage.format(k=k)])
    got = found(name, before)
    assert got and all(text in x for x in got), got


@pytest.mark.seed
def test_changed_customers_can_be_left_to_other_checks(name):
    before = merge_state.snapshot(name)
    single = group(name, "single1")[0]
    db.run_guarded(name, [MERGE, f"UPDATE account_user SET note = 'new', updated_at = now() WHERE id = {single}"])
    assert found(name, before) and found(name, before, touched={single}) == []
