# MigrationLab

[![CPU checks on main](https://github.com/harsha711/MigrationLab/actions/workflows/cpu.yml/badge.svg?branch=main)](https://github.com/harsha711/MigrationLab/actions/workflows/cpu.yml?query=branch%3Amain)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](pyproject.toml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**A research tool that runs a staged Django/PostgreSQL migration with the old and new versions of an app sharing one test database, and shows what breaks.**

During a rolling deploy, an app's old and new versions use the same database. A migration can succeed and still break the version that is running. In one [recorded run](examples/unsafe-rename), we renamed a column, and the old version could no longer read, save or create a user. The recording uses [Saleor](https://github.com/saleor/saleor), an open-source Django app.

Plans can be written by hand or by a language model. Only the runner decides pass or fail.

The demo below shows that rename, then a harder change: moving two columns to a new table. The same problem can affect any app that updates its database while it is running.

[![Three-minute captioned demo. A renamed column breaks the old app. In a second scenario, the old app cannot delete a user, so attempt 1 fails. The agent removes a foreign key, and attempt 2 passes.](docs/demo/migrationlab-demo.gif)](docs/demo/migrationlab-demo.mp4)

[Open it as a video](docs/demo/migrationlab-demo.mp4) to pause or skip (3 minutes, captions, no sound) or [read the same review step by step](docs/guides/walkthrough.md). The checks behind its result were written in this project.

## Try it without a GPU

**Replay recorded runs.** You need Git and [`uv`](https://docs.astral.sh/uv/). This runs no migration and calls no model.

```bash
git clone https://github.com/harsha711/MigrationLab.git
cd MigrationLab
env -u UV_PROJECT_ENVIRONMENT uv sync --locked                       # once, may download packages
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync migproto replay       # Ctrl+C stops it, --port N picks another port
```

Open http://127.0.0.1:8765/#/run/agent-repair-move-columns to see a failed attempt and its repair.

These commands are for Linux, macOS and WSL2. On native Windows, use the [PowerShell steps](docs/guides/running.md#native-windows). Linux is the verified reference. CI also passes the CPU tests on macOS and a smaller set on Windows, but nobody has checked those by hand, and WSL2 has not been run. [Test reports](docs/guides/contributing.md#test-your-platform) are welcome. See [platform scope](docs/guides/running.md#platforms).

**Run the tests without Docker or a database** (Windows has a [smaller set](docs/guides/running.md#native-windows)):

```bash
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync pytest -q --tier cpu
```

**Run a real migration on your machine.** Both options need Linux and a running Docker with Compose. [WSL2](docs/guides/running.md#wsl2) is an untested target. Neither option calls a model.

| | Tickets | Saleor |
|---|---|---|
| What it is | Small Django app written for this project | Large open-source Django app, the main research target |
| Start here | [Tickets steps](docs/guides/running.md#tickets) | `bash scripts/quickstart.sh`, after reading [what it changes](docs/release/v0.1.0/quickstart.md#what-it-changes) |
| Prepared plans | One scenario | 16 scenarios |
| Model-written plans and dry run | No | Yes |
| Strict checks with background traffic | No | Rename, move-columns and merge-duplicates only |
| Second judge | None | Saleor's own tests, run separately |

No other application, framework or database is supported yet. See the [roadmap](docs/roadmap.md) for what comes next.

## How to contribute

**We most want help supporting other databases and applications.** Read the [client interface design](docs/design/client-interface.md), then [review the client interface for your framework](https://github.com/harsha711/MigrationLab/issues/15) and tell us what would not work for your app.

To start smaller, pick a [good first issue](https://github.com/harsha711/MigrationLab/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). The [contributing guide](docs/guides/contributing.md) begins with a task that needs no installation. It also covers [CPU tasks and concurrency tests](docs/guides/contributing.md#pick-a-task), [profiling](docs/guides/contributing.md#profile-evidence-ingest-and-queries), [research hypotheses](docs/guides/contributing.md#research-hypotheses) and [optional model resources](docs/guides/contributing.md#resources-to-investigate). You can also browse the [tests](tests). [CONTRIBUTING.md](CONTRIBUTING.md) has the rules.

## How it works

![Architecture: an agent proposes a staged plan; a dry run on a separate database copy gives advice; the runner executes the plan with the old and new app on one shared throwaway database and decides; failed checks return to the agent; passing plans go to Saleor's own tests; every attempt is recorded](docs/images/architecture-current.svg)

The diagram shows a model review of Saleor. A plan written by hand goes straight to the runner. Tickets has no second judge.

The runner takes a plan through five stages:

1. **Expand:** add the new structure beside the old one.
2. **Backfill:** copy existing data and keep both places in sync.
3. **Deploy:** start the new app while the old one is still running.
4. **Retire:** stop the old app.
5. **Contract:** remove the old structure.

The runner works on a disposable database and checks reads, writes and data across both versions. It refuses to contract while the old app is running or after an earlier check has failed. In a model review, failed checks go back to the agent for another attempt. See the [architecture](docs/architecture.md).

## Results so far

We study whether agents can use execution results to decide what context to ask for and how much of a migration plan to repair under a limited inference budget. One open hypothesis is that several agents using models totaling at most 33B parameters can outperform both one small-model agent and one strong model. No strong reference model has been run yet. See the [research plan](research/decisions/adaptive-migration-review.md#research-question).

With Qwen3.8-27B on Saleor in December 2026, counting a plan as passed only if both the runner and Saleor's tests passed it:

- **Two easier cases:** one agent and a six-planner swarm each passed 5 of 5 reviews per case. The swarm used about 7 times the tokens.
- **Merging duplicate users:** 0 of 25 counted reviews passed the project's own runner, so Saleor's tests did not run on them, unlike in the two easier cases.

These samples are small and show no advantage for several agents. Read the [full trials](research/decisions/swarm.md) and the [latest pilot](research/decisions/phase5-solo-pilot.md). Earlier [Nemotron results](research/history/nemotron-overview.md) used different settings and are not comparable.

## Limits

- **A pass covers only what was tested:** this data, these versions, these request patterns and this machine. It does not promise zero downtime or safety under concurrency.
- **We wrote the scenarios and the runner's checks.** Saleor's tests are a separate judge, but they cannot see lost data.
- **The SQL guard is not a sandbox.** Read a plan before running it, and never point this tool at a production database.

## Documentation

| To | Read |
|---|---|
| Learn about database migrations | [One-page introduction](docs/about.md) |
| Run plans, tests or a model | [Running guide](docs/guides/running.md) |
| See what comes next | [Roadmap](docs/roadmap.md) |
| Follow one review from failure to repair | [Walkthrough](docs/guides/walkthrough.md) |
| Find anything else, or see where files belong | [Documentation index](docs/README.md) |
| Change the code | [Maintainer and agent rules](AGENTS.md) |

**License:** [Apache-2.0](LICENSE) for the project's own code and recorded data. Saleor excerpts and dependencies have [their own terms](THIRD_PARTY_NOTICES.md). Please report security problems [privately](SECURITY.md).
