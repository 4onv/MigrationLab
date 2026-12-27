# AGENTS.md: agent layer (migproto/agents)

Adds to the root `AGENTS.md` and never overrides it. The rules on evidence, compute, answers that must stay hidden from agents, and the 33B limit are there. Paths below are relative to this folder unless they start with `docs/`, `tests/`, `runs/`, `scripts/` or `migproto/`.

## Rules for this folder

- **Agents propose, the runner decides.** Run plans only through `migproto.runner_api`. Never set, soften or reinterpret a verdict here.
- **A dry run is not a verdict.** A clean one is not a pass.
- **Keep answers out of prompts:** no scripted solutions, expected verdicts, reference patches or `examples/` outcomes, in prompts, search results or feedback. `tests/agents/test_prompt_isolation.py` tests prompt isolation.
- **Every model call goes through the review's budget** (`budget.py`), including repair and selector calls.
- **Keep comparisons fair.** Put a new behaviour behind a setting that is off by default, record it in the run configuration in `loop.py`, and change one thing at a time. Give every arm the same setting unless it can only apply to one topology.
- **Extend `loop.py`.** Do not add a second controller.

## Files

| File | Responsibility | Owner |
|---|---|---|
| `llm.py` | OpenAI-compatible chat client (plain `requests`, JSON replies) | Mahek |
| `roles.py` | prompts and calls for the investigator, planner, tester, `solo` planner and swarm selector. `gather_hits` search tool, investigator scoring | Mahek |
| `loop.py` | controller for every topology: plan, optional dry run, execute, revise within the budget. `controller.py` re-exports `run_review` | Mahek |
| `request.py`, `budget.py`, `facts.py`, `tracing.py` | review request and default budget; shared call, token and time budget; per-scenario prompt facts and plan pre-checks; optional Langfuse traces | Mahek |
| `solo.py` | one agent, one continuing conversation | Harsha |
| `single.py` | one agent that replays the multi-agent call sequence | Avritti |
| `swarm.py` | swarm planner focuses, merging, ranking and the shared trail (`docs/decisions/swarm.md`) | Harsha |

## Topologies

The table of topologies is in the root file. Roles do not share chat history or communicate directly. The controller passes explicit JSON artifacts between isolated role calls. One shared vLLM endpoint serves the same checkpoint for every role and topology. Only `parallel` and `swarm` make model calls in parallel within a review; do not claim that for `roles`, `single` or `solo`.

A `roles` review runs sequentially because every step consumes the previous step's artifact:

```text
review request
  -> investigator findings
  -> planner plan
  -> tester proposals
  -> deterministic runner observations
  -> tester evidence summary
  -> optional planner revision, then tester and runner again, until PASS or the budget ends
  -> deterministic runner verdict
```

Design decisions that other agents must not silently revert (single-agent history compaction, invalid revisions as FAIL, scenario old-version search, `parallel`, revising from the best attempt) are recorded in `docs/decisions/single-history.md`. Those for `swarm` and `solo`, with their fairness and comparison rules, are in `docs/decisions/swarm.md`.

## Settings

Main opt-in review settings, off unless set (`docs/decisions/swarm.md` and the top of `loop.py` list the rest, a few of which are on by default). Give every arm of a comparison the same ones, except those that only apply to the swarm:

