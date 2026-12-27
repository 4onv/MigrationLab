# Phase 6 — Repair one SQL statement during solo validation

Status: Local counterfactual and advisory dry runs on saved replies. No live Phase 6 reviews.

Date: 2026-12-27

## Why try this

Both baseline merge-duplicates reviews in Phase 5 batch
`arc-batch-20261227-003839` returned a complete opening plan with one parser
failure. The next two replies in each review reached the 16,384-completion-token
cap and returned incomplete plans. Neither review reached the project runner.
The question is whether asking for a single SQL statement in an existing
validation retry can avoid regenerating the whole plan in this situation.
[Phase 5 protocol and results](phase5-solo-pilot.md)

The earlier partial-fix experiment started after a dry-run SQL error. It supplied
the entire plan and asked for replacement SQL lists for one or more stages. In
eight broken plans, the whole-plan and stage-replacement arms each produced one
dry run that reached the end and zero clean dry runs. Phase 6 uses a parser error
before preflight and fixes one SQL array entry at a controller-chosen address.
[Earlier partial-fix experiment](swarm.md#partial-fixes-tested-and-not-used-2026-12-26)

## Eligibility in saved replies

The eight Phase 5 reviews recorded 29 replies. Local revalidation found 12
passing the hard checks and prechecks, nine cutoffs, and eight complete replies
with parser failures. Five of the eight had exactly one failing SQL entry and
passed the other prechecks. Two of those came from the same opening request,
yielding four distinct opportunities.

| Phase 5 source | Saved reply | Finding |
|---|---|---|
| A/merge-duplicates 1, `20261227-003848-agent-loop-llm` | Opening reply 1 | One 5,242-character malformed block. A distinct outer delimiter produced one parsed `DO` statement. |
| A/merge-duplicates 2, `20261227-003854-agent-loop-llm` | Opening reply 1 | One 144-character trigger statement. Removing the unsupported temporary modifier produced one parsed `CREATE TRIGGER` statement. The draft already included its later removal. |
| B/move-columns 2, `20261227-003851-agent-loop-llm` | Opening reply 1 | One 244-character parser-failing update. |
| B/merge-duplicates 2, `20261227-003900-agent-loop-llm` | Opening replies 1 and 2 | Two successive body parser failures, each in one top-level function statement. |

The other three parser-failing drafts had 78, three, and two independently
failing entries. The 78-entry case also failed the dollar-quoting precheck.
The Phase 2.5 comparison batch `arc-batch-20261226-142710` had 23 saved
replies, including 11 passing local checks, four cutoffs, and eight parser
failures. Four of those failures met the same one-entry and other-precheck
criteria.

## Controller setting

Set `MIGPROTO_SOLO_SQL_RETRY=1` to enable this behavior. It defaults off and is
recorded in the run configuration and eval settings. It applies to solo's
opening proposal and optional dry-run repair requests. A completed full reply
must pass the plan schema and hard validator, fail parsing at exactly one SQL
entry, and pass the other prechecks. The controller asks for one replacement
statement at the frozen address. Drafts changed by validation before the
parser error and entries with multiple known top-level statements are
ineligible. The replacement must parse as exactly one top-level statement.
The full assembled plan must pass the original guards and prechecks and
preserve every value outside the target.

The fragment uses one existing retry slot, with the same wall, call, prompt,
completion and total-token controls. If it fails, a remaining retry uses the
full-plan prompt and schema. The transcript preserves the raw responses and
the successful repair event links the assembled plan, its source, the target
address and SHA256 hashes.

## Local counterfactual

The offline replay supplied the original Qwen opening reply for each baseline
merge review and supplied the two repairs above manually as mock responses.
Each produced one complete validated plan and reached the mocked preflight and
runner once. Both source roles were `planner-1`. The repaired addresses were
`install-merge-helpers` SQL index 0 and `sql-01-expand-add-email-guard` SQL
index 1, respectively. The replay checked every non-target value and verified
the source transcript, raw reply, draft and assembled-plan SHA256 hashes.
The manual fragments have no measured token usage.
Artifacts are under `runs/phase6-offline-counterfactual-leab6r9_`.

This establishes that the two saved failures can be repaired at one address and
that the controller can integrate those repairs. A syntactically valid
substitution can change behavior, including trigger lifetime and concurrency.
The scenarios and mandatory runner checks are project-authored. A plan passes
only when both the project runner and Saleor's separate judge pass. The replay
used neither judge and provides no evidence about autonomous repair success,
joint pass rate or inference cost.

## Local advisory dry runs

The two manually corrected plans were then dry-run on fresh clones from the
same local template with 245 starting customer rows. Both used Phase 5
baseline-A settings. Facts, insertion probes, race probes and later-error
collection were enabled. Contract-write, customer-event and move-lock probes
were disabled.

| Saved reply | First SQL or migration error | Further errors reported |
|---|---|---:|
| `003848` | `install-merge-helpers` tried to reference `public.zz_merge_target` before it existed. | 6 |
| `003854` | `sql-03-backfill-lowercase-all-emails` hit the unique email constraint while lowercasing a duplicate. | 1 |

Both dry runs stopped following the first error. The additional-error mode
tried statements individually in the failed stage and later SQL stages where
available. Those entries are diagnostic and may follow from the first error.
The dry runs ran neither the migration runner's tests nor Saleor's separate
judge. Raw reports, input hashes and settings are in
`runs/phase6-local-dry-runs-oxf3qskl`.

## Implementation checks

The full serial suite passed 799 tests. That run began before the final guard
against precheck-time draft mutation was added. The final focused agent and
eval suite passed 295 tests with local PostgreSQL available. An earlier sandboxed
focused run passed 294 and skipped the seeded schema-profile test because it
could not reach PostgreSQL. The final focused run exercised that test.

The model-free scripted rename smoke test, `20261227-103434-agent-loop-scripted`,
recorded 64 project-runner checks. Attempt 1 had 21 passes and nine failures.
Attempt 2 passed all 34 checks. Saleor's separate judge was outside this smoke
test.
