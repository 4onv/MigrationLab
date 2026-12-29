# v0.1.0 CPU CI and dependency pins

Status: active since 2026-12-28, by Harsha's decision. The workflow and Dependabot files are in `.github/`. Exact dependency pins are optional and not adopted.

**Baseline runs, 2026-12-28:** [`main`](https://github.com/harsha711/MigrationLab/actions/runs/52450942268) and [`dev`](https://github.com/harsha711/MigrationLab/actions/runs/52450533804), both at `1959374`, passed the baseline CPU checks on Ubuntu (including the tier rules), both macOS architectures, Windows (portable subset) and lint. They do not cover WSL2 or any real database. No hosted results exist for the current local changes.

**Dependency pull requests, checked 2026-12-28.** PRs [#8](https://github.com/harsha711/MigrationLab/pull/8) (`actions/checkout`), [#10](https://github.com/harsha711/MigrationLab/pull/10) (`pglast`) and [#11](https://github.com/harsha711/MigrationLab/pull/11) (`pytest`) targeted `main` from base `8a52f07`, which predates the server fixes in `2dc0238` and `ab68a1b`. Their runs ([#8](https://github.com/harsha711/MigrationLab/actions/runs/52366235121), [#10](https://github.com/harsha711/MigrationLab/actions/runs/52366294917), [#11](https://github.com/harsha711/MigrationLab/actions/runs/52366312815)) show the same failure types, which are Tickets server starts and replay readiness on macOS and an interrupted stop assertion on Windows. These failures are not evidence that the updates are incompatible. Each needs a refresh against the current base and a rerun. The latest run for [#9](https://github.com/harsha711/MigrationLab/pull/9) (`langfuse`) [passed](https://github.com/harsha711/MigrationLab/actions/runs/52374920810).

**Branches:** `main` is the default branch, and pull requests and Dependabot updates target it for now. Contributions [move to `dev` starting with the next release](../../roadmap.md#branches-and-releases).

| File | Purpose |
|---|---|
| [cpu.yml](../../../.github/workflows/cpu.yml) | CPU test matrix and Linux lint on every pull request and every push to `main` or `dev` |
| [dependabot.yml](../../../.github/dependabot.yml) | Weekly update pull requests for uv packages and GitHub Actions |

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
- **Any skip or xfail fails the run.** Tests declare what they need with a marker. The [tier checker](../../../scripts/release/check_tiers.py) runs on Ubuntu only, after the full CPU tier. Its last recorded local run passed all 18 cases, including unexpected skips and simulated missing prerequisites. It also passed on GitHub in the baseline runs above.
- The full CPU command follows [tiers.md](../../guides/tiers.md) and names `tests` explicitly. The Windows command lists each selected module.

The jobs pin the same checkout commit. [actions/checkout commit](https://github.com/actions/checkout/commit/de0fac2e4500dabe0009e67214ff5f5447ce83dd)

## Activation status

As of 2026-12-28:

1. **Done:** the CPU tier passed in a clean Linux `git archive` of `752886a` with an offline locked sync: 1,352 tests (1,281 unit, 71 replay).
2. **Done:** the pinned uv 0.9.26 and Ruff 0.14.0 ran on GitHub-hosted runners on 2026-12-28, for [`dev` at `752886a`](https://github.com/harsha711/MigrationLab/actions/runs/52391107492) and [`main` at `ccbb9a3`](https://github.com/harsha711/MigrationLab/actions/runs/52374494817).
3. **Done:** `cpu.yml` and `dependabot.yml` are in the root `.github/`.
4. **Not recorded:** a test pull request showing that deliberate CPU and lint failures block a merge. The five checks are already required. See the [hardening checklist](hardening.md#3-protected-main).

## Adopting the exact pins

This is optional. `uv.lock` already fixes the versions CI installs. Exact pins also fix the direct dependencies for anyone installing the package without the lock, but they can conflict with other packages in the same environment.

`uv.lock` records the version ranges from `pyproject.toml`, so changing one without the other makes `uv sync --locked` fail. Regenerate the lock in a scratch directory first. This needs network access.

Copy the root [`pyproject.toml`](../../../pyproject.toml) and `uv.lock` into a scratch directory, and set each direct dependency there to `==` its version in `uv.lock`:

```bash
scratch="$(mktemp -d)"
cp pyproject.toml uv.lock "$scratch/"
# Edit the direct dependency versions in "$scratch/pyproject.toml" before continuing.
env -u UV_PROJECT_ENVIRONMENT uv lock --project "$scratch"
env -u UV_PROJECT_ENVIRONMENT uv lock --check --project "$scratch"
diff -u uv.lock "$scratch/uv.lock"
```

The diff should change only the `specifier` values under `migproto`. If a package version or hash changes, stop and review it. Then:

1. In a clean clone, copy in both scratch files. Run `uv sync --locked` and the CPU tier there.
2. Commit both files together.

`hatchling`, the build backend, is not in `uv.lock`, so it has no locked version to copy and stays unpinned.

## JavaScript

The project has no npm dependencies. The UI is plain browser JavaScript, and `scripts/demo/render.mjs` uses only Node built-ins. There is therefore no `package.json`, npm install, JavaScript lint job or npm entry in Dependabot. Adding a manifest just to satisfy a tool would describe dependencies that do not exist.

This leaves a gap: the workflow does not check JavaScript, and the UI tests do not run it in a browser. Open the UI and check it by hand after changing it.

## Manual integration

The full integration tier needs Docker, Postgres, the seed database, Saleor and the separate Tickets environment. Run integration tests on a trusted local Linux machine with Docker already running, only for code you have reviewed, and never during a live experiment that uses the same database. The `test -x` line keeps an existing Tickets environment.

```bash
unset UV_PROJECT_ENVIRONMENT
uv sync --locked
test -x examples/apps/tickets/.venv/bin/python || uv venv --python 3.12 examples/apps/tickets/.venv
uv pip install --python examples/apps/tickets/.venv/bin/python -r examples/apps/tickets/requirements.lock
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
