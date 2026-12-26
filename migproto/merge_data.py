"""Synthetic duplicate customers for the merge-duplicates case, as plain SQL.

Every statement selects from customers that exist, so on an empty database it does nothing. A group
is a set of customers whose emails differ only in capitals. All of it is made up.
"""

DOMAIN = "twins.migproto.test"          # groups every run starts with, the dry run too
SOURCE = ("(SELECT * FROM account_user WHERE email LIKE '%@seed.migproto.test' ORDER BY id LIMIT 1)")
_COPIED = ("is_superuser, is_staff, is_active, password, date_joined, first_name, last_name, "
           "private_metadata, metadata, jwt_token_key, language_code, search_document, updated_at, "
           "is_confirmed")
_ORDER = ("created_at, tracking_client_id, total_net_amount, language_code, "
          "shipping_price_gross_amount, total_gross_amount, shipping_price_net_amount, status, "
          "display_gross_prices, customer_note, weight, checkout_token, currency, channel_id, "
          "undiscounted_total_gross_amount, undiscounted_total_net_amount, total_charged_amount, "
          "origin, search_document, updated_at, use_old_id, total_authorized_amount, "
          "authorize_status, charge_status, should_refresh_prices, base_shipping_price_amount, "
          "undiscounted_base_shipping_price_amount, lines_count")
_CHECKOUT = ("created_at, last_change, discount_amount, note, currency, country, channel_id, "
             "language_code, price_expiration, shipping_price_gross_amount, "
             "shipping_price_net_amount, shipping_tax_rate, subtotal_gross_amount, "
             "subtotal_net_amount, total_gross_amount, total_net_amount")


def _q(value: str | None) -> str:
    return "NULL" if value is None else "'" + value.replace("'", "''") + "'"


def customers(rows: list[tuple[str, str | None]]) -> str:
    """(email, note), with rising ids in this order."""
    values = ", ".join(f"({i}, {_q(email)}, {_q(note)})" for i, (email, note) in enumerate(rows))
    return (f"INSERT INTO account_user (email, note, uuid, {_COPIED}) SELECT v.email, v.note, "
            f"gen_random_uuid(), {', '.join('s.' + c for c in _COPIED.split(', '))} FROM "
            f"(VALUES {values}) v(n, email, note), {SOURCE} s ORDER BY v.n")


# One order, the way the app saves it: first the order, which does not lock the customer; the
# customer's count in a second step, after the order is stored. One parameter: the customer.
NEW_ORDER = (f"INSERT INTO order_order (id, number, user_id, user_email, {_ORDER}) SELECT "
             "gen_random_uuid(), 1000000 + (random() * 1000000000)::int, u.id, u.email, "
             + ", ".join("o." + c for c in _ORDER.split(", "))
             + " FROM account_user u, (SELECT * FROM order_order ORDER BY number LIMIT 1) o "
             "WHERE u.id = %s")
COUNT_ORDER = "UPDATE account_user SET number_of_orders = number_of_orders + 1 WHERE id = %s"


def orders(emails: str, each: int = 1) -> list[str]:
    """`each` orders for every customer that the condition `emails` (on u) selects, and the count."""
    return [NEW_ORDER.replace("WHERE u.id = %s", f", generate_series(1, {each}) WHERE {emails}"),
            f"UPDATE account_user u SET number_of_orders = number_of_orders + {each} WHERE {emails}"]


def addresses(emails: str, address: str) -> list[str]:
    """Puts the address with this street in the address book of the selected customers."""
    return [
        "INSERT INTO account_address (first_name, last_name, company_name, street_address_1, "
        "street_address_2, city, postal_code, country, country_area, phone, city_area, metadata, "
        "private_metadata, validation_skipped) SELECT 'A', 'B', '', "
        f"{_q(address)}, '', 'Raleigh', '27601', 'US', 'NC', '', '', '{{}}', '{{}}', false "
        f"WHERE EXISTS (SELECT 1 FROM account_user u WHERE {emails}) AND NOT EXISTS "
        f"(SELECT 1 FROM account_address WHERE street_address_1 = {_q(address)})",
        "INSERT INTO account_user_addresses (user_id, address_id) SELECT u.id, a.id FROM "
        f"account_user u, account_address a WHERE ({emails}) AND a.street_address_1 = {_q(address)}"]


