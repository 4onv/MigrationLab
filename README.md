# MigrationLab

**Find out whether a database change will break your running app, before your customers do.**

An AI agent writes a step-by-step migration plan. MigrationLab then runs that plan with the old
and the new version of a real shop app live on one test database, and sends any failure back to
the agent to repair. The agent proposes. Only the test runner decides pass or fail.

[![Demo: attempt 1 of a recorded review, where the old app fails to delete a customer](docs/demo/poster.png)](docs/demo/migrationlab-demo.mp4)

**[Watch the 3-minute demo](docs/demo/migrationlab-demo.mp4)** (captions, no sound): a migration
fails, the agent reads the evidence, and the repaired plan passes. Every result shown comes from
[recorded runs](examples/README.md). [Narration script](docs/demo/README.md).

## The problem

Most online services are updated without closing. New servers start while old ones still serve
customers, so for a while **two versions of the app share one database**. A change that suits the
new version can break the old one. Ordinary tests miss this because they run one version at a
time.

We reproduced it with [Saleor](https://github.com/saleor/saleor), an open-source shop. We renamed
one column in the customer table. The 110 Saleor account tests we ran all passed, and the
migration reported success. The old app could then no longer read, save or create a customer.

| What goes wrong | What a customer could notice | What we recorded |
|---|---|---|
| The old app asks for a column that was renamed | Pages that need their account show errors | Read, save and create all failed ([`unsafe-rename`](examples/unsafe-rename)) |
| A new rule blocks something the old app does | They cannot delete their account | 147 of 3,187 background requests failed ([`agent-repair-move-columns`](examples/agent-repair-move-columns)) |
| Old and new copies of the data drift apart | A saved change disappears | The new app did not see what the old app saved ([`scripted-sync-failure`](examples/scripted-sync-failure)) |
| Old columns are removed too early | Errors, and data that must be restored from a backup | The runner refuses this step ([`live-ordering-revision`](examples/live-ordering-revision)) |

The middle column is our reading of what each failure would mean in a live shop. We have not
measured customer or revenue impact in production.

**Who it is for:** teams that change a relational database while their app stays online.

## How it works

A staged plan makes the change in steps that both versions can live with: **expand** (add the new
structure), **backfill** (copy the data and keep both places in step), **deploy** the new app,
**retire** the old one, then **contract** (remove the old structure).

![Architecture: an agent proposes a staged plan; a dry run on a separate database copy gives advice; the runner executes the plan with the old and new app on one shared throwaway database and decides; failed checks return to the agent; passing plans go to Saleor's own tests; every attempt is recorded](docs/images/architecture-current.svg)

Only the model runs on the GPU. Everything else runs on the local machine. Saleor's own tests
run after a review ends, and the agents never see their results.

**The research question:** can several small-model agents, 33B parameters in total or less, beat a
single strong LLM at this? It is still open. So far a single small-model agent has done as well
as several, for far fewer tokens, and no large model has been run for comparison.

The model is Qwen3.8-27B-FP8 (27.8B parameters, counted from the checkpoint).

**Ways to organise the agents** (the runner, scenarios and model stay the same):

| Topology | How it works | Role now |
|---|---|---|
| `solo` | One agent in one continuing conversation | Recommended, and the baseline to beat |
| `swarm` | Several planners at once; code merges, dry-runs and ranks their plans | The multi-agent design being tested |
| `roles`, `single`, `parallel` | Investigator, planner and tester; one agent doing those steps; three planners per round | Earlier designs |

| Layer | Stack |
|---|---|
| Agents | Python 3.12, plain `requests` OpenAI-compatible client, JSON-schema-validated replies, optional Langfuse tracing (viewer only) |
| Inference | vLLM 0.27.1, Qwen3.8-27B-FP8, `qwen3` reasoning parser, prefix caching, thinking limit per call, draft tokens from the model's own MTP layer; `scripts/arc/` |
| Runner | Django `manage.py` per app version, uvicorn servers, psycopg 3, Postgres 15, Valkey; SQL guard limited to `127.0.0.1` databases named `migproto_run_*` |
| Target app | [Saleor](https://github.com/saleor/saleor) pinned at `0c0e2697`; each scenario's old/new versions are patches in `patches/` |
| Evidence and UI | SQLite evidence store, stdlib HTTP server, vanilla JS |
| Evaluation | Saleor's own tests as a second judge ([docs/saleor-judge.md](docs/saleor-judge.md)); NeMo Gym 0.7.0 resources server (`gym/`) |

## Try it without a GPU

**1. Look at the evidence** (about a minute; needs only [`uv`](https://docs.astral.sh/uv/)):

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked   # once; may download packages
./scripts/replay_examples.sh                     # Ctrl+C stops it; --port N picks another port
```

Open http://127.0.0.1:8765/#/run/agent-repair-move-columns to see both attempts, what broke and
what the agent changed. This replays the five recorded runs in [`examples/`](examples/README.md);
it does not execute a migration. It ignores your own `runs/` and `data/`, never calls a model, and
deletes its temporary evidence store when it stops. A
[read-only copy](https://migrationlab.onrender.com) is hosted online; it currently has only the
earlier Nemotron runs.

![Dashboard: what broke in attempt 1, with the recorded database error for each failed check](docs/images/ui-diagnosis.png)

**2. Reproduce the failure and the repair yourself.** This runs the two plans the agent wrote,
against real Saleor servers and Postgres on your machine. It needs Linux, Docker, `git`, `uv`,
`libmagic`, and free ports 55432, 56379, 8001 and 8002.

```bash
uv run migproto setup                       # once: Postgres, Valkey, both Saleor versions
uv run migproto baseline --skip-pytest      # once: test data; with setup, about 10 minutes

PLANS=examples/agent-repair-move-columns
uv run migproto staged --scenario move-columns --strict \
    --plan $PLANS/plan-a1-saleor-customer-profile.json      # FAIL: the old app cannot delete a customer
uv run migproto staged --scenario move-columns --strict \
    --plan $PLANS/plan-a2-saleor-customer-profile.json      # PASS: the repaired plan
```

Each plan takes 75 to 90 seconds. We repeated both on 2026-12-27: the first failed the same four
checks as in the recorded review, and the second passed all 67. (The recorded review ran 65; this
command adds two more by default.) The number of background requests varies a little each time.

**3. Other commands that need no model:**

```bash
uv run migproto unsafe                           # the rename that breaks the old app
uv run migproto agent-loop --proposals scripted  # the whole loop with prepared plans: FAIL, then PASS
uv run pytest                                    # all tests
```

## Example: one review from start to finish

This is a recorded review (run `20261227-003839`, 2026-12-27), including its failed attempt.

**The change:** move two columns, `note` and `language_code`, out of the customer table
(`account_user`) into a new table (`account_customerprofile`). The old app only knows the old
columns and the new app only knows the new table.

**The setup:** one agent (`solo`) running Qwen3.8-27B-FP8. The database held 100,000 added
synthetic customers.

| Time | Step | Result |
|---|---|---|
| 0 s | Search the old app's code and profile the table | 57 code matches |
| 0–217 s | Model call 1: write a plan | Dry run: SQL error, a column does not exist |
| 217–465 s | Model call 2: fix it | Dry run: the SQL runs, but a foreign key blocks creating customers |
| 465–638 s | Model call 3: fix it | Dry run: the foreign key still stops the old app deleting a customer. No dry-run fixes left, so the plan goes to the runner |
| 638–711 s | **Attempt 1** on the runner | **FAIL**: the old app could not delete customers, so the runner refused to drop the old columns |
| 711–788 s | Model call 4: revise from that evidence | Dry run: no problems |
| 788–922 s | **Attempt 2** on the runner | **PASS**: all 65 checks |

The fix was to remove the foreign key from the new table:

```diff
- user_id integer PRIMARY KEY REFERENCES account_user (id)
+ user_id integer PRIMARY KEY
```

The trade-off is that the database itself no longer prevents a profile row without a customer.
The review used 4 model calls and 65,661 tokens.

### The old app keeps running while the new table is built

A plan is tested in two places:

1. **Dry run, on a separate copy of the database.** No app is connected. It finds SQL errors and
   likely conflicts early, and never decides the result.
2. **Runner, on a fresh throwaway database with the old app running.** The new table is created
   and filled in the same database the old app is using, as in a real rolling deploy. Database
   triggers keep the old columns and the new table in step.

Attempt 2, in seconds from its start on the runner (not to scale):

```text
                    7 s      8-25 s      25 s       26-50 s      50-73 s     73 s     75 s
                    create   copy        sync new   start new    rollback    stop     drop old
                    table    old rows    to old     app, test    test        old app  columns
                    |        |           |          |            |           |        |
Old app   ===================================================================X
New table           [created, then filled and kept in sync ==================================>
New app                                             [starts ====  stop/start ================>
```

- **The old app's code was not changed.** It ran from before the table was created until it was
  retired, and handled 3,053 background reads and writes in that time. None failed.
- **The new app joined it** and handled 434 background requests. While both ran, the runner
  checked that each version could read what the other wrote, created or deleted.
- **No tracked write was lost**, out of 10,184 customers that the background requests could
  change, even though the copy was cut off once on purpose and run again.
- **The old columns were dropped only after the old app had stopped.** The runner refuses to do
  it earlier.

In attempt 1 the same background requests exposed the defect: 147 of them failed.

**What this shows, and what it doesn't.** The runner's checks were written in this project.
Saleor's own account tests, a separate judge, also passed on the final plan with no new failures
(1,095 tests for the old version, 1,106 for the new). This is one review of one scenario on one
machine, not a pass rate or a zero-downtime guarantee. The second review with the same scenario
and settings used up its model calls before it reached the runner. On a harder scenario,
merging duplicate customers, no review has passed yet. All reviews from this batch are in
[docs/decisions/phase5-solo-pilot.md](docs/decisions/phase5-solo-pilot.md).

## Results so far (Qwen3.8-27B, December 2026)

A plan counts as passed only if both the project's runner and Saleor's own tests pass it.

- **On the two easier cases, one agent matched six.** Five reviews per design, 100,000 synthetic
  customers, both judges:

| Scenario | Design | Passed | Passed on the first executed plan | Mean tokens | Median minutes |
|---|---|---|---|---|---|
| Rename a column | `solo` | 5 of 5 | 5 of 5 | 17,319 | 5.1 |
| Rename a column | `swarm`, 6 planners | 5 of 5 | 4 of 5 | 131,519 | 15.6 |
| Move columns to a new table | `solo` | 5 of 5 | 3 of 5 | 53,179 | 15.9 |
| Move columns to a new table | `swarm`, 6 planners | 5 of 5 | 1 of 5 | 390,055 | 48.4 |

- **With a smaller budget, `solo` is less reliable.** In two later pilots (5 model calls and
  110,000 tokens per review, varying settings) it passed 5 of 7 move-columns reviews.
- **The hard case is unsolved.** Merging customers whose emails differ only in capitals: 0 of 25
  counted reviews passed, with `solo` or either swarm version. The 7 merge reviews in
  those two pilots did not pass either.
- **What this means.** The easy cases are too easy and the hard one too hard to rank the designs
  on quality. The swarm used about 7 times the tokens and showed no advantage. Reviews
  lost to our own bugs are not counted, and the times are rough because reviews shared a GPU.

Sources, with excluded reviews and later corrections:
[docs/decisions/swarm.md](docs/decisions/swarm.md) (trials),
[docs/decisions/phase5-solo-pilot.md](docs/decisions/phase5-solo-pilot.md) (latest pilot) and
[docs/results-qwen-pilots.md](docs/results-qwen-pilots.md) (first pilots, with weaker checks).

## Known limitations

- **What a PASS covers:** the tested conditions only: synthetic customers, one machine, and the
  request patterns we scripted. The strict checks add background requests while the plan runs;
  other reviews test old and new requests one after another. It is not a zero-downtime or general
  concurrency guarantee.
- **The main judge is ours.** We wrote the scenarios and the runner's checks. Saleor's tests are
  independent, but they cannot see lost data.
- **Coverage:** one app (Saleor) and one table family. Scenarios are hand-written, and the strict
  checks exist only for the rename, move-columns and merge-duplicates cases.
- **Some PASSes are incomplete.** Without the strict checks, the runner can accept a plan that
  leaves the old column in place, or a shortened column that does not enforce its new limit.
- **Small samples:** 5 reviews per design in each Qwen trial, fewer in the pilots.
- **SQL guard:** a denylist on disposable local databases, not a security sandbox.
- **NeMo Gym:** the resources server is implemented and tested with scripted plans, but has
  not been run with a NeMo Gym trainer.

## Next steps

The [adaptive migration review decision](docs/decisions/adaptive-migration-review.md) records the research question and experiment sequence.

- Test with the model whether two new opt-in aids help on the hard case: retrying one invalid SQL
  statement, and a dry run that explains what its first error depended on.
- Run a large reference model on the same cases, which the main question needs.
- Find cases between "always passes" and "never passes", so designs can be compared.
- Consider fine-tuning or a new swarm design only if those results support it.

## Run it with a model

Any OpenAI-compatible endpoint works. The settings are read
from the process environment, so load your `.env` yourself:

```bash
cp .env.example .env                             # then edit it; never commit it
# MIGPROTO_LLM_BASE_URL=http://127.0.0.1:8000/v1
# MIGPROTO_LLM_MODEL=qwen3.8-27b                 # the name your server uses
# MIGPROTO_LLM_API_KEY=...                       # if your server needs one
# MIGPROTO_LLM_THINKING_BUDGET=8192              # thinking tokens per call; delete the line if unsupported
set -a; source .env; set +a
uv run migproto agent-loop --proposals llm --topology solo --scenario rename-note
```

Pass `--topology solo`: the command's own default is still the older `roles`. To serve Qwen on
NC State ARC and run batches of reviews, see [docs/serving-arc.md](docs/serving-arc.md).
Langfuse tracing is optional and off unless its keys are set.

Each command writes `runs/<timestamp>-<command>/` (`events.jsonl`, `summary.json`, plans, SQL,
server logs, agent transcripts). Exit code 0 = PASS, 1 = FAIL or INCOMPLETE, 2 = ERROR or
another run holds the lock.

## Data and provenance

The published dataset is in [`dataset/`](dataset/README.md). It covers the Nemotron work: the
245 seed rows, 14 scenario definitions, and all 226 recorded Lightning reviews (configurations A-K, failures
included) with their 213 saved final plans. Its
datasheet explains the method, and `scripts/export_dataset.py` regenerates it.

| Data | Provenance |
|---|---|
| Customer rows (245 in `account_user`) | **Synthetic only.** 200 customers from `migproto/seed.py` (deterministic, `random.Random(42)`: word-list notes, NULLs, unicode, quotes, a 2,000-char note) plus Saleor's own `populatedb` sample data (Faker-generated) and its local dev superuser. No real personal data. Snapshot hash recorded per run (`seed:61e4e7a7f3caa544`) |
| Optional Olist seed | `baseline --seed-source olist` uses review comments from the public Kaggle "Brazilian E-Commerce Public Dataset by Olist" as note text (downloaded by the user, not committed). Not used for any reported result |
| Added customers | **Synthetic only.** The strict checks add 100,000 generated customers (`migproto/traffic.py`) |
| Scenarios (16) | Written for this project in `migproto/scenarios.py`: renames, drops, type changes, constraints, foreign keys, backfills, a move to a new table, a merge of duplicates. Every schema change was **introduced on purpose**; none is an upstream Saleor bug |
| Expected outcomes | Manual labels in `proposals/manual/scenarios/`, used only for scoring and never shown to agents |
| Scripted plans | `proposals/scripted/`, manually authored, for running the loop without a model; also hidden from agents |
| Fixtures | `examples/`: sanitized exports of real runs (`scripts/export_example.py`) |
| Models | Current: `Qwen/Qwen3.8-27B-FP8` @ `c3a462cc3d38cf351f3b26cbd763469eeb74ef81`. Earlier: `nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4` @ `bee7596271d1495f6992ae224aefde4410e816b8` ([docs/model-inventory.md](docs/model-inventory.md)) |

## Hosting the review UI (read-only)

Live at **https://migrationlab.onrender.com**. `render.yaml` is the [Render](https://render.com)
Blueprint for this public, read-only copy of the UI: in Render, **New → Blueprint**, pick
this repository, deploy. It serves the frozen fixtures in `examples/` plus
`demo/runs.tar.xz`: all 227 recorded Lightning reviews and the 28 Brev batch records,
exported by `scripts/export_demo_runs.py`. The export drops model transcripts (prompts),
trace links, server logs and serving environment files, and replaces home paths. It runs
`migproto ui --host 0.0.0.0 --read-only`, so visitors can replay runs and batches and ask the
evidence chat (recorded facts only), but cannot start reviews. Live reviews need Docker,
Postgres, the Saleor worktrees and a model endpoint, so they run locally (see [Try it without a GPU](#try-it-without-a-gpu)).

## Earlier work: Nemotron, October 2026

The project began with NVIDIA Nemotron 3.5 Lightning (`NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4`,
32.9B total parameters counted from the checkpoint) on one H100 rented through NVIDIA Brev. That
setup is no longer used. Its results are kept here as a record and must not be mixed with the
Qwen results: the model, checks and settings all differ. Full tables, including every failed
review, are in [docs/results.md](docs/results.md), and the serving record is in
[docs/serving.md](docs/serving.md).

- **Agents revise from evidence.** Example run `20261017-214321` (`roles`, Lightning): 17 → 1
  → 0 failed checks. The fix was adding the missing two-way sync trigger stage.
- **Pre-registered comparison, configuration H.** `parallel` (3 planners per round) matched
  the expected outcome in 21 of 36 reviews, `single` in 19 of 36, across 9 scenarios.
  Fisher exact p = 0.81, so **no difference is established**. We do not claim multi-agent
  beats single-agent.
- **Pre-registered comparison, configuration K** (`roles` vs `single`, both with the schema
  profile and the dry run with write probe): 11 of 18 vs 11 of 18 matched, p = 1.0, no
  difference. `roles` used about half the tokens per matched review (156k vs 291k).
  Descriptively, runner attempts that halted on a stage or migration error fell from 73 of
  281 in H to 6 of 67 in K. The configurations differ in more than the dry run, so this is
  not its effect alone.
- **Reliability:** about half of reviews reached the expected outcome (40 of 72 in configuration
  H). Three scenarios never did in H (raw-SQL rename, shortening a column, the irreversible
  migration).
- **Unfinished migrations:** 18 of 40 PASSes in configuration H, and 8 of 23 in K, left the old
  column in place (no contract stage).
- **Not finished:** the K0 ablation of the dry run was cancelled after 21 of 36 reviews and not
  analysed. The comparison with gpt-oss-120b (configuration KB) was never run.

To replay the recorded demo, start the UI as in [Try it without a GPU](#try-it-without-a-gpu) and follow
[docs/demo-script.md](docs/demo-script.md).

![Architecture: the controller sends role prompts to Nemotron 3.5 Lightning on vLLM (Brev H100); pre-runner tools profile the schema and dry-run the plan; the deterministic runner executes the plan against old and new Saleor on one Postgres database and its checks flow back to the planner and into the evidence store](docs/images/architecture.png)

![Nemotron 3.5 Lightning (30B-A3B, NVFP4, 32.9B total parameters) on vLLM 0.27.1 on one Brev H100, serving 8 reviews at once; the serving bottlenecks we hit and what we did about each](docs/images/nemotron-h100.png)

![vLLM utilization from the server's /metrics counters: 1,130 requests, 19.1M tokens, 32% prefix-cache hits, about 7.5 requests in flight, 562 generated tokens per second for the whole server](docs/images/vllm-utilization.png)

**The review UI with these runs:**

| | |
|---|---|
| ![Migration activities: recorded outcomes per scenario, model and topology](docs/images/ui-activities.png) | ![Compatibility checks for run 20261017-214321, attempt 1: which old/new reads and writes broke](docs/images/ui-matrix.png) |
| **Migration activities:** recorded outcomes per scenario, model and topology | **Compatibility checks:** run `20261017-214321`, attempt 1 (FAIL), before the agents revised the plan |
| ![Brev batches: per-scenario results of configuration K](docs/images/ui-batches.png) | ![New review: choose a scenario, topology, mode and budget](docs/images/ui-review.png) |
| **Brev batches:** configuration K, scored against labels the agents never see | **New review:** submit a review job to the controller |

![Compare approaches: a recorded rename-note pair from configuration B, roles PASS with 200,226 tokens next to single INCOMPLETE with 305,854 tokens, with token, wall-time, call and failed-checks-per-attempt charts](docs/images/ui-compare-approaches.png)

**Compare approaches:** one rename-note pair from configuration B, same model and budget.
`roles` passed on attempt 4 with 200,226 tokens; `single` stopped INCOMPLETE when it hit the
300,000-token budget (305,854 used), both in 13 calls. This is one example, not a rate: in
that configuration `roles` passed 1 of 4 and `single` 0 of 5, and the pre-registered
comparisons (H, K) found no significant difference between topologies.

## Repository layout

```text
migproto/            CLI, runner (staged.py, checks.py, db.py), agents/ (controller, roles, LLM client),
                     memory/ (evidence store), ui/ (review UI), preflight.py and profile.py (pre-runner tools)
scripts/demo/        source of the demo video
scripts/arc/         Qwen serving on ARC and batch runs
scripts/brev/        October serving script; batch supervisor and scoring, still used by the ARC batches
gym/                 NeMo Gym resources server and frozen tasks
patches/             old/new Saleor versions per scenario
proposals/           scripted plans and manual labels (never shown to agents)
examples/            frozen fixtures from real runs
docs/                results, decisions, serving records, model inventory, contracts
tests/               runner, agents, memory/UI and gym tests
```

Rules for contributors and coding agents: [AGENTS.md](AGENTS.md).
