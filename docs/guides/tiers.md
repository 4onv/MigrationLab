# Test tiers

Status: Package 2 of the [open-source plan](../release/open-source-implementation.md#package-2-test-tiers-and-cpu-ci), in use since 2026-12-28. [CI](../../.github/workflows/cpu.yml) runs the full CPU tier on Ubuntu and macOS and a [portable subset](running.md#native-windows) on Windows.

## CPU commands

```bash
uv sync --locked                       # the only step that needs the network
uv run --no-sync pytest -q --tier cpu
```

After changing the tier rules below, also run their checker. It simulates missing prerequisites and complements the CPU tests. The CI workflow runs it on Ubuntu after them, and it passed there in the [2026-12-28 baseline runs](../release/v0.1.0/ci.md), which do not cover later changes:

```bash
uv run --no-sync python scripts/release/check_tiers.py
```

No service, secret, Docker or Saleor checkout is needed. Leave `UV_PROJECT_ENVIRONMENT` unset. Exit code 0 is the only success.

## Tiers

| `--tier` | Contains | Needs | Tests |
|---|---|---|---|
| `unit` | Every test without a marker below | Python environment | 1,351 |
| `replay` | `test_adapter.py` and `test_replay_examples.py` in `tests/memory/`, `test_ui.py` and `test_portable_replay.py` in `tests/ui/` | Same | 71 |
| `cpu` | `unit` and `replay` | Same | 1,422 |
| `integration` | Tests marked `postgres`, `seed`, `saleor` or `tickets` | All four, on a trusted local machine | 207 |
| `local` | Tests marked `local_artifacts` | Saved Phase 5 runs that are not in git. One test also needs Saleor | 5 |
| `all` (default) | Everything | Everything above | 1,634 |

Counts are from the [latest development clone check](#third-development-clone-check-2026-12-28) of `0bf6b39`. Every run prints its own counts and deselected tiers.

## Rules

[tests/conftest.py](../../tests/conftest.py) holds the markers and the checks.

- **A missing prerequisite stops the run before any test**, with exit code 4 and the missing item named. This also applies without `--tier`, to whatever is selected.
- **`--tier integration` always needs Postgres, the seed, Saleor and the tickets environment**, even if `-k` or `-m` selects less.
- **Any skip or xfail fails the run.** So does a run in which no test passed.
- **An unknown marker stops the run**, so a misspelled marker cannot move a test into the CPU tier.
- **A test without `postgres` or `seed` fails if it calls `psycopg.connect`**, even where a server is running.

Install the tickets environment once (this may download packages). The first line keeps an existing one:

```bash
test -x examples/apps/tickets/.venv/bin/python || uv venv --python 3.12 examples/apps/tickets/.venv
uv pip install --python examples/apps/tickets/.venv/bin/python -r examples/apps/tickets/requirements.lock
```

`seed` implies `postgres`. The Saleor check looks for its Python and every worktree's `manage.py`; it does not start them. The seed check looks for the database, not its contents. Valkey has no marker and is not checked.

## Evidence

### Test layout check, 2026-12-28

- A clean Linux archive of `f060c3d` passed 1,422 CPU tests (1,351 unit and 71 replay), with 212 deselected and zero skips in 36.40 s.
- The existing Linux checkout passed all 5 local artifact tests, with 1,629 deselected and zero skips in 9.23 s. The tier checker passed all 18 cases with simulated prerequisites.
- Docker was unavailable, so the 207 integration tests were not run for this revision.

### Development clone check, 2026-12-28

Development verification only. `fdb7526` is not a nominated release candidate.

- **Source:** a new local clone of `dev` (`git clone --no-local --single-branch`, no tags) at `fdb752609914843b95e7992a948448821673eca0`, on the existing Linux machine.
- **Commands:** `uv sync --locked --offline` from the local uv cache, then `uv run --no-sync pytest tests --tier=cpu`.
- **Result:** 1,422 passed (1,351 unit, 71 replay), 212 deselected (207 integration, 5 local), zero skips in 38.56 s.
- **Not covered:** the integration and local tiers in the clone, a new machine, a network install or hosted CI.

### Second development clone check, 2026-12-28

Development verification only, on the existing Linux machine. The clone was a new local one of `dev` at `90fc95d8ae722b054fbc9fc8cf424653caa2887f` (`git clone --no-local --single-branch --branch dev --no-tags`), with an offline locked sync from the uv cache.

- **CPU tier.** 1,422 passed (1,351 unit, 71 replay) with 212 deselected and zero skips in 34.83 s.
- **Replay.** The README's `migproto replay` returned HTTP 200 for the root and a detail page and served 5 recorded examples. Among them, `agent-repair-move-columns` shows attempt 1 FAIL and attempt 2 PASS on recorded project checks. No new review or Saleor test ran, and no browser rendering was checked.
- **Tickets.** The [Tickets guide](running.md#tickets) was followed in the same clone, with a fresh Tickets environment, requirements installed offline and the existing healthy local Docker PostgreSQL. Scripted staged run `20261228-155431-staged` passed 43 project checks on 1 attempt (Runner PASS, no second judge). `tests/apps/test_ticket_runs.py` passed all 32 integration tests in 41.73 s with no skips.
- **Replay launcher.** At `90fc95d`, `scripts/replay_examples.sh` served 5 fixtures with HTTP 200 and stopped cleanly.
- **Saleor.** A separate clone of `90fc95d` ran the [scripted quickstart](../release/v0.1.0/quickstart.md#development-run-2026-12-28).
- **Not covered.** The complete integration tier, the local tier or a new machine.

### Third development clone check, 2026-12-28

Development verification only, on the existing Linux machine. A new clean local clone of `dev` at `0bf6b39b26db187a3375aa0921dc1065108b8737` (`git clone --no-local --single-branch --branch dev --no-tags`) was synced with `uv sync --locked --offline`.

- **Package metadata.** The `importlib.metadata` Summary for `migproto` matched the new two-app description.
- **CPU tier.** `uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider tests --tier=cpu` gave 1,422 passed (1,351 unit, 71 replay), 212 deselected and zero skips in 38.55 s.
- **Not covered.** Tickets, Saleor, replay, the integration and local tiers or a new machine.

### Other results

| Check | Result |
|---|---|
| Full suite in the existing Linux checkout, 2026-12-28: `uv run --offline --no-sync --no-env-file pytest -q` | 1,634 passed, zero skips in 530.95 s. Same runner code and tests as `fdb7526`. Documentation and configuration edits and local commits were completed during the run, so it is not a clean-commit result |
| Clean `git archive` of `752886a` on Linux, 2026-12-28, offline locked sync from the uv cache | 1,352 CPU tests passed (1,281 unit, 71 replay). Replay served 5 recorded runs |
| GitHub CI, 2026-12-28: [`dev` at `752886a`](https://github.com/harsha711/MigrationLab/actions/runs/52391107492), [`main` at `ccbb9a3`](https://github.com/harsha711/MigrationLab/actions/runs/52374494817) | Passed: full CPU tier on Ubuntu and both macOS architectures, portable subset on Windows, lint |
| CPU verification before those commits: fresh checkout with working changes overlaid, offline locked sync, no `vendor/`, `runs/` or `.claude/` | 1,326 passed (1,267 unit, 59 replay), 189 deselected (184 integration, 5 local), zero skips in 31.94 s. 1,515 collected. |
| Final focused Tickets verification | 9 passed in 27.20 s, zero skips or errors. All database and port cleanup checks passed. |
| Earlier Tickets tree, before the plan-ID fixes, tiers split into parallel parts | 1,246 CPU, 184 integration and 5 local tests passed, zero skips |
| Earlier tree: CPU tier, offline locked sync in the fresh checkout with changes overlaid | 1,096 passed (1,037 unit, 59 replay), 180 deselected (175 integration, 5 local), 0 skipped in 28.23 s |
| Earlier tree: integration tier on the existing trusted setup | 175 passed in 379.95 s, zero skips, errors or failures |
| Local tier on the existing trusted setup | 5 passed in 2.90 s, zero skips, errors or failures |
| CPU tier with Postgres, Saleor and `runs/` simulated as missing | Passed |
| Integration with Postgres, the seed, Saleor or the tickets environment simulated as missing | Exit 4 each time, item named, no test run |
| All cases in [check_tiers.py](../../scripts/release/check_tiers.py) | 18 of 18 |

The earlier Tickets tree's CPU, integration and local tiers ran in separate invocations. The 1,326-test CPU checkout includes the plan-ID fixes. It did not rerun the entire integration or local tier. The 1,096 CPU and 175 integration results predate Tickets.

The simulation replaces `psycopg.connect` and the Saleor paths in child processes. No service was stopped or contacted.

**Skip reasons:** none. The old skips for Postgres, the seed, Saleor worktrees and saved runs are now markers.

### Release candidate clone check, 2026-12-28

A fresh local clone of `aef1aa5` on Linux, after `uv sync --locked`:

- **CPU tier.** 1,422 passed with zero skips, run as four parallel groups with `pytest -q -p no:cacheprovider --tier=cpu`: 403 in `tests/agents`; 389 in `tests/release`, `tests/evaluation` and `tests/gym`; 256 in `tests/ui` and `tests/memory`; 374 in the other folders.
- **Tier rules and lint.** 18 of 18 tier checks and Ruff 0.14.0 passed.
- **Replay.** `migproto replay` started, loaded the five recorded examples and served its page.
- **Not run in this clone.** Integration and local tests, a Saleor or Tickets migration, and Saleor's own tests. Integration (207) and local (5) tests passed at `1123382` in the working checkout. Since then only documents, comments and docstrings have changed.

Fresh-clone result: PASS for commit `aef1aa5f804226ddf94e0f9445781d73d26e1c6b`

## Not verified

- **No release commit has been nominated or approved.** The clone results cover `fdb7526`, `90fc95d` and `0bf6b39` within the limits above, so test the approved commit.
- The complete integration tier and the local tier have not been run from a fresh clone. At `90fc95d`, only the Tickets integration tests in `test_ticket_runs.py` were.
- WSL2, and real database runs on anything but Linux.
- Two tests in `test_strict_runs.py` inherit `seed` from their file and may need less: `test_clients_share_one_login` needs no database, and `test_the_number_of_large_runs_at_once_can_be_raised` needs only Postgres.
