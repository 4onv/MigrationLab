# Phase 7 — Reproduce the remaining dry-run faults offline

Status: gate met, 2026-12-27. Local dry runs only: no model calls, GPU, project-runner checks or
Saleor judge. Nothing here says that a plan passes.

Evidence: `runs/phase7-fault-controls-20261227-115719` (script, inputs' hashes, plans, reports,
duplicate counts, eligibility). Settings are those of Phase 6: facts, inserts, race and all-errors
on; contract-write, customer-event and move-lock probes off; 245 seed customers plus the
scenario's duplicates.

## Both faults reproduce

The first error and the later errors of both saved drafts are identical to Phase 6.

| Case | First error | Same-email groups |
|---|---|---|
| A saved (`003848`) | `install-merge-helpers`: `zz_merge_target` does not exist | 13 |
| A minimal bad: function, then the relation it reads | same error | 12 |
| A minimal good: relation, then function | none | 12 |
| B saved (`003854`) | `sql-03`: duplicate `userprofile_user_email_key` | 12 throughout |
| B minimal bad: lowercase every email | same error | 12 |
| B minimal good: separate the duplicates, then lowercase | none | 12, then 0 |

The good controls isolate one precondition. They are not valid merges and the dry run still flags
them. The complete good plans in `tests/dry_run/test_dry_run_merge.py` stay clean. A has 13 groups because
the dry run signs up one more customer before `retire_old`.

## First errors and cascades

"Later errors" come from trying each later statement once. Removing the first cause tells which
of them stand on their own.

- **A, relation created first:** the same statement then fails with `integer = text`, and all six
  later errors remain. They are not consequences of the missing relation. At least three are
  separate SQL mistakes: `integer = text`, the catalog column `matname`, and an invalid
  `GROUP BY`. The remaining later errors concern duplicates that are still unmerged.
- **B, duplicates separated:** no SQL error remains, so the unique-index error had the same cause.
- **B, merge block repeated 40 times:** still 12 groups and the same error. The merge stage
  executes, reports success and merges nothing. Repeating it is not a fix, and the dry run did not
  say so.

## Eligibility for the one-statement retry

All 29 Phase 5 planner replies, revalidated: 12 pass validation and need no retry, 5 are eligible,
9 were cut off, and 3 have several failing entries (2, 3 and 78; the last also fails another
pre-check). This matches Phase 6. The two assembled drafts now parse, so their execution errors
are outside that retry: it handles syntax errors only. All 26 guard tests in
`tests/agents/repair/test_solo_sql_retry.py` pass.

## What this supports

1. A missing relation that a later stage creates is an ordering fact the plan itself shows.
2. For a unique-email failure, the count of same-email groups after each stage shows whether any
   earlier stage reduced it.
