# Phase 5 — Paired pilot of solo recovery and diagnostic probes

Status: Pre-run protocol, 2026-12-27 (America/Los_Angeles). No reviews have started.

## Question and fixed design

Does the combined recovery/probe package yield more joint passes or better diagnosis than current
full-history solo within the same budget? Eight reviews are fixed in advance: two replicates of
arms A and B on each development scenario, `move-columns` and `merge-duplicates`. All share one
Qwen3.8-27B-FP8 server on ARC with vLLM 0.27.1; record exact revision, quantization, allocation,
endpoint and serving flags from the actual serving record. No other models, training or Brev.

Both arms use full solo history and ordinary validation-retry history. A explicitly disables all
four settings below. B enables only these four differences:

- `MIGPROTO_SOLO_REPAIR_FALLBACK=1`
- `MIGPROTO_DRY_RUN_CONTRACT_WRITES=1`
- `MIGPROTO_DRY_RUN_CUSTOMER_EVENTS=1`
- `MIGPROTO_DRY_RUN_MOVE_LOCKS=1`

Every review has 110,000 total tokens, five model calls, one revision, two dry-run repairs and
2,100 seconds; 8,192 thinking tokens and 16,384 maximum completion tokens, including advance
reservation. The eight-review token ceiling is 880,000, including every repair/retry. There are no
additional Qwen generation requests, unmetered generation prerequisites or replacement reviews.
Schema profiles, repeat notices, state goal, stage-ID repair, dry-run facts/races/all-errors and
strict 100,000-row runner checks are common. At most one large runner executes at a time. External
tracing is disabled. Sampling is common and recorded; default temperature 1.0 and top-p 0.95.

Launch order is balanced in two four-review blocks, three seconds apart, workers 1–8:

| Launch | Arm | Scenario | Replicate |
|---|---|---|---|
| 1 | A | move-columns | 1 |
| 2 | B | merge-duplicates | 1 |
| 3 | B | move-columns | 1 |
| 4 | A | merge-duplicates | 1 |
| 5 | B | move-columns | 2 |
| 6 | A | merge-duplicates | 2 |
| 7 | A | move-columns | 2 |
| 8 | B | merge-duplicates | 2 |

Application ports, Redis databases and execution locks are distinct for all workers. Verify actual
local eight-worker safety, shared-template behavior and resources before launch. If prerequisites
require lower concurrency, record and approve that change before any review; do not adapt based on
review outcomes. The launch deadline must leave the allocated review budget within serving time.

## Outcomes and decision

The primary result is joint PASS per scenario: the project's strict runner and Saleor's separate
judge both pass. Run Saleor only on strict runner passes and report both outcomes. The scenarios
and runner checks are project-authored; Saleor tests do not replace data-preservation checks.
Record every attempt, including failures before a successful final attempt, and all infrastructure
errors. Preserve raw logs, plans, refused checks and exceptions without overwriting earlier files.

Secondary results: reviews reaching runner execution; INCOMPLETE separately from FAIL, refused and
error outcomes; prompt, cached-subset, completion and total tokens; model-call latency and wall time;
reply validity, dry-run results, executed attempts, fallback opportunities/use and each probe's
opportunity, result or inconclusive reason. Cached tokens remain included in prompts and totals.
A diagnostic improvement is distinct from a correct solution or efficiency improvement. Shared
server contention means latency is not per-review dedicated GPU time.

Missing run scope, usage or judge results remain unknown; do not infer a pass or impute token
savings. No discretionary review reruns, extra samples or budget changes; budgeted validation retries and
revisions remain part of the fixed controller. Failures caused by infrastructure
remain listed and are not silently replaced. No pass-rate significance or formal benefit claim
follows from two replicates on development cases or from this bundled intervention.

Keep defaults unchanged. Improved joint passes with no observed scenario regression are a signal
for a larger confirmatory experiment, not evidence to change defaults. Improved diagnosis alone
supports separate diagnostic work. Record the exact dirty-worktree source hashes, driver/settings,
connection-file hashes without keys, allocation and all raw evidence in a new ignored pilot folder.
