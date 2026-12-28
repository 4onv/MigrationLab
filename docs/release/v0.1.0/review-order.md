# Local commit review order

The status review covers the mixed working tree at `b1747e9`. These are suggested local checkpoints. Release scope and activation still depend on the [publication decision](../publication.md). This review did not stage or commit anything.

| Order | Checkpoint | Review boundaries |
|---|---|---|
| 1 | Existing research and Phase 9 | Keep the offline driver, scorer, protocol and their tests together. Keep failure-context and dry-run diagnosis behavior, instrumentation and tracker entries with the research changes they explain. Review `agents/loop.py`, `evals.py`, `tests/evaluation/test_evals.py` and the decision docs by hunk. The campaign's pinned source digest needs its own offline recheck before reuse. |
| 2 | CPU tiers and replay | Put marker assignments, `tests/conftest.py` and the tier checker together. Separate marker-only hunks from diagnosis or assertion changes in existing tests. Group the launcher, replay tests and first root README command, then review the interchange schema, implementation and tests together. Inspect UI and memory hunks individually. App identity belongs with Tickets, and the story assets are a separate UI change. |
| 3 | Exports and transport | Keep safe exporters, their tests and the historical dataset README together. Review provider routing as its own change across `compatible.py`, `llm.py`, `budget.py` and adjacent loop and eval hunks. Preserve existing vLLM and research behavior. |
| 4 | Application boundary and Tickets | Keep the adapter extraction and Saleor characterization together. Where staged, runner API or checks hunks depend on Tickets, include the companion app, lock file, explicit CLI inputs, no-empty-pass controls, scripted plans and tests in the same reviewable checkpoint. Review app identity in record readers, UI and evaluation filters here. Keep the plan ID guard and its focused test with the staged artifact-path change or as an independent prerequisite. |
| 5 | Onboarding and release drafts | Review the model-free quickstart and tests independently from publication text. Keep the audit, release checks, licensing choices and inactive proposed CI, license, security and issue templates as local preparation. Approval for moving any draft into a live location is separate. |

Use explicit paths and hunk selection for mixed files. Check each proposed commit's name and diff list before committing locally. Avoid blanket staging such as `git add -A` or `git add .`.

## Staging risks found

- `.claude/settings.json` is **untracked and visible to broad staging**. Exclude `.claude/` and other local agent state. Leave ignored `.env`, `.agent-logs/`, `.github/modernize/`, virtual environments including the Tickets one, caches, databases, `runs/`, `research/snapshots/demo/runs/`, `vendor/` and any unreviewed experiment outputs out of the commits.
- Root `.gitignore` already has tracked edits. Review them separately from `proposed/gitignore.txt`. A nested `.github` exists under the draft tree intentionally. Moving those files to the root changes their effect.
- `examples/apps/tickets/` and `research/scenarios/proposals/scripted/tickets-rename-memo/` contain new source, a lock and control plans. The plans belong with runner regression coverage and must stay outside evaluated-agent inputs. Avoid collecting ignored app environment files with the source.
- Root and agent `AGENTS.md` contain broad existing edits alongside test-command cleanup. Review the pending `docs/agents/` and `research/history/` additions with their owner. The histories carry internal context and need an explicit public-snapshot decision. Preserve the frozen dataset and demo evidence.
