# Ways to contribute

Start with a recorded review, or contribute CPU tests, profiling, documentation or accessibility work. These tasks need no model, GPU or paid service.

The license and contribution terms are still [pending](../decisions/publication.md). Ask the maintainer how to share your work before preparing a large change.

## Start without installing anything

1. Read the [walkthrough](walkthrough.md) of a recorded review that failed and was then repaired.
2. Open its [event log](../../examples/agent-repair-move-columns/events.jsonl) and find a check with `"status": "FAIL"` in attempt 1.
3. Write two or three sentences on what broke, which app version was affected and which fields show it. Note anything the walkthrough left unclear.

A useful note names the check and lets another reader reach the same conclusion from the file. It can grow into [starter idea 1](../release/v0.1.0/starter-issues.md#1-explain-the-five-recorded-examples).

## Run focused CPU tests

You need [`uv`](https://docs.astral.sh/uv/). On Linux, macOS or WSL2, run these from the repository root. On native Windows, use the [PowerShell steps](running.md#native-windows).

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked   # may download packages
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync pytest -q --tier cpu tests/core/test_lock.py tests/memory/test_owner2.py
```

This checks the execution lock and evidence replay from a synthetic run. The [running guide](running.md#tests) covers the full CPU tier.

## Test your platform

Linux is the verified reference. We have not yet run macOS, WSL2 or native Windows, so a report from any of them is useful, including one where everything passes.

1. Check the [scope for your platform](running.md#platforms) and install with its steps.
2. Start the [replay](running.md#replay-recorded-runs), open a recorded run, then stop it with Ctrl+C.
3. Run the CPU tests for your platform. That is the [full CPU tier](running.md#tests) on macOS and WSL2, and the [portable subset](running.md#native-windows) on native Windows.
4. Report the commit, OS version, processor (Apple Silicon, Intel or x64), shell, and `uv` and Python versions. Add each command with its exit code and test summary, the first full error, and whether Ctrl+C stopped the replay cleanly.

## Pick a task

The [draft starter ideas](../release/v0.1.0/starter-issues.md) list files and acceptance criteria.

| Task | Start in | Done when |
|---|---|---|
| [Profile evidence ingest and queries](../release/v0.1.0/starter-issues.md#8-profile-evidence-ingest-and-queries) | [`test_owner2.py`](../../tests/memory/test_owner2.py) and the [synthetic run](../../tests/memory/fixtures/owner2-synthetic-loop) | You report repeated CPU timings and peak Python allocations for ingest and queries, with checks on the returned evidence |
| [Test lock contention and handoff](../release/v0.1.0/starter-issues.md#7-test-execution-lock-contention-and-handoff) | [`test_lock.py`](../../tests/core/test_lock.py) | Every contender is refused with the holder's metadata. After the holder exits normally, one contender acquires the lock, publishes its metadata and clears it on release |
| Test that evidence keeps its scope | [`test_interchange.py`](../../tests/memory/test_interchange.py) and [`test_store.py`](../../tests/memory/test_store.py) | Same-named checks from different runs and attempts stay separate, and missing scope stays null |
| Improve replay accessibility | [`app.js`](../../migproto/ui/static/app.js) and starter ideas [2](../release/v0.1.0/starter-issues.md#2-label-the-run-table-for-screen-readers) and [5](../release/v0.1.0/starter-issues.md#5-manage-keyboard-focus-in-the-drawer-and-tour) | Keyboard or screen reader steps work, and you name the browser and tools used |
| Test provider errors with mocked HTTP | [`test_compatible_transport.py`](../../tests/agents/client/test_compatible_transport.py) | A new case, such as a timeout or malformed body, checks retries, token reservations and key redaction with no external call |

For lock tests, point `MIGPROTO_LOCK_PATH` at one temporary file and synchronize the contenders with a barrier or events. Use bounded waits and clean up child processes on failure.

### Profile evidence ingest and queries

This example profiles one synthetic run. Each operation gets a fresh temporary SQLite store for each pass. The query store is populated before measurement. The command needs a POSIX shell.

<details>
<summary>Run the profiling example</summary>

```bash
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync python - <<'PY'
import cProfile
import pstats
import shutil
import tracemalloc
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import process_time

from migproto.memory import query, store

fixture = Path("tests/memory/fixtures/owner2-synthetic-loop")
with TemporaryDirectory() as temp:
    work = Path(temp)
    runs = work / "runs"
    shutil.copytree(fixture, runs / fixture.name)

    for operation in ("ingest", "query"):
        for measurement in ("cpu", "memory"):
            with closing(store.connect(work / f"{operation}-{measurement}.sqlite")) as conn:
                if operation == "query":
                    store.ingest_all(conn, sources=(runs,))
                    function, argument = query.run_detail, fixture.name
                else:
                    function, argument = store.ingest_all, (runs,)

                if measurement == "cpu":
                    print(f"{operation}: cumulative CPU profile")
                    profile = cProfile.Profile(timer=process_time)
                    profile.runcall(function, conn, argument)
                    pstats.Stats(profile).sort_stats("cumulative").print_stats(15)
                else:
                    tracemalloc.start()
                    function(conn, argument)
                    peak = tracemalloc.get_traced_memory()[1]
                    tracemalloc.stop()
                    print(f"{operation}: {peak} peak Python allocation bytes")
PY
```

</details>

For a benchmark report, record workload size, repeats, Python and SQLite versions, and units. Check evidence correctness separately. If you report process memory (RSS), label it separately because it also includes SQLite and other native memory.

Changes to `migproto/**/*.py` may have to wait for the [Phase 9 hold](../release/v0.1.0/starter-issues.md). Tests and measurements can go ahead.

## Optional integration work

With Linux and Docker [already running](running.md#before-you-start), start with [Tickets](running.md#tickets). It is the smaller setup and has no second judge. [Saleor](running.md#saleor) is a larger setup, supports model reviews and needs both judges for a pass. A useful report includes the expected failing plan as well as the passing one.

Database developers can use disposable PostgreSQL to test a synchronized lost-update interleaving with known-good and known-bad controls, following [`test_dry_run_race.py`](../../tests/dry_run/test_dry_run_race.py). This exercises concurrent data writes separately from the runner's execution lock.

## Optional model experiments

Check the path with mocked HTTP before using any quota.

```bash
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync pytest -q --tier cpu tests/agents/client/test_compatible_transport.py
```

These tests cover JSON object replies, the completion token cap and token usage. A live endpoint must support all three for the [provider settings](../release/v0.1.0/providers.md) that use JSON mode. Model reviews work only with Saleor. Send synthetic data only, and keep secrets and [hidden answers](../../AGENTS.md#hidden-from-evaluated-agents) out of prompts. Get approval before using project GPUs or credits, follow the [33B parameter rule](../../AGENTS.md#current-direction), and report results separately from the benchmarks.

### Resources to investigate

Checked 2026-12-28. Quotas change, and open weights do not imply free hosting.

- **Colab** suits small interactive experiments. Eligible accounts on Google's Gemini plans get 50 Colab compute units with [Google AI Plus](https://support.google.com/accounts/answer/16882689?hl=en) or 200 with [Google AI Pro](https://support.google.com/googleone/answer/14534406?hl=en). Check your account and country. Trials are excluded. Free Colab [does not guarantee GPU access or hours](https://research.google.com/colaboratory/faq.html).
- **Groq** has a [free plan with rate limits](https://console.groq.com/docs/rate-limits) that includes models such as `openai/gpt-oss-20b`. Our [`groq` adapter](../release/v0.1.0/providers.md) has been tested only with mocks.
- **OpenRouter** offers [exact `:free` model variants](https://openrouter.ai/docs/guides/routing/model-variants/free). Avoid paid fallbacks and add-ons. This project has no named adapter for it.
- **Cloudflare Workers AI** has a [free daily allocation](https://developers.cloudflare.com/workers-ai/platform/pricing/), with overages charged on the paid plan. This project has no named adapter for it.
- **Coding helpers** can assist with your changes. OpenCode's [free chat](https://opencode.ai/docs/console/api/inference/) works only within OpenCode. [Hermes Agent](https://hermes-agent.nousresearch.com/) can use free models through Nous Portal or a provider you configure. Neither is a supported MigrationLab endpoint.

## What to include in a report or pull request

- The commit, any local changes, and your system and Python version
- The commands, inputs and results, including failures
- What you did not run, and "unknown" for anything you did not record
- For model runs, the exact model, provider, settings, calls and tokens

Remove credentials, usernames, home paths and private data. Keep each pull request to one change. The [draft contribution rules](../release/v0.1.0/proposed/CONTRIBUTING.md) have more detail and are not yet in force.
