<!--
DRAFT, not in force. Links are written for the repository root. Before moving this file there:
1. The maintainer chooses the license, and "License" below is updated.
2. SECURITY.md and CODE_OF_CONDUCT.md are in force, with working private contacts.
3. The CPU test tier passes in a fresh clone.
4. This comment is removed.
-->

# Contributing to MigrationLab

MigrationLab runs database migration plans while an old and a new version of an app share one database, and records what breaks. You can contribute without a GPU, a model or a paid service. The [contributing guide](docs/guides/contributing.md) has a first task that needs no installation and more ideas for any hardware.

## Start on a CPU

You need [`uv`](https://docs.astral.sh/uv/). On Linux, macOS or WSL2:

```bash
unset UV_PROJECT_ENVIRONMENT   # otherwise uv can install into the wrong environment
uv sync --locked
uv run --no-sync pytest tests --tier=cpu
```

This runs the unit and replay tests, without Docker or a database. Native Windows has [PowerShell steps and a smaller test set](docs/guides/running.md#native-windows).

Linux is the verified reference. macOS, WSL2 and native Windows are [targets](docs/guides/running.md#platforms) that have not been run yet. You can help by [testing your platform](docs/guides/contributing.md#test-your-platform).

### Tickets, without Saleor

Tickets is a small Django and PostgreSQL example written in this project. It needs Linux and a running Docker. The [running guide](docs/guides/running.md#tickets) shows how to install its locked environment, start PostgreSQL and run a plan. With both in place, run its end-to-end tests:

```bash
uv run --no-sync pytest -q tests/apps/test_ticket_runs.py
```

### Full integration tests

Changes to the runner, checks, SQL or migrations also need the integration tier, which uses Docker, Saleor **and** the Tickets environment. Start Docker first, then run these on Linux:

```bash
uv run migproto setup
uv run migproto baseline --skip-pytest
uv run pytest tests --tier=integration
uv run migproto agent-loop --proposals scripted
```

If you cannot run these, say so in the pull request. A maintainer will decide whether to run them after reviewing the code.

## What fits

**Good first contributions**

- clearer messages when a service is missing
- explanations of the recorded examples
- failure cases for exports
- UI accessibility

**Open an issue first**

- a new scenario, or a change to a check
- another application, or a database or ORM adapter. The project supports Saleor and the staged-only Tickets example, both on Django and PostgreSQL. Anything else needs a real use case, someone to help maintain it, and the maintainer's approval
- any new dependency or model

**Out of scope**

- running against production databases
- claims of zero downtime, production safety or support for every app
- a second runner or agent loop. Every plan goes through `runner_api.execute_plan`

## Stay safe

- **The SQL guard is a denylist, not a sandbox.** It accepts only local databases named `migproto_run_*` and rejects known dangerous statements, but SQL can be written to get past such a list. Read every plan before running it. Run plans you do not trust only on a disposable machine with nothing valuable on it.
- **Never include credentials or private data** in code, issues, logs, screenshots or run records. Use made-up data. Remove usernames, home paths, hostnames and private endpoints.
- **If you expose a credential, revoke it first.** Deleting it from Git is not enough.
- **Report vulnerabilities privately**, as described in [SECURITY.md](SECURITY.md).

### Safety tests

Changes must not weaken these. If your change touches one of these areas, add a test that fails without your fix.

| Area | Test |
|---|---|
| SQL guard and plan validation | `tests/core/test_guard_and_schema.py` |
| Single execution path and verdicts | `tests/runner/test_runner_api.py` |
| One run at a time | `tests/core/test_lock.py` |
| Answers hidden from agents | `tests/agents/prompts/test_prompt_isolation.py`, `tests/gym/test_task_isolation.py` |

A new or changed check also needs a known bad plan that it catches and a valid plan that it accepts.

## Judges

Saleor plans have two judges:

1. **This project's runner** executes the plan and checks reads, writes and data across both versions. We wrote these checks, so they are not independent.
2. **[Saleor's own tests](research/evaluation/saleor-judge/README.md)** run afterward. They are independent, but they can miss data loss.

A Saleor plan counts as passed only if **both** pass. Report the two results separately, and write "not run" if one was not run. A missing result is not a pass, and replaying a recorded run is not a new result.

Tickets has only the first judge. This project wrote its app, plans and checks. Report a success as "Runner PASS, no second judge", and never add it to Saleor results.

A pass covers only the data, versions and conditions tested.

## Reporting results

Include:

- the commit, and whether you had local changes
- the application, scenario, plan, command and machine
- every attempt, including failures and errors
- each judge's result, or "no second judge" for Tickets
- for model runs: the exact model, quantization, settings, tokens and calls

Write "unknown" for anything you did not record. Do not edit or regenerate existing results.

Agents under evaluation must never see expected answers. Do not add reference plans, labels, scores or held-out cases to prompts, tools or feedback.

## Pull requests

1. Keep each pull request to one change, and explain the problem it solves.
2. Add or update tests, and update any documentation the change makes wrong.
3. List the commands you ran, their results, and what you did not run.
4. Stage files by name, so local files do not slip in. Never commit `vendor/`, `runs/` or `.env`.

Changes to Saleor go through `research/scenarios/patches/`, not `vendor/`. [AGENTS.md](AGENTS.md) has the full development rules, which also apply to work done with coding agents. You are responsible for anything you submit, however it was written.

This is a small project and does not promise response times.

## License

`LICENSE-DECISION-PENDING`. The terms for contributions will be stated here once the license is chosen.

## Conduct

Please follow the [code of conduct](CODE_OF_CONDUCT.md).
