# v0.1.0 model-free quickstart

Status: draft, 2026-12-27. The full quickstart script was tested with fake `docker`, `git` and `uv` commands. The replay launcher passed its local checks and the SQL smoke passed all five checks in Docker. The full Saleor quickstart still needs a clean-machine run, and its first-run time is unknown.

| Path | What it executes | Is it a review? |
|---|---|---|
| [Quickstart](#run-it) | The existing runner, on real Saleor servers and Postgres, with prepared plans | Yes, a **scripted** one. No model writes the plans |
| [SQL smoke](#proposed-sql-smoke) (proposed) | One hand-written SQL file on one small table | No |
| [Replay](../../../README.md#try-it-without-a-gpu) | Nothing. It shows earlier recorded runs | No |

## Run it

You need Linux, Docker with Compose, `git`, `uv`, `libmagic`, and free ports 55432, 56379, 8001 and 8002. From the repository root:

```bash
bash scripts/quickstart.sh
```

It takes no arguments and stops at the first failure:

| Step | Command | Effect |
|---|---|---|
| 1 | `uv sync --locked` | Installs this project's environment in `.venv` |
| 2 | `migproto setup` | Starts Postgres and Valkey from [docker-compose.yml](../../../docker-compose.yml), then fetches Saleor and builds its versions and environment in `vendor/` |
| 3 | Read-only seed check | Stops if a different or incomplete `migproto_seed` database exists |
| 4 | `migproto baseline --skip-pytest` | Creates the standard test data, or reuses it, and checks the old app |
| 5 | `migproto agent-loop --proposals scripted` | Runs [plan_v1](../../../research/scenarios/proposals/scripted/plan_v1.json), then the revised [plan_v2](../../../research/scenarios/proposals/scripted/plan_v2.json) |

The sample is the default `rename-note` scenario: Saleor's `account_user.note` becomes `customer_note`. The first plan should **fail**, because old-app writes after the backfill never reach the new column. The second should **pass**. The script exits 0 only if the loop ends in a pass.

The first run needs the network for Python packages, two container images and the public Saleor source.

## What it changes

- **Results:** each command adds a new directory under `runs/`. Existing ones are not changed.
- **Seed database:** a matching seed is reused. A different one, such as an Olist seed, is never replaced. The script stops and prints the command that would replace it.
- **Vendor:** an existing Saleor clone and worktrees are reused. Saleor's environment is synced to its lock file.
- **Credentials:** API keys, tokens, model and tracing settings, and every `MIGPROTO_*` variable are removed for the child commands, and `.env` is not read. Proxy and `DOCKER_*` settings are kept, and Docker and Git can still use their own configuration files. Saleor's `admin` and `saleor` logins are local defaults.
- **Afterward:** Postgres and Valkey keep running. `docker compose stop` stops them. Postgres data is in memory, so stopping it discards **every** database there, including the seed.

Do not run it during an experiment. The services, seed and app ports are shared between checkouts, and the lock covers only one checkout. A process with its own `MIGPROTO_LOCK_PATH` is not blocked either.

## What a pass means

The scripted plans passed this project's own checks for this data, these versions and this sequence of requests. The checks were written here and are not Saleor's tests, which this script does not run. A pass says nothing about model quality, production safety, concurrency or other migrations.

## Proposed SQL smoke

These files are **drafts and are not active**. The Compose smoke passed all five SQL checks using the cached image. The image emitted a nonfatal locale warning.

- [compose.quickstart.yaml](proposed/compose.quickstart.yaml)
- [quickstart.sql](proposed/quickstart.sql)

From the repository root:

```bash
docker compose -f docs/release/v0.1.0/proposed/compose.quickstart.yaml run --rm smoke
```

It starts the stock `postgres:15-alpine` image in one throwaway container and creates `migproto_run_quickstart` on `127.0.0.1` **inside that container**. There is no network or published port, data stays in memory, and the only file mounted is the SQL file, read-only. Docker downloads the image if it is missing.

The SQL checks five things and exits nonzero at the first error:

1. An immediate rename breaks the old query.
2. The backfill preserves every value, including `NULL` and empty text.
3. Old writes are visible to the new version.
4. New writes are visible to the old version.
5. The final table holds exactly the expected rows.

**Limits.** "Old" and "new" are SQL statements taking turns in one session, not two applications. The smoke does not use Saleor, the runner, its checks, an agent or a model, and it writes no run record. It does not test concurrency, locks, large tables or rollback. Do not report it as a review, a benchmark result or evidence that a migration is safe.
