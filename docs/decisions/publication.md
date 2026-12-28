# Publication decisions

Status: **on hold**, 2026-12-27. No row is approved. This records the open decisions in [Package 4](open-source-implementation.md#package-4-publication-decisions) and draws no legal conclusions.

| Area | Status | Decision | Date | Files | Evidence |
|---|---|---|---|---|---|
| License | Pending | - | - | `LICENSE`, `pyproject.toml` | [Audit: decide first](../release/v0.1.0/audit.md#decide-first), [MIT draft](../release/v0.1.0/proposed/LICENSE) |
| Third-party material | Pending | - | - | `THIRD_PARTY_NOTICES.md` | [Audit: data and notices](../release/v0.1.0/audit.md#data-recorded-output-and-notices), [notices draft](../release/v0.1.0/proposed/THIRD_PARTY_NOTICES.md) |
| Privacy | Pending | - | - | None | [Hygiene: review before publishing](../release/v0.1.0/hygiene.md#review-before-publishing), [secret scanning checklist](../release/v0.1.0/hardening.md#5-secret-scanning) |
| Contributor files | Pending | - | - | `CONTRIBUTING.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/bug.yml`, `.github/ISSUE_TEMPLATE/adapter.yml`, `.github/ISSUE_TEMPLATE/scenario.yml` | [Contributing draft](../release/v0.1.0/proposed/CONTRIBUTING.md), [security draft](../release/v0.1.0/proposed/SECURITY.md) |
| Release | Pending | - | - | None | [Tiers: not verified](../release/v0.1.0/tiers.md#not-verified), [clean source review](../release/v0.1.0/audit.md#clean-source-only-review) |

The evidence shows what is open. It does not show that a row is ready. "Files" lists what must exist at the repository root before the row is complete.

## What must be decided

Harsha decides every row. Past contributors must confirm the rights to their own work.

- **License.** Choose a license for original code, and say whether documentation and data use the same one. MIT is only a draft. First settle `pglast`, a direct runtime dependency that declares GPL-3.0-or-later. Record each contributor's confirmation without publishing private messages.
- **Third-party material.** Accept the notices for Saleor-derived patches and excerpts, and for dependencies. For `dataset/`, `examples/` and `demo/runs.tar.xz`, confirm where the content came from, which model produced it and which terms cover sharing it. Confirm the origin of images, video and logos.
- **Privacy.** Keep, redact or leave out each of these: author names and emails in patch headers, machine paths, cluster details, sample users, and run records, including those inside the demo archive. Decide separately whether to publish the existing Git history, because removing a file now leaves it in earlier commits. Never redact original evidence in place. Link the finished review, with its scan coverage and anything not scanned.
- **Contributor files.** Approve the text, including the two judges, the report fields and the SQL guard's limits. Choose and test a private way to report vulnerabilities.
- **Release.** Name the full commit hash, link its fresh-clone test result and explicitly approve publishing it. No fresh clone has been tested yet.

## Completing a row

Set the status to `Approved` only after Harsha's decision. Write the decision, its date as `YYYY-MM-DD`, and a relative link to the evidence. Then run:

```bash
uv run --offline --no-sync python scripts/release/check_publication.py
```

The check fails while any row is incomplete or a named file is missing. It is run by hand before a release and does not block ordinary development. Passing means only that the record is complete. It cannot tell whether a decision is genuine or sound, and it does not authorize publication.
