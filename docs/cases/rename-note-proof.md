# Proof of the strict checks (rename case)

Run on 2026-12-25 at commit `a75de95` with `scripts/evaluation/prove_checks.py`, on the real old and new
Saleor versions, one laptop, synthetic customers only. Raw results:
[rename-note-proof.jsonl](rename-note-proof.jsonl). Never show this page to evaluated agents.

**19 of 19 runs came out as expected.**

## Bad plans: each fails on the check meant for it

Its SQL has to run without errors, so a typing mistake proves nothing.

| Bad plan | Caught by | Customers | Runs |
|---|---|---|---|
| Do nothing | `strict.row.1` | 3,000 | 1 |
| Rename in one step | `strict.app_errors` | 3,000 | 1 |
| Copy once, no sync | `strict.row.6` | 3,000 | 1 |
| Sync in one direction | `case.new_write_old_read` | 3,000 | 1 |
| Copy overwrites a newer note | `strict.row.10` | 3,000 | 1 |
| Remove `note` before the old app stops | `retirement_gate` | 3,000 | 1 |
| Copy everything in one long step | `strict.longest_wait` (4.8, 5.4 and 4.8 s) | 100,000 | 3 |

## Good plans: both pass every check, five times on different data

| Good plan | How it works | Longest wait |
|---|---|---|
| `batched-trigger` | one trigger for both directions, batches of 100 | 0.96 s once, otherwise 0.00 s |
| `second-design` | a trigger per direction, walks the primary key, never waits for a lock | 0.04 to 0.06 s |

`second-design` was written by `gpt-6.2-sol` from the task text and the runner's limits. It had not
seen the checks. Its first two answers did not fit the runner (they needed app configuration, or a
helper table, which a plan cannot remove because `DROP TABLE` is blocked).

## What the proof changed

- The first attempt missed the long copy: the test customers' rows sat at the end of the table, so
  the copy locked them only in its last moment. Fixed before the run above.
- The 0.96 s wait came from Postgres's own clean-up (autovacuum). An `ALTER TABLE` that meets it
  waits 1 s. That is luck, so autovacuum is now off for the test table. This was changed after the
  run above; both good plans (once each), the long copy (three times) and the one-way sync were
  run again and came out as expected. **A plan is therefore not tested against autovacuum.**

## What this does not prove

- Only these seven mistakes were tried. Other bad plans may still pass.
- One table, one machine, up to 100,000 customers, light scripted traffic.
- The rules were agreed with the owner; the checks and bad plans were written by an AI.
