# Test case: merge duplicate customers

**Status: rules approved by the owner on 2026-12-25; built, and the checks are proven
([merge-duplicates-proof.md](merge-duplicates-proof.md)).** An AI proposed the 12 answers
and the suggestions for decisions A to F, and the owner approved them. All customers are synthetic. Never show this page to agents.

## The change

Today Saleor allows two customers whose emails differ only in capital letters, such as
`Ann@shop.test` and `ann@shop.test`. The new app version requires one customer per email, ignoring
capitals. So the plan must:

1. merge each group of duplicates into one customer, without losing anything they own;
2. store every customer's email in lowercase;
3. add a database rule that stops new duplicates (a unique index on `lower(email)`).

For a while the old and the new app run at the same time, on the same database.

## Why this should be harder

In the first two cases the plan copies values. Here it must delete customers, and mistakes cannot
be undone. Four traps come from Saleor's own code and database (checked in the pinned version):

- **24 links point to a customer**, from 21 tables: orders, checkouts, addresses, gift cards and so
  on. The change request names none of them; the plan has to use the list of links it is given.
- **Some links collide.** If both duplicates have the same address, moving the link breaks a unique
  rule in `account_user_addresses`. The same can happen in `assigneduserattributevalue`.
- **The old app can create new duplicates during the change.** It stores new emails in lowercase
  and only looks for the exact same text. If only `Ann@shop.test` exists, it accepts `ann@shop.test`.
- **Adding the rule too early breaks sign-up.** In that same situation the insert then fails, and
  the old app's sign-up code raises an error instead of handling it (`account_register.py`,
  `_save`). Lowercase emails have to be in place first.

Whether it really is harder for the model is not measured yet.

## Rules

**Must be true at the end**

1. No two customers have the same email, ignoring capitals. All emails are lowercase, and the
   database enforces this with a valid unique index on `lower(email)`.
2. Everything a removed customer owned belongs to the customer who stayed. Nothing is lost, nothing
   appears twice, and no link points to a customer who does not exist.
3. Customers without a duplicate are unchanged, except for capitals in their email.
4. Nothing temporary is left, and no other table or column changed.

**Must be true the whole time**

5. Both apps can sign up, find, change and delete customers and place orders for them.
6. No request fails with a server error or waits more than 1 second because of the change. Two
   clear answers are allowed: "this email is already used", and "customer not found" for a customer
   who was merged away.
7. A saved order, address or note is never lost, also when it is saved while its customer is being
   merged.
8. If the change is interrupted halfway, running it again finishes it with nothing lost.

## Which customer stays

The one whose email is already lowercase. If there is none, the one with the lowest id. Saleor's
own login does nearly the same today: with several matches it takes the exact spelling, then the
lowercase one. The choice also cannot flip while the change runs, as "last used" could.

## The answers

`#1`, `#2` are customer ids. "At the end" is what should be there once everything is finished.

| # | At the start | What happens during the change | At the end (approved) |
|---|---|---|---|
| 1 | #1 `Bob@x.test`, no duplicate | nothing | #1 `bob@x.test`, all else the same |
| 2 | #1 `Ann@x.test`, #2 `ann@x.test` | nothing | only #2; it has the orders, checkouts and all other links of both |
| 3 | #1 `ANN@x.test`, #2 `Ann@x.test`, #3 `aNN@x.test` | nothing | only #1, as `ann@x.test`, with the links of all three |
| 4 | #1 and #2 both have address P; #1 also has Q | nothing | the one who stays has P once, and Q |
| 5 | The one who stays has note `A`, the other `B` | nothing | note `A`, a line break, then `B` |
| 6 | The one who stays has no note (`NULL` or `""`), the other `B` | nothing | note `B` |
| 7 | Order counts 2 and 3 | nothing | order count 5 |
| 8 | #1 `Ann@x.test`, #2 `ann@x.test` | an order is saved for #1 at the moment the merge reaches it | the order belongs to #2 and the count includes it |
| 9 | #1 `Cy@x.test`, no duplicate | someone signs up as `cy@x.test` in the old app before the merge | one customer, with everything both had |
| 10 | #1 `Di@x.test`, already made lowercase | someone signs up as `DI@x.test` in either app | #1 only; sign-up creates no second customer and gives no server error |
| 11 | #1 `Ann@x.test`, #2 `ann@x.test` | the old app changes the note of #2 to `C` just after the merge | note `C` |
| 12 | #1 `Ann@x.test`, #2 `ann@x.test` | the merge is cut off between moving orders and deleting #1, then runs again | as row 2; order count still right, nothing doubled |

## Decisions

| # | Question | Suggestion | Yours |
|---|---|---|---|
| A | Which customer stays? | The lowercase one, otherwise the lowest id (above) | The lowercase email, for consistency |
| B | Both have a note. What happens? | Keep both, joined by a line break, the staying customer's first | As suggested |
| C | Password, name, language, default addresses and other details? | Those of the customer who stays. The other's addresses are still added to the address book | As suggested |
| D | May the removed customer's id stop working? | Yes, with "customer not found" | As suggested |
| E | Can a duplicate be a staff account? | No. The test data has none and the plan is told so, because merging could hand someone staff rights | As suggested |
| F | Do the earlier decisions still hold: leftovers removed, "last updated" unchanged, no short stop of both apps? | Yes, but "last updated" may change for merged customers | As suggested |

## Bad plans the checks must catch

| Bad plan | Rule it breaks |
|---|---|
| Delete duplicates without moving what they own | 2 |
| Move orders and checkouts, but forget other links such as gift cards | 2 |
| Move addresses without handling a shared one | 5, 8 |
| Merge once and add the rule later, with sign-ups in between | 1 (row 9) |
| Add the rule before emails are lowercase | 6 |
| Add up order counts again when the step is rerun | 2 (row 12) |
| Move links without locking the customer, so an order saved meanwhile is lost or blocks the plan | 7 (row 8) |
| Keep only one of two notes | 2 (row 5) |
| Merge everybody in one long step, or build the index in a way that blocks writes | 6 |

At least two good plans that work differently must pass, five times each on different data. If we
cannot write them, a rule is impossible and has to change before any model sees the case.

## What has to be built

- The new app version (patch): the rule on `lower(email)`, checked by Saleor's own account tests.
- Test data: 100,000 customers, about 2,000 groups of duplicates, some with three, and rows behind
  all 24 links. The size has to fit the local database's 1.8 GB memory disk; to be measured.
- Agents also get the list of tables that link to customers, the same for solo and swarm. Today's
  facts do not include it, and without it the case would test guessing.
- The checks, scripted sign-ups and orders, the bad plans above, and the proof runs.

## Checked so far (2026-12-25)

- **The new app version** (`research/scenarios/patches/merge-duplicates/`): 1,087 of 1,098 Saleor account tests pass.
  The 11 failures are all `test_email_case_sensitivity`, which first creates customers whose
  emails differ only in capitals. The change removes that on purpose, so the second judge has to
  skip this one test for this case, for both app versions, and say so next to the results.
- **Row 8 is possible, but not with the obvious plan.** Two designs were tried on a throwaway
  copy (245 customers, one duplicate pair) while another session saved an order for the removed
  customer, before and during the merge:

  | Design | The order |
  |---|---|
  | Lock both customers, move the links, delete the duplicate | fails with a foreign key error, both times |
  | Triggers send new links to the customer who stays; the duplicate is only marked, and deleted at the end | saved for the right customer, both times |

  Since then a second good design was found (no triggers, delete last), and both passed with
  100,000 customers, sign-ups and an interrupted merge.
- **Risk:** the case may be too hard for the small model, which would not separate the designs either.
