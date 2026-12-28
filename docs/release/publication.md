# Publication decisions

Status: **on hold**, 2026-12-28. Only the license is approved. This records the open decisions in [Package 4](open-source-implementation.md#package-4-publication-decisions) and draws no legal conclusions.

| Area | Status | Decision | Date | Files | Evidence |
|---|---|---|---|---|---|
| License | Approved | Apache-2.0 for original code. Harsha reports that both past contributors agreed | 2026-12-28 | `LICENSE`, `pyproject.toml` | [Audit: decide first](v0.1.0/audit.md#decide-first), [license](../../LICENSE) |
| Third-party material | Pending | - | - | `THIRD_PARTY_NOTICES.md` | [Audit: data and notices](v0.1.0/audit.md#data-recorded-output-and-notices), [notices, with open items](../../THIRD_PARTY_NOTICES.md) |
| Privacy | Pending | - | - | None | [Hygiene: review before publishing](v0.1.0/hygiene.md#review-before-publishing), [secret scanning checklist](v0.1.0/hardening.md#5-secret-scanning) |
| Contributor files | Pending | Published by Harsha's decision. Private reports go through GitHub only. The text still needs Harsha's review | 2026-12-28 | `CONTRIBUTING.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/bug.yml`, `.github/ISSUE_TEMPLATE/adapter.yml`, `.github/ISSUE_TEMPLATE/scenario.yml` | [Contributing draft](../../CONTRIBUTING.md), [security draft](../../SECURITY.md) |
| Release | Pending | - | - | None | [Tiers: not verified](../guides/tiers.md#not-verified), [clean source review](v0.1.0/audit.md#clean-source-only-review) |

The evidence shows what is open. It does not show that a row is ready. "Files" lists what must exist at the repository root before the row is complete.

## What must be decided

Harsha decides every row. Past contributors must confirm the rights to their own work.

- **License.** Harsha chose Apache-2.0 for original code on 2026-12-28 and reported that both past contributors agreed to it. Harsha keeps their replies privately. The Git history stays as it is, so their credit remains. Only source is published. `pglast`, a direct runtime dependency that declares GPL-3.0-or-later, is not included, and distributing a build that bundles it is [not decided](v0.1.0/licensing-options.md). The terms for recorded data are part of the next row.
- **Third-party material.** Accept the notices for Saleor-derived patches and excerpts, and for dependencies. For `research/snapshots/dataset/`, `examples/` and `research/snapshots/demo/runs.tar.xz`, confirm where the content came from, which model produced it and which terms cover sharing it. Confirm the origin of images, video and logos.
- **Privacy.** Keep, redact or leave out each of these: author names and emails in patch headers, machine paths, cluster details, sample users, and run records, including those inside the demo archive. Decide separately whether to publish the existing Git history, because removing a file now leaves it in earlier commits. Never redact original evidence in place. Link the finished review, with its scan coverage and anything not scanned.
- **Contributor files.** Approve the text, including the two judges, the report fields and the SQL guard's limits. Choose and test a private way to report vulnerabilities.
- **Release.** Name the full commit hash, link its fresh-clone test result and explicitly approve publishing it. No fresh clone has been tested yet.

## Completing a row

Set the status to `Approved` only after Harsha's decision. Write the decision, its date as `YYYY-MM-DD`, and a relative link to the evidence. Then run:

```bash
uv run --offline --no-sync python scripts/release/check_publication.py
```

The check fails while any row is incomplete or a named file is missing. It is run by hand before a release and does not block ordinary development. Passing means only that the record is complete. It cannot tell whether a decision is genuine or sound, and it does not authorize publication.
