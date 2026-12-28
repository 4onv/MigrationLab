# v0.1.0 CPU CI and dependency pins

Status: draft, 2026-12-27. The workflow has been parsed locally. Running the jobs on GitHub is pending. The files are in `proposed/`, which GitHub does not read for workflows or Dependabot.

| Draft | Purpose |
|---|---|
| [cpu.yml](proposed/.github/workflows/cpu.yml) | Tests and lint on every pull request |
| [dependabot.yml](proposed/.github/dependabot.yml) | Weekly update pull requests for uv packages and GitHub Actions |
| [pyproject.toml.txt](proposed/pyproject.toml.txt) | Direct dependencies pinned to the versions in `uv.lock` |

## What the workflow does

- Runs on `pull_request`, on GitHub-hosted Ubuntu, with a read-only token. It uses no secrets, Docker, database, model or GPU.
- **Tests:** installs from `uv.lock` with `uv sync --locked`, which fails if the lock is out of date. Then it runs `pytest tests --tier=cpu`.
- **Lint:** Ruff with only `E9,F63,F7,F82`, which cover syntax errors, some invalid comparisons and statements, and undefined names. It does not check style or formatting.

## Test tiers

The `--tier` option comes from [tests/conftest.py](../../../tests/conftest.py), which was uncommitted work in progress when this was written. If its names change, update the workflow.

| Tier | Contents | In CI |
|---|---|---|
| `unit` | Tests with no service or local-file marker | Yes |
| `replay` | `test_adapter.py` and `test_replay_examples.py` in `tests/memory/`, `test_ui.py` in `tests/ui/` | Yes |
| `integration` | Marked `postgres`, `seed` or `saleor` | No |
| `local` | Marked `local_artifacts`: files that are not in Git | No |

- `cpu` means `unit` plus `replay`.
- **Any skip fails the run.** Tests declare what they need with a marker instead of skipping. The local tier checker passed all 17 cases, including unexpected skips and simulated missing prerequisites.
- The command matches the one in [tiers.md](tiers.md), which was still being written. The workflow also names `tests` explicitly and omits `-q`.

Both jobs pin the same verified commit. [actions/checkout commit](https://github.com/actions/checkout/commit/de0fac2e4500dabe0009e67214ff5f5447ce83dd)

## Before activating

1. Commit the test markers and `tests/conftest.py`. Confirm that `uv run pytest tests --tier=cpu` passes in a fresh clone with no services.
2. Confirm the tool versions in the clean checkout. uv 0.9.26 is the version that created the local `.venv`. Ruff 0.14.0 was fetched and the exact lint command passed locally. GitHub-hosted execution remains pending.
3. Move `cpu.yml` and `dependabot.yml` to the root `.github/`, and remove their draft comments.
4. Open a test pull request with a deliberate failure and confirm that both jobs report it. Only then make them required checks, as described in the [hardening checklist](hardening.md#3-protected-main).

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

Integration tests need Docker, Postgres, the seed database and Saleor. Run them on a trusted local machine, only for code you have reviewed, and never during a live experiment that uses the same database.

```bash
uv run migproto setup
uv run migproto baseline --skip-pytest
uv run pytest tests --tier=integration
uv run migproto agent-loop --proposals scripted
```

The integration tier stops before running any test if Postgres, the seed or Saleor is missing, and names what is missing. Report the commit, the counts per tier, and any tier that was not run. A green CPU check says nothing about integration.

Never attach a laptop, database host or cluster node as a runner for pull requests.

## What Dependabot does not cover

- `UV_VERSION` and `RUFF_VERSION` in the workflow, which need manual updates
- `hatchling`
- the Docker image tags in `docker-compose.yml`

Review each update like any other change. A new `pglast`, `psycopg` or `langfuse` version also needs the integration tier, because the CPU tier does not use a real database.
