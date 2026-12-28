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
| `migproto/` | The Python package. See [its layers](#inside-migproto) |
| `apps/tickets/` | Old and new versions of the Tickets example |
| `patches/` | Old and new Saleor versions for each scenario |
| `proposals/` | Prepared plans and scoring labels. Hidden from evaluated agents |
| `gym/` | [NeMo Gym server](../gym/README.md) and frozen tasks. Never run against a trainer |
| `scripts/` | Launchers and one-off tools. See the [script index](../scripts/README.md) |
| `scripts/evaluation/`, `scripts/export/`, `scripts/release/` | Judging and scoring, exports, and release checks |
| `scripts/arc/`, `scripts/brev/` | GPU serving and batches. Brev itself is no longer used, but ARC batches reuse some of its scripts |
| `examples/` | [Recorded runs](../examples/README.md), exported with `scripts/export/export_example.py`. Do not edit by hand |
| `dataset/`, `demo/` | Frozen October 2026 snapshots. Do not regenerate |
| `runs/`, `data/`, `vendor/` | Local output and the Saleor checkout. Never commit |

### Inside `migproto/`

Imports point down this list. A package may use anything below it, except where noted.

```text
cli.py            commands; loads what each one needs
ui/               review pages. Uses memory/; starts reviews through agents/controller.py
memory/           evidence store and queries. Never runs anything
agents/           loop.py runs a review
  repair/           fixes for part of a plan, and the failure lookup
  topologies/       single, solo, swarm
  prompts/          request, scenario facts, role prompts, reply schemas
  client/           model client, budget, tracing
runner_api.py     the only way to run a plan
dry_run/          tries a plan on a copy. Advisory, never a verdict
runner/           stages, checks, strict checks, traffic. Decides the verdict
apps/             saleor/ and tickets/: setup, seed, servers, own checks. Independent of each other
definitions/      scenarios, plan format, start-data profile, merge data and rules
core/             settings, database and SQL guard, run log, lock
```

- `ui/` and `memory/` import only each other and `definitions/`. The UI loads `agents/` and `core/` by name, when a review or chat needs them.
- `evals.py` scores saved reviews and imports nothing. Agents never see it.
- No package cycles remain. Inside `runner/`, `strict.py` loads `strict_merge.py` and `strict_move.py` only when called, because both import it.

`docs/history/`, `examples/` and `dataset/` are records and still name older paths, such as `migproto/seed.py`. File names did not change, so search by name.

## Where new files go

**Documents**

| Folder | Use it for |
|---|---|
| `docs/guides/` | How to do something with the current code |
| `docs/decisions/` | Why something was chosen, experiment protocols and their outcomes. See the [index](decisions/README.md) |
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
| `tests/core/`, `tests/definitions/`, `tests/apps/` | The packages of the same name |
| `tests/runner/` | Plan execution, verdicts, strict checks and triggers |
| `tests/dry_run/` | Dry run, its optional probes and failure context |
| `tests/agents/` | The review loop, with `client/`, `prompts/`, `topologies/` and `repair/` as in the package |
| `tests/memory/`, `tests/ui/` | Evidence store and replay, and the review UI. Both use `tests/memory/fixtures/` |
| `tests/evaluation/` | Scoring, batches, rescoring and trace exports |
| `tests/release/` | Quickstart, backend adapters, safe exports and publication checks |
| `tests/gym/` | NeMo Gym server and task isolation |

Folders follow `migproto/`. If a test reuses a helper from a test module in another folder, that folder must be in `pythonpath` in `pyproject.toml`.

Mark any test that needs a service or local files, so that it stays out of the CPU tier. See [test tiers](release/v0.1.0/tiers.md).