def checkouts(emails: str) -> str:
    return (f"INSERT INTO checkout_checkout (token, user_id, {_CHECKOUT}) SELECT gen_random_uuid(), "
            f"u.id, {', '.join('c.' + c for c in _CHECKOUT.split(', '))} FROM account_user u, "
            f"(SELECT * FROM checkout_checkout ORDER BY created_at LIMIT 1) c WHERE {emails}")


def everything(emails: str) -> list[str]:
    """One row behind each link to a customer, except the three that only staff have (groups,
    permissions, staff notifications)."""
    of = f"FROM account_user u WHERE {emails}"
    event = "now(), 'x', '{}'"
    return [
        checkouts(emails), *orders(emails),
        f"INSERT INTO account_customerevent (date, type, parameters, user_id) SELECT {event}, u.id {of}",
        "INSERT INTO account_customernote (date, content, is_public, customer_id, user_id) "
        f"SELECT now(), 'x', false, u.id, u.id {of}",
        "INSERT INTO app_app (name, identifier, created_at, is_active, type, is_installed, uuid) "
        "SELECT 'synthetic', 'synthetic', now(), true, 'local', true, gen_random_uuid() "
        f"WHERE EXISTS (SELECT 1 {of}) AND NOT EXISTS "
        "(SELECT 1 FROM app_app WHERE name = 'synthetic')",
        "INSERT INTO app_appproblem (created_at, updated_at, message, key, count, is_critical, "
        "dismissed, app_id, dismissed_by_user_id) SELECT now(), now(), 'x', 'x', 1, false, true, "
        f"a.id, u.id FROM account_user u, app_app a WHERE a.name = 'synthetic' AND ({emails})",
        "INSERT INTO attribute_assigneduserattributevalue (user_id, value_id) SELECT u.id, v.id FROM "
        "account_user u, (SELECT id FROM attribute_attributevalue ORDER BY id LIMIT 1) v "
        f"WHERE {emails}",
        "INSERT INTO csv_exportfile (status, created_at, updated_at, user_id) "
        f"SELECT 'success', now(), now(), u.id {of}",
        "INSERT INTO csv_exportevent (date, type, parameters, export_file_id, user_id) SELECT "
        f"{event}, f.id, u.id FROM account_user u JOIN csv_exportfile f ON f.user_id = u.id "
        f"WHERE {emails}",
        "INSERT INTO discount_promotionevent (id, date, type, parameters, promotion_id, user_id) "
        f"SELECT gen_random_uuid(), {event}, p.id, u.id FROM account_user u, "
        f"(SELECT id FROM discount_promotion ORDER BY id LIMIT 1) p WHERE {emails}",
        *(f"INSERT INTO giftcard_giftcard (code, created_at, is_active, initial_balance_amount, "
          f"current_balance_amount, currency, {col}) SELECT left(md5(gen_random_uuid()::text), 16), now(), true, 5, "
          f"5, 'USD', u.id {of}" for col in ("used_by_id", "assigned_to_id", "created_by_id")),
        "INSERT INTO giftcard_giftcardevent (date, type, parameters, gift_card_id, user_id) SELECT "
        f"{event}, g.id, u.id FROM account_user u JOIN giftcard_giftcard g ON g.used_by_id = u.id "
        f"WHERE {emails}",
        f"INSERT INTO invoice_invoiceevent (date, type, parameters, user_id) SELECT {event}, u.id {of}",
        "INSERT INTO order_orderevent (date, type, parameters, order_id, user_id) SELECT "
        f"{event}, o.id, u.id FROM account_user u JOIN order_order o ON o.user_id = u.id WHERE {emails}",
        "INSERT INTO order_ordergrantedrefund (created_at, updated_at, amount_value, currency, reason, "
        "order_id, user_id) SELECT now(), now(), 1, 'USD', '', o.id, u.id FROM account_user u JOIN "
        f"order_order o ON o.user_id = u.id WHERE {emails}",
        "INSERT INTO payment_transactionitem (created_at, modified_at, available_actions, currency, "
        "charged_value, authorized_value, refunded_value, token, user_id) SELECT now(), now(), '{}', "
        f"'USD', 0, 0, 0, gen_random_uuid(), u.id {of}",
        "INSERT INTO payment_transactionevent (created_at, transaction_id, currency, user_id) SELECT "
        "now(), t.id, 'USD', u.id FROM account_user u JOIN payment_transactionitem t "
        f"ON t.user_id = u.id WHERE {emails}",
        f"INSERT INTO thumbnail_thumbnail (image, size, user_id) SELECT 'x', 32, u.id {of}",
    ]


