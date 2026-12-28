# AGENTS.md: agent layer (migproto/agents)

Adds to the root `AGENTS.md`, which holds the rules on evidence, compute, hidden answers and the 33B limit. Read its "Current direction" section and the [adaptive migration review decision](../../research/decisions/adaptive-migration-review.md) before changing agent behavior. They separate what exists from what is proposed. Update the [implementation tracker](../../research/decisions/adaptive-migration-review.md#implementation-tracker) in the same change as the behavior or evidence it describes.

## Rules for this folder

- **The runner decides.** Run plans only through `migproto.runner_api`. Never set, soften or reinterpret a verdict here. A clean dry run is not a pass.
- **Keep answers out of prompts,** search results and feedback. `tests/agents/prompts/test_prompt_isolation.py` tests this.
- **Every model call goes through the review's budget** (`client/budget.py`), including repair and selector calls.
- **Keep comparisons fair.** Put new behaviour behind a setting that is off by default, record it in the run configuration in `loop.py`, and change one thing at a time. Give every arm the same settings, except those that apply to only one topology.
- **Extend `loop.py`,** the only controller.
- **Do not silently revert recorded decisions:** history compaction, invalid revisions as `FAIL`, old-version search, `parallel` and revising from the best attempt are in `research/decisions/single-history.md`; `swarm` and `solo` are in `research/decisions/swarm.md`.

## Where things are

`loop.py` runs a review and calls the rest. Imports go one way: `client` ← `prompts` ← `topologies` ← `repair` ← `loop.py`.

| Folder | Holds |
|---|---|
| `client/` | Model client, other providers, review budget, tracing |
| `prompts/` | Review request, scenario facts, role prompts and reply schemas |
| `topologies/` | Side-effect-free parts of `single`, `solo` and `swarm`. `roles` is in `prompts/roles.py`; `parallel` is in `loop.py` |
| `repair/` | One-statement retry, changed-stage repair and the failure lookup |

## Topologies

| `--topology` | What runs |
|---|---|
| `solo` | one agent, one continuing conversation; the baseline to beat |
| `swarm` | several planners at once, dry-run every plan, execute one per round, share a trail between rounds |
| `roles` | investigator, planner and tester in sequence |
| `single` | the same sequence in one agent, with compacted history |
| `parallel` | three planners per round, each with its own context; valid plans are executed one after another until one passes |

- `solo` and `swarm` need a live model and always use the dry run. `parallel` never does.
- Only `parallel` and `swarm` make model calls in parallel within a review.
- Roles share no chat history. The controller passes JSON artifacts between them, and all use the same served model.
- The default budget is 1 revision, 10 model calls, 40,000 tokens and 600 s. `scripts/arc/run_batch.py` sets larger limits.

## Settings

Off unless noted. The top of `loop.py` and `research/decisions/swarm.md` list the rest.

**Model calls**

- `MIGPROTO_LLM_THINKING_BUDGET`: thinking tokens per call.
- `MIGPROTO_LLM_MAX_COMPLETION_TOKENS`: output limit per call. Turns on token reservation before each call, shared across planners, so the vLLM server must support chat `/tokenize`. It must cover both reasoning and JSON (for example 16384 with an 8192 thinking limit). Leave it unset to reproduce earlier accounting.
- `MIGPROTO_LLM_COMPACT_RETRIES=1`: a retry sees only the original request and the latest invalid reply and error.
- `MIGPROTO_SOLO_SQL_RETRY=1`: reserves no extra calls. One existing validation retry in solo's opening or dry-run repair request can replace one invalid SQL statement. The full assembled plan must pass validation before preflight.

**What agents see**

- `MIGPROTO_SCHEMA_PROFILE=1`, `MIGPROTO_STATE_GOAL=1`: the table profile, and the stated goal.
- `MIGPROTO_STRICT=1`, `MIGPROTO_STRICT_ROWS` (default 100000): also judge by the case's strict checks (rename cases, `move-columns`, `merge-duplicates`; others are refused) and tell agents those rules. Feedback says which rule broke, never the expected answer. `MIGPROTO_LARGE_RUNS=2` lets two such runs share the database.

**Dry run**

- `MIGPROTO_PREFLIGHT=1`: turns it on for `roles` and `single`.
- `MIGPROTO_DRY_RUN_FACTS=1`: also tests the runner's stated rules. `_RACE` and `_CONTRACT_WRITES` need it.
- `MIGPROTO_DRY_RUN_ALL_ERRORS=1`: after the first SQL error, tries every later statement once and reports those errors too.
- `MIGPROTO_DRY_RUN_RACE=1`: edits one customer, deletes one and drops the connection once during the copy stage.
- `MIGPROTO_DRY_RUN_MOVE_LOCKS=1`: with `_FACTS`, checks one move-columns copy/customer-edit lock interleaving on a separate disposable clone. Only observed deadlocks add an advisory flag.
- `MIGPROTO_DRY_RUN_CUSTOMER_EVENTS=1`: with `_FACTS`, checks a rolled-back customer-created event after each successful merge-duplicates SQL stage. Advisory only.
- `MIGPROTO_DRY_RUN_DIAGNOSE=1`: the first SQL error also says which stage creates a missing relation, and, when merge-duplicates hits a duplicate email, how many same-email groups each stage left. States facts, never a fix.
- `MIGPROTO_DRY_RUN_CONTRACT_WRITES=1`: advisory new-app writes after move-columns contract stages, once the old app has retired.
- `MIGPROTO_DRY_RUN_FIXES` (default 1): repair calls per plan per round. Zero disables the solo dry run and swarm repairs.

**Solo and swarm**

- `MIGPROTO_SOLO_COMPACT=1`: rebuilds the conversation from the original request, the best and latest executed plans with feedback, and the current draft.
- `MIGPROTO_SOLO_REPAIR_FALLBACK=1`: if the call or token limit blocks an optional repair, runs the round's latest dry-run draft, then ends the review (`research/decisions/solo-repair-budget.md`).
- `MIGPROTO_SOLO_FAILURE_CONTEXT=1`: experimental, `solo` only, not benchmarked. Keep it off in both Phase 9 arms.
  - **Eligibility:** a dry-run repair is still allowed, a SQL stage failed, PostgreSQL named one `public` table, and the budget has at least two model calls and an estimated two calls' worth of tokens left. Otherwise the ordinary repair runs. The token figure is only an estimate (average prompt so far plus the output limit) and reserves nothing; the review's call, token and time limits are what is enforced.
  - **Snapshot:** taken at the first SQL error, before `_ALL_ERRORS` probes. Covers only that table's primary, unique and foreign keys and its indexes, at most 12 of each and 4 KB. No rows, expressions, predicates, trigger bodies or incoming keys. Earlier committed statements may show. Advisory, never a verdict.
  - **Tool:** one fixed lookup per repair; the model cannot choose the SQL or the table. A lookup costs one extra model call from the same review budget. The offer and the follow-up share one ordinary allowance (three calls, at most one of them a SQL retry), so a repair with a lookup makes at most four calls. Later requests do not see the offer or the result.
  - **Refused follow-up:** if the call or token limit blocks the call after a lookup, the latest draft runs only with `MIGPROTO_SOLO_REPAIR_FALLBACK=1` (Phase 3) and only if that draft passed its pre-checks. Otherwise the review ends `INCOMPLETE`.
  - **Metrics:** `valid_proposal_rate` stays valid plans over all model calls, so a lookup lowers it. `evals.py` reports `context_lookups` separately (unknown when the setting is off) and counts a lookup that never got a follow-up reply as an unusable first reply.
- `MIGPROTO_SWARM_V2=1`, `MIGPROTO_SWARM_SIZE` (default 6): swarm version 2, and its number of planners.
- `MIGPROTO_SWARM_GROW=1` (needs version 2): starts with one planner and adds two only when its fixed plan still has a known problem, which needs `MIGPROTO_DRY_RUN_FIXES=2` or more.

## Tests

```bash
uv run pytest -q --tier=cpu tests/agents        # no model, Docker or Postgres needed
uv run migproto agent-loop --proposals scripted # end to end, no model, needs Docker
```

Run both, plus the full suite, before merging a change to the loop.

## Tracing (optional)

Off unless `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set. When on, prompts, replies and reasoning go to Langfuse Cloud, so leave it off for content that must stay local. Set `LANGFUSE_TRACING_ENVIRONMENT` to keep test traces apart from measurements. Traces are never evidence, and a tracing failure never fails a review.
