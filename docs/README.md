# Documentation

## Find what you need

| I want to | Read |
|---|---|
| Try the project | [README](../README.md#try-it-without-a-gpu) |
| Run Tickets, Saleor, a model or the tests | [Running guide](guides/running.md) |
| Contribute with any hardware | [Contributing guide](guides/contributing.md) |
| See how a failed plan was repaired | [Walkthrough](guides/walkthrough.md) |
| Understand how the parts fit together | [Architecture](architecture.md) |
| Use the review UI | [UI guide](guides/ui.md) |
| Read or change a run record | [Contracts](contracts/README.md) |
| Understand the second judge | [Saleor's own tests](saleor-judge/README.md) |
| Quote a result | [Design trials](decisions/swarm.md), [latest pilot](decisions/phase5-solo-pilot.md), [first Qwen pilots](research/results-qwen-pilots.md) |
| See the research question and what is built | [Adaptive review decision and tracker](decisions/adaptive-migration-review.md) |
| Serve the model on NC State ARC | [ARC guide](guides/serving-arc.md) |
| Prepare a release | [v0.1.0 drafts](release/v0.1.0/README.md), [open publication decisions](decisions/publication.md) |
| Look up the October 2026 work | [Nemotron overview](history/nemotron-overview.md) |

## Repository map

Harsha maintains the whole repository. [AGENTS.md](../AGENTS.md) holds the rules for people and coding agents; the agent layer adds [its own](../migproto/agents/AGENTS.md).

| Path | What belongs there |
|---|---|
| `migproto/` | The CLI, runner, checks and dry run. Every plan runs through `runner_api.py` |
| `migproto/agents/` | Agent designs, prompts, budgets and the model client |
| `migproto/memory/`, `migproto/ui/` | Evidence store and review UI |
| `apps/tickets/` | Old and new versions of the Tickets example |
| `patches/` | Old and new Saleor versions for each scenario |
| `proposals/` | Prepared plans and scoring labels. Hidden from evaluated agents |
| `gym/` | [NeMo Gym server](../gym/README.md) and frozen tasks. Never run against a trainer |
| `scripts/` | Launchers, exports, scoring and release checks. See the [script index](../scripts/README.md) |
| `scripts/arc/`, `scripts/brev/` | GPU serving and batches. Brev itself is no longer used, but ARC batches reuse some of its scripts |
| `examples/` | [Recorded runs](../examples/README.md), exported with `scripts/export_example.py`. Do not edit by hand |
| `dataset/`, `demo/` | Frozen October 2026 snapshots. Do not regenerate |
| `runs/`, `data/`, `vendor/` | Local output and the Saleor checkout. Never commit |

## Where new files go

**Documents**

| Folder | Use it for |
|---|---|
| `docs/guides/` | How to do something with the current code |
| `docs/decisions/` | Why something was chosen, experiment protocols and their outcomes |
| `docs/research/` | Results, model records and serving measurements. Add new files; do not overwrite old results |
| `docs/contracts/`, `docs/saleor-judge/` | Record formats, and the second judge with its data |
| `docs/cases/`, `docs/evals/` | Case answers and scores. Hidden from evaluated agents |
| `docs/agents/` | Conventions for coding agents working on this repository |
| `docs/release/` | Release preparation, one folder per version |
| `docs/images/`, `docs/demo/` | Images used by documents, and the demo video |
| `docs/history/` | Finished or replaced work, kept as a record |

**Tests**

| Folder | Covers |
|---|---|
| `tests/runner/` | Plan execution, applications, scenarios, seed data, locking and the SQL guard |
| `tests/migrations/` | Dry run, triggers, data merging and strict checks |
| `tests/agents/` | Agent designs, prompts, budgets and the model client |
| `tests/memory/` | Evidence store, replay and UI |
| `tests/evaluation/` | Scoring, batches, rescoring and trace exports |
| `tests/release/` | Quickstart, backend adapters, safe exports and publication checks |
| `tests/gym/` | NeMo Gym server and task isolation |

Mark any test that needs a service or local files, so that it stays out of the CPU tier. See [test tiers](release/v0.1.0/tiers.md).
