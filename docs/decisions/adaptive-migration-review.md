# Adaptive migration review under constrained inference budgets

Status: accepted research direction. Experiments are proposed.

## Implementation tracker

Last reviewed 2026-12-28 at `9905e40` with portability changes overlaid. See the [portability verification](#portability-verification-2026-12-28) for current results and the [reorganization check](#reorganization-verification-2026-12-28) and [release preparation note](#release-preparation-note-2026-12-27) for earlier runs.

"Mocked" means scripted model replies. "Local DB" means a real disposable PostgreSQL. "Live" means recorded reviews with a served model. The experiment flags named in the table are off by default. Other `MIGPROTO_` settings have their own defaults.

**Prior local verification (earlier session, not part of this documentation review).** Reported from the lead's execution records; no full log was kept. The full suite passed 829 tests before the final shared retry allowance refinements and was not recorded again after them. The final targeted run passed 345 tests with real PostgreSQL, including `tests/agents`, evals, `tests/migrations/test_failure_context.py` and `tests/migrations/test_dry_run_diagnose.py`. Scripted smoke run `20261227-141757-agent-loop-scripted` failed 9 checks on attempt 1 and passed on attempt 2, by project checks only.

| Part | State | Evidence so far | Next unresolved step |
|---|---|---|---|
| Runner-gated `solo` baseline | Built, default choice. Plans run through [`execute_plan`](../../migproto/runner_api.py). Since 2026-12-27 a failed `sqlmigrate` [stops the deploy as an error](../release/v0.1.0/adapters.md#limits), tested offline only | Live, both judges passed 5 of 5 on [rename](swarm.md#trial-on-the-rename-case-with-the-strict-checks-2026-12-25) and [move-columns](swarm.md#trial-on-the-move-columns-case-with-the-strict-checks-2026-12-25). Runner passed 0 of 10 on [merge-duplicates](swarm.md#results-of-both-merge-duplicates-trials-2026-12-26). The later [Phase 5 pilot](phase5-solo-pilot.md#pilot-results-2026-12-27) had 3 of 4 joint passes on move and 0 of 4 on merge across both arms | Solve merge-duplicates |
| Original `swarm` and `roles` | Built. These use fixed roles or planner counts and predate selective specialists | Live, `swarm` version 2 matched `solo` on rename and move at 7 to 8 times the tokens. Versions 2 and 3 passed 0 of 15 on merge. On Nemotron, [`roles` and `single` tied](../research/results.md#configuration-k-results-done-0800) at 11 of 18 matched outcomes. No multi-agent advantage established | Compare with `solo` at matched budgets on a case that separates them |
| Budget recovery for `solo`, [Phase 3](solo-repair-budget.md) | Built, `MIGPROTO_SOLO_REPAIR_FALLBACK=1`. If the call or token limit refuses an optional repair, the latest eligible draft runs once | [Mocked replay](solo-repair-budget.md#results-2026-12-26) handed 2 of 3 drafts to the runner. Both then failed the strict runner. Live in [Phase 5](phase5-solo-pilot.md#dry-run-results-and-diagnostic-opportunities), used in 2 merge reviews and both plans failed. That pilot bundled it with the three probes below, so its own effect is unknown | Compare reviews with and without it |
| Bounded dry-run probes: [stale trigger](solo-repair-budget.md#results-2026-12-26) (Phase 3), [customer events](customer-event-probe.md) (4A), [lock ordering](move-lock-probe.md) (4B) | Built, advisory. `MIGPROTO_DRY_RUN_CONTRACT_WRITES=1`, `MIGPROTO_DRY_RUN_CUSTOMER_EVENTS=1` and `MIGPROTO_DRY_RUN_MOVE_LOCKS=1`, each with `MIGPROTO_DRY_RUN_FACTS=1` | Local DB, each flagged its one saved bad control. The stale-trigger and event good controls had no such flag. The lock good control was inconclusive because its copy never waited. Live in the bundled [Phase 5](phase5-solo-pilot.md#dry-run-results-and-diagnostic-opportunities) pilot, none reported its target failure, and failed backfills left later merge stages unprobed. No evidence that they caused the difference in passes | Measure each separately if new evidence warrants it |
| Scoped dry-run diagnosis, [Phase 8 and 8.1](phase8-dry-run-diagnosis.md#phase-81-follow-up) | Built, `MIGPROTO_DRY_RUN_DIAGNOSE=1`. For a missing relation, reports matching CREATE text, with execution and dependency unverified. For a duplicate customer email in merge-duplicates, reports the number of groups sharing `lower(email)` at each stage. Neither identifies a cause. Count queries are read-only with a one-second limit | [Local DB tests](../../tests/migrations/test_dry_run_diagnose.py). No live reviews, so its effect on repairs is unknown | Measure separately from the SQL retry |
| Fixed one-statement SQL retry, [Phase 6](phase6-solo-sql-retry.md) | Built, `MIGPROTO_SOLO_SQL_RETRY=1`. The [controller](../../migproto/agents/sql_retry.py) picks the one failing statement, so the scope is fixed. Syntax errors only | [Mocked tests](../../tests/agents/test_solo_sql_retry.py) and offline replay with two hand-written repairs. Both plans then [failed their local dry runs](phase6-solo-sql-retry.md#local-advisory-dry-runs) on other SQL errors. No live reviews | Phase 9 |
| On-demand failure metadata for `solo` | Experimental, `MIGPROTO_SOLO_FAILURE_CONTEXT=1`. One optional [lookup](../../migproto/agents/context_tool.py) per eligible dry-run repair | [Mocked controller tests](../../tests/agents/test_solo_failure_context.py) and [local DB snapshot tests](../../tests/migrations/test_failure_context.py). No live reviews, so its effect is unknown | A separate matched comparison after Phase 9 |
| Broader context tools | Proposed. Application references, foreign keys from other tables and stage-level profiles cannot be requested | None | Choose the next tool from recorded unanswered questions |
| Adaptive repair scope (statement, stage, architecture) | Proposed. No planner-declared scope or controller check of it exists | None for adaptive scope. An earlier test of [changed-stage repairs](swarm.md#partial-fixes-tested-and-not-used-2026-12-26), run outside the review loop on 8 saved broken plans with a served model and dry runs, showed no gain. The review loop does not use it | Define the scope declaration and frozen-content check |
| Selective specialists | Proposed. The earlier [specialist proposal](swarm-specialists.md) is also unbuilt | None | Wait for the context and repair results |
| Phase 9 paired comparison | [Preregistered 2026-12-27](phase9-fixed-draft-pairs.md). Full-plan retry against `MIGPROTO_SOLO_SQL_RETRY=1` on four fixed Phase 5 drafts, eight reviews, with diagnosis and failure context off in both arms. The [driver](../../scripts/arc/phase9.py) checks deployment, services and OS lock contention before using a cell. The [scorer](../../scripts/score_phase9.py) requires the live record for every review and blocks advancement after an in-flight cutoff | [Portability recheck](#portability-verification-2026-12-28) reached the expected first retry for all eight cells offline. The [earlier offline check](phase9-fixed-draft-pairs.md#offline-verification-2026-12-27) verified that the scorer rejects frozen-only folders. 132 earlier driver, SQL retry and scorer tests passed, including a synthetic pair through the live command and scorer with fake services. The [local input check](#phase-9-local-input-check-2026-12-27) rebuilt all eight openings from the measured schema profile and code search. The Phase 5 response schema remains unknown, and a live precheck with real services remains unverified | Recheck the approved revision and obtain GPU approval before the first live comparison |
| Support for other databases | **Next standing goal.** Proposed. Only PostgreSQL works. `DatabaseAdapter` covers two operations, [running guarded SQL and listing columns](../release/v0.1.0/adapters.md) | None on any other database | Follow the [to-do list](#to-do-support-other-databases) |
| Held-out generalization | Deferred to [Phase 10](phase7-10-handoff.md#phase-10--decide-whether-to-generalize) | No held-out results recorded | Meet the Phase 9 criteria first |
| Strong reference model | Unrun. An October comparison was [planned and not run](../research/results.md#configuration-kb-not-run-0820) | None | Fix the model, cases and budget, then get approval |
| Fine-tuning | Deferred | None | Revisit if held-out results justify it |

### To do: support other databases

Standing goal set by Harsha on 2026-12-28. The aim is a runner that does not depend on one database vendor, built with outside contributors. Nothing below has started. Work in this order, because contributors need a stable interface and a clear test for "done".

- [ ] **Choose the license** before accepting outside code. Settle [`pglast`](../release/v0.1.0/licensing-options.md) as part of it: it parses only PostgreSQL, so SQL parsing must become replaceable anyway.
- [ ] **State the goal in the README** and ask for help with it.
- [ ] **Widen the database interface**, with PostgreSQL still passing every test. Cover creating and dropping run databases, seeding, column details, connection errors, SQL parsing and the safety guards.
- [ ] **Let each database declare what it supports**, such as undoing schema changes in a transaction. Report anything unsupported as "not checked", never as a pass.
- [ ] **Write one shared test suite** that every database adapter must pass, including known-good and known-bad plans.
- [ ] **Prove it with MySQL on the Tickets app.** Most MySQL schema changes cannot be rolled back in a transaction, so it tests the interface properly.
- [ ] **Open one contributor issue per further database**, such as MariaDB, SQL Server and Oracle, each with the shared suite as its acceptance test.

Saleor, the strict checks, the dry run and the agents stay on PostgreSQL until this works. Changes to `migproto/**/*.py` alter the Phase 9 code digest, so repeat its offline check afterwards.

### Phase 9 local input check, 2026-12-27

No model, cluster or live mode was used. The script and its hash-only result are in `runs/phase9-local-20261227/` (local, not in git).

- **Inputs.** For each of the 8 cells, the real `solo` controller measured the schema profile on a disposable local clone and searched the local old-version code. Profile, search hits and opening messages all equal the saved Phase 5 ones. The driver's replay accepted each opening request and stopped at the expected first retry. The code digest at that time was `bc46f5ae…`, matching the earlier offline report. The code has changed since, so that report no longer applies: see the [later recheck](#release-preparation-note-2026-12-27).
- **Environment.** `uv.lock` has SHA-256 `50f4506d5553d329b3b5402fd4f5a0033f5c927f64a3fa7fc4b1f5e181842133`, as in Phase 5. The full serial suite passed 953 tests, none skipped.
- **Compared with `c318001`, by file hash.** The SQL guard (`db.py`), plan validation (`plans.py`), scenarios, strict rules, `solo.py` and `request.py` have the Phase 5 bytes. `profile.py` has the bytes Phase 5 ran, which already included one uncommitted removal of an unused constant. In `roles.py` only `solo_plan` changed: undoing that edit gives the recorded Phase 5 hash, so `plan_schema` is unchanged.
- **By review of the current source only.** `facts.py`, `llm.py`, `loop.py` and `budget.py` have changed, and their old text was not compared. The recorded sampling settings and the messages match Phase 5. The old response schema and request bytes were not saved, so their equality is inferred.
- **Not covered.** The server's token count, the live precheck and any later change to the seed database or search code. This says nothing about either arm.

### Release preparation note, 2026-12-27

No live model results were added. Test counts are as reported from the release work and were not rerun for this note. Publication is [on hold](publication.md).

- **Providers.** `MIGPROTO_LLM_PROVIDER` is an opt-in setting for [other model providers](../release/v0.1.0/providers.md). 58 mocked tests passed. The default is still vLLM, with unchanged requests.
- **Runner and replay.** The staged runner now calls PostgreSQL and Django through [adapters](../release/v0.1.0/adapters.md), and a failed `sqlmigrate` stops the deploy. Finished runs can be saved in a [portable replay format](../release/v0.1.0/replay.md). 75 focused tests passed. Replay shows the recorded `app_id`, unknown on older runs. Runs of another application stay out of Saleor scores and comparisons, tested offline with [synthetic records](../../tests/memory/test_app_identity.py) only.
- **Second application.** The bundled tickets application runs through the same `execute_plan` path, for `staged` plans only. On real PostgreSQL its correct plan passed and its four bad plans failed their intended checks ([results](../release/v0.1.0/adapters.md#tickets-the-second-application)). Runner PASS, no second judge. Agents do not use it.
- **Earlier Tickets tree, before plan-ID validation fixes.** 1,246 CPU, 184 integration and 5 local tests passed. The scripted Saleor run `20261227-225951-agent-loop-scripted` failed attempt 1 and passed attempt 2, by project checks only.
- **Scripted run.** In `20261227-192734-agent-loop-scripted`, attempt 1 had 21 passes, 8 failures and 1 refusal, and attempt 2 passed all 34 checks. These are this project's own checks. Saleor's tests, the second judge, were not run.
- **Earlier Phase 9 offline recheck.** In `runs/phase9-offline-v010-01/` (local, not in git), 8 of 8 cells reached the expected first retry with nothing sent, at code digest `7206bec7ba06e5d01bd4797975d16cc5f3a0f662468faf0f224398d6cc80634e`. Two of the four saved drafts, used in four cells, have no pinned reply hash. The Phase 5 response schema is still unknown. The live comparison has not run and needs renewed approval from Harsha.

- **Final CPU verification.** A fresh checkout at `b1747e9` with uncommitted working changes overlaid passed 1,326 CPU tests (1,267 unit, 59 replay), with 189 deselected (184 integration, 5 local) and zero skips in 31.94 s. It used the offline lock and had no `vendor/`, `runs/` or `.claude/`. Collection totaled 1,515. Ruff 0.14.0 passed the draft CI rules. The entire integration suite was not rerun on this snapshot. See [tier evidence](../release/v0.1.0/tiers.md#evidence).
- **Final Saleor scripted check.** The default `rename-note` run `20261227-234630-agent-loop-scripted` exited 0 in 56.041 s. The first attempt recorded 21 passes, 8 failures and 1 refusal at contract. The revised attempt passed all 34 project-authored runner checks. Saleor's own tests, the second judge, were not run.
- **Plan IDs and final Tickets check.** The runner validates IDs before plan artifact writes, reports null for an invalid ID on refusal and uses bounded ASCII database labels. Staged CLI run `20261227-234558-staged/a1` in a temporary checkout passed 43 of 43 project-authored Tickets checks, with every mandatory type exercised. It used isolated offline-locked dependencies and existing local PostgreSQL. No new run databases or app ports remained. All nine focused Tickets tests passed in 27.20 s with zero skips or errors, including database and port cleanup. This project wrote the app and checks. Runner PASS, no second judge. [Source hashes and scope](../release/v0.1.0/adapters.md#isolated-staged-cli-check)
- **Pre-reorganization Phase 9 offline verification.** `runs/phase9-offline-posttickets-02` reached the expected first retry in all eight cells with no live model calls, at code digest `201472a27ba2d69d37be60df9f1e0c883c48b3c5d604e2fa360ac4028e3c0593`. Four cells have pinned reply hashes and four do not. The Phase 5 response schema remains unknown. Verify the approved revision again and obtain approval before any live run.

### Reorganization verification, 2026-12-28

At `d4c8c9d` plus unstaged changes, 46 test modules moved. All 1,515 collected test IDs and tier selections matched after accounting for the path moves. The tier checker passed 18 of 18 cases. AST and executable shell comparisons confirmed that source reference edits affected only comments and docstrings. Earlier test execution counts describe their original snapshots.

Phase 9 offline run `runs/phase9-offline-structure-01` reached the expected first retry for all eight cells without services, at source SHA-256 `da5ebaa33da15ee1304170608c1b5956aebcb4e3d685ce177e46c6ff507477d2`. Four cells have pinned reply hashes, four do not, and the Phase 5 response schema remains unknown. The approved revision still needs a recheck and there is no live run approval.

**After the reorganization was committed (`b38f0ca`, then numbered `598b0cb`), 2026-12-28.** All 184 integration, 1,326 CPU and 5 local tests passed from their new paths, with zero skips. The scripted Saleor run `20261228-001701-agent-loop-scripted` failed attempt 1 and passed attempt 2, by project checks only; Saleor's tests were not run. The Phase 9 offline check passed 8 of 8 in `runs/phase9-offline-598b0cb` (local, not in git), at code digest `da5ebaa33da15ee1304170608c1b5956aebcb4e3d685ce177e46c6ff507477d2`. The limits above still apply, and a live run still needs approval.

### Portability verification, 2026-12-28

- The [Phase 9 lock probe](../../migproto/lock.py) tries the existing OS lock through a separate handle and releases it immediately on success. It creates no file and leaves owner metadata untouched. A missing lock file or an unlocked stale record counts as idle. Contention counts as busy, including transient contention with another probe. Unexpected lock or I/O errors fail the precheck closed.
- Offline run `runs/phase9-offline-portability-01` reached the expected first retry for all eight cells with zero model or service calls. All four A/B pairs had matching fingerprints at code SHA-256 `3e9e47d4d4975ff2bc5f1625fabd2990ac8a118a703f144b12c4d9fef97a23b4`. Two historical reply pins matched across four cells. The other two drafts have no historical pin, and the Phase 5 response schema remains unknown. The live comparison remains unrun and requires new approval.
- A clean Linux snapshot of `9905e40` with the tracked changes and three new code and test files, without local data, used offline locked sync, CPython 3.12.9, uv 0.9.26 and `PYTHONUTF8=1`. All 1,350 CPU tests passed in 36.23 s with zero skips (1,280 unit and 70 replay). The 189 deselected tests comprised 184 integration and 5 local tests. The portable selection passed 116 of 116 on Linux, and CLI replay showed five fixtures and shut down cleanly on SIGINT. The tier checker passed 18 of 18 cases and Ruff passed. macOS, Windows and WSL2 remain unverified. [Tier counts](../release/v0.1.0/tiers.md#tiers)
- The full local Linux suite passed all 1,539 tests with zero skips. Scripted `rename-note` run `20261228-102512-agent-loop-scripted` had eight failed checks and one refused contract check on attempt 1. Attempt 2 passed all 34 project-runner checks. The separate Saleor regression judge was not run.

### Limits of the failure metadata lookup

- **Scope.** It needs a failed SQL stage where PostgreSQL names one `public` table. The model cannot choose the table or the SQL. The [snapshot](../../migproto/failure_context.py) holds that table's primary, unique and foreign keys and its indexes, up to 12 of each and 4 KB. Rows, expressions, predicates, trigger bodies and incoming keys are left out.
- **Timing.** It is captured at the first SQL error, before the `MIGPROTO_DRY_RUN_ALL_ERRORS` probes. Earlier committed statements may show in it.
- **Budget.** A lookup adds one model call from the same review budget. The follow-up keeps only the repair's remaining retries. The check before the offer is an estimate and reserves nothing, so the follow-up can still be refused.
- **Provenance.** The log records the attempt, plan, stage and snapshot path, and the snapshot carries a plan hash. The snapshot names no application version or database. It is advisory and never a runner check or verdict.

## Research question

Can execution-guided agents with adaptive context acquisition and repair strategies perform reliable database migrations under constrained inference budgets?

Keep `solo` as the default and the small-model baseline. The original hypothesis that several small-model agents could outperform one small-model agent and a single strong reference model remains open. Count every model, including inactive experts and auxiliary models, against the 33B total parameter limit for small-model systems. Report the strong reference separately. See [model inventory](../research/model-inventory.md).

## Broad reasoning freedom, narrow execution authority

An agent can submit a plan directly or request context as questions arise. In this design, the runner owns typed, read-only tools for schema and constraint metadata, relevant application references, and bounded aggregate profiles. Use allowlisted inputs and capped fields and results. Each response identifies the run, attempt, stage or step, application version and database or schema state where available. Mark missing scope and unresolved facts as unknown. Record tool requests, responses and provenance, and keep evidence distinct from agent inferences. Claims cite observation IDs when based on runner checks. Meter model calls, tokens, time and tool use within the review budget.

For example, after a unique violation during a backfill, the agent could ask which columns or expressions belong to the actual constraint, whether its index has a predicate, and which foreign keys or application operations depend on those fields. If it needs more evidence, it could request an aggregate collision profile for the relevant stage and schema. The agent uses those facts to decide whether the backfill, its ordering or the design needs repair. The tool supplies facts without a hardcoded interpretation of the error.

Tool responses exclude user rows, reference plans, held-out cases, expected answers and second-judge results. Agents propose SQL in candidate plans. Tool calls confer no authority to execute arbitrary SQL or override validation, mandatory checks, the retirement gate or either judge. All plans go through `runner_api.execute_plan`. Preflight remains advisory. Only the runner creates executed check observations and its verdict.

## Adaptive repair and selective specialists

Let the planner justify the smallest adequate repair scope, from one statement to a stage to the plan architecture, and widen it when evidence shows a local fix is inadequate. The controller applies the edit deterministically, verifies that all portions outside the declared scope are unchanged and revalidates the complete assembled plan. Its execution uses the existing checks and judging path.

Give a lead planner the allowed plan and evidence state. Invoke a database, application compatibility or reliability specialist only when a specific unresolved question warrants it. Specialists share scoped evidence and claims with the lead, and their calls count against the same review budget.

## Experiment sequence

Address the [Phase 8 diagnostic limitations](phase8-dry-run-diagnosis.md#limitations) first. Local prototyping can proceed in parallel while preserving the fixed Phase 9 settings. Use opt-in settings and record them per run.

1. Measure the current full-history `solo` baseline.
2. Preregister the paired [Phase 9](phase7-10-handoff.md#phase-9--measure-one-live-change) comparison of full-plan retry and fixed one-statement SQL retry. Hold diagnosis and all other settings constant. Prespecify validity and token outcomes for the saved syntax failures and record both judge outcomes where available.
3. Isolate on-demand context and adaptive repair in separate comparisons against matched controls before testing them together.
4. Compare selective specialists with the matched solo configuration. Include the original swarm comparison where it tests the multi-agent hypothesis.
5. Evaluate a strong reference on the same cases under explicit budgets and report it separately.

Control budgets and settings within comparisons. Test generalization on held-out cases after the development gates. Measure joint correctness from the project-authored runner and Saleor's separate judge, reporting both outcomes and all attempts. Track tokens, costs, model and tool calls, latency, invalid replies, regressions and recovery. Report results within the tested conditions. Defer fine-tuning until the evidence justifies it. This direction establishes no performance result.