- `MIGPROTO_LLM_THINKING_BUDGET`: thinking tokens per call
- `MIGPROTO_SCHEMA_PROFILE=1`, `MIGPROTO_STATE_GOAL=1`: give agents the table profile, and the stated goal
- `MIGPROTO_PREFLIGHT=1`, `MIGPROTO_DRY_RUN_FACTS=1`: dry run for `roles` and `single`, and the dry-run version that tests the runner's stated rules
- `MIGPROTO_DRY_RUN_ALL_ERRORS=1`: after the first SQL error, the dry run tries every later statement once and reports those errors too
- `MIGPROTO_DRY_RUN_RACE=1` (needs the facts): the dry run also edits one customer, deletes one and drops the connection once while the copy stage runs (`migproto/dry_race.py`)
- `MIGPROTO_DRY_RUN_MOVE_LOCKS=1`: with `_FACTS`, checks one move-columns copy/customer-edit lock interleaving on a separate disposable clone. Only observed deadlocks add an advisory flag.
- `MIGPROTO_DRY_RUN_CUSTOMER_EVENTS=1`: with `_FACTS`, checks a rolled-back customer-created event after each successful merge-duplicates SQL stage. Advisory only.
- `MIGPROTO_DRY_RUN_DIAGNOSE=1`: the first SQL error also says which stage creates a missing relation, and, when merge-duplicates hits a duplicate email, how many same-email groups each stage left. States facts, never a fix.
- `MIGPROTO_DRY_RUN_CONTRACT_WRITES=1` (needs the facts) adds advisory new-app write probes after successful move-columns contract stages when the old app has retired. Give every comparison arm the same setting.
- `MIGPROTO_DRY_RUN_FIXES` (default 1) limits repair calls per plan per round. At positive limits `solo` and `swarm` version 2 dry-run each successful repair, including the last. Zero disables solo preflight and swarm repairs. The runner decides the verdict.
- `MIGPROTO_SOLO_REPAIR_FALLBACK=1` lets solo execute the latest prechecked, dry-run draft of the current round if the call or token limit blocks an optional repair before generation and time remains. The review ends after that runner execution.
- `MIGPROTO_SOLO_SQL_RETRY=1`: reserves no extra calls. One existing validation retry in solo's opening or dry-run repair request can replace one invalid SQL statement. The full assembled plan must pass validation before preflight.
- `MIGPROTO_SOLO_COMPACT=1` rebuilds the solo conversation from the original request, best and latest executed plans with their feedback, and the current draft for dry-run repairs. Each transcript records the retained attempts and draft ID under `history_compaction`.
- `MIGPROTO_LLM_COMPACT_RETRIES=1` limits validation retries across topologies to the original request and the most recent invalid response and error. For a truncated reply it asks for a shorter complete answer and omits the partial text. Both settings default to off. See the offline replay in `docs/decisions/swarm.md`.
- Set `MIGPROTO_LLM_MAX_COMPLETION_TOKENS` to a positive per-call output limit to enable advance token reservation in the review client. For example, `16384` leaves room for both reasoning and JSON with an 8192 thinking limit. Requires the same vLLM server to support chat `/tokenize` and `max_completion_tokens`. The client counts each prompt including retries, shares the review budget across planners, and shortens the output allowance when needed. Tokenization failures stop that request. Unmetered calls retain their entire reservation separately from reported usage. Leave unset to reproduce the earlier post-response accounting. Compare arms with the same setting.
- `MIGPROTO_STRICT=1`, `MIGPROTO_STRICT_ROWS` (default 100000): also judge plans by the strict checks of the case (the rename cases, `move-columns` and `merge-duplicates`; other scenarios are refused) and tell the agents those rules (`strict.for_scenario(...).rules`). Agents see which rule broke and what happened, never the expected answers (`strict.feedback`). `MIGPROTO_LARGE_RUNS=2` lets two such runs share the database
- `MIGPROTO_SWARM_V2=1`, `MIGPROTO_SWARM_SIZE`: swarm version 2, and the number of planners (default 6)
- `MIGPROTO_SWARM_GROW=1`: swarm version 3 (with version 2). One planner first, two more only when its fixed plan still has a known problem; after a failed run, two repairs and one fresh plan

## Tests

```bash
uv run pytest -q tests/agents                   # no model needed
uv run migproto agent-loop --proposals scripted # end to end, no model, needs Docker
```

Run both before merging a change to the loop, plus the full suite.

## Tracing (optional)

`tracing.py` can send each live review to Langfuse Cloud as a viewer for prompts and replies. It is off unless `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set in the process environment (`.env` is not auto-loaded; see `.env.example`). `LANGFUSE_BASE_URL` selects the region. Set `LANGFUSE_TRACING_ENVIRONMENT` (for example `dev` for tests, something else for measurement batches) so test traces can be filtered out.

- **What is sent:** one trace per review (`session_id` = run ID, name `review <topology>`). It holds one generation per model request, named after the role (input messages as sent, reply, reasoning, token usage, latency; `ERROR` level for invalid replies, `WARNING` when a valid reply exhausted the budget) and one span per runner attempt (the runner's verdict and failed check names). Trace metadata records topology, model, thinking budget, reasoning flag, `max_revisions` and `request_id`. Tags are `source:`, `topology:` and `verdict:<PASS|FAIL|INCOMPLETE|ERROR|EXCEPTION>`. Prompts, replies and reasoning leave the machine, so do not enable tracing for content that must stay local.
- **Run link:** `runs/<run_id>/agents/trace.json` stores the trace ID and URL. `summary.json` is unchanged.
- **Evidence:** traces are a viewer. They never decide anything and are not evidence. `events.jsonl` and `summary.json` from `RunLog` remain the record, and only the runner produces checks. A tracing failure (bad key, network) is logged and never fails a review.
- **Tests:** `tests/agents/conftest.py` clears `LANGFUSE_*` so the suite never sends traces; tracing tests use the real SDK with an in-memory exporter.

## Integration points

Mahek owns the agent-side integration points: review request to controller, controller to role prompts, OpenAI-compatible client to vLLM, structured model response to schema validation, runner evidence back to the revision loop, and agent telemetry to `RunLog`. Harsha owns plan execution and verdicts; Avritti owns persisted evidence queries and UI. Cross-owner interface changes require a handoff note and owner review.
