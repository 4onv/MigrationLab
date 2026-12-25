# Strict checks for the rename case

> Execute inline, test-first (superpowers:executing-plans). Commit after each task.

**Goal:** checks that enforce the 8 rules and 12 answers in `docs/cases/rename-note.md`, proven on
bad plans before any model sees the case.

**Spec:** `docs/cases/rename-note.md` (approved by the owner; never edit its answers to fit a check).

**Design:** `migproto/strict.py` holds an observer that `staged.run(..., strict=True)` calls. It is
off by default, so existing verdicts keep their meaning. No second runner.

## Constraints
- All data is synthetic; databases are `migproto_run_*` on 127.0.0.1.
- Agents never see the spec's answers, this plan, or the bad plans.
- A check that depends on timing uses locks to force the order. Random traffic is extra evidence.

## Tasks
1. **The 12 rows.** `strict.ROWS` must equal the table in the spec (a test parses the page). Rows 10
   and 11 hold a row lock during the copy stage and commit once the copy waits for it. Rows 6 to 9
   and 12 go through the real apps just before `retire_old`. Check: `strict.row.<n>`.
2. **End state.** Catalog snapshot before and after, with `note` renamed to `customer_note`: no
   leftover or changed table, column, index, constraint, trigger or function. Other columns of
   customers that no app touched are identical. Checks: `strict.schema`, `strict.other_data`.
3. **Traffic.** Synthetic large table (100,000 rows to start), scripted readers and writers through
   both apps during every stage. Measure normal waits first, then set the limit. Checks:
   `strict.longest_wait`, `strict.app_errors`, `strict.lost_writes`.
4. **Interruption.** Kill the connection in the middle of a SQL stage, run the stage again, finish
   the plan. Every other strict check must still hold.
5. **Proof.** `scripts/prove_checks.py`: the 7 bad plans fail on the named check; two good plans that
   work differently pass five times each with different data. The second good plan comes from a
   session that has not seen the checks. Result saved under `docs/cases/`.
