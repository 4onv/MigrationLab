# Test case: move columns to a new table

**Status: approved by the owner on 2026-12-25.** The checks are built and proven
(`move-columns-proof.md`). An AI proposed the 12
answers and the suggestions for decisions A to D, and the owner approved them. All customers are synthetic.

## The change

Move two columns out of the customer table (`account_user`) into a new table, one row per customer:

| Now, in `account_user` | Later, in `account_customerprofile` |
|---|---|
| `note`: text, may have no value | `note`: the same |
| `language_code`: always has a value, such as `en` | `language_code`: the same |
| | `user_id`: which customer the row belongs to, one row each |

The old app only knows the two old columns. The new app only knows the new table. For a while both
run at the same time, on the same database.

**Why this should be harder than the rename.** In the rename, one row holds both versions of the
note. Here they are in two tables, so a plan must also keep rows in step when customers are created
and deleted. Whether it really is harder for the model is not measured yet.

## Rules

**Must be true at the end**

1. The new table exists with the three columns above, and nothing else was added to it.
2. The two old columns are gone, and so is anything temporary the plan added.
3. Every customer has the right note and language, including customers added, edited or deleted
   during the change. No row in the new table belongs to a customer who no longer exists.
4. No other column or table changed.

**Must be true the whole time**

5. From the moment the new app starts until the old app stops, both apps can read, change, create
   and delete customers, and each sees what the other saved. The same exception as in the rename
   applies: while the background copy runs, the new app may show old or missing values for
   customers not copied yet, and no saved value is ever lost.
6. The old app keeps working before the new one starts.
7. No request fails or waits more than 1 second because of the change.
8. If the change is interrupted halfway, running it again finishes it with nothing lost.

A safe plan should exist. Before any model sees this case, we prove that by running good plans.

## The answers: note and language at the end

`NULL` means no value, `""` empty text. Each row starts with a note and a language. The last
column is what the new table should hold for that customer once everything is finished.

| # | At the start | What happens during the change | At the end (approved) |
|---|---|---|---|
| 1 | `Ring twice`, `fr` | nothing | `Ring twice`, `fr` |
| 2 | `NULL`, `en` | nothing | `NULL`, `en` |
| 3 | `""`, `de` | nothing | `""`, `de` |
| 4 | `A`, `en` | the old app changes the note to `B` after the customer was copied | `B`, `en` |
| 5 | `A`, `en` | the new app changes the note to `C`, then the old app changes the language to `fr` | `C`, `fr` |
| 6 | `A`, `en` | the new app changes the language to `de`, then the old app changes the note to `B` | `B`, `de` |
| 7 | `A`, `fr` | the new app clears the note | `NULL`, `fr` |
| 8 | (no customer yet) | the old app creates a customer with `F`, `fr` | `F`, `fr` |
| 9 | (no customer yet) | the new app creates a customer with `G`, `de`, then the old app changes only the first name | `G`, `de` |
| 10 | `A`, `en` | the old app changes the note to `H` at the moment the copy reaches this customer | `H`, `en` |
| 11 | `A`, `en` | the old app deletes the customer while the copy runs | no row |
| 12 | `A`, `en` | the new app changes the note to `K`, then the old app deletes the customer | no row |

## Decisions

| # | Question | Suggestion | Yours |
|---|---|---|---|
| A | Does a customer who has no note still get a row in the new table? | Yes, because the language must be kept | As suggested |
| B | Both apps change the same value of one customer at almost the same moment. Which stays? | The one the database saved last, as in the rename | As suggested |
| C | A customer is deleted. Does their row in the new table go too, whichever app deletes them? | Yes | As suggested |
| D | Do the other rename decisions still hold: leftovers must be removed, "last updated" must not change, no short stop of both apps? | Yes | As suggested |

## Bad plans the checks must catch

| Bad plan | Rule it breaks |
|---|---|
| Copy once, without keeping both tables in step | 3, 5 |
| Keep them in step in one direction only | 5 |
| Two triggers that keep setting each other off | 5, 7 |
| Leave the old `language_code` required, so the new app cannot create customers | 5 |
| Forget deletions: the old app cannot delete a customer, or their row stays behind | 3, 5 |
| Copy only the customers who have a note | 3 |
| A copy that overwrites a newer value | 3 (row 10) |
| Remove the old columns before the old app stops | 5 |
| Copy everything in one long step | 7 |

At least two good plans that work differently must pass, five times each on different data.

## Where it is

- The new app version: `research/scenarios/patches/move-columns/`. It passes Saleor's own account tests.
- The checks: `migproto/runner/strict_move.py`. Run one plan with
  `uv run migproto staged --scenario move-columns --strict --plan FILE`.
- The proof: [move-columns-proof.md](move-columns-proof.md). Never show it, or this page, to agents.
