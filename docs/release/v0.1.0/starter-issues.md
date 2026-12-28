# v0.1.0 starter issues

Status: draft, 2026-12-27. No issue has been opened. The gaps were found by reading the working tree, so recheck line numbers against the release commit.

None of these needs a GPU, a model, Docker, Saleor or the Tickets environment. They leave out work already done or under way: the replay and quickstart scripts, export safety, model transport, database adapters, the Tickets example, the replay data format, test tiers and CPU CI.

The project supports two Django and PostgreSQL applications: Saleor, the reference implementation, and Tickets, a small staged-only example with no second judge. A third application is not a starter issue.

| # | Issue | Label | Changes `migproto/**/*.py` |
|---|---|---|---|
| 1 | [Explain the five recorded examples](#1-explain-the-five-recorded-examples) | `good first issue` | No |
| 2 | [Label the run table for screen readers](#2-label-the-run-table-for-screen-readers) | `good first issue` | No |
| 3 | [Test relative links in the docs](#3-test-relative-links-in-the-docs) | `good first issue` | No |
| 4 | [Explain Docker failures in setup](#4-explain-docker-failures-in-setup) | `good first issue` | **Yes** |
| 5 | [Manage keyboard focus in the drawer and tour](#5-manage-keyboard-focus-in-the-drawer-and-tour) | `help wanted` | No |
| 6 | [Make Langfuse an optional dependency](#6-make-langfuse-an-optional-dependency) | `help wanted` | Only if needed |
| 7 | [Test execution lock contention and handoff](#7-test-execution-lock-contention-and-handoff) | `help wanted` | No |
| 8 | [Profile evidence ingest and queries](#8-profile-evidence-ingest-and-queries) | `help wanted` | No |

**Phase 9 hold.** Its source hashes cover every `migproto/**/*.py` file. Do not merge issue 4, or any Python change from issue 6, into the campaign checkout until Phase 9 is scored.

Before opening these, confirm that the test commands work in a fresh clone.

---

## 1. Explain the five recorded examples

**Label:** `good first issue`

**Problem.** `examples/README.md` lists each run's verdict and check counts, but not what went wrong or where to look. Nothing tests that its numbers match the recorded files.

**Files**

- `examples/README.md`
- `tests/memory/test_example_guide.py` (new)

**Acceptance**

- Each example has two or three sentences: the change, what the evidence shows, and which check to open first.
- `unsafe-rename` explains why `REPRODUCED` with 0 failed checks still means the old app broke.
- `agent-repair-move-columns` describes the failed attempt as well as the passing one.
- The recorded files are unchanged.

**Tests.** Compare each example's verdict and total check count in the README with its `summary.json`. Show that changing one number in a temporary copy makes the test fail.

```bash
uv run --no-sync pytest -q tests/memory/test_example_guide.py tests/memory/test_adapter.py
```

---

## 2. Label the run table for screen readers

**Label:** `good first issue`

**Problem.** Every checkbox in **Browse runs** has the same label, "select for compare" (`migproto/ui/static/app.js:272`), so a screen reader cannot tell the rows apart. The table's headers (`app.js:291`) also lack `scope="col"`.

**Files**

- `migproto/ui/static/app.js`
- `tests/memory/test_ui.py`

**Acceptance**

- Each checkbox label includes its run ID, escaped with the existing `esc` helper.
- Every column header in this table has `scope="col"`, and the checkbox column keeps its accessible name.
- Selecting and comparing two Saleor runs still works. Tickets rows stay disabled, because comparisons cover Saleor only.

**Tests.** Add assertions for the label and headers to `test_ui.py`. These tests read the source and do not run a browser, so also check the page by hand and say which browser you used.

```bash
uv run --no-sync pytest -q tests/memory/test_ui.py
```

---

## 3. Test relative links in the docs

**Label:** `good first issue`

**Problem.** The docs link to each other and to code, and no test catches a link to a missing file.

**Files**

- `tests/release/test_doc_links.py` (new)
- Markdown files with broken links

**Acceptance**

- Checks relative Markdown links in the root `README.md`, `examples/` and `docs/`, using only the standard library and no network.
- Ignores external URLs, code blocks and HTML comments. Checks that the target file exists; heading anchors are out of scope.
- Skips `docs/release/v0.1.0/proposed/`, whose links are written for the repository root.
- A failure names the source file, line and target.
- Fixes change only the link. If the right target is unclear, ask in the issue. Do not alter recorded results.

**Tests.** Use temporary files for a valid link, a missing file, a link with an anchor, an external URL and a link inside a code block.

```bash
uv run --no-sync pytest -q tests/release/test_doc_links.py
```

---

## 4. Explain Docker failures in setup

**Label:** `good first issue`

**Problem.** `docker_ready` in `migproto/setup_env.py:25` runs `docker info` directly. If Docker is not installed, `migproto setup` reports only a missing file. If Docker is stopped, setup tries to start the `docker-desktop` user service, which does not suit Docker Engine users, and can then wait about three minutes.

**Files**

- `migproto/setup_env.py`
- `tests/runner/test_setup_env.py` (new)

**Acceptance**

- With no `docker` command, setup fails at once and says that Docker is missing.
- If the `docker-desktop` service cannot be started, setup fails without the long wait and tells the user to start Docker.
- A working Docker Desktop or Docker Engine setup behaves as before.
- Setup never installs anything or uses `sudo`.

**Tests.** Replace `subprocess.run` and `time.sleep` with fakes. Cover a missing command, a service that cannot start, a service that becomes ready, and Docker already running. No test may call the real Docker.

```bash
uv run --no-sync pytest -q tests/runner/test_setup_env.py
```

---

## 5. Manage keyboard focus in the drawer and tour

**Label:** `help wanted`

**Problem.** Opening the evidence drawer or the welcome tour does not move keyboard focus, and closing either does not return it. The closed drawer is moved off screen with `aria-hidden="true"` (`style.css:189`), but its Close button can still receive focus. Escape closes the drawer and not the tour (`app.js:1366`).

**Files**

- `migproto/ui/static/app.js`
- `migproto/ui/static/index.html`
- `migproto/ui/static/style.css`, if needed
- `tests/memory/test_ui.py`

**Acceptance**

- Opening either one moves focus inside it. Closing it returns focus to the control that opened it, if that control still exists.
- Nothing in the closed drawer can receive focus.
- Tab stays inside the tour while it is open, because it is marked as a modal dialog.
- Escape closes whichever is open.
- No JavaScript dependency is added, and the reduced-motion setting still works.

**Tests.** Add source assertions to `test_ui.py`. In the pull request, list a manual keyboard check: open, Tab, Shift+Tab, Escape and focus return for both, with the browser used.

```bash
uv run --no-sync pytest -q tests/memory/test_ui.py
```

---

## 6. Make Langfuse an optional dependency

**Label:** `help wanted`

**Problem.** Tracing is off by default and `migproto/agents/tracing.py` imports Langfuse only when it is used. Even so, `pyproject.toml` installs Langfuse and its OpenTelemetry packages for everyone, including people who only replay recorded runs.

**Files**

- `pyproject.toml` and `uv.lock`
- `tests/agents/test_tracing.py`
- `migproto/agents/tracing.py`, only if a test shows it is needed
- the tracing notes in `README.md` and `migproto/agents/AGENTS.md`

**Acceptance**

- A `tracing` extra installs Langfuse. A plain install does not.
- The development group still installs it, so the existing tracing tests run and are not skipped.
- Without the package, reviews work with tracing off. With tracing keys set, a review logs a warning and continues.
- Tracing behaves as before when the extra is installed.
- The lock update changes no unrelated package version. Regenerating it needs network access.

**Coordinate first.** The [draft dependency pins](ci.md#adopting-the-exact-pins) change the same two files.

**Tests.** Simulate a missing package and confirm that a review continues. In a separate environment without development packages, confirm that `import migproto.cli` works and `import langfuse` fails.

```bash
uv run --no-sync pytest -q tests/agents/test_tracing.py
uv run --no-sync pytest -q tests --tier=cpu
```

---

## 7. Test execution lock contention and handoff

`help wanted`

`tests/runner/test_lock.py` covers one competing process and recovery after a holder is killed. Add a CPU-tier test in that file for several independent contenders and an orderly handoff.

**Acceptance**

- Point every process at the same temporary `MIGPROTO_LOCK_PATH`. Have the holder signal after `execution_lock` has acquired the lock and written its owner metadata.
- Release the contenders together using an event or barrier while the holder still has the lock. Verify that each gets `ExecutionBusy` with the holder's PID, command and run ID.
- Let the holder exit the context normally. Have one contender retry and verify it can acquire the lock, publish its own owner metadata and clear that metadata when it releases the lock.
- Use bounded waits and clean up all child processes even on failure. Synchronize through events or barriers without sleeps. Keep the change in the test file.

```bash
uv run --no-sync pytest -q --tier=cpu tests/runner/test_lock.py
```

---

## 8. Profile evidence ingest and queries

`help wanted`

Add an opt-in CPU benchmark to measure the cost of ingesting completed runs into SQLite and reading their evidence. Use `tests/memory/fixtures/owner2-synthetic-loop` as the workload and `tests/memory/test_owner2.py` as a guide to its expected results.

**Acceptance**

- Copy the synthetic fixture into uniquely named directories under a temporary runs directory at documented workload sizes. Use a fresh temporary SQLite database for each ingest trial and pass the temporary runs directory explicitly to `store.ingest_all`.
- Profile `store.ingest_all` and `query.run_detail` separately. Report process CPU time and peak Python allocations in separate measurement passes, using `time.process_time` and `tracemalloc`. Keep fixture copying and database setup outside the measured operations.
- Document the command and report workload size, repeat count, Python and SQLite versions, and results with units. Keep the benchmark opt-in and free of timing thresholds.
- Check run and attempt counts, verdicts, scoped observation IDs, and both resolved and unresolved claim links. Scope the work to the benchmark and its instructions. Preserve the fixture, evidence semantics and query behavior.

```bash
uv run --no-sync pytest -q --tier=cpu tests/memory/test_owner2.py
```
