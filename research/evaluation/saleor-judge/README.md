# Saleor's own tests as a second judge

The runner's checks and the scenarios were written in this project. To have evidence that does not
come from us, a plan is also judged with tests from the Saleor repository. A plan counts as passed
only if **both** judges pass, and the two results are always reported separately.

## How it works

Saleor's CI (`test-migrations-compatibility.yml`) applies a pull request's migrations, then runs
the old version's tests on that database. `migproto/apps/saleor/saleor_tests.py` does the same with a staged
plan:

1. Start from an empty database with the old version's schema.
2. Apply the plan up to the point where the old version would be retired. Run the **old** version's
   tests.
3. Apply the rest. Run the **new** version's tests.

It runs `saleor/account` and `saleor/graphql/account`, 1,095 tests, because every scenario changes
the `account_user` table. Saleor's full suite is not run.

- **Tests that fail without any plan are ignored.** Some scenarios change the app but not Saleor's
  tests. Dropping a field, for example, breaks 26 tests that still ask for it. These come from a
  baseline run per app version, saved in `runs/saleor-baselines/`.
- **A broken test run is an error,** never a pass or a fail.
- **Agents never see the result,** and it never changes the runner's verdict.

```bash
uv run python scripts/evaluation/saleor_judge.py --out research/evaluation/saleor-judge/<name>.jsonl runs/<review> ...
```

It needs no model or GPU. On the runner laptop a passing plan takes about 4 minutes and a failing
one about 1, three at a time, after a one-time baseline per app version.

## Can it tell good plans from bad ones?

Checked on 2026-12-25 with 26 plans whose right answer was already known
(`research/evaluation/saleor-judge/known-plans.jsonl`):

| Plans | Result |
|---|---|
| 13 good | 13 passed |
| 13 bad | 8 failed, 5 passed |

The 8 it caught all break the old version while both versions run. The 5 it missed:

| Plan | What is wrong with it |
|---|---|
| `plan_v1` (rename) | Notes written by the old version never reach the new column |
| irreversible-data-migration, unsafe | Empties the old column while the old version still reads it |
| shorten-note, unsafe | Existing notes are too long for the new limit |
| shorten-note, truncate | Cuts existing notes to fit |
| foreign-key-orphans, unsafe | Existing rows point to customers that do not exist |

**This is a limit of the method, not a bug.** Saleor's tests start from an empty database and run
one version at a time. They cannot see existing rows change, or a write from one version fail to
reach the other. Only the runner checks that, so this judge cannot replace it.

It also shares the runner's gap on `shorten-note`: a plan that never enforces the new limit can
pass. `scripts/evaluation/rescore_runs.py --replay` measures that separately.

## The Qwen pilot reviews

The last executed plan of each of the 20 pilot reviews, judged afterwards
(`research/evaluation/saleor-judge/qwen-pilots.jsonl`):

| Runner | Saleor's tests | Both | Reviews |
|---|---|---|---|
| PASS | pass | PASS | 15 |
| FAIL | pass | FAIL | 4 |
| ERROR | no plan was executed | ERROR | 1 |

- All 15 plans the runner passed also pass the independent judge. Two of them are the
  `shorten-note` plans known not to enforce the limit, so that gap is still there with both judges.
- The 4 the runner failed are all `shorten-note`, and Saleor's tests passed every one.
- Saleor's tests failed no pilot plan. On these reviews they confirm results; they do not separate
  the topologies.

## Real Saleor migrations

One was tried by hand: the October 14, 2026 change that adds `is_available_for_purchase` to variant
channel listings (`925b6995`), with 1,133 product and checkout tests. The old version passed before
and after the real migration, and the new version passed its 1,151. With the column's database
default removed, the old version had 6 failures and 1,070 errors.

Merged migrations are expected to pass this kind of test already, so most would not be hard cases.
Harder ones would come from changes Saleor split over time, given to the agents as one request. For
example, digital products were removed from the code in March 2026 (`492952d5`) and from the
database in July (`701e8508`). That has not been tried, and older commits need their own
dependencies.
