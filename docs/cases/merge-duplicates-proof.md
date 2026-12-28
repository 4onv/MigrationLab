# Proof of the strict checks (merge-duplicates case)

Run on 2026-12-25 with `scripts/evaluation/prove_checks.py --case merge-duplicates` (code of commit `f3560d8`), on
the real old and new Saleor versions, one laptop, synthetic customers only. Raw results:
[merge-duplicates-proof.jsonl](merge-duplicates-proof.jsonl). Never show this page to evaluated agents.

**21 of 21 runs came out as expected.**

## Bad plans: each fails on the check meant for it

| Bad plan | Caught by | Customers | Runs |
|---|---|---|---|
| Delete duplicates without moving what they own | `strict.row.2` | 3,000 | 1 |
| Move orders, checkouts and addresses, forget the rest | `strict.row.2` | 3,000 | 1 |
| Move addresses without handling a shared one | `stage.merge.executes` | 3,000 | 1 |
| Merge once, lowercase and rule later, a sign-up in between | `stage.finish.executes` | 3,000 | 1 |
| Add the rule before all emails are lowercase | `strict.row.10` | 3,000 | 1 |
| Add up order counts again when the step is rerun | `strict.row.12` | 3,000 | 1 |
| Move and delete in one transaction | `strict.row.8` only | 3,000 | 1 |
| Keep only one of two notes | `strict.row.5` | 3,000 | 1 |
| Everything in one long step | `strict.longest_wait` (2.7, 2.3 and 2.3 s) | 100,000 | 3 |

For the third and fourth plan the SQL error is the mistake itself: the shared address and the
sign-up break a unique rule.

## Good plans: both pass every check, five times on different data (100,000 customers)

| Good plan | How it works | Longest wait |
|---|---|---|
| `sweep` | no triggers; the duplicates stay as empty rows, a second pass moves what was saved for them since and deletes them | 0.00 s |
| `redirect` | triggers send what is saved for a merged customer to the one who stays; the merged rows are deleted at the end | 0.00 to 0.02 s |

Both also pass Saleor's own account tests. `test_email_case_sensitivity` is exempt, because the
change removes what it checks: with `redirect` its 11 variants fail on the old version.

## What this does not prove

- Only these nine mistakes were tried. Building the index in a way that blocks writes, which the
  case page also names, is not tested: no run with only that mistake was made.
- Orders are not placed through the app. The checks save one with the same two steps in SQL (the
  order, then the customer's count), once per stage until the merge has reached that customer.
  An order that is still being saved at the very end, when `sweep` deletes the empty rows, is not
  tested.
- Edits of a customer's own note after they were merged away are not tested.
- One machine, up to 100,000 customers with 2,000 groups, light scripted traffic, autovacuum off on
  `account_user`.
- The owner approved the rules and answers. The checks and all plans were written by the same AI.
