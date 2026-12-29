# v0.1.0 repository hygiene

Status: proposal from 2026-12-27, updated 2026-12-28 for `dev` at `752886a`. The license and notices are now at the root. Harsha decided the exclusions on 2026-12-28, and the obsolete planning documents are [removed](#removed-planning-documents). Home-path redaction in three research files was approved on 2026-12-28. Counts and scan scope are in the [2026-12-28 review](audit.md#source-and-privacy-review-2026-12-28), and its [decision list](audit.md#decisions-for-harsha) is the current one. See also the [hardening checklist](hardening.md).

## Root files

- [LICENSE](../../../LICENSE): Apache-2.0 for original code, since 2026-12-28.
- [THIRD_PARTY_NOTICES.md](../../../THIRD_PARTY_NOTICES.md): at the root since 2026-12-28. Its "Open" items still need resolving.
- [`.gitignore`](../../../.gitignore): the authoritative ignore rules.

## What changes in `.gitignore`

The root ignore rules retain the existing protections at any depth, including the exception for `.env.example`. The approved additions cover credential files such as `.envrc`, `.netrc`, `.pgpass`, key files and credential JSON, as well as SQLite journals and related transient files.

The root `/data/`, `/build/` and `/dist/` directories are ignored, along with `*.egg-info/` and local tool directories such as `/.agents/`, `/.aws/`, `/.codex/`, `/.agent-logs/`, `/.superpowers/` and `/.github/modernize/`. The exception for `tests/memory/fixtures/batches/*/supervisor.log` keeps those test fixtures visible.

`.csv`, `.jsonl`, `.sql` and `.tar.xz` should stay unignored. The three synthetic Olist CSV fixtures, `examples/`, `research/snapshots/dataset/` and `research/snapshots/demo/runs.tar.xz` stay visible. Real Olist downloads belong in `/data/`, because a CSV saved elsewhere would show up as untracked.

Ignore rules do not untrack files, clean Git history or filter every kind of archive. They are not a substitute for reviewing the release file list.

## Removed planning documents

Harsha asked on 2026-12-28 to remove the obsolete hackathon and planning documents, because they could confuse readers. These 19 files left the current tree:

- `research/history/team/` (13 files)
- `research/history/bounties.md`, `demo-script.md` and `submission.md`
- `research/history/superpowers/plans/` (2 files)
- `research/evaluation/gym/HANDOFF.md`

Exact copies are kept privately, and the files remain in [Git history at `1959374`](https://github.com/harsha711/MigrationLab/tree/1959374/research/history). Pages that cite them as evidence link there. The [report](../../../research/history/REPORT.md) and one frozen test fixture still name an old path, because they are records.

## Proposed exclusions

"Exclude" means leave out of the public snapshot and keep the local copy.

| Files | Proposal | Before excluding |
|---|---|---|
| Obsolete hackathon and planning documents | Done on 2026-12-28 | See [removed planning documents](#removed-planning-documents) |
| `research/history/`, other files | Kept, with the "record only" label | `AGENTS.md` points to it |
| `research/results/local-standin-runs.md` | Kept | Linked from `research/results/results.md` |
| `.env`, `.claude/`, `.agent-logs/`, `.superpowers/`, `.scratch/`, `.github/modernize/` | Exclude | None. `.env` was not opened. `.claude/settings.json` only enables two plugins |
| `runs/`, `research/snapshots/demo/runs/`, `vendor/`, `data/`, caches | Exclude | None |

Phase 9 is paused, so `migproto/**/*.py` can be edited. Check whether a test depends on the fixture text before changing it.

## Review before publishing

| Item | Finding | Proposal |
|---|---|---|
| Home paths in configuration and notes | `research/evaluation/gym/resources_server/migproto_review/configs/migproto_review.yaml`, `research/history/team/04-gym.md` | The YAML uses a placeholder. The note is [removed](#removed-planning-documents) |
| Home paths in evidence | Seven rows each in `research/results/dry-run-accuracy-20261225.jsonl` and `research/results/dry-run-accuracy-20261225-2.jsonl` | Approved on 2026-12-28. [Redacted public copies](audit.md#redacted-public-copies), originals kept privately |
| Author details | All 35 patch headers use a single neutral `migproto` local identity | Decided on 2026-12-28: keep them |
| Email-like text | Classified in the [final scan](audit.md#final-privacy-and-secret-scan-2026-12-28) | Done. No private address found |
| Sample users | `research/snapshots/dataset/`, including `seed/account_user.jsonl`: 245 sample addresses, 200 under `.test` and 45 at `example.com` | Decided on 2026-12-28. Keep all 245 addresses unchanged |
| Cluster details | `docs/guides/serving-arc.md`, `scripts/arc/`, `research/decisions/` | [Partly decided](../publication.md#partial-decisions). Omit the hosting institution's name and site-specific example connection labels from current copies. Earlier commits remain public. Generic hardware details, job IDs and timestamps stay. Not reviewed line by line |
| Recorded runs | `examples/`, `research/snapshots/dataset/`, `research/snapshots/demo/runs.tar.xz` | Scanned on 2026-12-28 with zero findings. Saleor references are present and counted. Kept under [Apache-2.0](../../../THIRD_PARTY_NOTICES.md#recorded-data), with failed attempts and historical labels |
| Images and video | `docs/images/`, `docs/demo/`. The [demo README](../../demo/README.md) records the video workflow, | Origin confirmed on 2026-12-28: Harsha made them all |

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
