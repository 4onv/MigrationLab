# Traces and evals

## See what the agents did

```bash
uv run python scripts/export/export_traces.py              # local page: runs/traces/index.html
uv run python scripts/export/export_traces.py --langfuse   # also send finished reviews to Langfuse
```

Both read the saved run folders, so reviews do not have to run with tracing on. The page shows what
goes wrong, solo against swarm, and for each review a timeline; choose a call to read its prompt,
thinking and reply. In Langfuse each review is one trace, named `case / design`, with the tags
`scenario:`, `topology:`, `verdict:` and `counted` or `not-counted`, and the scores below.

`--langfuse` sends prompts, replies and thinking to the project in `.env`. Local paths are replaced,
and it stops if your user name, host name or a key is still in the text. The page and the scores are
a viewer. The runner alone decides PASS or FAIL. `not-counted.json` lists the reviews that crashed or
were stopped because of us, with the reason.

## Scores on every review

| Score | Question |
|---|---|
| `passed` | Did the runner pass the final plan? |
| `first_plan_passed` | Did the first executed plan pass? |
| `plans_run` | How many plans did the runner execute? |
| `usable_first_replies` | How often was the first reply a usable plan? |
| `clean_first_plans` | How often was a first-round plan clean in the dry run, before any fix? |
| `dry_run_missed` | How many executed plans looked clean in the dry run and then failed? |
| `ran_out_of_tokens`, `server_faults` | Replies cut off, and calls lost to the server |
| `total_tokens`, `minutes` | Cost |

A score that the saved files cannot answer is left out. Call times are rebuilt from the file times
and the length of each call, so they are close, not exact.

## Evals: one call instead of a whole review

`cases.jsonl` holds the exact prompts of moments that went wrong in strict reviews, of four kinds:
the first plan, the retry after an unusable reply, the fix after a dry run problem, and the new plan
after a failed run.

```bash
MIGPROTO_DRY_RUN_FACTS=1 MIGPROTO_DRY_RUN_RACE=1 MIGPROTO_LLM_THINKING_BUDGET=8192 \
  uv run python scripts/evaluation/run_evals.py run --out runs/evals/<name>.jsonl --repeat 2
```

It needs `MIGPROTO_LLM_BASE_URL`, `_MODEL` and `_API_KEY`, and the local database. A reply counts as
clean when it keeps the plan rules and its dry run finds no problem. That is less than the runner
checks, so clean does not mean PASS.

Limits: these are development cases, cut from the cases we tune on. The prompts are frozen, so they
compare models, serving and sampling, not new prompt wording. Whether they predict the result of a
whole review is not known yet.

## First baseline (2026-12-26)

Every case once, `qwen3.8-27b`, thinking limit 8,192, with the race and all SQL errors in the dry run.
7 of 33 replies gave a plan with a clean dry run. One reply per case is a rough starting point: repeat
the cases before calling a small change an improvement.

| Case kind | merge-duplicates | move-columns | rename-note |
|---|---|---|---|
| First plan | 0 of 1 | 0 of 1 | 0 of 1 |
| Unusable reply | 0 of 4 | 0 of 4 | 3 of 4 |
| Dry run problem | 0 of 4 | 2 of 4 | 1 of 1 |
| Failed run | 1 of 3 | 0 of 4 | 0 of 2 |

The grades are in `runs/evals/20261226-baseline.jsonl` (local, not in git). This run did not save the
replies, so the one clean merge-duplicates plan could not be run through the full checks. The tool
saves them now.
