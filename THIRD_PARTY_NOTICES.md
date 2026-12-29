# Third-party notices

The [Apache-2.0 license](LICENSE) covers original MigrationLab code only. It does not relicense the third-party material described here. This file records what was found; it is not a legal conclusion. Items marked "Open" have not been settled, so do not assume that the project's license covers them.

## Saleor

MigrationLab tests migrations against [Saleor](https://github.com/saleor/saleor), commit `0c0e2697`. `migproto setup` clones Saleor into `vendor/`, which is not committed or distributed with this project. MigrationLab is not affiliated with or endorsed by Saleor.

The notice below applies to Saleor-derived material in this repository. Counts from 2026-12-28 are in the [source review](docs/release/v0.1.0/audit.md#source-and-privacy-review-2026-12-28).

| Path | Material | Status |
|---|---|---|
| `research/scenarios/patches/` | Diffs containing Saleor source lines, plus experimental changes | Saleor-derived |
| `examples/*/agents/search_hits.json` | Recorded search results from Saleor's source | Contains excerpts |
| `research/evaluation/gym/tasks/migration_review.jsonl` | Task prompts that include Saleor search results | Contains excerpts. All 16 prompts reference Saleor source files |
| Other files in `examples/`, `research/snapshots/dataset/`, `docs/` | Generated SQL, plans, logs and sample rows from Saleor's data command | Open: may contain excerpts |
| `research/snapshots/demo/runs.tar.xz` | Recorded runs, including search results | Contains Saleor references. Open: acceptance of this notice for the archive |

The following text is copied from Saleor's `LICENSE` file:

```text
BSD 3-Clause License

Copyright (c) 2020-2023, Saleor Commerce
Copyright (c) 2010-2020, Mirumee Software
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the copyright holder nor the names of its
  contributors may be used to endorse or promote products derived from
  this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## Python dependencies

These packages are installed separately under their own terms. Their code is not committed here. The table lists direct dependencies and the packages marked for review; versions come from `uv.lock` and licenses are as declared in the installed package metadata.

| Package | Version | Use | Declared license | Status |
|---|---|---|---|---|
| pglast | 8.6 | Direct, runtime | GPL-3.0-or-later | Stronger terms than this project's own. See below |
| psycopg | 3.3.6 | Direct, runtime | LGPL-3.0-only | Open |
| psycopg-binary | 3.3.6 | Through psycopg | LGPL-3.0-only | Open, including libraries bundled in the wheel |
| certifi | 2026.7.22 | Transitive | MPL-2.0 | Open |
| langfuse | 5.0.2 | Direct, runtime | MIT | Listed |
| requests | 2.34.2 | Direct, runtime | Apache-2.0 | Listed |
| pytest | 9.1.1 | Direct, development | MIT | Listed |

The full list of 37 packages is in the [release audit](docs/release/v0.1.0/audit.md#python-dependencies). Regenerate it with `scripts/release/inventory.py`. The script does not see code bundled inside binary wheels. Distributing an environment, container image or bundled application would need the complete notices for everything inside it.

MigrationLab imports `pglast`, which declares GPL-3.0-or-later. This repository contains only MigrationLab's own source and does not include `pglast`. If you distribute something that bundles the two, such as an image or installer, the GPL's terms may apply to the whole. See the [pglast notes](docs/release/v0.1.0/licensing-options.md).

## Bundled artifacts

| Artifact | Question | Status |
|---|---|---|
| `research/snapshots/dataset/`, `examples/`, `research/snapshots/demo/runs.tar.xz` | Which license covers the data, and which model terms apply to published output? The dataset and demo reviews record Nemotron models | Open |
| `docs/images/`, `docs/demo/` | Where did the images, video, names and logos come from? Harsha reported on 2026-12-28 creating the older architecture diagrams, UI screenshots and historical performance visualizations using Claude Skills. This is provenance only. The [demo README](docs/demo/README.md) separately records the video workflow | Open: rights clearance pending |

## Used but not distributed

| Item | Terms |
|---|---|
| Postgres and Valkey container images | Open: not checked |
| vLLM, NeMo Gym, Qwen and Nemotron models | Open: not checked. No weights are committed |
| Olist dataset | CC BY-NC-SA 4.0, as stated in `migproto/apps/saleor/olist.py`. Users download it themselves. The CSV files in `tests/fixtures/olist-mini/` are described in `tests/apps/test_olist.py` as hand-written synthetic text, not Olist data |
