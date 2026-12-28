<!--
DRAFT, not in force. Links are written for the repository root. Before moving this file there:
Local verification passed for the replay launcher and all five Docker SQL smoke checks.
1. Complete a clean-machine run of scripts/quickstart.sh and measure the first-run time.
2. Done: the license is chosen.
3. CONTRIBUTING.md, SECURITY.md and CHANGELOG.md are at the root.
4. Rights to the demo video and poster are confirmed.
5. This comment is removed.
-->

# MigrationLab

**Run a staged database migration with the old and new versions of an app sharing one test database, and see what breaks.**

[![Demo: attempt 1 of a recorded review, where the old app fails to delete a customer](docs/demo/poster.png)](docs/demo/migrationlab-demo.mp4)

[Watch the 3-minute demo](docs/demo/migrationlab-demo.mp4) (captions, no sound).

During a rolling deploy, old and new servers use the same database. In one [recorded run](examples/unsafe-rename), we renamed a column in [Saleor](https://github.com/saleor/saleor), an open-source shop. The migration succeeded, but the old app could no longer read, save or create a customer.

MigrationLab runs each stage of a plan on a disposable PostgreSQL database and checks reads, writes and data across both versions. Plans can be written by hand or by a language model. Only the runner decides pass or fail.

## Try it without a GPU

**Replay recorded runs.** You need [`uv`](https://docs.astral.sh/uv/). This runs no migration and calls no model.

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
bash scripts/replay_examples.sh
```

Open http://127.0.0.1:8765/#/run/agent-repair-move-columns to see a failed attempt and its repair.

**Or run prepared plans against Saleor.** You need Linux, Docker with Compose, `git`, `uv`, `libmagic`, and free ports 55432, 56379, 8001 and 8002.

```bash
bash scripts/quickstart.sh
```

The first plan should fail and the revised one should pass. No model is called. The first run downloads Python packages, container images and Saleor. See [what the script changes](docs/release/v0.1.0/quickstart.md#what-it-changes).

**Or run the small Tickets example, without Saleor.** Tickets is a tiny Django app in this repository. It renames `memo` to `internal_memo`. You need Linux, `uv`, Docker with Compose for a real local PostgreSQL, and free ports 55432, 8001 and 8002. If the project's PostgreSQL is already running, Compose reuses it.

Set up once. Tickets gets its own environment from a locked requirements file, and the second line keeps an existing one:

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
test -x examples/apps/tickets/.venv/bin/python || uv venv --python 3.12 examples/apps/tickets/.venv
uv pip install --python examples/apps/tickets/.venv/bin/python -r examples/apps/tickets/requirements.lock
docker compose up -d --wait db
```

Run the staged plan:

```bash
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync migproto staged \
  --scenario tickets-rename-memo \
  --plan research/scenarios/proposals/scripted/tickets-rename-memo/staged.json \
  --tests research/scenarios/proposals/scripted/tickets-rename-memo/tester.json \
  --provenance scripted
```

It should exit 0, with verdict `PASS` in `summary.json` under a new `runs/` directory. Replace `staged.json` with `immediate.json` to see the old app break; that run should exit 1. Report a success as **"Runner PASS, no second judge"**: this project wrote the app, plans and checks. [More about Tickets](docs/guides/adapters.md#tickets-the-second-application).

`docker compose stop db` stops PostgreSQL and discards every database in it, including any Saleor seed.

## Supported applications

Both use Django and PostgreSQL.

| | Saleor | Tickets |
|---|---|---|
| Role | Reference implementation | Small staged-only example |
| Application written by | Saleor | This project |
| Prepared plans through `migproto staged` | Yes | Yes, one scenario |
| Model-written plans and dry run | Yes | No |
| Strict checks and background traffic | Yes, for some scenarios | No |
| Second judge | Saleor's own tests, run separately | None |

## How it works

The diagram shows the Saleor path. Tickets uses only the plan, runner, two app versions, database and run record.

```mermaid
flowchart LR
    P["Plan: written by hand or by a model"] --> R["Runner: executes stages, decides the verdict"]
    P -. "live solo reviews" .-> D["Dry run on a database copy: advice only"]
    D -. "problems found" .-> P
    R --> O["Old app"]
    R --> N["New app"]
    O --> DB[("One disposable PostgreSQL database")]
    N --> DB
    R -- "failed checks" --> P
    R -- "after a runner pass" --> S["Saleor's own tests: second judge, run separately"]
    R --> E["Run record and replay UI"]
```

A typical plan adds the new structure, copies the data and keeps both places in sync, starts the new app, retires the old one, then removes the old structure. The runner refuses that last step while the old app is running or after an earlier check has failed. More detail is in [the architecture guide](docs/architecture.md).

## Benchmarks

These are two separate experiments with different models, settings and scoring. Do not compare or combine them. Both used Saleor only; neither says anything about Tickets.

### 1. Nemotron, October 2026 (historical)

Configuration K compared two ways of organizing Nemotron 3.5 Lightning, with 18 reviews each across 9 scenarios. `roles` uses separate investigator, planner and tester calls. `single` does the same steps in one conversation.

| | `roles` | `single` |
|---|---:|---:|
| Matched the project's expected outcome | 11 of 18 | 11 of 18 |
| Total tokens | 1,716,848 | 3,200,390 |
| Summed review time | 4.8 h | 4.1 h |

- `roles` used **46.36% fewer tokens** but more summed review time. The match counts showed no difference (Fisher exact p = 1.0).
- A match means agreement with labels written in this project, including one case where the right answer is to reject the change. It is not a pass from Saleor's tests.

[Full record](research/results/results.md#configuration-k-results-done-0800)

### 2. Qwen, December 2026 (pilot)

Phase 5 ran `solo`, a single agent, on Qwen3.8-27B-FP8. It compared current settings with a bundle of four: a fallback that runs the latest draft when the budget blocks another repair, plus three dry-run probes. Each arm had four reviews, two per scenario.

| | Current settings | Four-setting bundle |
|---|---:|---:|
| Reached the runner | 1 of 4 | 4 of 4 |
| Passed both the project's runner and Saleor's tests | 1 of 4 | 2 of 4 |
| Of those, move columns | 1 of 2 | 2 of 2 |
| Of those, merge duplicate customers | 0 of 2 | 0 of 2 |

- The pilot is too small, and the settings too bundled, to say that they caused any difference.
- The lock probe saw one session wait for another and both finish. No recovery from a live deadlock was observed.

[Full record](research/decisions/phase5-solo-pilot.md#pilot-results-2026-12-27)

## Limits

- **A pass covers only what was tested:** this data, these versions, these request patterns and this machine. It is not a zero-downtime or concurrency guarantee.
- **We wrote the scenarios and the runner's checks.** Saleor's tests are a separate judge, but they can miss lost data. Tickets has no second judge.
- **One stack, two applications:** Saleor and the Tickets example, both on Django and PostgreSQL. Other applications, frameworks and databases are not supported.
- **The SQL guard is not a sandbox.** Read a plan before running it, and never point this tool at a production database.
- **Merging duplicate customers is unsolved.** No counted review has passed that case.

## Contributing

No GPU or model is needed. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## License

[Apache-2.0](LICENSE) for the project's own code. See the [third-party notices](THIRD_PARTY_NOTICES.md).
