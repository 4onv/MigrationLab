# Running MigrationLab

Run every command from the repository root. To look at recorded runs only, use the [replay in the README](../../README.md#try-it-without-a-gpu).

## Before you start

You need Linux, `uv` and Docker with Compose. Saleor also needs `git` and `libmagic`.

| Port | Used by |
|---|---|
| 55432 | PostgreSQL |
| 56379 | Valkey (Saleor only) |
| 8001, 8002 | Old and new app |

```bash
unset UV_PROJECT_ENVIRONMENT   # otherwise uv can install into another project's environment
uv sync --locked
```

Run one command at a time. The services, seed databases and app ports are shared between checkouts, but the lock covers only one. PostgreSQL keeps its data in memory, so stopping it discards **every** database in it, including the Saleor seed.

## Tickets

Tickets is a tiny Django app in [`apps/tickets/`](../../apps/tickets). Its one scenario renames `memo` to `internal_memo`.

Set up once. Tickets has its own environment, and the first line leaves an existing one alone:

```bash
test -x apps/tickets/.venv/bin/python || uv venv --python 3.12 apps/tickets/.venv
uv pip install --python apps/tickets/.venv/bin/python -r apps/tickets/requirements.lock
docker compose up -d --wait db
```

Run the staged plan:

```bash
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync migproto staged \
  --scenario tickets-rename-memo \
  --plan proposals/scripted/tickets-rename-memo/staged.json \
  --tests proposals/scripted/tickets-rename-memo/tester.json \
  --provenance scripted
```

It should exit 0. Replace `staged.json` with `immediate.json` to see the old app break; that run should exit 1.

Report a success as **"Runner PASS, no second judge"**, because this project wrote the app, plans and checks. Tickets does not accept model reviews, strict checks, `--rows`, `--seed` or `--keep-db`. [More about Tickets](../release/v0.1.0/adapters.md#tickets-the-second-application).

## Saleor

`bash scripts/quickstart.sh` does the whole setup and runs two prepared plans: the first should fail and the revised one should pass. It has not yet been tested on a clean machine. Read [what it changes](../release/v0.1.0/quickstart.md#what-it-changes) first.

To run the steps yourself:

```bash
uv run migproto setup                       # once: services, Saleor source and both versions
uv run migproto baseline --skip-pytest      # once: test data; with setup, about 10 minutes
```

Then replay the two plans an agent wrote in the [walkthrough](walkthrough.md):

```bash
PLANS=examples/agent-repair-move-columns
uv run migproto staged --scenario move-columns --strict \
    --plan $PLANS/plan-a1-saleor-customer-profile.json      # FAIL: the old app cannot delete a customer
uv run migproto staged --scenario move-columns --strict \
    --plan $PLANS/plan-a2-saleor-customer-profile.json      # PASS: the repaired plan
```

Each took 75 to 90 seconds on our machine. Two more commands need no model:

```bash
uv run migproto unsafe                           # the rename that breaks the old app
uv run migproto agent-loop --proposals scripted  # the whole loop with prepared plans: FAIL, then PASS
```

A runner pass is only the first of two judges. [Saleor's own tests](../saleor-judge/README.md) run separately, and a Saleor plan counts as passed only if both pass.

## With a model

Model reviews work only with Saleor and need the setup above. The model client uses the OpenAI-compatible chat API. Set the endpoint and model name for your server:

```bash
export MIGPROTO_LLM_BASE_URL=http://127.0.0.1:8000/v1
export MIGPROTO_LLM_MODEL=qwen3.8-27b             # the name your server uses
export MIGPROTO_LLM_THINKING_BUDGET=8192          # leave out if your server does not support it
# export MIGPROTO_LLM_API_KEY=...                 # if your server needs one; never commit it
uv run migproto agent-loop --proposals llm --topology solo --scenario rename-note
```

- **Always pass `--topology solo`.** The command's own default is still the older `roles`.
- **`.env` is not loaded for you.** [`.env.example`](../../.env.example) lists every setting. Replace or delete each `<placeholder>` before sourcing a copy. Its reasoning parser value is from the Nemotron setup.
- **Langfuse tracing is off unless its keys are set.** When on, it sends prompts and replies to that service.

See [review settings](../../migproto/agents/AGENTS.md), and [serving Qwen on NC State ARC](serving-arc.md) for the maintainer's GPU setup.

## Results of a run

Each command writes `runs/<timestamp>-<command>/`, which Git ignores. It holds `events.jsonl`, `summary.json` and, depending on the command, plans, SQL, server logs and agent transcripts.

| Exit code | Meaning |
|---|---|
| 0 | `PASS` or `REPRODUCED` |
| 1 | `FAIL` or `INCOMPLETE` |
| 2 | `ERROR`, or another run holds the lock |

`uv run migproto ui` shows your own runs next to the examples at http://127.0.0.1:8765/. Unlike the replay script, it can start reviews. See the [UI guide](ui.md).

## Tests

```bash
uv run --no-sync pytest -q --tier cpu   # no Docker, database or Saleor
uv run pytest                           # everything; needs all services and saved local runs
```

A missing prerequisite stops the run and is named. See [test tiers](../release/v0.1.0/tiers.md).

## Host a read-only copy

[`render.yaml`](../../render.yaml) is a [Render](https://render.com) Blueprint for the replay UI. The Blueprint is configured to serve the committed examples and the archive with `--read-only`, which disables starting reviews. The archive, `demo/runs.tar.xz`, holds 227 Nemotron reviews and 28 batch records from October 2026, without model transcripts, trace links or server logs. Check the [publication decisions](../decisions/publication.md) before deploying it.
