# Test tiers

Status: Package 2 of the [open-source plan](../release/open-source-implementation.md#package-2-test-tiers-and-cpu-ci), 2026-12-27. Uncommitted. The CI workflow is a separate change.

## Command for CPU CI

```bash
uv sync --locked                       # the only step that needs the network
uv run --no-sync pytest -q --tier cpu
uv run --no-sync python scripts/release/check_tiers.py   # checks the rules below
```

No service, secret, Docker or Saleor checkout is needed. Leave `UV_PROJECT_ENVIRONMENT` unset. Exit code 0 is the only success.

## Tiers

| `--tier` | Contains | Needs | Tests |
|---|---|---|---|
| `unit` | Every test without a marker below | Python environment | 1,280 |
| `replay` | `test_adapter.py` and `test_replay_examples.py` in `tests/memory/`, `test_ui.py` and `test_portable_replay.py` in `tests/ui/` | Same | 70 |
| `cpu` | `unit` and `replay` | Same | 1,350 |
| `integration` | Tests marked `postgres`, `seed`, `saleor` or `tickets` | All four, on a trusted local machine | 184 |
| `local` | Tests marked `local_artifacts` | Saved Phase 5 runs that are not in git. One test also needs Saleor | 5 |
| `all` (default) | Everything | Everything above | 1,539 |

Counts come from the clean Linux snapshot at `9905e40` with portability changes overlaid on 2026-12-28. Every run prints its own counts and deselected tiers. [Verification details](../../research/decisions/adaptive-migration-review.md#portability-verification-2026-12-28)

## Rules

[tests/conftest.py](../../tests/conftest.py) holds the markers and the checks.

- **A missing prerequisite stops the run before any test**, with exit code 4 and the missing item named. This also applies without `--tier`, to whatever is selected.
- **`--tier integration` always needs Postgres, the seed, Saleor and the tickets environment**, even if `-k` or `-m` selects less.
- **Any skip or xfail fails the run.** So does a run in which no test passed.
- **An unknown marker stops the run**, so a misspelled marker cannot move a test into the CPU tier.
- **A test without `postgres` or `seed` fails if it calls `psycopg.connect`**, even where a server is running.

Install the tickets environment once (this may download packages):

```bash
uv venv --python 3.12 examples/apps/tickets/.venv
uv pip install --python examples/apps/tickets/.venv/bin/python -r examples/apps/tickets/requirements.lock
```

`seed` implies `postgres`. The Saleor check looks for its Python and every worktree's `manage.py`; it does not start them. The seed check looks for the database, not its contents. Valkey has no marker and is not checked.

## Evidence

| Check | Result |
|---|---|
| Final CPU verification: fresh checkout with working changes overlaid, offline locked sync, no `vendor/`, `runs/` or `.claude/` | 1,326 passed (1,267 unit, 59 replay), 189 deselected (184 integration, 5 local), zero skips in 31.94 s. 1,515 collected. |
| Final focused Tickets verification | 9 passed in 27.20 s, zero skips or errors. All database and port cleanup checks passed. |
| Earlier Tickets tree, before the plan-ID fixes, tiers split into parallel parts | 1,246 CPU, 184 integration and 5 local tests passed, zero skips |
| Earlier tree: CPU tier, offline locked sync in the fresh checkout with changes overlaid | 1,096 passed (1,037 unit, 59 replay), 180 deselected (175 integration, 5 local), 0 skipped in 28.23 s |
| Earlier tree: integration tier on the existing trusted setup | 175 passed in 379.95 s, zero skips, errors or failures |
| Local tier on the existing trusted setup | 5 passed in 2.90 s, zero skips, errors or failures |
| CPU tier with Postgres, Saleor and `runs/` simulated as missing | Passed |
| Integration with Postgres, the seed, Saleor or the tickets environment simulated as missing | Exit 4 each time, item named, no test run |
| All cases in [check_tiers.py](../../scripts/release/check_tiers.py) | 18 of 18 |

The earlier Tickets tree's CPU, integration and local tiers ran in separate invocations. The final CPU checkout includes the plan-ID fixes. It did not rerun the entire integration or local tier. The 1,096 CPU and 175 integration results predate Tickets.

The simulation replaces `psycopg.connect` and the Saleor paths in child processes. No service was stopped or contacted.

**Skip reasons:** none. The old skips for Postgres, the seed, Saleor worktrees and saved runs are now markers.

## Not verified

- **The approved release commit still needs verification.** The fresh checkout included overlaid working changes, which may differ from the final approved files.
- Two tests in `test_strict_runs.py` inherit `seed` from their file and may need less: `test_clients_share_one_login` needs no database, and `test_the_number_of_large_runs_at_once_can_be_raised` needs only Postgres.
