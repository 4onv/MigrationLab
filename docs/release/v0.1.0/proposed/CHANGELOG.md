<!--
DRAFT, not in force. Links are written for the repository root. Before moving this file there:
1. Check every entry against the approved release commit. Some of this work was uncommitted when this was written.
2. Replace "Unreleased" with the release date.
3. Remove this comment.
-->

# Changelog

## [0.1.0] - Unreleased

First planned public release. This is a research tool, and its interfaces may change.

### Added

- **Staged runner.** Runs a migration plan while old and new versions of an app share one disposable PostgreSQL database. It checks reads, writes and data, and refuses to remove old structure while the old app is running or after an earlier check has failed. Saleor is the reference implementation.
- **Tickets example.** A small Django and PostgreSQL app for `migproto staged --scenario tickets-rename-memo`, with its own locked environment and no Saleor setup. It includes one good plan and four bad ones. This project wrote the app, plans and checks, so a success is "Runner PASS, no second judge".
- **Strict checks** for Saleor's rename, move-columns and merge-duplicates cases, with background requests and 100,000 synthetic customers by default.
- **Dry run.** Tries a Saleor plan on a database copy and reports problems. It never decides a verdict.
- **Agent reviews** of Saleor migrations through an OpenAI-compatible endpoint, with limits on calls, tokens and time. `solo` is the recommended setup.
- **Second judge.** Runs Saleor's own account tests on a finished Saleor plan, separately from the project's checks.
- **Replay UI** with five recorded examples, including failed attempts.
- **Model-free quickstart,** `scripts/quickstart.sh`, which runs prepared plans against Saleor.
- **Database and migration interfaces** inside the staged runner, with PostgreSQL and Django implementations. The CLI cannot select others.
- **Isolated replay command,** `scripts/replay_examples.sh`, which shows only the recorded examples and calls no model.
- **Test tiers,** including a CPU tier that needs no services.
- **Replay JSON.** Export and import a completed run as a validated `migproto.replay/v1` document.
- **Experimental provider switches.** Ollama, OpenAI, Groq and Anthropic settings have mocked HTTP coverage. Live compatibility remains unverified.

### Changed

- **Safer exports.** Dataset and demo exports require an explicit `--out` outside protected snapshots. Example exports require a fresh fixture name. The exporters validate inputs and verify output checksums before publishing.
- **Failed migration inspection.** The staged runner records a failed Django `sqlmigrate` check and stops before applying the migration.

### Recorded experiments

These are separate experiments with different models, settings and scoring. Do not compare or combine them. Both used Saleor only, not Tickets.

- **Nemotron 3.5 Lightning, configuration K (October 2026, historical).** `roles` and `single` each matched the project's expected outcomes in 11 of 18 reviews. `roles` used 1,716,848 tokens and `single` 3,200,390, or 46.36% fewer for `roles`. Summed review time was 4.8 h for `roles` and 4.1 h for `single`. These are the project's labels, not results from Saleor's tests. [Record](research/results/results.md#configuration-k-results-done-0800)
- **Qwen3.8-27B-FP8, Phase 5 (December 2026, pilot).** Current `solo` settings were compared with a bundle of one fallback and three dry-run probes. Reviews reached the runner in 1 of 4 and 4 of 4 cases, and passed both the project's runner and Saleor's tests in 1 of 4 and 2 of 4. No merge-duplicates review passed, and no recovery from a live deadlock was observed. The pilot does not show that the bundle caused any difference. [Record](research/decisions/phase5-solo-pilot.md#pilot-results-2026-12-27)

### Known limits

- Supports two applications, Saleor and the Tickets example, both on Django and PostgreSQL.
- Tickets runs prepared plans only. It has no planner, dry run, strict checks, background traffic or second judge.
- The project wrote its own scenarios and runner checks. Saleor's tests can miss lost data.
- A pass covers only the tested data, versions, request patterns and machine. It does not establish zero downtime or concurrency safety.
- For Saleor, without strict checks, the runner can pass a plan that leaves the old column in place.
- The SQL guard is a denylist, not a sandbox.
- The UI has no login. Keep it on `127.0.0.1`.
