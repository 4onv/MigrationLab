# v0.1.0 repository hygiene

Status: proposal from 2026-12-27, updated 2026-12-28 for `dev` at `752886a`. The license and notices are now at the root. The exclusions below still await Harsha's decision. Home-path redaction in three research files was approved on 2026-12-28. Counts and scan scope are in the [2026-12-28 review](audit.md#source-and-privacy-review-2026-12-28), and its [decision list](audit.md#decisions-for-harsha) is the current one. See also the [hardening checklist](hardening.md).

## Root files

- [LICENSE](../../../LICENSE): Apache-2.0 for original code, since 2026-12-28.
- [THIRD_PARTY_NOTICES.md](../../../THIRD_PARTY_NOTICES.md): at the root since 2026-12-28. Its "Open" items still need resolving.
- [`.gitignore`](../../../.gitignore): the authoritative ignore rules.

## What changes in `.gitignore`

The root ignore rules retain the existing protections at any depth, including the exception for `.env.example`. The approved additions cover credential files such as `.envrc`, `.netrc`, `.pgpass`, key files and credential JSON, as well as SQLite journals and related transient files.

The root `/data/`, `/build/` and `/dist/` directories are ignored, along with `*.egg-info/` and local tool directories such as `/.agents/`, `/.aws/`, `/.codex/`, `/.agent-logs/`, `/.superpowers/` and `/.github/modernize/`. The exception for `tests/memory/fixtures/batches/*/supervisor.log` keeps those test fixtures visible.

`.csv`, `.jsonl`, `.sql` and `.tar.xz` should stay unignored. The three synthetic Olist CSV fixtures, `examples/`, `research/snapshots/dataset/` and `research/snapshots/demo/runs.tar.xz` stay visible. Real Olist downloads belong in `/data/`, because a CSV saved elsewhere would show up as untracked.

Ignore rules do not untrack files, clean Git history or filter every kind of archive. They are not a substitute for reviewing the release file list.

## Proposed exclusions

"Exclude" means leave out of the public snapshot and keep the local copy.

| Files | Proposal | Before excluding |
|---|---|---|
| `research/history/team/`, `research/history/bounties.md`, `research/history/submission.md`, `research/evaluation/gym/HANDOFF.md` | Exclude: internal hackathon notes | Fix the links listed below |
| `research/history/superpowers/plans/` | Exclude: agent working plans | Fix `research/decisions/swarm-specialists.md:53` |
| `research/history/` | Harsha decides. If published, keep the "record only" label | `AGENTS.md` points to it, and it contains old bounty and Brev details |
| `research/history/demo-script.md`, `research/results/local-standin-runs.md` | Harsha decides | Linked from `README.md:324` and `research/results/results.md:29` |
| `.env`, `.claude/`, `.agent-logs/`, `.superpowers/`, `.scratch/`, `.github/modernize/` | Exclude | None. `.env` was not opened. `.claude/settings.json` only enables two plugins |
| `runs/`, `research/snapshots/demo/runs/`, `vendor/`, `data/`, caches | Exclude | None |

Current references to the team notes remain in [the scenario results](../../../research/results/results-scenarios.md), `migproto/memory/adapter.py`, `migproto/memory/query.py` and `tests/memory/test_v1.py`. Review those references if the notes are excluded.

Phase 9 is paused, so `migproto/**/*.py` can be edited. Check whether a test depends on the fixture text before changing it.

## Review before publishing

| Item | Finding | Proposal |
|---|---|---|
| Home paths in configuration and notes | `research/evaluation/gym/resources_server/migproto_review/configs/migproto_review.yaml`, `research/history/team/04-gym.md` | The YAML uses a placeholder. The note is a [redacted public copy](audit.md#redacted-public-copies), and its exclusion is still only proposed |
| Home paths in evidence | Seven rows each in `research/results/dry-run-accuracy-20261225.jsonl` and `research/results/dry-run-accuracy-20261225-2.jsonl` | Approved on 2026-12-28. [Redacted public copies](audit.md#redacted-public-copies), originals kept privately |
| Author details | All 35 patch headers use a single neutral `migproto` local identity | No regeneration has been decided |
| Email-like text | Outside `research/scenarios/patches/` and `research/snapshots/dataset/`: `research/evaluation/saleor-judge/known-plans.jsonl` (2 lines), `research/evaluation/gym/tasks/migration_review.jsonl` (3), and single lines in `AGENTS.md`, `research/history/superpowers/plans/2026-12-25-swarm-specialists.md` and `migproto/core/config.py` | Confirm each is a test value. They were counted, not classified |
| Sample users | `research/snapshots/dataset/`, including `seed/account_user.jsonl`: 245 sample addresses, 200 under `.test` and 45 at `example.com` | Partly decided on 2026-12-28. Keep all 245 addresses unchanged. Privacy, rights and publication are still pending |
| Cluster details | `docs/guides/serving-arc.md`, `scripts/arc/`, `research/decisions/` | [Partly decided](../publication.md#partial-decisions). Omit the hosting institution's name and site-specific example connection labels from current copies. Earlier commits remain public. Still check for account names, hostnames and private endpoints. Not reviewed line by line |
| Recorded runs | `examples/`, `research/snapshots/dataset/`, `research/snapshots/demo/runs.tar.xz` | Scanned on 2026-12-28 with zero findings. Saleor references are present and counted. Harsha decides on notices and data terms. Keep failed attempts and historical labels |
| Images and video | `docs/images/`, `docs/demo/`. The [demo README](../../demo/README.md) records the video workflow, with rights clearance pending | Look for names, paths, browser details and logos, and confirm the origin |

Results, scores and decision records stay as they are, including negative findings.

## Steps once approved

1. Record Harsha's decision on each row above.
2. Prepare the release in a separate clone, leaving this checkout unchanged. List the approved files by name and never use `git add -A`.
3. List tracked files that the ignore rules match: `git ls-files -ci --exclude-standard`. Explain or fix every result.
4. Check links and run the CPU tests in the clone.
5. Scan the files, the unpacked demo archive and the full Git history for secrets.
6. Build the source archive and wheel, then compare their contents with the approved list.
7. Publish only after explicit approval.

Excluding a file from a new commit does not remove it from earlier commits. If the existing history is published, those versions are public too. Decide whether to accept that or publish from a fresh history; do not rewrite this repository's history as routine preparation.

## Limits of this review

This describes the 2026-12-27 review. The later archive and secret scans are in the [2026-12-28 review](audit.md#source-and-privacy-review-2026-12-28).

It used file listings and text searches, without running Git, tests or a secret scanner. It did not open the demo archive, images, video, `.env` or Git history. The proposed ignore rules were checked by reading them against file listings, not by running Git.
