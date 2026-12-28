# Proof of the strict checks (move-columns case)

Run on 2026-12-25 with `scripts/evaluation/prove_checks.py --case move-columns` (code of commit `a4092d6`), on the
real old and new Saleor versions, one laptop, synthetic customers only. Raw results:
[move-columns-proof.jsonl](move-columns-proof.jsonl). Never show this page to evaluated agents.

**21 of 21 runs came out as expected.**

## Bad plans: each fails on the check meant for it

Its SQL has to run without errors, so a typing mistake proves nothing.

| Bad plan | Caught by | Customers | Runs |
|---|---|---|---|
| Copy once, no sync | `strict.row.4` | 3,000 | 1 |
| Sync in one direction | `case.new_write_old_read` | 3,000 | 1 |
| Two triggers that keep setting each other off | `strict.app_errors` | 3,000 | 1 |
| The old `language_code` stays required | `case.new_create_old_read` | 3,000 | 1 |
| Forget deletions (the old app cannot delete) | `case.old_delete_new_gone` | 3,000 | 1 |
| Copy only customers with a note | `strict.row.2` | 3,000 | 1 |
| Copy overwrites a newer value | `strict.row.10` | 3,000 | 1 |
| Remove the old columns before the old app stops | `retirement_gate` | 3,000 | 1 |
| Copy everything in one long step | `strict.longest_wait` (5.1, 8.1 and 6.7 s) | 100,000 | 3 |

## Good plans: both pass every check, five times on different data (100,000 customers)

| Good plan | How it works | Longest wait |
|---|---|---|
| `batched-trigger` | a trigger on each table that ignores nested calls; copies 2,000 at a time and waits for busy customers | 0.00 to 0.14 s |
| `second-design` | triggers that stop when both tables already agree; copies at most 64 at a time and skips busy customers | 0.00 s |

`second-design` was written by `gpt-6.2-sol` from the text the agents get, plus the request not to
use `pg_trigger_depth()`. It had not seen the checks or the first plan. Its SQL is unedited; only
the `recommendation` field, which the agent loop also removes, was taken out.

## What this does not prove

- Only these nine mistakes were tried. Other bad plans may still pass. The other form of forgotten
  deletions (the row stays behind) and a copy that revives a deleted customer are tested only with
  stand-in apps (`tests/runner/test_strict_move.py`).
- One machine, up to 100,000 customers, light scripted traffic, autovacuum off on `account_user`.
- Customers are changed through `customerUpdate`, `customerCreate` and `customerDelete` only.
- The owner approved the rules and answers. The checks, the bad plans and one good plan were
  written by an AI.
