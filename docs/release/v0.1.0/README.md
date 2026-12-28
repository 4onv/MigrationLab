# MigrationLab v0.1.0 release preparation

**Not cleared for release.** This record includes the original audit at `b1747e9` and the 2026-12-28 reorganization at `d4c8c9d` with unstaged changes. Apache-2.0 was adopted later on 2026-12-28. Harsha's approval is pending for the public file list, root-facing configuration and publication. The [publication decision](../publication.md) is drafted and awaits approval. No history rewrite, tag, push, publication or external post was performed for this preparation.

## Phase checklist

| Phase | Prepared and checked | Pending |
|---|---|---|
| Git hygiene and legal | [Audit](audit.md), [hygiene proposal](hygiene.md), [licensing options](licensing-options.md), [local review order](review-order.md), [hardening checklist](hardening.md), [ignore rules](proposed/gitignore.txt), [license](../../../LICENSE), [third-party notices](../../../THIRD_PARTY_NOTICES.md), [safe exporters](#exports) | Decide each data and third-party redistribution question, approve the file list and history approach, then inspect the source and wheel manifests in a clean release checkout. |
| Architecture and CPU verification | [Architecture](../../architecture.md), [test tiers](../../guides/tiers.md), [tier checker](../../../scripts/release/check_tiers.py), [CI proposal](ci.md), [CPU workflow](../../../.github/workflows/cpu.yml), [Dependabot](../../../.github/dependabot.yml), [pins](proposed/pyproject.toml.txt), [adapters](../../guides/adapters.md), [provider settings](../../guides/providers.md) | Verify the approved clean checkout and get approval before activating GitHub settings or configs. |
| Onboarding | [Proposed README](proposed/README.md), [replay](../../guides/replay.md), [quickstart](quickstart.md), [Compose smoke](proposed/compose.quickstart.yaml), [SQL smoke](proposed/quickstart.sql), [contributing](../../../CONTRIBUTING.md), [security](../../../SECURITY.md), [code of conduct](../../../CODE_OF_CONDUCT.md) | Complete and time a clean-machine Saleor quickstart. Resolve and test the private contact routes. |
| Launch | [Changelog](proposed/CHANGELOG.md), [metadata and GIF storyboard](metadata.md), [starter issues](starter-issues.md), issue forms for [bugs](../../../.github/ISSUE_TEMPLATE/bug.yml), [scenarios](../../../.github/ISSUE_TEMPLATE/scenario.yml) and [adapters](../../../.github/ISSUE_TEMPLATE/adapter.yml), [release and post drafts](launch.md) | Resolve placeholders and review final claims. Get explicit approval before activating settings, tagging or posting. |

## Audit trail

At `b1747e9`, Gitleaks 8.30.1 accounted for 22 origin tips and 292 commits, including an identical-tree stash commit. The Git diff scan covered 291 commits with differences and reported zero findings.

```bash
gitleaks version
gitleaks git --log-opts="--all --full-history -m" --redact=100 --ignore-gitleaks-allow .
uv run --offline --no-sync python scripts/export/safe_export.py examples dataset research/snapshots/demo/runs.tar.xz
```

The extended scan checked 292 commit messages with zero findings, 1,507 blobs, 762 working files at scan time and 5,317 demo archive members. Review classified all seven `generic-api-key` matches as false positives. Six were the placeholder at `.env.example:7` across five historical blobs and the current file. The seventh was the `prompt_token_count` algorithm name in `migproto/agents/client/compatible.py:63`. Default exclusions included 21 PNGs and two SVGs. The read-only snapshot scanner checked 5,589 text files with zero findings and zero unscanned files. These scans produced no confirmed credential. Their coverage and rules cannot prove that secrets are absent. The archive still needs excerpt and redistribution review.

## Local verification

| Area | Evidence and limits |
|---|---|
| Reorganized checkout | 46 test modules moved. The 1,515 collected test IDs and tier selections matched after path normalization. The tier checker passed 18 of 18 cases. AST and executable shell comparisons confirmed source reference changes were limited to comments and docstrings. |
| Clean CPU verification after reorganization | A fresh checkout with the reorganized changes overlaid completed an offline locked sync and passed 1,326 CPU tests (1,267 unit, 59 replay), with 189 deselected and zero skips in 30.96 s. Ruff 0.14.0 passed the draft CI rules. |
| Earlier CPU execution | Fresh checkout of `b1747e9` with uncommitted working changes overlaid, offline locked sync and no `vendor/`, `runs/` or `.claude/`. It collected 1,515 tests and passed 1,326 CPU tests (1,267 unit, 59 replay) in 31.94 s, with zero skips and 189 deselected (184 integration, 5 local). Ruff 0.14.0 passed the draft CI rules. The approved release revision still needs verification. |
| Earlier CPU tooling | Before Tickets, 1,096 CPU tests passed. Ruff 0.14.0 passed `E9,F63,F7,F82` across `migproto`, `tests`, `scripts` and `gym`. The later Tickets tree passed the same lint rules and all 18 tier-checker cases. All five draft GitHub YAML files parsed locally. GitHub-hosted jobs remain pending. |
| Earlier Tickets tree | Before the plan-ID fixes, separate runs on the existing setup passed 1,246 CPU, 184 integration and 5 local tests. The final CPU verification did not rerun the full integration or local tier. See [tier history](../../guides/tiers.md#evidence). |
| Provider transport and interchange | 58 mocked transport tests and 75 interchange tests passed. Live provider compatibility and migration quality remain unverified. |
| Exports | 111 export tests passed. The read-only scan results above cover the frozen snapshots. |
| Replay | The launcher serves committed fixture evidence read-only on loopback, uses a temporary store and calls no model. It replays existing outcomes without executing the migration. |
| SQL smoke | All five teaching checks passed in a disposable PostgreSQL container. The checks cover sequential SQL on one table. The smoke supplies no Saleor, runner or concurrency evidence. |
| Earlier Saleor scripted runner | `20261227-192734-agent-loop-scripted` recorded 21 passed, 8 failed and 1 refused check on the first attempt, then 34 passed checks on the revised attempt. These were project-authored runner checks. Saleor's own tests, the second judge, were not run. The result covers the versions, data and sequence exercised by this run. |
| Final Saleor scripted runner | The default `rename-note` run `20261227-234630-agent-loop-scripted` exited 0 in 56.041 s. Attempt 1 had 21 passes, 8 failures and 1 contract refusal. Attempt 2 passed all 34 project-authored runner checks. Saleor's own tests, the second judge, were not run. |
| Tickets staged CLI | `20261227-234558-staged/a1` passed all 43 runner checks, with every mandatory check type exercised. The fresh isolated Tickets environment used locked offline packages and the existing local PostgreSQL server. No new run databases or app ports remained. All nine focused Tickets tests passed in 27.20 s with zero skips or errors, including database and port cleanup. This project wrote the app and checks. Runner PASS, no second judge. [Source hashes and scope](../../guides/adapters.md#isolated-staged-cli-check) |
| Plan-ID validation | Invalid IDs are refused before writing plan artifacts and reported as null. Valid IDs use bounded ASCII database labels. [Details](../../guides/adapters.md#limits) |
| Phase 9 after reorganization | Offline run `runs/phase9-offline-structure-01` reached the expected first retry for all eight cells without services, at source SHA-256 `da5ebaa33da15ee1304170608c1b5956aebcb4e3d685ce177e46c6ff507477d2`. Four cells have pinned reply hashes and four do not. The Phase 5 response schema remains unknown. Recheck the approved revision and obtain approval before a live run. [Tracker](../../../research/decisions/adaptive-migration-review.md#reorganization-verification-2026-12-28) |
| Earlier Phase 9 | Offline run `runs/phase9-offline-posttickets-02` reached the expected first retry for all eight cells at digest `201472a27ba2d69d37be60df9f1e0c883c48b3c5d604e2fa360ac4028e3c0593`. Four cells have pinned reply hashes and four do not. The Phase 5 response schema is unknown. Recheck the approved revision and obtain new approval before any live run. [Tracker](../../../research/decisions/adaptive-migration-review.md#release-preparation-note-2026-12-27) |

## Commands

Run from the repository root.

```bash
uv run --offline --no-sync python scripts/release/check_tiers.py
uv tool run --from ruff==0.14.0 ruff check --isolated --no-cache --target-version py312 --select E9,F63,F7,F82 migproto tests scripts gym
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
./scripts/replay_examples.sh                    # optional --port N
docker compose -f docs/release/v0.1.0/proposed/compose.quickstart.yaml run --pull never --rm smoke
bash scripts/quickstart.sh
```

The Compose command uses a cached `postgres:15-alpine` image. The full quickstart needs the Saleor prerequisites in [quickstart.md](quickstart.md) and can start local services.

### Exports

The [dataset](../../../scripts/export/export_dataset.py) and [demo](../../../scripts/export/export_demo_runs.py) exporters require explicit `--out` paths outside protected snapshots. Demo also writes a sibling `<out>.tar.xz`. The [example exporter](../../../scripts/export/export_example.py) takes a fresh fixture name. The [shared checks](../../../scripts/export/safe_export.py) validate input, sanitize output and verify its checksums before publication.

```bash
uv run python scripts/export/export_dataset.py --out /tmp/migproto-dataset-export
uv run python scripts/export/export_demo_runs.py --out /tmp/migproto-demo-export
uv run python scripts/export/export_example.py runs/RUN_DIR NEW_FIXTURE --kind KIND
```
