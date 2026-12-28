# v0.1.0 launch drafts

Status: **unreleased**, 2026-12-27. Nothing here has been posted.

## Before posting

- [ ] Harsha has approved the release commit, the license and publication.
- [ ] Verify `scripts/replay_examples.sh` in a fresh clone. The launcher passed local checks in the working tree.
- [ ] `scripts/quickstart.sh` has been run from start to finish.
- [ ] The Tickets commands in the [proposed README](proposed/README.md#try-it-without-a-gpu) have been run in a fresh clone.
- [ ] Every `REPO-URL` is replaced, and its links work while signed out.
- [ ] Each community's current rules on self-promotion and AI-written text have been checked. Put the posts in your own words first.

**When editing results:** keep the two experiments separate. Never combine their numbers, call an expected-outcome match a Saleor pass, or say the Qwen settings caused a difference. Both experiments used Saleor only. Never credit their results to Tickets, and report a Tickets success as "Runner PASS, no second judge".

Sources: [configuration K](../../../research/results/results.md#configuration-k-results-done-0800) and [Phase 5](../../../research/decisions/phase5-solo-pilot.md#pilot-results-2026-12-27).

---

## Release notes

**Title:** MigrationLab v0.1.0 (unreleased draft)

MigrationLab runs a staged database migration while the old and new versions of an app share one disposable PostgreSQL database. It records which reads, writes and data checks fail. This first release supports two Django and PostgreSQL applications: Saleor, an open-source shop and the reference implementation, and Tickets, a small example written for this project.

**Included**

- A runner that executes plans stage by stage and decides pass or fail
- Five recorded runs to replay without a GPU, including failed attempts
- A quickstart that runs prepared plans against Saleor without a model
- A Tickets example that runs prepared plans without Saleor. It has no planner, strict checks, background traffic or second judge
- Optional model-written plans for Saleor through an OpenAI-compatible endpoint
- Saleor's own account tests as a separate second judge for Saleor plans

**Start here**

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
bash scripts/replay_examples.sh
```

To run the prepared Saleor plans, use `bash scripts/quickstart.sh`. It needs Linux, Docker, `git`, `uv` and `libmagic`.

To try Tickets without Saleor, first install its locked environment and start a local PostgreSQL, as the README shows. Then run:

```bash
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync migproto staged \
  --scenario tickets-rename-memo \
  --plan research/scenarios/proposals/scripted/tickets-rename-memo/staged.json \
  --tests research/scenarios/proposals/scripted/tickets-rename-memo/tester.json \
  --provenance scripted
```

The project wrote the Tickets app, plans and checks, so a success means "Runner PASS, no second judge".

**Two separate experiments, both on Saleor**

1. **Nemotron 3.5 Lightning, October 2026 (historical).** Separate agent roles and a single agent each matched this project's expected outcomes in 11 of 18 reviews. Roles used 46.36% fewer tokens (1,716,848 vs 3,200,390) but more summed review time (4.8 h vs 4.1 h). These are not passes from Saleor's tests.
2. **Qwen3.8-27B-FP8, December 2026 (pilot).** With four settings bundled together, 4 of 4 reviews reached the runner, against 1 of 4 without them. Reviews that passed both the runner and Saleor's tests were 2 of 4 against 1 of 4. No review that merged duplicate customers passed, and no recovery from a live deadlock was observed. The pilot cannot show that the settings caused the difference.

**Limits**

A pass covers only the data, versions, request patterns and machine tested. It is not a zero-downtime guarantee. We wrote the scenarios and runner checks, and the SQL guard is not a sandbox. Do not use this on a production database.

---

## Technical post

**Title:** The migration succeeded. The old app stopped working.

During a rolling deploy, old and new servers run at the same time and share a database. A schema change can suit the new version and break the old one.

I reproduced this with Saleor, an open-source shop, by renaming one column in its customer table. The 110 account tests I ran passed, and so did the migration. The old app could then no longer read, save or create a customer. The tests had checked one version at a time.

### Run both versions

MigrationLab takes a plan made of stages:

1. Add the new structure.
2. Copy the data and keep both places in sync.
3. Start the new app beside the old one.
4. Stop the old app.
5. Remove the old structure.

It runs the plan on a disposable PostgreSQL database with real servers for both versions. Saleor is the reference application. A small Tickets app that I wrote is a second, simpler example. Along the way it checks whether each version can read what the other wrote, and whether existing data survived. It refuses step 5 while the old app is running or after an earlier check has failed.

For Saleor, a person or a language model can write the plan. The model can revise it after a failure, but only the runner decides whether it passed. Tickets takes prepared plans only.

### A failure that is easy to miss

In one recorded review, a model moved two columns from the customer table into a new table. Its first plan gave the new table a foreign key to the customer table.

The old app knew nothing about the new table. When it tried to delete a customer, the foreign key blocked it. In that attempt, 147 of 3,187 background requests failed, and the runner refused to drop the old columns.

The model's fix was to remove the foreign key. The second attempt passed all 65 checks, and Saleor's own account tests found no new failures. The fix has a cost: the database no longer prevents a profile row without a customer.

That is one review, not a success rate.

### What the experiments show

I ran two separate experiments, both on Saleor. The models, settings and scoring differ, so the numbers cannot be compared.

**Experiment 1: Nemotron 3.5 Lightning, October 2026.** I compared separate investigator, planner and tester roles with one agent doing the same steps. Each matched the expected outcome in 11 of 18 reviews. I wrote those expected outcomes; they are not results from Saleor's tests. Roles used 1,716,848 tokens and the single agent used 3,200,390, or 46.36% fewer for roles. Roles also took longer in total: 4.8 hours of summed review time against 4.1.

**Experiment 2: Qwen3.8-27B-FP8, December 2026.** I compared one agent's current settings with a bundle of four. One setting runs the latest draft when the budget blocks another repair. The other three add checks to the dry run.

| | Current settings | Bundle |
|---|---:|---:|
| Reached the runner | 1 of 4 | 4 of 4 |
| Passed the runner and Saleor's tests | 1 of 4 | 2 of 4 |

All three passes were on the move-columns case. Merging duplicate customers passed in none of its four reviews. The lock probe saw one session wait and both finish, so it did not test recovery from a live deadlock. With four reviews per arm and four settings changed at once, I cannot say that the bundle caused the difference.

### Limits

- It supports two applications, Saleor and the Tickets example, both on Django and PostgreSQL.
- I wrote the scenarios and the runner's checks. Saleor's tests are a second judge for Saleor plans, but they can miss lost data. Tickets has no second judge.
- A pass covers only the data, versions, requests and machine tested. It does not prove zero downtime.
- The SQL guard blocks known dangerous statements. It is not a sandbox.

You can replay the recorded runs, including the failures, without a GPU: REPO-URL

---

## Show HN

**Title:** Show HN: MigrationLab – Run DB migrations against old and new app versions

**URL:** REPO-URL

**First comment**

I built this after renaming one column in Saleor, an open-source Django shop. The migration and the 110 account tests I ran all passed, but the old version could no longer read, save or create a customer. That matters in a rolling deploy, where both versions share a database for a while.

MigrationLab runs a staged plan on a disposable Postgres database with both versions live. It checks reads and writes across versions, and refuses to drop old columns while the old app is running. Plans can be written by hand or, for Saleor, by a model. The runner decides the result.

You can replay five recorded runs without a GPU. With Docker, you can also run prepared plans against Saleor, or against Tickets, a tiny Django app I wrote that needs no Saleor setup.

I have run two model experiments, both on Saleor, which are not comparable:

1. Nemotron 3.5 Lightning, October: separate roles and a single agent each matched my expected outcomes in 11 of 18 reviews. Roles used 46.36% fewer tokens (1,716,848 vs 3,200,390) but more summed review time (4.8 h vs 4.1 h). Those are my labels, not Saleor's tests.

2. Qwen3.8-27B, December: with four settings bundled, 4 of 4 reviews reached the runner, vs 1 of 4 without them. Passing both my runner and Saleor's tests: 2 of 4 vs 1 of 4. Merging duplicate customers never passed, and I saw no recovery from a live deadlock. The sample is too small to credit the settings.

It supports only Saleor and the Tickets example, both on Django and Postgres. I wrote the runner's checks, Tickets has no second judge, and a pass is not a zero-downtime guarantee.

I would most like to hear about migrations that broke an old app version in ways these checks would miss.

---

## r/PostgreSQL

**Title:** A foreign key on the new table broke deletes in the old app during a staged migration. How do you handle this?

I am building a tool that runs staged migrations with the old and new versions of an app connected to the same Postgres database. One recorded failure, from Saleor, seemed worth sharing.

The migration moved two columns from a customer table into a new profile table. Triggers kept both in sync while the two versions ran. The new table had this:

```sql
user_id integer PRIMARY KEY REFERENCES account_user (id)
```

The old app did not know about the profile table, so its customer deletes hit the foreign key. In that attempt, 147 of 3,187 background requests failed.

The revised plan removed the foreign key and passed the checks. The cost is that Postgres no longer prevents orphaned profiles.

How would you handle this: `ON DELETE CASCADE`, a delete trigger, or adding the constraint after the old version is gone?

The tool is MigrationLab. It currently supports two Django apps, Saleor and a small Tickets example I wrote, tested with Postgres 15 and synthetic data. A pass is not a zero-downtime guarantee, and its SQL guard is not a sandbox. The recorded run includes both plans and the failed checks: REPO-URL

---

## r/LocalLLaMA

**Title:** Testing local models on database migrations by running their plans against two live app versions

MigrationLab asks a model for a staged Postgres migration, then runs it with old and new versions of Saleor sharing one database. Failed checks go back to the model. The model never grades itself.

The repository also has Tickets, a small Django example for prepared plans. It does not use a model and is not part of the results below.

I have two separate experiments, both on Saleor. Models, settings and scoring differ, so please do not compare the numbers across them.

**1. Nemotron 3.5 Lightning 30B-A3B, NVFP4 (October, historical)**

18 reviews per setup, 9 scenarios:

| | Separate roles | Single agent |
|---|---:|---:|
| Matched my expected outcome | 11/18 | 11/18 |
| Total tokens | 1,716,848 | 3,200,390 |
| Summed review time | 4.8 h | 4.1 h |

Roles used 46.36% fewer tokens but took longer in total. The expected outcomes are my labels, not Saleor's tests.

**2. Qwen3.8-27B-FP8 on vLLM 0.27.1 (December, pilot)**

One agent, four reviews per arm. The second arm turned on four settings together: a fallback that runs the latest draft when the budget blocks another repair, and three dry-run probes.

| | Current settings | Bundle |
|---|---:|---:|
| Reached the runner | 1/4 | 4/4 |
| Passed my runner and Saleor's tests | 1/4 | 2/4 |
| Merge-duplicates passes | 0/2 | 0/2 |

This is too small, with too many settings changed at once, to say that the bundle caused anything. I also saw no recovery from a live deadlock.

In the two merge reviews with current settings, the first replies failed SQL validation. The retries were then cut off at the 16,384-token output limit.

Live reviews need an OpenAI-compatible endpoint. Some token-limit settings also need vLLM's tokenizer endpoint. You can replay the recorded runs without a GPU or model: REPO-URL

How do you stop reasoning models from using up the output limit before they finish long structured JSON?

---

## X

A thread of five posts.

**1**

> In a rolling deploy, two versions of your app share one database. A migration can succeed and still break the old one.
>
> MigrationLab runs a staged plan with both versions live on a throwaway Postgres database and records what fails.
>
> REPO-URL

**2**

> I renamed one column in Saleor, an open-source shop. The migration and the 110 account tests I ran all passed.
>
> The old app could then no longer read, save or create a customer.
>
> You can replay that recorded run without a GPU.

**3**

> Experiment 1 (Saleor, Nemotron 3.5 Lightning, October): separate roles and one agent each matched my expected outcomes in 11 of 18 reviews.
>
> Roles used 46.36% fewer tokens (1,716,848 vs 3,200,390) but more summed time (4.8 h vs 4.1 h).
>
> My labels, not Saleor's tests.

**4**

> Experiment 2 (Saleor, Qwen3.8-27B, December, not comparable): 4 of 4 reviews reached the runner with four settings bundled, 1 of 4 without.
>
> Passed my runner and Saleor's tests: 2 of 4 vs 1 of 4. Merges: 0.
>
> No live deadlock recovery seen. Too small to show cause.

**5**

> Limits: Django and Postgres only, with Saleor and a small Tickets example that has no second judge. Data is synthetic, and I wrote the runner checks. A pass is not a zero-downtime guarantee.
>
> Starter issues need no GPU: REPO-URL/issues

---

## LinkedIn

A database migration can succeed and still break the version of your app that is already running.

During a rolling deploy, old and new servers share one database. I renamed a single column in Saleor, an open-source shop. The migration and the 110 account tests I ran all passed, but the old app could no longer read, save or create a customer.

MigrationLab runs a staged migration with both versions live on a disposable PostgreSQL database, and records what fails. For Saleor, a person or a language model can write the plan. The runner decides whether it passes.

I have run two separate experiments, both on Saleor, and their results are not comparable:

1. Nemotron 3.5 Lightning, October 2026. Separate agent roles and a single agent each matched my expected outcomes in 11 of 18 reviews. Roles used 46.36% fewer tokens (1,716,848 vs 3,200,390) but more summed review time (4.8 h vs 4.1 h). These are my labels, not results from Saleor's tests.

2. Qwen3.8-27B, December 2026. With four settings bundled together, 4 of 4 reviews reached the runner, against 1 of 4 without them. Passes from both my runner and Saleor's tests were 2 of 4 against 1 of 4. Merging duplicate customers never passed, and I saw no recovery from a live deadlock. The pilot is too small to say that the settings caused the difference.

This is a research tool for Django and PostgreSQL. It supports Saleor and Tickets, a small example app I wrote that runs prepared plans and has no second judge. A pass covers only what was tested and does not guarantee zero downtime.

You can replay the recorded runs, including the failures, without a GPU: REPO-URL

Which migration has broken an older version of your app?
