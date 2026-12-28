# Phase 8 — Say what the first dry-run error depended on

Status: implemented, opt-in, verified on local controls, 2026-12-27. No model has seen it, so
there is no evidence yet that it improves a repair. Defaults are unchanged.

## Setting

`MIGPROTO_DRY_RUN_DIAGNOSE=1` (`migproto/dry_run/dry_diagnose.py`) adds `first_error.diagnosis` for the
two conditions reproduced in [Phase 7](phase7-fault-controls.md). It is recorded in the run
configuration and eval settings, and applies to every topology that uses the dry run.

| Error | What it adds |
|---|---|
| A relation does not exist | the stages whose text creates it, and whether they run later, earlier or are the failed stage; or that no CREATE was found |
| Duplicate key on `account_user`, merge-duplicates only | the number of same-email groups at the start, after each SQL stage, and at the failure |

It uses only the plan's text and the throwaway copy. It proposes no fix, uses no reference plan,
expected answer or second-judge result, and changes no flag, check or verdict.

## Results on the Phase 7 plans

Evidence: `runs/phase8-diagnosis-20261227-115923`.

- **A saved:** the missing relation has a CREATE "in stage create-mapping-view, which runs later".
- **B saved:** 12 groups at the start, after `sql-01`, after `sql-02` (the merge) and at the
  failure. The report previously showed the merge stage only as "executed".
- **Good controls:** no diagnosis. Other SQL errors and other tables' keys: none.
- **Rest of the report:** identical in six of seven plans. In the seventh, PostgreSQL named another
  duplicate in the unique-index error (`twin0` instead of `twin3`); the setting does not affect it.

## Checks

The full suite passed 808 tests, 8 of them new, in `tests/dry_run/test_dry_run_diagnose.py`. Scripted loop
`20261227-120505-agent-loop-scripted`: PASS, with 9 failed checks on attempt 1 (its plan is flawed on purpose) and 0 on
attempt 2. These project-authored checks are not Saleor's tests; the Saleor judge was not run.

## Limitations

- Only the first error is explained. Draft A has at least three independent SQL mistakes
  (Phase 7), so the ordering fact alone would not make it run.
- The relation search reads text. It misses names built at run time and cannot tell whether a
  conditional CREATE runs. Its CREATE can itself be broken, as in draft A.
- The counts show that a stage reduced nothing, not why. They appear only once a later statement
  fails; a no-op merge without a later error is left to the existing flags.
- The evidence is two saved drafts of one scenario.

## Before Phase 9

Phase 9 as proposed measures `MIGPROTO_SOLO_SQL_RETRY`, which repairs syntax errors only. Both
saved merge drafts still fail in the dry run after such a repair, so a trial on those drafts can
show better validity or lower token use but is unlikely to show more passes. Preregister validity
and tokens as the outcome, hold `MIGPROTO_DRY_RUN_DIAGNOSE` at the same value in both arms, and
measure it separately. Any trial needs GPU approval first.

## Phase 8.1 follow-up

The comparison above records the original implementation. The follow-up bounds
each optional count query to one second on a read-only connection with a two-second
connection timeout. It reports unavailable snapshots at their actual stage. It preserves the original SQL error when a count cannot run.

Email counts now require PostgreSQL diagnostics identifying `public.account_user`
and a key on `email` or a recognized `lower(email)` expression. The text reports
groups sharing `lower(email)`, which can include equal emails. Relation hints
preserve qualifiers and quoted case and report matching CREATE text as a mention.
They can include CREATE literals from a DO block. Comments and ordinary SQL
string values are skipped. A mention leaves execution and dependency unverified,
and search-path equivalence and dynamically assembled names remain unresolved.
