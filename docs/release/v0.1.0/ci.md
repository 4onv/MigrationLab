# v0.1.0 CPU CI and dependency pins

Status: active since 2026-12-28, by Harsha's decision. The workflow and Dependabot files are in `.github/`. The dependency pins are still a draft.

| File | Purpose |
|---|---|
| [cpu.yml](../../../.github/workflows/cpu.yml) | CPU test matrix and Linux lint on every pull request and every push to `main` |
| [dependabot.yml](../../../.github/dependabot.yml) | Weekly update pull requests for uv packages and GitHub Actions |
| [pyproject.toml.txt](proposed/pyproject.toml.txt) | Direct dependencies pinned to the versions in `uv.lock` |

## What the workflow does

- Pull requests use GitHub-hosted runners with a read-only token. Test jobs install pinned uv through pipx, sync from `uv.lock` with `uv sync --locked`, and run with `PYTHONUTF8=1`. They require no project secrets, Docker, database, model or GPU.
- Ubuntu 24.04 and both macOS 15 architectures run the full CPU tier. Windows Server 2025 runs the seven portable CPU test modules enumerated in the workflow. Those cover execution locking, setup diagnostics, the Tickets process stand-in, evidence and replay, the review controller, and compatible model transport. POSIX shell suites are exercised by the full CPU tier. [GitHub-hosted runner labels](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
- The Ubuntu lint job runs Ruff rules `E9,F63,F7,F82` for syntax errors, invalid comparisons and statements, and undefined names.

## Test tiers

The `--tier` option and prerequisite checks come from [tests/conftest.py](../../../tests/conftest.py).

| Tier | Contents | In CI |
|---|---|---|
| `unit` | Tests with no service or local-file marker | Full on Ubuntu and macOS, selected modules on Windows |
| `replay` | `test_adapter.py` and `test_replay_examples.py` in `tests/memory/`, `test_ui.py` and `test_portable_replay.py` in `tests/ui/` | Full on Ubuntu and macOS, portable replay on Windows |
| `integration` | Marked `postgres`, `seed`, `saleor` or `tickets` | No |
| `local` | Marked `local_artifacts`: files that are not in Git | No |

- `cpu` means `unit` plus `replay`.
- **Any skip or xfail fails the run.** Tests declare what they need with a marker. The local tier checker passed all 18 cases, including unexpected skips and simulated missing prerequisites.
- The full CPU command follows [tiers.md](../../guides/tiers.md) and names `tests` explicitly. The Windows command lists each selected module.

The jobs pin the same checkout commit. [actions/checkout commit](https://github.com/actions/checkout/commit/de0fac2e4500dabe0009e67214ff5f5447ce83dd)

## Before activating

1. Confirm that `uv run pytest tests --tier=cpu` passes in a fresh clone with no services.
2. Confirm the tool versions in the clean checkout. uv 0.9.26 is the version that created the local `.venv`. Ruff 0.14.0 was fetched and the exact lint command passed locally. GitHub-hosted execution remains pending.
3. Move `cpu.yml` and `dependabot.yml` to the root `.github/`, and remove their draft comments.
4. Run a test pull request on all four runners. Confirm that the CPU and lint checks report deliberate failures before making them required. Follow the [hardening checklist](hardening.md#3-protected-main).

## Adopting the exact pins

This is optional. `uv.lock` already fixes the versions CI installs. Exact pins also fix the direct dependencies for anyone installing the package without the lock, but they can conflict with other packages in the same environment.

`uv.lock` records the version ranges from `pyproject.toml`, so changing one without the other makes `uv sync --locked` fail. Regenerate the lock in a scratch directory first. This needs network access.

```bash
scratch="$(mktemp -d)"
cp docs/release/v0.1.0/proposed/pyproject.toml.txt "$scratch/pyproject.toml"
cp uv.lock "$scratch/uv.lock"
env -u UV_PROJECT_ENVIRONMENT uv lock --project "$scratch"
env -u UV_PROJECT_ENVIRONMENT uv lock --check --project "$scratch"
diff -u uv.lock "$scratch/uv.lock"
```

The diff should change only the `specifier` values under `migproto`. If a package version or hash changes, stop and review it. Then:

1. Check the draft against the current root `pyproject.toml`, in case that has changed.
2. In a clean clone, copy in both scratch files and drop the draft comment. Run `uv sync --locked` and the CPU tier there.
3. Commit both files together.

`hatchling`, the build backend, is not in `uv.lock`, so it has no locked version to copy and stays unpinned.

## JavaScript

The project has no npm dependencies. The UI is plain browser JavaScript, and `scripts/demo/render.mjs` uses only Node built-ins. There is therefore no `package.json`, npm install, JavaScript lint job or npm entry in Dependabot. Adding a manifest just to satisfy a tool would describe dependencies that do not exist.

This leaves a gap: the workflow does not check JavaScript, and the UI tests do not run it in a browser. Open the UI and check it by hand after changing it.

## Manual integration

The full integration tier needs Docker, Postgres, the seed database, Saleor and the separate Tickets environment. Follow the [Tickets setup instructions](../../guides/running.md#tickets). Run integration tests on a trusted local machine, only for code you have reviewed, and never during a live experiment that uses the same database.

```bash
uv run migproto setup
uv run migproto baseline --skip-pytest
uv run pytest tests --tier=integration
uv run migproto agent-loop --proposals scripted
```

The integration tier checks its prerequisites before running and names any that are missing. Report the commit, the counts per tier, and any tier that was not run.

Never attach a laptop, database host or cluster node as a runner for pull requests.

## What Dependabot does not cover

- `UV_VERSION` and `RUFF_VERSION` in the workflow, which need manual updates
- `hatchling`
- the Docker image tags in `docker-compose.yml`

Review each update like any other change. A new `pglast`, `psycopg` or `langfuse` version also needs the integration tier, because the CPU tier does not use a real database.
