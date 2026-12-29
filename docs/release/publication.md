# Publication decisions

Status: **on hold**, 2026-12-28. Only the License row is approved, with [partial decisions](#partial-decisions) on other material. This records the open decisions in [Package 4](open-source-implementation.md#package-4-publication-decisions) and draws no legal conclusions.

The repository is already public. "On hold" covers the release and the open rows below, which list what is still undecided. The current findings and choices are in the [2026-12-28 audit review](v0.1.0/audit.md#decisions-for-harsha).

| Area | Status | Decision | Date | Files | Evidence |
|---|---|---|---|---|---|
| License | Approved | Apache-2.0 for original code. Harsha reports that both past contributors agreed | 2026-12-28 | `LICENSE`, `pyproject.toml` | [Audit: decide first](v0.1.0/audit.md#decide-first), [license](../../LICENSE) |
| Third-party material | Pending | - | - | `THIRD_PARTY_NOTICES.md` | [Audit: current decisions](v0.1.0/audit.md#decisions-for-harsha), [notices, with open items](../../THIRD_PARTY_NOTICES.md) |
| Privacy | Pending | - | - | None | [Audit: source and privacy review](v0.1.0/audit.md#source-and-privacy-review-2026-12-28), [Hygiene: review before publishing](v0.1.0/hygiene.md#review-before-publishing), [secret scanning checklist](v0.1.0/hardening.md#5-secret-scanning) |
| Contributor files | Pending | Published by Harsha's decision. Private reports go through GitHub only. The text still needs Harsha's review | 2026-12-28 | `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `.github/ISSUE_TEMPLATE/bug.yml`, `.github/ISSUE_TEMPLATE/adapter.yml`, `.github/ISSUE_TEMPLATE/scenario.yml` | [Contributing draft](../../CONTRIBUTING.md), [security draft](../../SECURITY.md) |
| Release | Pending | - | - | None | [Development evidence, release scope pending](../guides/tiers.md#evidence), [Tiers: not verified](../guides/tiers.md#not-verified), [clean source review](v0.1.0/audit.md#clean-source-only-review) |

The evidence shows what is open. It does not show that a row is ready. "Files" lists what must exist at the repository root before the row is complete.

## Partial decisions

Harsha approved these on 2026-12-28. They do not complete a row or permit a release.

- Keep the Saleor-derived material, including patches, search excerpts and Gym prompts, with its existing attribution.
- Plan v0.1.0 as source only, with dependencies, including `pglast`, installed separately. Bundled builds are deferred.
- Retain `examples/`, `research/snapshots/dataset/` and `research/snapshots/demo/runs.tar.xz` for planned v0.1.0 with their original provenance, subject to privacy and redistribution review.
- Redact personal home-directory prefixes in [three public research files](v0.1.0/audit.md#redacted-public-copies). The originals are kept privately, and Git history is unchanged.
- Keep all 245 sample email addresses in `research/snapshots/dataset/seed/account_user.jsonl` unchanged. Of these, 200 are under `.test` and 45 are at `example.com`.
- Omit the hosting institution's name and site-specific example connection labels from current copies, including historical research prose, the recorded move-columns replay hardware label and future serving metadata. Use generic Slurm wording. `scripts/arc/` paths, run IDs, job IDs, GPU model and experiment outcomes stay. Git history is unchanged, so earlier commits remain public. Other cluster details are still undecided.

The Third-party material row stays pending, including recorded data, outputs and media. The Privacy row also stays pending.

## What must be decided

Harsha decides every row. Past contributors must confirm the rights to their own work.

- **License.** Harsha chose Apache-2.0 for original code on 2026-12-28 and reported that both past contributors agreed to it. Harsha keeps their replies privately. The Git history stays as it is, so their credit remains. Only source is published. `pglast`, a direct runtime dependency that declares GPL-3.0-or-later, is not included, and builds that bundle it are [deferred](v0.1.0/licensing-options.md). The terms for recorded data are part of the next row.
- **Third-party material.** Saleor-derived material is [kept with attribution](#partial-decisions). Accept the notices for dependencies. For `research/snapshots/dataset/`, `examples/` and `research/snapshots/demo/runs.tar.xz`, confirm where the content came from, which model produced it and which terms cover sharing it. Confirm the origin of images, video and logos. Harsha's [reported provenance](v0.1.0/audit.md#decisions-for-harsha) for some older images does not settle rights or embedded third-party material.
- **Privacy.** The sample email addresses and [three redacted path copies](#partial-decisions) are decided. Keep, redact or leave out each of these: author names and emails in patch headers, other machine paths, cluster details, other sample user data, and run records, including those inside the demo archive. The Git history is already public, so removing a file now leaves it in earlier commits. Never redact original evidence in place. Link the finished review, with its scan coverage and anything not scanned.
- **Contributor files.** Approve the text, including the two judges, the report fields and the SQL guard's limits. GitHub's private vulnerability reporting setting is enabled, but no report has been tested end to end.
- **Release.** Name the full commit hash, link its fresh-clone test result and explicitly approve publishing it, in the [required form](#approving-the-release-row). No release commit has been nominated. [Development evidence](../guides/tiers.md#evidence) includes CPU checks of `0bf6b39`, and replay, Tickets and Saleor checks from separate `90fc95d` clones. The scope required for release is still pending.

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
