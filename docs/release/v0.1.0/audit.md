# v0.1.0 release audit: dependencies and repository hygiene

Current state: the [2026-12-28 review](#source-and-privacy-review-2026-12-28) of `dev` at `752886a`. Everything from [Decide first](#decide-first) on is the original audit with its later addenda, kept as a record. Where they disagree, the review wins.

Licenses below are what each package or file declares. This document draws no legal conclusions. "Unknown" means not established here.

## Source and privacy review, 2026-12-28

This covers `752886a` only. It records counts, not approval. Private values are omitted.

| Material | Found |
|---|---|
| `research/snapshots/demo/runs.tar.xz` | 6,014 members: 5,317 regular UTF-8 files, 697 directories, no links. 227 review groups have a summary and events, with Nemotron in their model fields. 28 other groups |
| Saleor references in the demo archive | 226 `search_hits` files, 172 of them nonempty, with 6,820 context entries that reference Saleor |
| Saleor references in `examples/` | 2 nonempty `search_hits` files, with 92 context entries that reference Saleor |
| `research/evaluation/gym/tasks/migration_review.jsonl` | All 16 prompts reference Saleor `.py` paths |
| `research/snapshots/dataset/` | 226 Nemotron reviews and 213 plans. 245 sample addresses: 200 under `.test`, 45 at `example.com` |
| `research/scenarios/patches/` | 35 patch files with an author header |
| Home-path indicators | 4 tracked text files under `research/`: the Gym config, `research/history/team/04-gym.md` and the two dry-run accuracy JSONL files |
| `docs/demo/` | Its [README](../../demo/README.md) records how the video was made. The video is H.264, 1280x720, without audio. Rights clearance is pending |

The demo archive (227) and the dataset (226) are separate snapshots. They share 224 run IDs, with 2 only in the dataset and 3 only in the archive. Why they differ was not established.

After `752886a`, the Gym config was changed to use a placeholder path.

### Redacted public copies

Harsha approved this redaction on 2026-12-28 for the three other files. The public copies keep the same paths and replace only the personal home directory with `<HOME>`.

| Redacted public copy | Replacements |
|---|---|
| `04-gym.md`, [removed on 2026-12-28](hygiene.md#removed-planning-documents) | 1 |
| [`dry-run-accuracy-20261225.jsonl`](../../../research/results/dry-run-accuracy-20261225.jsonl) | 11, in 7 of 108 rows (`first_error`) |
| [`dry-run-accuracy-20261225-2.jsonl`](../../../research/results/dry-run-accuracy-20261225-2.jsonl) | 11, in 7 of 108 rows (`first_error`) |

The original bytes are preserved privately. Git history is public and unchanged, so earlier commits still hold the home paths.

All 35 patch headers use a single neutral `migproto` local identity.

**Follow-up on `752886a`**

- **Dataset:** all 216 checksums in the manifest match. This shows the files are unchanged since the manifest was written, not that they are cleared to share.
- **Demo archive:** a broader review found two distinct email-like strings outside example and test domains, in 25 members. Both are now explained, and neither is evidence of a private address:
  - 108 raw matches are an escaped JSON newline followed by a Python decorator. They disappear when the JSON is decoded.
  - 2 occurrences are one synthetic test address from [`runner/checks.py`](../../../migproto/runner/checks.py), cut short by an ellipsis in the logs.

**Secret scans**

- **History:** Gitleaks 8.30.1, with redaction, covered 315 commits from the local origin tracking refs. The latest changed Dependabot `uv.lock` diff was scanned separately. The one match was a false positive: a fixed prompt-counting label. Private refs were not scanned.
- **Snapshots:** the `safe_export.py` scan covered 5,611 tracked files (76 in `examples/`, 218 in the dataset, 5,317 in the demo archive), with zero findings and zero unscanned files.

These scans cannot prove that secrets or private data are absent.

**Note added 2026-12-28**

- A local, redacted Gitleaks scan of `dev` over `origin/dev..90fc95d` covered 5 commits with no matches. It excludes later edits, including uncommitted files.
- [`social.png`](../../images/social.png) is original SVG diagram artwork, rendered with Chrome and ffmpeg. It references [`examples/agent-repair-move-columns`](../../../examples/agent-repair-move-columns) and the [walkthrough](../../guides/walkthrough.md), uses Lato and Fira Mono typography and contains no third-party logos. [`migrationlab-demo.gif`](../../demo/migrationlab-demo.gif) is a conversion of the demo video.
- Rights and privacy decisions were open when this note was written. See the current [decisions](#decisions-for-harsha).

### Final privacy and secret scan, 2026-12-28

This covers the tracked files at `1123382`, plus the origin branches and the four local commits after `1959374`. Harsha approved keeping the remaining material the same day.

| Check | Result |
|---|---|
| Gitleaks 8.30.1, origin branches | 334 commits. One match, the known false positive: the `prompt_token_count` label |
| Gitleaks 8.30.1, `1959374..1123382` | 4 commits, no matches |
| `safe_export.py` on `examples/`, the dataset and the unpacked demo archive | 5,611 files, zero findings, zero unscanned |
| Institution name | None in tracked files |
| Home paths | No personal path. The only matches are placeholders in `tests/release/test_safe_exports.py` |
| Email addresses | Outside example and test domains, only `cursoragent@cursor.com`, a tool's trailer in 9 patch files, and generated `saleor.local` addresses |

Images, video and private local branches were not covered by these scans. A clean scan does not prove that secrets or private data are absent.

**Changed since the original audit:** Apache-2.0 and the notices file were adopted, [CI is active](ci.md), the contributor files were added, and Phase 9 is paused.

### Decisions for Harsha

1. **Saleor-derived material:** decided on 2026-12-28. Keep the patches, search excerpts and Gym prompts with their existing [attribution](../../../THIRD_PARTY_NOTICES.md).
2. **Recorded data:** decided on 2026-12-28. Keep `examples/`, the dataset and the demo archive with their original provenance, under [Apache-2.0](../../../THIRD_PARTY_NOTICES.md#recorded-data). The Nemotron model used is under OpenMDW-1.1, which places no conditions on output.
3. **Patch author headers:** decided on 2026-12-28. Keep all 35 as they are, with the single neutral `migproto` identity.
4. **Home paths:** decided on 2026-12-28 for the team note and the two evidence files. Publish [redacted copies](#redacted-public-copies) and keep the originals privately. The Gym config uses a placeholder.
5. **Addresses and run records:** decided on 2026-12-28. Keep all 245 sample addresses in `research/snapshots/dataset/seed/account_user.jsonl` unchanged, 200 under `.test` and 45 at `example.com`. Also keep generic hardware details, Slurm job IDs, timestamps and sanitized run records.
6. **Images and video:** answered on 2026-12-28. Harsha is the sole creator of the demo video, GIF, social preview and diagrams, and reported no third-party assets. Claude Skills helped make the older diagrams, screenshots and charts.
7. **Dependencies:** partly decided on 2026-12-28. Plan a source-only v0.1.0 with dependencies, including `pglast`, installed separately. [Bundled builds](licensing-options.md) are deferred. Harsha accepted the dependency notices as written, for now, and plans to replace `pglast`.
8. **Git history:** nothing to choose. The repository is already public and its history stays as it is. The choices above affect later commits and release files only; earlier commits keep the originals.
9. **Release:** launch first as a research preview without a version tag. Still approve the exact commit, and any tag or announcement.

Record each outcome in the [publication decisions](../publication.md).

## Original audit scope

Phase 1, 2026-12-27. Read-only inspection at `b1747e9` plus uncommitted local work. Only this file and `scripts/release/inventory.py` were added. Nothing was changed, deleted, staged or published.

**Not covered:** secrets (a separate Gitleaks process), Git history, the contents of `research/snapshots/demo/runs.tar.xz`, images and video, and GitHub-side settings. No tests, builds, Docker or network calls were run.

## Decide first

| # | Finding | Decision needed |
|---|---|---|
| 1 | Settled on 2026-12-28, after this audit: Apache-2.0 for original code, with a root license and notices file | None |
| 2 | `pglast` 8.6, a **direct runtime** dependency, declares **GPL-3.0-or-later** and lists no license file in its metadata | Qualified review of how it fits the MIT proposal, or replace or isolate it, before choosing a license |
| 3 | `psycopg` and `psycopg-binary` 3.3.6 declare LGPL-3.0-only. `certifi` declares MPL-2.0 | Manual review, including what the binary wheel bundles |
| 4 | Saleor (BSD-3-Clause) code appears in `research/scenarios/patches/`, with no Saleor notice in the tracked tree. Recorded runs also hold source search results | Add the notice and state which files it covers |
| 5 | All 35 patch files carry an author email header, and 9 also have a co-author or sign-off trailer | Keep, or regenerate with a neutral identity. Git history needs its own review |
| 6 | A clean checkout of the commit differs from this working tree | Choose the exact release snapshot |

`pglast` is imported at module level in `migproto/agents/topologies/swarm.py:22` and `migproto/dry_run/dry_diagnose.py:5-6`, and inside functions in `migproto/agents/prompts/facts.py:364,403`, `migproto/agents/repair/sql_retry.py:76`, `migproto/definitions/plans.py:152,174` and `migproto/dry_run/dry_move_locks.py:54`. Removing it would be a code change with test impact, not a packaging edit.

## Python dependencies

Tracked manifests: `pyproject.toml` and `uv.lock`. The lock holds 37 third-party packages: 5 direct (4 runtime, 1 dev) and 32 transitive. Of these, 35 are installed at the locked version. `colorama` and `tzdata` are Windows-only and not installed, so their licenses are unknown here.

Regenerate:

```bash
uv run --offline --no-sync python scripts/release/inventory.py
```

| Package | Locked | Installed | Scope | Relation | Required by | Marker | Declared license | Read from | License files | Flags |
|---|---|---|---|---|---|---|---|---|---|---|
| annotated-types | 0.8.0 | 0.8.0 | runtime | transitive | pydantic | - | MIT | License-Expression | 1 | - |
| anyio | 4.15.1 | 4.15.1 | runtime | transitive | httpx | - | MIT | License-Expression | 1 | - |
| backoff | 2.2.1 | 2.2.1 | runtime | transitive | langfuse | - | MIT | License field | 0 | no license file listed |
| certifi | 2026.7.22 | 2026.7.22 | runtime | transitive | httpcore, httpx, requests | - | MPL-2.0 | License field | 1 | review terms |
| charset-normalizer | 3.5.2 | 3.5.2 | runtime | transitive | requests | - | MIT | License field | 1 | - |
| colorama | 0.4.6 | no | dev | transitive | pytest | sys_platform == 'win32' | unknown (not installed) | - | 0 | not installed |
| googleapis-common-protos | 1.75.5 | 1.75.5 | runtime | transitive | opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License-Expression | 1 | - |
| h11 | 0.16.0 | 0.16.0 | runtime | transitive | httpcore | - | MIT | License field | 1 | - |
| httpcore | 1.0.9 | 1.0.9 | runtime | transitive | httpx | - | BSD-3-Clause | License-Expression | 1 | - |
| httpx | 0.28.1 | 0.28.1 | runtime | transitive | langfuse | - | BSD-3-Clause | License field | 0 | no license file listed |
| idna | 3.20 | 3.20 | runtime | transitive | anyio, httpx, requests | - | BSD-3-Clause | License-Expression | 1 | - |
| iniconfig | 2.3.1 | 2.3.1 | dev | transitive | pytest | - | MIT | License-Expression | 1 | - |
| langfuse | 5.0.2 | 5.0.2 | runtime | direct | migproto | - | MIT | License-Expression | 1 | - |
| opentelemetry-api | 1.45.1 | 1.45.1 | runtime | transitive | langfuse, opentelemetry-exporter-http-transport, opentelemetry-exporter-otlp-proto-http, opentelemetry-sdk, opentelemetry-semantic-conventions | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-exporter-http-transport | 0.66b1 | 0.66b1 | runtime | transitive | opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-exporter-otlp-common | 0.66b1 | 0.66b1 | runtime | transitive | opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-exporter-otlp-proto-common | 1.45.1 | 1.45.1 | runtime | transitive | opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-exporter-otlp-proto-http | 1.45.1 | 1.45.1 | runtime | transitive | langfuse | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-proto | 1.45.1 | 1.45.1 | runtime | transitive | opentelemetry-exporter-otlp-proto-common, opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-sdk | 1.45.1 | 1.45.1 | runtime | transitive | langfuse, opentelemetry-exporter-otlp-common, opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License-Expression | 1 | - |
| opentelemetry-semantic-conventions | 0.66b1 | 0.66b1 | runtime | transitive | opentelemetry-sdk | - | Apache-2.0 | License-Expression | 1 | - |
| packaging | 26.3 | 26.3 | runtime+dev | transitive | langfuse, pytest | - | Apache-2.0 OR BSD-2-Clause | License-Expression | 3 | - |
| pglast | 8.6 | 8.6 | runtime | direct | migproto | - | GPL-3.0-or-later | License-Expression | 0 | review terms, no license file listed |
| pluggy | 1.7.0 | 1.7.0 | dev | transitive | pytest | - | MIT | License field | 1 | - |
| protobuf | 7.36.2 | 7.36.2 | runtime | transitive | googleapis-common-protos, opentelemetry-proto | - | 3-Clause BSD License | License field | 0 | no license file listed |
| psycopg | 3.3.6 | 3.3.6 | runtime | direct | migproto | - | LGPL-3.0-only | License-Expression | 1 | review terms |
| psycopg-binary | 3.3.6 | 3.3.6 | runtime | transitive | psycopg | implementation_name != 'pypy' | LGPL-3.0-only | License-Expression | 1 | review terms |
| pydantic | 2.14.1 | 2.14.1 | runtime | transitive | langfuse | - | MIT | License-Expression | 1 | - |
| pydantic-core | 2.50.1 | 2.50.1 | runtime | transitive | pydantic | - | MIT | License-Expression | 1 | - |
| pygments | 2.21.0 | 2.21.0 | dev | transitive | pytest | - | BSD-2-Clause | License-Expression | 2 | - |
| pytest | 9.1.1 | 9.1.1 | dev | direct | migproto | - | MIT | License-Expression | 1 | - |
| requests | 2.34.2 | 2.34.2 | runtime | direct | migproto, opentelemetry-exporter-http-transport, opentelemetry-exporter-otlp-proto-http | - | Apache-2.0 | License field | 2 | - |
| typing-extensions | 4.16.0 | 4.16.0 | runtime | transitive | anyio, langfuse, opentelemetry-api, opentelemetry-exporter-otlp-proto-http, opentelemetry-sdk, opentelemetry-semantic-conventions, psycopg, pydantic, pydantic-core, typing-inspection | - | PSF-2.0 | License-Expression | 1 | - |
| typing-inspection | 0.4.4 | 0.4.4 | runtime | transitive | pydantic | - | MIT | License-Expression | 1 | - |
| tzdata | 2026.5 | no | runtime | transitive | psycopg | sys_platform == 'win32' | unknown (not installed) | - | 0 | not installed |
| urllib3 | 2.8.0 | 2.8.0 | runtime | transitive | requests | - | MIT | License-Expression | 1 | - |
| wrapt | 2.5.1 | 2.5.1 | runtime | transitive | langfuse | - | BSD-2-Clause | License-Expression | 1 | - |

- "No license file listed" describes the installed metadata only. The upstream project may still ship one.
- Code bundled inside binary wheels is not visible to this script. Check at least `psycopg-binary` and `pglast`.
- `hatchling`, the build backend, has no version constraint and is not in the lock. Its license was not checked.
- `langfuse` is described as optional tracing in the README but is a required dependency. It brings in the OpenTelemetry packages.

## Outside the lock

| Item | Version evidence | Declared license | Note |
|---|---|---|---|
| Saleor | Commit `0c0e2697`, `migproto/core/config.py:10-11` | BSD-3-Clause (`vendor/saleor/LICENSE`) | Cloned by `setup` into ignored `vendor/`. Not committed |
| Saleor's own dependencies | Saleor's lock at that commit | Not inventoried | Installed locally into `vendor/venv`. Review separately if ever redistributed |
| Postgres image | `postgres:15-alpine`, `docker-compose.yml:5` | Unknown here | Mutable tag, no digest |
| Valkey image | `valkey:8.1-alpine`, `docker-compose.yml:20` | Unknown here | Mutable tag, no digest |
| `nemo-gym[dev]` | 0.7.0 per `research/evaluation/gym/README.md:11`. `requirements.txt` uses an unpinned relative path | Unknown here | Not in the runner venv. The README says it needs Python >= 3.13.14, while `migproto` needs 3.12 |
| vLLM | 0.27.1, `scripts/brev/serve_lightning.sh:14`, `scripts/arc/serve_qwen.sh:46` | Unknown here | Serving only, separate environment |
| NVIDIA CUDA compiler packages | 13.0.88.*, `scripts/brev/serve_lightning.sh:33-34` | Unknown here | Historical Brev script |
| `uv` | `scripts/brev/serve_lightning.sh:23` pipes a remote installer to a shell | Unknown here | |
| Qwen3.8-27B-FP8, Nemotron 3.5 Lightning | Revisions pinned in `research/results/model-inventory.md:9,18` | Unknown here | Weights not committed. Check terms covering published outputs |
| Olist dataset | User download, `migproto/apps/saleor/olist.py:3-4` | CC BY-NC-SA 4.0, as the code states | Not committed. The test fixture says it is hand-written synthetic text (`tests/apps/test_olist.py:1-2`) |

## JavaScript, CI, Docker and desktop

| Area | State |
|---|---|
| JS manifests | None first-party. The only `package.json` and `package-lock.json` found are Saleor's, in ignored `vendor/` |
| JS assets | The UI is plain HTML, CSS and JS served locally. No CDN URL, `@import`, `@font-face` or library license header was found in first-party web files |
| Unused script | `migproto/ui/static/reactive-jquery.js` expects jQuery and Bootstrap (lines 1, 49-72). No page loads it or them, and nothing references it |
| Demo renderer | `scripts/demo/render.mjs` uses Node built-ins, Google Chrome and ffmpeg with libx264. No npm packages. The tools are not versioned or redistributed |
| Previews | Three tracked HTML files in `research/history/ui-preview/`. No other tracked text file refers to them |
| CI | **None.** The repository has no `.github/workflows/`. Local `.github/modernize/` holds an editor tool's runtime hooks, including telemetry scripts. It is untracked and ignored by its own nested `.gitignore` |
| Docker | One Compose file with two loopback-only services and local default credentials. No Dockerfile or application image |
| Desktop | No desktop app. `migproto/apps/saleor/setup_env.py:31` tries to start the `docker-desktop` user service when Docker is down, which will not suit Docker Engine users |
| Hosting | None. The Render Blueprint was removed on 2026-12-28 |

## Data, recorded output and notices

Do not edit or regenerate published data. Each row needs a redistribution decision.

| Material | Question |
|---|---|
| `research/snapshots/dataset/` | No data license is stated. It holds seed rows, scenarios, 226 reviews and 213 model-written plans. The seed includes 45 users from Saleor's sample-data command |
| `research/snapshots/demo/runs.tar.xz` | Contents not inspected. The exporter copies agent JSON and strips home paths (`scripts/export/export_demo_runs.py:10-16`). Check for Saleor excerpts, and confirm the counts: `README.md:266` says 226 reviews, `README.md:286` says 227 |
| `examples/` | Contains recorded model output, and source search results in `examples/*/agents/search_hits.json` |
| `research/scenarios/patches/` | Diffs against Saleor files. Needs Saleor's notice, separate from the license for original code |
| `research/evaluation/gym/tasks/migration_review.jsonl` | Task prompts include search hits from Saleor's source (`research/evaluation/gym/README.md:55`) |
| `docs/images/`, `docs/demo/` | Confirm the origin of images, video and any third-party names or logos shown |

Proposed split, for review: original code under the chosen license (MIT proposed); original documentation and data under a stated license; Saleor-derived material under Saleor's notice; dependencies and models under their own terms, listed in a third-party notices file.

## Hygiene findings

Tracked status is inferred: a file on disk that is neither ignored nor listed as untracked. Private values are omitted.

| Finding | Location | Proposed action |
|---|---|---|
| Local home paths | `research/history/team/04-gym.md:10`; `research/evaluation/gym/resources_server/migproto_review/configs/migproto_review.yaml:9` | Replace with a placeholder. The YAML path also breaks other machines |
| Local home paths in evidence | `research/results/dry-run-accuracy-20261225.jsonl:29,33,47,61,69,70,107`; `research/results/dry-run-accuracy-20261225-2.jsonl:28,29,47,61,66,70,107` | Publish a redacted copy with a note, or leave out of the release. Do not silently rewrite evidence |
| Not a leak | `scripts/export/export_demo_runs.py:35` | This is the sanitizer's pattern. Keep |
| Author emails | Header of every `research/scenarios/patches/**/*.patch` | Decide with row 5 above. Regeneration must keep `git am` working |
| CSV files | Three in `tests/fixtures/olist-mini/` | Intentional synthetic fixtures. Keep |
| SQLite | `data/memory.sqlite` | Ignored local store. Never include it in an archive |
| Local output | `runs/`, `research/snapshots/demo/runs/`, `vendor/`, `research/evaluation/gym/**/__pycache__/` | Already ignored. Keep on disk |
| Agent tool folders | `.claude/`, which is untracked and visible; `.agent-logs/` and `.superpowers/`, which appear to be hidden by nested ignore files | Not reviewed. Exclude from release |
| Private addresses | Pattern check found one IP-like match, in `tests/core/test_guard_and_schema.py` | Confirm it is a test value |

### Internal documents and historical records

| Files | Reading | Proposed action |
|---|---|---|
| `research/history/team/`, `research/history/bounties.md`, `research/history/submission.md`, `research/evaluation/gym/HANDOFF.md` | Event hand-offs and submission notes | Move under `research/history/` with a banner, or leave out. Fix inbound links first, including `research/history/REPORT.md:173`, `docs/contracts/README.md:3,121`, `research/results/results-scenarios.md:53`, `research/results/model-validation.md:298`, `research/results/serving.md:20`, `research/evaluation/gym/README.md:3` and `research/evaluation/gym/HANDOFF.md:24` |
| `research/history/superpowers/plans/` | Agent working plans | Same choice. `research/decisions/swarm-specialists.md:53` links here |
| `research/history/` | Intentional record, currently untracked | Keep. Review names before publishing |
| `research/history/REPORT.md`, `research/results/results*.md`, `research/results/rescored*/`, `research/decisions/`, `research/results/serving.md` | Evidence and decisions, including failures | Keep as historical records |
| `research/history/REPORT.md:158,163`, `research/results/model-inventory.md:3`, `research/results/model-validation.md:3,59`, `docs/contracts/README.md` (from line 3) | Old "Owner N" roles | Add a note that ownership is historical |
| `migproto/memory/{adapter,query,retrieval,store}.py`, `migproto/ui/{review,server}.py`, `migproto/ui/static/style.css:122` | Old owner or event wording in comments | Tidy after Phase 9 scoring: its source hashes cover every `migproto/**/*.py` file |

## Proposed configuration changes

None applied. Each needs approval.

1. **License.** After items 1 to 4 are decided, add `LICENSE` and a third-party notices file.
2. **`pyproject.toml`.** Add `license`, `license-files`, `readme` and `urls`. Constrain `hatchling`. Consider moving `langfuse` to an extra, which needs a lock update and import checks.
3. **Source archive.** No sdist file list is configured, so a build from this directory could pick up untracked work. Set an explicit list, build only from a clean checkout and inspect the archive.
4. **`.gitignore`.** It already has uncommitted edits, so merge by hand. Consider `data/`, `.agent-logs/`, `.superpowers/`, `.github/modernize/` and local agent settings.
5. **CI.** Add a CPU-only workflow with read-only permissions and no secrets, after the test tiers in the [open-source plan](../open-source-implementation.md#package-2-test-tiers-and-cpu-ci).
6. **Reproducibility.** Pin image digests.
7. **Contributor files.** Add `CONTRIBUTING.md` and `SECURITY.md`.

## Clean source-only review

The branch is `feat/schema-profile`, not `main`. At the start there were 22 modified tracked files and 17 untracked entries, some of them directories. How far the branch is from `main` was not measured.

- **Tracked edits alone are not releasable.** The modified `migproto/ui/static/index.html` loads `story.css` and `story.js`, both untracked.
- **Phase 9 is in progress.** Do not change `migproto/**/*.py`, its driver, protocol or scorer in this checkout before scoring.
- **This audit is untracked too**, as is the helper script.

Steps, once approved:

1. Harsha names the files in the release snapshot. Stage them by name, never with `git add -A`.
2. Make a fresh clone of that commit in a new directory. Leave this checkout as it is.
3. In the clone, rerun the inventory, the CPU tests and the separate Gitleaks scan, including history.
4. Build there, compare the archive's file list with the approved list, then review data and notices.
5. Publish only after explicit approval.

## Verification addendum

PyPI release metadata identifies the license for each Windows-only dependency absent from the local environment.

- `colorama` 0.4.6 uses BSD-3-Clause. [PyPI release](https://pypi.org/project/colorama/0.4.6/)
- `tzdata` 2026.5 uses Apache-2.0. [PyPI release](https://pypi.org/project/tzdata/2026.5/)

The follow-up scans included the demo archive. The extended scan checked 5,317 archive members, and the snapshot pattern scan covered 5,589 text files across `examples/`, `research/snapshots/dataset/` and the demo archive with zero findings or unscanned files. See the [release audit trail](README.md#audit-trail) for scope and the reviewed matches. This leaves manual review of Saleor excerpts, data notices and redistribution rights open.

## Tickets dependency addendum

The bundled Tickets app has its own [requirements lock](../../../examples/apps/tickets/requirements.lock) and environment. The installed versions below match that lock. License declarations came from `importlib.metadata` in the Tickets environment. The installed sqlparse license file supplies the three-clause detail absent from its classifier. The conditional Windows package uses the PyPI verification above.

| Distribution | Locked version | Declared license | Verification |
|---|---:|---|---|
| asgiref | 3.8.1 | BSD-3-Clause | Installed metadata |
| Django | 5.2.18 | BSD-3-Clause | Installed metadata |
| psycopg (binary extra) | 3.3.6 | LGPL-3.0-only | Installed metadata |
| psycopg-binary | 3.3.6 | LGPL-3.0-only | Installed metadata |
| sqlparse | 0.5.3 | BSD-3-Clause | Installed BSD classifier and license file |
| typing-extensions | 4.16.0 | PSF-2.0 | Installed metadata |
| tzdata | 2026.5 | Apache-2.0 | Windows only, absent locally. [PyPI release](https://pypi.org/project/tzdata/2026.5/) |

The declarations describe the Python distributions. Review additional notices for bundled native libraries in any artifact containing `psycopg-binary`. For the root project's direct GPL dependency, see the [pglast release options](licensing-options.md).
