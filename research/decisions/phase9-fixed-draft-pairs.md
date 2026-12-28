# Phase 9: one-statement SQL retry against full-plan retry on four fixed drafts

Status: preregistered design, written before generation. The replay passed its
[offline check](#offline-verification-2026-12-27). Live results are pending.

Date: 2026-12-27. Clarified the same day, still before any generation: how a time limit is read, what
the driver checks before it uses a cell, and which driver records the scorer requires. The drafts,
arms, budgets, outcomes and the four advancement conditions did not change.

No Phase 9 review has run. GPU work needs Harsha's explicit approval first.

## Question

When a complete opening plan has exactly one SQL syntax error, does asking for that one statement
repair the plan more often, and with fewer tokens, than asking for the whole plan again?

## Drafts

The four drafts are the known eligible ones from the
[Phase 6 replay of saved replies](phase6-solo-sql-retry.md#eligibility-in-saved-replies). Each is
the first reply of `planner-1` in a Phase 5 run. They were chosen because they are eligible, so
they say nothing about how often this error occurs.

| Draft | Source run | Scenario | Recorded tokens (prompt + completion) | Historical latency | Launch order |
|---|---|---|---:|---:|---|
| 1 | `20261227-003848-agent-loop-llm` | merge-duplicates | 16,419 (3,819 + 12,600) | 276.2 s | A, B |
| 2 | `20261227-003854-agent-loop-llm` | merge-duplicates | 15,346 (3,819 + 11,527) | 258.0 s | B, A |
| 3 | `20261227-003851-agent-loop-llm` | move-columns | 13,482 (3,780 + 9,702) | 226.0 s | B, A |
| 4 | `20261227-003900-agent-loop-llm` | merge-duplicates | 14,660 (3,819 + 10,841) | 244.1 s | A, B |

- The second reply of `20261227-003900` was also eligible. It is excluded because it belongs to the
  same request as draft 4.
- Drafts 3 and 4 come from Phase 5 arm B. Its extra settings act after the opening request, so they
  did not affect these replies.

## Arms and launch

Eight reviews: each draft runs once in arm A and once in arm B. The launch order is
A1 B1, B2 A2, B3 A3, A4 B4.

- **A:** the Phase 5 full-history `solo` baseline, `MIGPROTO_SOLO_SQL_RETRY=0`.
- **B:** the same, with `MIGPROTO_SOLO_SQL_RETRY=1`. This is the only difference.

Both arms receive the recorded opening messages and the recorded first reply, then continue live.
Arm A is a new control. The Phase 5 continuations are not used as controls, because two of the
drafts continued under other settings and all of them are single past samples.

The switch stays on for the whole B review, so it can also act in a later dry-run repair. The
primary outcomes cover the opening request only.

There are no replacement runs, extra samples or changes after the first launch. A review that fails
or never starts stays in the results as it is.

## Fixed settings

| Setting | Value in both arms |
|---|---|
| Model | `Qwen/Qwen3.8-27B-FP8@c3a462cc3d38cf351f3b26cbd763469eeb74ef81`, served as `qwen3.8-27b` |
| Server | vLLM 0.27.1 with the [Phase 5 serving flags](phase5-solo-pilot.md#reproducibility-and-scope), one server shared by all eight reviews |
| Sampling | temperature 1.0, top-p 0.95, reasoning on, nonempty content enforced |
| Per call | 8,192 thinking tokens, 16,384 completion tokens, 600 s timeout |
| Per review | 5 model calls, 110,000 total tokens, 2,100 s, 1 revision |
| Dry-run repairs | at most 2 per round (`MIGPROTO_DRY_RUN_FIXES=2`) |
| Strict checks | on, 100,000 rows, one large runner at a time (`MIGPROTO_LARGE_RUNS=1`) |
| On | schema profile, state goal, repeat notice, stage-ID repair, dry-run facts, race and all-errors |
| Off | `MIGPROTO_SOLO_COMPACT`, `MIGPROTO_LLM_COMPACT_RETRIES`, `MIGPROTO_SOLO_REPAIR_FALLBACK`, `MIGPROTO_DRY_RUN_CONTRACT_WRITES`, `MIGPROTO_DRY_RUN_CUSTOMER_EVENTS`, `MIGPROTO_DRY_RUN_MOVE_LOCKS`, `MIGPROTO_DRY_RUN_DIAGNOSE`, `MIGPROTO_SOLO_FAILURE_CONTEXT`, external tracing |

**The frozen reply is charged.** It uses one of the five calls and its full recorded usage counts
towards the 110,000 tokens. The 2,100 s start when the new review starts, so the historical latency
is reported separately and never added.

**Ceilings.** All eight reviews together: 40 calls and 880,000 tokens, including 119,814 tokens for
the frozen replies charged twice. That leaves at most 32 new calls and 760,186 new tokens.
The opening request has at most two retries after the frozen reply.

## Before launch

1. Get approval for the GPU time and follow `docs/guides/serving-arc.md`.
2. Run the offline check in a new folder and review it. Any later change to `migproto/` or the driver
   needs a new one.
3. Fix the Slurm job ID and the most reviews to run at once. Both must be the same for all eight.
4. Run each cell's precheck, then the cell, in the fixed order:

   ```bash
   uv run --offline --no-sync python scripts/arc/phase9.py live --n 1 \
     --endpoint http://127.0.0.1:<port>/v1 --serving-dir <dir> \
     --approved runs/phase9-offline-20261227-02 \
     --allocation <job id> --concurrency <1-8> --check-only
   ```

   Without `--check-only`, the same command repeats the precheck and then runs the review.

**Precheck or used cell.** A failed precheck prints `REFUSED: precheck of <cell> failed, nothing was
started`. The cell is still free, so fix the cause and try again. Once the driver prints `CELL USED`,
that cell can never start again, whatever happens next.

The precheck generates nothing and writes only the cell's lock file. It requires:

- **Deployment:** `serving.env` equals the Phase 5 settings, including every server flag and the
  server's own `--port 8000`. GPU, driver and CUDA may differ, but GPU and driver must be recorded.
- **Code:** the draft, schema and code match the approved offline report.
- **Batch:** the cell's lock is free and stays held. Earlier cells were all used, in order, with the
  same code, protocol text, serving settings, allocation and concurrency. Fewer reviews are running
  than the configured limit.
- **Machine:** the app ports are free, the cache answers and the seed database exists (one read-only
  query). Each check has a 5-second timeout.
- **Server:** `/models` lists the model, and `/tokenize` counts the saved opening as Phase 5 did. Both
  use the endpoint key, a 5-second timeout and no redirects. Errors never show the key.

The driver then saves this protocol, the driver, the scorer and all source hashes in
`runs/phase9-live/<cell>/`. Its `replay.json` records the job ID, concurrency, start and finish
times, and settings without the key, including `MIGPROTO_LARGE_RUNS`. **Do not edit this file or
the code between the first and last launch:** the next precheck would refuse.

## Offline verification, 2026-12-27

This checks the replay and the scorer only. No model, server or database was contacted, and there is
no result for either arm. The design and advancement rule above and below are unchanged.

```bash
uv run --offline --no-sync pytest -q tests/agents/test_phase9.py \
  tests/agents/repair/test_solo_sql_retry.py tests/evaluation/test_score_phase9.py   # 132 passed, none skipped
uv run --offline --no-sync python scripts/arc/phase9.py offline --out runs/phase9-offline-20261227-02
```

Use a new folder name to repeat it. An earlier check, `runs/phase9-offline-20261227-01`, also passed 8
of 8, but the driver has changed since, so it can no longer approve a live cell.

All 8 cells passed. In each, the real `solo` controller sent the recorded opening request, received
the saved reply, rejected it with the recorded error, and built the expected first retry. The driver
stopped it there. All 8 have the code digest `bc46f5ae…`. Each cell's `replay.json` is under
`runs/phase9-offline-20261227-02/` (local, not in git).

| Cell | Frozen tokens charged | Retry built, not sent |
|---|---:|---|
| `01-A-003848` | 16,419 | full plan |
| `02-B-003848` | 16,419 | one statement |
| `03-B-003854` | 15,346 | one statement |
| `04-A-003854` | 15,346 | full plan |
| `05-B-003851` | 13,482 | one statement |
| `06-A-003851` | 13,482 | full plan |
| `07-A-003900` | 14,660 | full plan |
| `08-B-003900` | 14,660 | one statement |

**Driver output against the scorer**

- **Settings, reply and tokens:** the scorer accepts the driver's recorded settings, budget and frozen
  reply in all 8 cells.
- **Frozen-only folders:** the scorer blocks all 8. They are marked offline and have no new call, so
  their validity and opening tokens stay unknown. A test checks this on the real drafts.
- **One full pair with fake services:** a test records a synthetic source, checks it offline, runs
  cells 1 and 2 through the real `live` command and scores them. Settings, client, controller,
  replay and records are the real code. The model server, profile, dry run, runner, database and cache
  are fakes, and any other connection made from Python fails the test. The scorer finds no problem in
  the pair and blocks only because the other three drafts are missing. This tests the wiring and says
  nothing about either arm.
- **Time:** the replayed reply is recorded at a few milliseconds. The scorer leaves it out of opening
  seconds and reports the Phase 5 latency separately. Review wall and model time also exclude it.
- **Whole-review tokens** include the frozen reply. The cached count includes its 2,448 cached prompt
  tokens from Phase 5. Do not divide these totals by the review's model time.
- **Run IDs:** offline IDs repeat across cells, because each cell has its own folder and several start
  in the same second. Name offline cells by folder. Live reviews share `runs/`, so their IDs are unique.

**Not verified**

- **Response schema.** Phase 5 did not record it, and `roles.py`, `facts.py` and `llm.py` in
  `migproto/agents/` have changed since. Review those changes before approving the offline report.
- **Two reply hashes.** Phase 6 recorded hashes only for `003848` and `003854`. The replies of `003851`
  (`ddd9c334…`) and `003900` (`50386149…`) were checked only against their local run files.
- **Server and machine.** The opening prompt was not counted by a server. The GPU and driver in the
  offline reports are copied from Phase 5, and the schema profile is the saved one.
- **Real services.** The precheck has never contacted a real server, database or cache. The real dry
  run and strict runner were not run in this check.
- **Prompt drift.** The precheck does not rebuild the search results or measure the schema profile,
  because a profile needs a database copy. If either differs from Phase 5, the driver refuses the
  opening request, and the cell is already used.
- **The job ID** is what the operator typed. Nothing checks it against Slurm.
- **Large runs, one at a time.** The scorer checks the recorded setting, not the actual timing.
- **Cost.** The scorer reports tokens and time, not money or GPU hours.

## Primary outcomes

The unit is the draft, so n = 4. Both outcomes concern the opening request only.

1. **Immediate repair yield.** A draft is repaired if the opening request, including its remaining
   retries, ends with a plan that passes the schema, every hard check and every pre-check. The
   controller also accepts a last reply that only misses an advisory pre-check. That counts as not
   repaired.
2. **Opening-repair tokens.** All prompt and completion tokens spent after the frozen reply within
   the opening request, including every failed retry. Cached prompt tokens are included. Dry-run
   repairs and later attempts are excluded.

## Advancement rule

Phase 9 advances only if all of these hold:

1. All four pairs are complete and fully metered, with no infrastructure faults in any of the eight
   reviews.
2. No draft that A repaired is unrepaired in B.
3. B repairs at least one draft that A did not.
4. The median paired difference in opening-repair tokens, B minus A, is below zero.

If condition 1 fails, the decision is **blocked**: the comparison is incomplete and says neither
yes nor no. If any other condition fails, the decision is **do not advance**.

How condition 1 is read:

- **Complete** means that the opening request ended with an accepted plan or used both retries. If a
  limit stopped it earlier, its lower token count is not a saving and the pair has no difference.
- An infrastructure fault is a request that failed or timed out, a call without usage, a crashed
  review, or missing or contradictory records. It counts anywhere in the review and blocks the
  decision. It is never scored as a result for either arm.
- **Any request cut off in flight is a fault, even when the review's own 2,100 s limit cut it off.**
  This includes token counts, which leave no transcript entry, so the driver records them.
- **A limit that stops the review between requests is not a fault.** After a complete opening, running
  out of calls, tokens or time before the next request is an ordinary `INCOMPLETE` outcome. So is a
  complete, metered reply that arrives just past the time limit.
- A review that ends in `ERROR` after three invalid opening replies is a valid negative result.

## What is reported

- **Per pair:** both arms' validity, retries, cutoffs at the completion limit, errors and tokens, the
  difference, and any draft that B lost.
- **Per full review, separately:** the project runner's verdict and every attempt with its failed
  checks, Saleor's separate judge on each strict pass, the joint result, dry runs, SQL syntax failures
  and one-statement retries used, calls, prompt, cached, completion and total tokens, wall and model
  time, stop reasons, and all reply errors.

The project wrote the scenarios and runner checks. They are not Saleor's tests, and a plan counts as
passed only if both judges pass. The full-review results do not enter the advancement rule.

## Limits

- Four selected drafts, three of them from one scenario, with one sample per arm. This is a research
  signal only. It cannot establish a pass rate, a general saving or a reason to change defaults.
- A syntactically valid statement can still be wrong. Repair yield is not migration correctness.
- Latency on a shared server is not dedicated GPU time per review.
- Advancing permits planning the next experiment. It does not approve a GPU run.

## Scoring

`scripts/evaluation/score_phase9.py` reads saved review folders. It uses no model, database or network. Name
each source, A and B run explicitly, and write `-` for a review that has no run folder:

```bash
uv run python scripts/evaluation/score_phase9.py \
  --pair runs/20261227-003848-agent-loop-llm runs/<A1> runs/<B1> \
  --pair runs/20261227-003854-agent-loop-llm runs/<A2> runs/<B2> \
  --pair runs/20261227-003851-agent-loop-llm runs/<A3> runs/<B3> \
  --pair runs/20261227-003900-agent-loop-llm runs/<A4> runs/<B4> \
  --cells runs/phase9-live --saleor <saleor.jsonl>

uv run pytest -q tests/evaluation/test_score_phase9.py
```

`--cells` is the driver's folder (this is the default). `--saleor` takes the output of `scripts/evaluation/saleor_judge.py`. Without it, Saleor's result for a strict
pass is unknown. The script prints JSON and exits with 0 for advance, 1 for do not advance, and 2 for
blocked or bad arguments.

For developers:

- It refuses a Phase 5 source as a live review, a draft or review given twice, and any other source.
- It compares the first reply with the source, replays the accepted plan through the current
  validator, and in arm B through the current one-statement retry code. It therefore blocks unless
  the current code is the code that ran the reviews.
- It checks the recorded settings, arm, scenario and token totals. Any mismatch blocks the decision
  but stays in the report.
- **Driver record, per review.** It blocks unless the cell's `replay.json` is live, was never refused,
  has no request faults, and names this cell, arm, source and run. The reply, messages, transcript,
  request, schema and code hashes must equal the ones it derives itself. The run must contain exactly
  one matching `frozen_opening` event. The driver's calls must be one replayed reply followed by fresh
  calls, each matching a recorded reply by messages and usage.
- **Driver records, across all eight.** It blocks on mixed code, protocol text, serving settings,
  allocation or concurrency, on another launch order, and on more overlapping reviews than configured.
- It only notes a different endpoint, GPU or driver, configuration times out of order, or a scorer
  changed after launch.
- The report contains plan IDs and SQL errors. Never show it to evaluated agents.
