# Publication decisions

Status: **on hold**, 2026-12-28. Every row except Release is approved. This records the decisions in [Package 4](open-source-implementation.md#package-4-publication-decisions) and draws no legal conclusions.

The repository is already public. "On hold" covers the release and the open rows below, which list what is still undecided. The current findings and choices are in the [2026-12-28 audit review](v0.1.0/audit.md#decisions-for-harsha).

| Area | Status | Decision | Date | Files | Evidence |
|---|---|---|---|---|---|
| License | Approved | Apache-2.0 for original code. Harsha reports that both past contributors agreed | 2026-12-28 | `LICENSE`, `pyproject.toml` | [Audit: decide first](v0.1.0/audit.md#decide-first), [license](../../LICENSE) |
| Third-party material | Approved | Keep Saleor material with attribution. Recorded data under Apache-2.0. Images and video made by Harsha. Dependency notices accepted as written, for now, until Harsha finds a replacement for `pglast` | 2026-12-28 | `THIRD_PARTY_NOTICES.md` | [Audit: current decisions](v0.1.0/audit.md#decisions-for-harsha), [notices](../../THIRD_PARTY_NOTICES.md) |
| Privacy | Approved | Keep sample emails, generic hardware details, Slurm job IDs, timestamps, anonymized patch headers and sanitized run records. Personal paths and the institution's name stay redacted | 2026-12-28 | None | [Audit: final privacy and secret scan](v0.1.0/audit.md#final-privacy-and-secret-scan-2026-12-28), [source and privacy review](v0.1.0/audit.md#source-and-privacy-review-2026-12-28) |
| Contributor files | Approved | Approved as written, including the pull request template. Private reports go through GitHub only | 2026-12-28 | `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/bug.yml`, `.github/ISSUE_TEMPLATE/adapter.yml`, `.github/ISSUE_TEMPLATE/scenario.yml` | [Contributing](../../CONTRIBUTING.md), [security](../../SECURITY.md), [code of conduct](../../CODE_OF_CONDUCT.md) |
| Release | Pending | - | - | None | [Development evidence, release scope pending](../guides/tiers.md#evidence), [Tiers: not verified](../guides/tiers.md#not-verified), [clean source review](v0.1.0/audit.md#clean-source-only-review) |

The evidence shows what is open. It does not show that a row is ready. "Files" lists what must exist at the repository root before the row is complete.

## Partial decisions

Harsha approved these on 2026-12-28. They do not permit a release.

- Keep the Saleor-derived material, including patches, search excerpts and Gym prompts, with its existing attribution.
- Plan v0.1.0 as source only, with dependencies, including `pglast`, installed separately. Bundled builds are deferred.
- Retain `examples/`, `research/snapshots/dataset/` and `research/snapshots/demo/runs.tar.xz` for planned v0.1.0 with their original provenance, subject to privacy and redistribution review.
- Redact personal home-directory prefixes in [three public research files](v0.1.0/audit.md#redacted-public-copies). The originals are kept privately, and Git history is unchanged.
- Keep all 245 sample email addresses in `research/snapshots/dataset/seed/account_user.jsonl` unchanged. Of these, 200 are under `.test` and 45 are at `example.com`.
- Omit the hosting institution's name and site-specific example connection labels from current copies, including historical research prose, the recorded move-columns replay hardware label and future serving metadata. Use generic Slurm wording. `scripts/arc/` paths, run IDs, job IDs, GPU model and experiment outcomes stay. Git history is unchanged, so earlier commits remain public. Generic hardware specifications, Slurm job IDs and experiment timestamps stay too.
- License the project's own recorded data under Apache-2.0, like the code. Harsha confirmed this over CC BY 4.0, and the [notices](../../THIRD_PARTY_NOTICES.md#recorded-data) give the model terms behind it.
- Remove the obsolete hackathon and planning documents from the current tree. [Copies are kept privately](v0.1.0/hygiene.md#removed-planning-documents), and Git history still has them.
- Enable Dependabot alerts and automatic security updates, and keep the administrator bypass, the five CI checks and the one review. The [settings record](v0.1.0/hardening.md#observed-on-github-2026-12-28) has the details.
- Launch first as an open-source research preview without a version tag. v0.1.0 comes later. Harsha answered "yes" to this question, which is read here as accepting the recommended option. Tagging, releasing and announcing each still need Harsha's go-ahead.

Harsha also accepted the [dependency notices](../../THIRD_PARTY_NOTICES.md#python-dependencies) as written, for now, and plans to replace `pglast`. The [replacement scope](v0.1.0/licensing-options.md#replacement-scope) lists what that involves.

## What must be decided

Harsha decides every row. Past contributors must confirm the rights to their own work.

- **License.** Harsha chose Apache-2.0 for original code on 2026-12-28 and reported that both past contributors agreed to it. Harsha keeps their replies privately. The Git history stays as it is, so their credit remains. Only source is published. `pglast`, a direct runtime dependency that declares GPL-3.0-or-later, is not included, and builds that bundle it are [deferred](v0.1.0/licensing-options.md).
- **Third-party material.** Decided on 2026-12-28, including the [dependency notices](../../THIRD_PARTY_NOTICES.md#python-dependencies). Review them again when `pglast` is replaced or a bundled build is planned. Dependencies are installed separately and are not distributed here.
- **Privacy.** Decided on 2026-12-28, after the [final scan](v0.1.0/audit.md#final-privacy-and-secret-scan-2026-12-28). The Git history is already public, so earlier commits keep what was later removed. Never redact original evidence in place.
- **Contributor files.** Approved as written on 2026-12-28. GitHub's private vulnerability reporting is enabled, but no report has been tested end to end.
- **Release.** Name the full commit hash, link its fresh-clone test result and explicitly approve publishing it, in the [required form](#approving-the-release-row). No commit has been approved. `aef1aa5` passed the [fresh-clone CPU and replay check](../guides/tiers.md#release-candidate-clone-check-2026-12-28) and is the proposed one. [Development evidence](../guides/tiers.md#evidence) includes CPU checks of `0bf6b39`, and replay, Tickets and Saleor checks from separate `90fc95d` clones. The scope required for release is still pending.

## Completing a row

Set the status to `Approved` only after Harsha's decision. Write the decision, its date as `YYYY-MM-DD`, and a relative link to the evidence. Then run:

```bash
uv run --offline --no-sync python scripts/release/check_publication.py
```

The check fails while any row is incomplete, a named file is missing or an evidence link points to a Markdown heading that does not exist. The license, notices, contributing guide, security policy, code of conduct, `pyproject.toml`, and issue and pull request templates must exist whatever "Files" says. A symlink that leads outside the repository does not count.

It is run by hand before a release and does not block ordinary development. Passing means only that the record is complete. It cannot tell whether a decision is genuine or sound, whether the clone test really ran, or whether the commit exists. It does not authorize publication.

### Approving the Release row

The Decision cell must contain only this, with the full 40-character lowercase hash:

```text
Publish commit `<hash>`
```

A Markdown file linked from the row's Evidence cell, other than this one, must contain this line for the same hash. Put it on its own line, unindented and outside code blocks and comments:

```text
Fresh-clone result: PASS for commit `<hash>`
```

If the link names a heading, only that section counts, including its subsections, up to the next heading of the same or a higher level. Without a heading, the whole file counts. Use `#` headings: underlined ones are not recognized.

Write the line only after testing a fresh clone of that commit, next to the commands and their output. Any other `Fresh-clone result:` line naming the same hash in the linked text, such as a `FAIL`, blocks the row. Record the final result in this form and describe earlier failed attempts in ordinary text.

The check reads files only, so it also works in a `git archive` copy. It never compares the hash with `HEAD`, because the evidence is committed after the commit it describes. If the candidate changes, test the new commit and update both lines.
