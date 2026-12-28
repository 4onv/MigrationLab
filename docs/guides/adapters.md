# Backend adapters in the staged runner

Status: implemented 2026-12-27. The runner supports two applications: Saleor and the bundled [tickets](#tickets-the-second-application) application. Both use PostgreSQL and Django.

[`databases/base.py`](../../migproto/databases/base.py) and [`runner/migration_engine.py`](../../migproto/runner/migration_engine.py) name the database and migration operations that [`staged.py`](../../migproto/runner/staged.py) already used. The staged path now calls them through these interfaces.

| Interface | Operations | Reference implementation |
|---|---|---|
| `DatabaseAdapter` | `run_guarded`, `columns` | `PostgresAdapter`, a thin layer over [`db.py`](../../migproto/databases/postgresql/db.py) |
| `MigrationEngine` | `sqlmigrate`, `apply_migration`, `reverse_to_previous` | `DjangoMigrationEngine`, built from a `manage.py` function, an app label and one previous migration |

**Default.** `staged.run` uses PostgreSQL and the Django migrations of the scenario's application unless Python code passes `database=` or `migrations=`. The CLI, `runner_api.execute_plan` and agents cannot select a backend.

## What stays in the runner

- Stage order, mandatory checks, the retirement gate and verdicts.
- Creating and dropping run databases. The name guard applies whichever adapter is passed.
- Deciding whether a connection was lost and when a repeated backfill has finished.

## Limits

- **An injected adapter is trusted code.** `PostgresAdapter` keeps both guards in `db.run_guarded`. Another implementation must provide its own. Plan validation still applies the statement denylist first, but scenario `prepare_sql` relies on the adapter alone.
- **Rollback has one target.** `reverse_to_previous` goes to the migration fixed when the engine was built. It undoes Django migrations only, not plan SQL.
- **No lock or schema-diff operations.** The interfaces make no promise about either.
- **Plan IDs and artifact paths.** The runner validates the plan ID before writing plan artifacts. An invalid ID is reported as null on refusal. The database label is bounded to 30 ASCII characters, with a hash-derived label for valid IDs that fall outside the label alphabet. See [plan-ID tests](../../tests/definitions/test_plan_identifier.py).
- **A failed `sqlmigrate` stops the deploy.** In both deploy modes, a nonzero exit records `<stage>.sqlmigrate` with `outcome: error`, the exit code and the end of stderr. The run halts before `migrate` or the new app starts, then cleans up as usual. Previously the exit code was ignored, so a failure with no output passed the "state only" check. A successful `sqlmigrate` records the same checks as before. Exit 0 with empty output is still accepted.

## Tickets, the second application

`migproto staged --scenario tickets-rename-memo` renames `memo` to `internal_memo` through the same `execute_plan` path. `staged.py` keeps stage order, the retirement gate, cleanup and the verdict, and calls one small class per application for the rest. [`ticket_app.py`](../../migproto/apps/tickets/ticket_app.py) runs the servers and seed, and [`ticket_checks.py`](../../migproto/apps/tickets/ticket_checks.py) holds the checks.

Results on real PostgreSQL and Django servers, 2026-12-27. This project wrote the application, plans and checks. Report a success as "Runner PASS, no second judge", and never add it to Saleor results.

| Plan | Result |
|---|---|
| `staged` | PASS, and every mandatory check ran |
| `immediate` | FAIL, all four cross-version cases |
| `copy-without-sync` | FAIL, all four cross-version cases |
| `early-contract` | FAIL, contract refused by the retirement gate |
| `missing-column` | FAIL, column and preservation checks during expand |

- **First real run.** Every plan was rejected at validation, because the command passed its default `--rows 100000` and tickets refuses rows. Two of the bad plans also lacked the required contract stage. Offline tests had missed both. A plan rejected that way also reports `FAIL`, so the tests require each bad plan to pass validation and fail its own check.
- **Refused:** strict checks, `--rows`, `--seed`, `--keep-db`, rollback checks and extra tests. Agents, Gym and Saleor's judge do not accept tickets.
- **What it shows.** The runner's staged path is not tied to Saleor's schema or API. Another framework, database or a larger application is untested.

### Isolated staged CLI check

Run `20261227-234558-staged/a1` used the temporary checkout, a fresh isolated Tickets environment installed from the offline lock and the existing local PostgreSQL server. The staged plan passed all 43 runner checks. Every mandatory check type had a positive count. No new run databases or open app ports remained after the command. All nine focused Tickets tests passed in 27.20 s with zero skips or errors, including database and port cleanup.

**Runner PASS, no second judge.** This project wrote the app and checks. The result applies to the versions, data and request sequence exercised by this run.

| App version | Source SHA-256 |
|---|---|
| `tickets-old` | `35217aaa2f1cdaee94d46ae73891ca5014bfaccc744a8c741576dfadfa130eec` |
| `tickets-new` | `fd80c0b2ce425ded941d9711238cf863b32c950a626f61ece9ff4d87b62bf585` |

## Remaining Saleor dependencies

The agents, dry run (`preflight.py`), strict checks, synthetic traffic, seed and second judge work only with Saleor. The empty-pass gate (`mandatory_checks_ran`) applies only to tickets. Enabling it for Saleor needs the maintainer's approval, because it could change recorded verdicts.

## Tests

[`tests/release/test_release_adapters.py`](../../tests/release/test_release_adapters.py) replaces connections, subprocesses, servers and checks, so it needs no services. It covers the order and arguments of every backend call in a full plan, failed and irreversible migrations, a failed `sqlmigrate` in both deploy modes, the retirement gate, a lost connection, cleanup, injection and both SQL guards. Real runs are covered by [`tests/apps/test_ticket_runs.py`](../../tests/apps/test_ticket_runs.py) for tickets and by the integration tier and scripted loop for Saleor.

```bash
uv run --offline --no-sync pytest -q -p no:cacheprovider \
  tests/release/test_release_adapters.py tests/runner/test_infrastructure_errors.py \
  tests/core/test_guard_and_schema.py tests/definitions/test_scenarios.py tests/runner/test_runner_api.py
```

Before merging, also run the full suite and `uv run migproto agent-loop --proposals scripted`, which need local services.

**Phase 9.** The source digest covers `migproto/**/*.py`. The [offline recheck](../../research/decisions/adaptive-migration-review.md#release-preparation-note-2026-12-27) reached the expected first retry for all eight cells on the reviewed working tree. Repeat it on the approved revision before any live run.
