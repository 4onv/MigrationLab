# Open-source implementation plan

Status: proposed, 2026-12-27. Audited baseline: `b1747e9`, plus uncommitted local work. Nothing here is built unless it is listed under [What exists](#what-exists-today). This plan does not approve commits, publication, GPU time or spending, and it changes no experiment.

**Note, 2026-12-28.** This is the original plan, kept as a record. Parts of it have since been built, so do not rerun its [first-PR prompt](#prompt-for-the-first-pr) or read "today" below as current. For current state, see the [README](../../README.md), the [roadmap](../roadmap.md) and [v0.1.0 preparation](v0.1.0/README.md). Pull requests target `main` until the next release.

**Handoff.** Reading this file is not a request to build anything.

## Goal

MigrationLab should be a CPU-first, open-source framework that runs and evaluates database migrations while two application versions share one database. PostgreSQL comes first. Saleor stays the main benchmark, and the existing agents become reference clients of the runner.

A result covers only the conditions tested. The project does not claim novelty, production safety or support for every application.

The [research direction](../../research/decisions/adaptive-migration-review.md) continues separately under its own rules, including the 33B total parameter limit for small-model systems. No package needs a GPU, a Slurm cluster or a paid service. NVIDIA Brev stays prohibited, and contributors get no cluster access.

## Read first

| Source | Why |
|---|---|
| [Root AGENTS.md](../../AGENTS.md) | Evidence, compute, hidden-answer and development rules |
| [Agent AGENTS.md](../../migproto/agents/AGENTS.md) | Rules for the agent layer |
| [README](../../README.md) | Current commands and stated limits |
| [Adaptive review decision](../../research/decisions/adaptive-migration-review.md) | Research status and tracker |
| [Phase 9 protocol](../../research/decisions/phase9-fixed-draft-pairs.md) | Files that must not change during the experiment |

## What exists today

| Capability | Current code | Needs |
|---|---|---|
| Replay of recorded runs | `migproto ui`, five fixtures in [examples](../../examples/README.md) | Python environment only |
| Execution of one plan | `migproto staged --scenario ID --plan FILE`, through [`execute_plan`](../../migproto/runner_api.py) | Docker, Saleor setup, seed database |
| Scripted review | `migproto agent-loop --proposals scripted` | Same as above |
| Live review | `migproto agent-loop --proposals llm` | Same, plus a model endpoint |
| Scoring one answer | [`research/evaluation/gym/verify_cli.py`](../../research/evaluation/gym/verify_cli.py) | Same as execution, no model |

A replay shows an earlier result. It does not execute a migration, so reports must keep the two apart.

There is no root license, contributing guide, security policy or CI workflow.

### Judges

| Application | First judge | Second judge | How to report a success |
|---|---|---|---|
| Saleor | This project's runner and checks | [Saleor's own tests](../../research/evaluation/saleor-judge/README.md), run after the review | Passed only if both pass. Show both results |
| Tickets (Package 6) | This project's runner and checks | None | "Runner PASS, no second judge" |

A tickets success is not equivalent to a Saleor pass. Never add the two together or describe tickets as independently judged. A missing or unrun second judge is unknown, not a pass.

## Protect the current work

The working tree mixes tracked edits with untracked files for Phase 9, failure context and the UI story.

- **A fresh clone differs from this tree.** For example, the edited [index.html](../../migproto/ui/static/index.html) loads `story.css` and `story.js`, which are untracked. Committing only tracked edits would break that page.
- **Stage files by name.** Never use `git add -A`, and never stash, reset or reformat existing work. The maintainer chooses the reviewed snapshot for later packages.
- **Phase 9 hashes its code.** [`source_hashes`](../../scripts/arc/phase9.py) covers every `migproto/**/*.py` file and the driver. The protocol and scorer are also tied to the results. Leave all of these unchanged in the campaign checkout from first launch through scoring. A source change before launch needs a new offline check and approval.
- **Worktrees do not isolate services.** They share the Postgres port, the `migproto_seed` database, the cache and the default app ports. The default [lock](../../migproto/core/lock.py) sits under each checkout's `runs/`, so it does not stop two worktrees from colliding. Run database work serially, and never during a live campaign.

## Order of work

| Package | Result | Depends on | Changes `migproto/*.py` |
|---|---|---|---|
| 1 | Safe replay in one command | None | No |
| 2 | Explicit test tiers and CPU CI | 1 | No |
| 3 | Exports that cannot damage snapshots | None | No |
| 4 | Publication decisions | 2, 3 | No |
| 5 | Saleor behavior pinned, application boundary extracted | 2, Phase 9 scored or a separate snapshot | Yes |
| 6 | One small second application | 5 | Yes |
| 7 | Plan submission without inference | 4, 6 | Possibly |

Each package is one reviewable change. Split it if review becomes difficult.

## Package 1: replay launcher

**Problem.** The UI always loads `examples/`, but it also loads `runs/` and writes to `data/memory.sqlite` by default. Passing only `--db`, as the README does, can still show private runs. `--read-only` stops new reviews and decisions, but [chat](../../migproto/ui/chat.py) still calls a model when an endpoint is configured.

**Files.** Add `scripts/replay_examples.sh` and `tests/memory/test_replay_examples.py`. Update step 1 of the README section "Try it without a GPU". Change nothing else.

Install once, which may need the network. Clear `UV_PROJECT_ENVIRONMENT` first, or uv can sync this project into another environment, such as Saleor's.

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
```

The script wraps the existing CLI. This sketch is a starting point and is **unverified until the PR tests it**. `--no-env-file` is an option of `uv run`; confirm the flags with `uv run --help`.

```bash
#!/usr/bin/env bash
set -euo pipefail
unset UV_PROJECT_ENVIRONMENT UV_ENV_FILE \
      MIGPROTO_LLM_BASE_URL MIGPROTO_LLM_MODEL MIGPROTO_LLM_API_KEY \
      LANGFUSE_PUBLIC_KEY LANGFUSE_SECRET_KEY
port=8765   # or a validated --port value
root="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd -- "$root"
if [[ ! -x .venv/bin/migproto ]]; then
  echo "Run first: env -u UV_PROJECT_ENVIRONMENT uv sync --locked" >&2
  exit 1
fi
tmp="$(mktemp -d "${TMPDIR:-/tmp}/migproto-replay.XXXXXXXX")" || exit 1
[[ -n "$tmp" && -d "$tmp" ]] || exit 1
trap 'rm -rf -- "$tmp"' EXIT   # set only after the directory is confirmed
mkdir -- "$tmp/runs"
PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file migproto ui \
  --host 127.0.0.1 --port "$port" --read-only \
  --db "$tmp/evidence.sqlite" --runs "$tmp/runs"
```

**Tasks**

1. Accept only `--port`, an integer from 1 to 65535. Reject other arguments before creating anything.
2. If the environment is missing, print the install command and exit nonzero. Never install.
3. If the temporary directory cannot be created, exit nonzero without starting the server. Never fall back to `runs/` or `data/`.
4. Delete only the directory this process created. Do not `exec` the server, because that drops the cleanup trap. `SIGKILL` can still leave a directory behind; do not sweep up others by pattern.
5. Test the real script in a temporary copy, never by planting data in the user's `runs/` or `data/`. Confirm that the child imports `migproto` from that copy, because an editable install can point back to the original.
6. Give test processes a minimal environment, not the developer's. Use fake keys, and point both `MIGPROTO_LLM_BASE_URL` and `LANGFUSE_BASE_URL` at a recorder on `127.0.0.1` with proxies disabled. The unsafe control really does send requests, so it must have no real endpoint to reach.

**Acceptance.** The response values below come from [server.py](../../migproto/ui/server.py) and [chat.py](../../migproto/ui/chat.py) at `b1747e9`. On a newer base, reread them and assert the denial itself.

| Check | Required result |
|---|---|
| Fixtures | `/api/runs` returns exactly the five committed fixtures |
| Private run | A sentinel run and batch in the copy's `runs/` appear in neither `/api/runs` nor `/api/batches` |
| Existing store | A prepopulated `data/memory.sqlite` is neither shown nor changed, by hash |
| Missing store | If `data/memory.sqlite` is absent, it is still absent afterward |
| Configured endpoint | Chat returns `mode: facts` with null `model` and `endpoint`, and the recorder gets no request. `mode` alone proves nothing, because a failed model call also returns `facts` |
| Read-only | A valid `POST /api/review` is denied (503, `controller not available`), `/api/jobs` stays empty and no run directory appears |
| Temporary directory failure | With an unusable `TMPDIR`, the script exits nonzero and no server starts |
| Cleanup | SIGINT and SIGTERM, each sent to the process group, end the server, free the port and remove the directory |
| Test sensitivity | Without the wrapper, `migproto ui` in the copy shows the sentinel and chat reaches the recorder |

**Fixture check.** This selection passed 10 tests in the existing environment, before `--no-env-file` was added to the command. It covers four of the five fixtures; `test_ui.py` checks all five names.

```bash
env -u UV_PROJECT_ENVIRONMENT PYTHONDONTWRITEBYTECODE=1 \
  uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider tests/memory/test_adapter.py
```

**Clean-clone check.** Clone the repository into a new temporary directory with `git clone --no-local`, and check out the chosen base there. If no commit was authorized, copy in only the three changed files. `git status --porcelain --untracked-files=all` must list exactly those three, and the report must call the result uncommitted. If a commit was authorized, check out that commit instead. Install there, then run the launcher and these tests:

- `tests/memory/test_replay_examples.py`
- `tests/memory/test_adapter.py`
- `tests/ui/test_ui.py`

Report whether installation used the network.

## Prompt for the first PR

Sending this prompt authorizes one worktree, one branch and Package 1. It does not authorize a commit. To use a newer base, replace `b1747e9` with a commit you have reviewed.

```text
Implement Package 1 of docs/release/open-source-implementation.md, then stop.
BASE is b1747e9, the audited baseline. Use it even if HEAD has moved on, unless I
replaced it here with a newer commit I reviewed. Never pick a newer base yourself.

First read that plan, AGENTS.md and migproto/agents/AGENTS.md in this checkout. They
may be uncommitted or newer than BASE, so these copies win.

Protect this checkout. It has uncommitted work. Record the output of
`git status --porcelain --untracked-files=all` and a hash of `git diff --binary HEAD`.
Do not edit, stage, stash, reset or clean anything here.

Check BASE before creating anything:
- `git cat-file -e BASE^{commit}` succeeds.
- `git show BASE:README.md` has the heading "## Try it without a GPU" with a step 1.
- BASE has the `migproto ui` flags --read-only, --db and --runs.
If one fails, report it and stop.

Create a worktree outside this checkout on a new branch from BASE. Start from
../migrationLab-replay and oss/replay-launcher. If either name is taken, add the same
unused suffix to both. Never reuse, move or delete an existing path or branch.

In the worktree, change only these files:
- scripts/replay_examples.sh
- tests/memory/test_replay_examples.py
- README.md, step 1 of "Try it without a GPU"
Do not edit migproto/ or add a runner.

Write the negative tests first and show that they catch the unsafe default command.
Then add the launcher around the existing CLI. Meet every Package 1 acceptance check,
including fixtures, private sentinel, existing and missing store, and recorder.

Network: only `env -u UV_PROJECT_ENVIRONMENT uv sync --locked`, in the worktree and
the clean clone, plus loopback traffic for the UI and recorder tests. No Docker,
database server, model, real endpoint, Slurm cluster, Brev or paid service.

Run tests/memory/test_replay_examples.py, tests/memory/test_adapter.py and
tests/ui/test_ui.py in the worktree. Then do the plan's clean-clone check in a
temporary directory: a local clone at BASE with only the three changed files copied in.

Do not commit unless I explicitly authorized it in this conversation. If I did, stage
the three files by name, commit locally and check that commit in the clone instead.
Do not push, open a PR or publish anything.

Keep the worktree and branch for my review. Remove only temporary directories you
created. Compare this checkout with your first record, then report:
- BASE, worktree path, branch, and the commit ID or "uncommitted"
- changed files, commands, and exact pass, fail and skip counts
- each acceptance check, the clean-clone result and any network use
- whether this checkout is unchanged, and anything unverified
If a check fails or needs a wider change, report that and stop. Wait for my review.
Do not start Package 2.
```

## Package 2: test tiers and CPU CI

**Problem.** The database fixtures in [test_merge_data.py](../../tests/definitions/test_merge_data.py) and [test_merge_state.py](../../tests/definitions/test_merge_state.py) have no availability check. [test_preflight.py](../../tests/dry_run/test_preflight.py) checks only the connection, although it also needs the seed and the Saleor environment. Some Gym and Phase 9 tests skip without local worktrees or untracked runs.

**Tasks**

- Audit every test, then add strict markers for Postgres, seed, Saleor and local artifacts. Put the shared checks in `tests/conftest.py`.
- Give the dedicated integration command a list of required capabilities. A missing one must fail before the tests start.
- Add a CPU workflow with read-only permissions, no secrets and only the replay and unit tiers.
- Keep integration on a trusted local machine. Never run an untrusted PR on a privileged or cluster runner.

**Acceptance.** The CPU tier passes in a fresh clone without services. Stopping Postgres, removing the seed or hiding Saleor makes integration fail with the missing item named. A run with no passing tests or an unexpected skip fails.

**Report** the counts per tier, every skip reason and which tiers were not run.

## Package 3: export safety

Finish this before creating any dataset, example or demo archive.

| Script | Current risk |
|---|---|
| [export_dataset.py](../../scripts/export/export_dataset.py) | Writes to `research/snapshots/dataset/` by default. After the seed is read, it opens `reviews.jsonl` with `w`. With no matching runs it leaves that file empty and keeps old plans |
| [export_example.py](../../scripts/export/export_example.py) | Deletes the target before checking the source. The name is not confined to `examples/`. Call errors are written without the text sanitizer |
| [export_demo_runs.py](../../scripts/export/export_demo_runs.py) | Deletes an existing output directory and overwrites the archive beside it |

**Tasks**

- Require a new or empty output directory outside committed snapshots. Validate all inputs, including nonzero review counts, before writing.
- Build in a temporary sibling, check counts, checksums and sensitive patterns, then rename it into place.
- Scan `examples/`, `research/snapshots/dataset/`, new exports and the contents of `research/snapshots/demo/runs.tar.xz`. Report the patterns used. A clean pattern scan does not prove that no secrets exist.
- Label [the dataset](../../research/snapshots/dataset/README.md) as a historical snapshot of 226 Nemotron reviews and 14 scenarios. The current registry has 16. Do not regenerate it.

**Acceptance.** A valid synthetic source exports with matching checksums. Zero reviews, malformed input, a planted credential, a path escape, a nonempty target and an interruption each leave every existing file unchanged, by hash.

**Report** scan coverage, findings and unscanned files.

## Package 4: publication decisions

Publication stays on hold until Harsha approves each row. This table lists open questions and gives no legal conclusions.

| Area | Needed |
|---|---|
| License | Harsha's choice, and confirmation of the rights of past contributors |
| Third-party material | Notices for Saleor and its derived patches, dependencies, recorded model output and images |
| Privacy | Review of author names and emails in patch headers, machine paths, cluster details, run records and all Git history |
| Contributor files | `CONTRIBUTING.md`, `SECURITY.md` with a private reporting route, issue templates |
| Release | A reviewed commit that passes from a fresh clone, plus explicit approval to publish |

`CONTRIBUTING.md` should state that the SQL guard is a denylist, not a sandbox. It should also explain the [two judges](#judges) and the [report fields](#benchmark-reports).

**Acceptance.** Record each row in `docs/release/publication.md` with a decision, date and evidence link. A CPU test passes only when every row is complete and every file it names exists. Blanking one decision or removing one named file must make it fail. A passing test shows that the record is complete; it does not replace Harsha's approval to publish.

**Report** the open rows and the fresh-clone result for the candidate commit.

## Package 5: application boundary

The aim is to find where Saleor assumptions decide behavior, not to make every file generic. First add characterization tests for prompts, scenario requests, check names, event fields and scripted results. Then extract only what Package 6 needs.

| Area | Current assumption | Change |
|---|---|---|
| [scenarios.py](../../migproto/definitions/scenarios.py) | Global `APP_LABEL`, `TABLE` and `PREVIOUS_MIGRATION`. Import fills `WORKTREES` | Each scenario selects one canonical `app_id` with its own migration settings, and keeps its own cases and protected data |
| [config.py](../../migproto/core/config.py), [setup_env.py](../../migproto/apps/saleor/setup_env.py) | One Saleor clone, environment and `SEED_DB` | Application-owned source, environment and seed names |
| [seed.py](../../migproto/apps/saleor/seed.py) | `all_rows` accepts only `note` and `customer_note` in `account_user` | Application-owned readers with fixed identifiers |
| [saleor_app.py](../../migproto/apps/saleor/saleor_app.py) | `manage` and `AppServer` combine processes with Saleor GraphQL | Small process and operation interface. Saleor's client stays here |
| [staged.py](../../migproto/runner/staged.py) | Direct `account_user` reads and branches on column names | Call the selected application and keep stage order and gates |
| [checks.py](../../migproto/runner/checks.py) | `run_case` uses customer methods. A new app without note support is logged as a skip but returns success | Declare supported operations and reject a missing mandatory one before execution |
| [scope.py](../../migproto/apps/saleor/scope.py) | `app_identity`, `schema_state` and `snapshot_id` assume Saleor | Record `app_id` and a source hash per bundled version |
| [strict.py](../../migproto/runner/strict.py), [traffic.py](../../migproto/runner/traffic.py) | Scenario flags such as `rename_hooks` select Saleor strict checks | Keep these Saleor-only and refuse strict mode elsewhere |
| [request.py](../../migproto/agents/prompts/request.py), [roles.py](../../migproto/agents/prompts/roles.py), [facts.py](../../migproto/agents/prompts/facts.py) | Saleor target, prompts and search paths. `target.app` is not checked | Reject a target that disagrees with the scenario. Keep Saleor prompts byte-identical |
| [Gym tasks](../../research/evaluation/gym/migration_review/tasks.py) | `build_all` lists every scenario, and a test requires one frozen task for each | Select Saleor explicitly so the frozen tasks stay unchanged |
| [UI server](../../migproto/ui/server.py), [evals.py](../../migproto/evals.py) | No application field. Evals also classifies failures by check name | Show the application, and keep other applications out of Saleor scores |

### No empty PASS

Today a run passes when every stage completes and no check failed. Nothing confirms that the required checks ran. `_data_checks` in `staged.py` skips a protected column that no longer exists, a skipped case returns success, and `preservation` passes when it expects zero rows.

The scenario declares its cases, its protected tables and columns, and the phases in which each must exist. The runner owns the gates and decides the verdict. Agents and contributors may add checks but cannot shorten either list.

| Situation | Runner result |
|---|---|
| No mandatory cross-version case or no preservation check declared | Refused before a database is created |
| Expected table or column missing in a phase that requires it | `fail` |
| Preservation expects zero rows | `error`, because nothing was tested |
| Stages complete, but a mandatory check was skipped or never ran | `error`, naming the check |
| Case not applicable, such as reading a dropped field | Declared in the scenario with a reason. At least one cross-version case must remain |

These gates apply to every new application. For Saleor, first report which recorded verdicts they would change. Enabling them there needs the maintainer's approval, because it breaks comparison with earlier results.

### Limits and acceptance

**Must not change.** `runner_api.execute_plan` remains the only execution path. The SQL guard, retirement gate, mandatory checks, evidence scope, CLI, old records and traces also stay. An old record without `app_id` shows it as unknown. Saleor's scenario invariants, strict traffic, second judge and vendor patches stay Saleor-only.

**Acceptance.** Saleor prompt and frozen task hashes match the baseline. The full suite, `setup`, `baseline`, `unsafe` and the scripted loop give the expected results on trusted local services. An unknown application, a mismatched target and an unsupported operation each fail before a database is created. There is no fallback to Saleor's seed or scripted tester. Each row under [No empty PASS](#no-empty-pass) has a negative test that would pass without its gate.

**Report** the reviewed snapshot, any differences and the repeated Phase 9 offline check if that campaign will use the new source.

## Package 6: tickets application

Add a tiny Django and PostgreSQL JSON application under `examples/apps/tickets/`, outside `vendor/`. The old version stores `memo` and the new version stores `internal_memo`. It needs separate version directories, a locked environment and its own seed database, with no Saleor import or cache dependency.

Django keeps the migration mechanism fixed while the schema, API and seed change. That tests the boundary with fewer unknowns than a FastAPI port. A MySQL port would also change the SQL guard, triggers, database cloning and parser, so it would hide which assumption failed.

Build one staged slice through the existing `staged` command, with explicit scenario, plan, tests and provenance. Today `--tests` defaults to Saleor's scripted tester, so tickets must not inherit it. Do not extend the planner yet.

| Case | Required result |
|---|---|
| Immediate rename | Fails an old-version check |
| Copy without sync | Fails a cross-version or agreement check |
| Contract before old version retires | Refused by the retirement gate |
| Expected column or table missing | Fails, never skipped |
| Cross-version cases or preservation removed from the scenario | Refused before a database is created |
| Correct staged plan | Passes all declared checks, with the count of each mandatory type above zero |
| Strict mode or second judge | Refused as unsupported |
| Success, failure and interruption | Servers stop, ports close and run databases are dropped |

**Report** both source hashes, all attempts, scope, cleanup and unknowns. State that this project wrote the application and its checks, and label a success "Runner PASS, no second judge". It says nothing about Saleor.

## Package 7: contributor plans

Contributors should be able to test a plan without inference.

- **Local plan file.** Extend `migproto staged` documentation with explicit `--scenario`, `--plan`, `--tests` and `--provenance`.
- **Machine interface.** `research/evaluation/gym/verify_cli.py` reads one JSON object with `scenario_id`, `output_text` and optional `model`. `output_text` is a string containing the plan. Its last stdout line is one JSON result. Exit 0 means that a result was printed, not that the plan passed.
- **Limits.** That bridge does not use strict checks or Saleor's tests. Its reward uses hidden labels, so neither the labels nor the scores may reach evaluated agents. Keep Gym limited to Saleor.
- **Models.** A model is optional. Contributors may use their own endpoint.
- **Untrusted SQL.** Review plans before running them on a disposable, unprivileged machine. Never execute PR SQL on privileged systems.

### Benchmark reports

Keep these three kinds of result in separate tables and never pool them. A replay is not a benchmark result.

| Kind | Who runs it | Needs a model |
|---|---|---|
| CPU plan result | Anyone | No |
| Contributor model result | Contributor, with their own endpoint | Yes |
| Official result | Maintainer, after approval | Only for model benchmarks |

| Minimum field | Applies to |
|---|---|
| Kind of result, run ID, date, `app_id`, scenario and machine | All |
| Repository commit, whether the tree was clean, both application source hashes and the plan hash | All |
| Provenance, strict or not, rows, seed and the tests used | All |
| Every attempt, including failed and excluded ones, with its verdict and pass, fail, refused, error and skipped counts | All |
| Each judge's result separately, or "no second judge" or "not run" | All |
| Exact model and revision, quantization, total parameters, endpoint without credentials, serving configuration, sampling, budgets, calls and tokens | Model results |

Every applicable field must be present. Write "unknown" when a value was not recorded; a result with an unknown field cannot be official.

**Acceptance.** Known good and bad plans keep their expected verdicts through both routes. Bad envelopes, wrong scenarios and missing services never appear as passes. A report that omits an applicable field, or labels a contributor result or one with unknown fields as official, is rejected. An official Saleor result counts as a pass only when both judges pass.

## First issues and stopping point

Good first issues are fixture explanations, clearer missing-service messages, export failure cases and UI accessibility. Changes to checks need maintainer review and a known bad control.

Useful signals are a first replay completed without help, an outside plan reproduced from its report, and a concrete request for another application. Record failures too. Stars are not evidence that the framework works.

**Stop after Package 7.** Until then, tickets is the only second application. Do not generalize beyond it unless a real user brings a case and can help maintain it, and the maintainer approves. This covers another application, framework, database or plugin API.