def seed_groups() -> tuple[str, ...]:
    """What every run starts with: groups of two and three, single customers with capitals, shared
    addresses, one and two notes, and rows behind the links."""
    at = "@" + DOMAIN
    rows = []
    for i in range(12):
        rows += [(f"Twin{i}{at}", None if i % 3 == 1 else f"first note {i}"),
                 (f"twin{i}{at}" if i % 4 else f"TWIN{i}{at}", "" if i % 3 == 2 else f"second note {i}")]
        if i % 5 == 0:
            rows.append((f"tWIn{i}{at}", f"third note {i}"))
    rows += [(f"Single{i}{at}", f"single {i}") for i in range(6)]
    mine = f"u.email LIKE '%{at}'"
    return (customers(rows), *everything(f"{mine} AND u.email ILIKE 'twin1{at}'"),
            *orders(f"{mine} AND u.email ILIKE 'twin%'", 2),
            *addresses(f"{mine} AND u.email ILIKE 'twin%'", "1 Shared Street"),
            *addresses(f"{mine} AND u.email LIKE 'T%'", "2 Other Street"))


# --- many groups, for the runs with 100,000 customers -------------------------------------------

MANY = "pairs.migproto.test"


def many_groups(groups: int) -> list[str]:
    """`groups` groups under MANY: pairs, every tenth one of three. All have orders, a shared and an
    own address; one in fifty has a row behind every link."""
    at = "@" + MANY
    mine = f"u.email LIKE '%{at}'"
    copied = ", ".join("s." + c for c in _COPIED.split(", "))
    return [
        f"INSERT INTO account_user (email, note, uuid, {_COPIED}) SELECT v.name || g || '{at}', "
        "CASE WHEN (g + v.n) % 3 = 0 THEN NULL WHEN (g + v.n) % 3 = 1 THEN '' ELSE v.name || "
        f"' note ' || g END, gen_random_uuid(), {copied} FROM generate_series(1, {groups}) g, "
        "(VALUES (1, 'Pair'), (2, 'pair'), (3, 'PAIR')) v(n, name), "
        f"{SOURCE} s WHERE v.n < 3 OR g % 10 = 0 ORDER BY md5(g::text), md5(v.name || g)",
        # In every tenth group nobody is lowercase, so the lowest id stays.
        f"UPDATE account_user u SET email = 'pAIR' || substr(u.email, 5) WHERE {mine} AND "
        "u.email LIKE 'pair%0" + at + "'",
        *orders(mine), *addresses(mine, "3 Shared Street"),
        *addresses(f"{mine} AND u.email LIKE 'P%'", "4 Other Street"),
        *everything(f"{mine} AND u.email ~ '^[a-zA-Z]+[0-9]*7[05]@'")]
