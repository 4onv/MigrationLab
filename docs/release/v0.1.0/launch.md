# v0.1.0 launch drafts

Status: **unreleased and unapproved**, updated 2026-12-28. None of these posts has been sent. v0.1.0 is planned as source only.

## Required checks before posting

All are pending.

- [ ] Harsha has approved the release commit and publication.
- [ ] The linked files and `migproto replay` exist on `main`.
- [ ] The replay steps below work in a fresh clone of that commit.
- [ ] `scripts/quickstart.sh` has run from start to finish on a clean machine.
- [ ] The [Tickets steps](../../guides/running.md#tickets) work in a fresh clone.
- [ ] Every link works while signed out.
- [ ] Each community's rules on self-promotion and AI-written text have been checked. Rewrite posts in your own words.

**Editing rules.** Keep experiments separate. Say that the runner checks are ours. Claim no advantage for either agent design, and report Tickets as "Runner PASS, no second judge".

Sources are the [walkthrough](../../guides/walkthrough.md) and [design trials](../../../research/decisions/swarm.md).

---

## Release notes

**Title:** MigrationLab v0.1.0 (unreleased draft)

A migration can succeed and still break the app version that is already running. In one recorded Saleor review, the first attempt added a foreign key that broke customer deletes in the old app, and our runner failed it. The model removed the key. The second attempt passed our project-authored runner checks, and Saleor's own account tests had no new failures. Without the key, the database no longer blocks orphaned profiles.

MigrationLab is a research tool that runs staged PostgreSQL migrations with old and new app versions sharing one test database. See the [changelog](https://github.com/harsha711/MigrationLab/blob/main/CHANGELOG.md) for contents and limits.

**Replay the recorded runs** with `git` and [`uv`](https://docs.astral.sh/uv/). This runs no migration and calls no model.

```bash
git clone https://github.com/harsha711/MigrationLab.git
cd MigrationLab
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync migproto replay
```

Open http://127.0.0.1:8765/#/run/agent-repair-move-columns. For native Windows, use the [PowerShell steps](https://github.com/harsha711/MigrationLab/blob/main/docs/guides/running.md#native-windows).

---

## Technical post

**Title:** The first migration broke customer deletes in the old app. The revision passed.

During a rolling deploy, old and new servers share one database. I asked a model (Qwen3.8-27B) to move two columns out of the customer table in Saleor, an open-source shop.

Its first executed plan gave the new table a foreign key to the customer table. The old app knew nothing about the new table, so the key blocked its customer deletes. 147 of 3,187 background requests failed, and the runner refused to drop the old columns.

The model revised the plan from that evidence and removed the foreign key. The second attempt passed all 65 of our runner checks, and Saleor's own account tests had no new failures. The database no longer prevents a profile row without a customer, so a person should review that trade-off. This is one review and gives no success rate.

**What is still hard.** In separate trials on merging duplicate customers, our runner passed 0/25 counted reviews. Saleor's tests weren't run because no plan passed.

On the easier rename and move-columns cases, one agent and a six-planner swarm each passed both judges in 5 of 5 reviews per case. The swarm used about 7 times the tokens. Five reviews per arm on cases this easy cannot rank the designs. I have not run a strong reference model. The merge trials used different settings, so do not compare their numbers with these.

I wrote the scenarios and runner checks. A pass covers only the data, versions, requests and machine tested.

Replay the failure and repair locally: https://github.com/harsha711/MigrationLab

**Help wanted.** Explain a recorded failure, add CPU tests, profile the evidence store or check accessibility. None of these needs a GPU. [Contributor tasks](https://github.com/harsha711/MigrationLab/blob/main/docs/guides/contributing.md). The larger goal is support for other databases and applications ([roadmap](https://github.com/harsha711/MigrationLab/blob/main/docs/roadmap.md)).

---

## Show HN

**Title:** Show HN: MigrationLab – Run DB migrations against old and new app versions

**URL:** https://github.com/harsha711/MigrationLab

**First comment**

In one recorded run, a model's first migration added a foreign key that broke customer deletes in the old version of Saleor, and our runner failed it. The model removed the key. The second attempt passed my project-authored runner checks, and Saleor's own account tests had no new failures. The tradeoff is that the database no longer blocks orphaned profiles.

To replay it, clone the repository, then run:

```bash
env -u UV_PROJECT_ENVIRONMENT uv sync --locked
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync migproto replay
```

Merging duplicate customers is still unsolved here. In those trials, our runner passed 0/25 counted reviews. Saleor tests weren't run. One agent and a swarm both passed 5 of 5 per easy case. I have no strong-model baseline.

Today it works only with PostgreSQL, Saleor and a small Django example. I would most like to hear about breakages these checks would miss.

---

## r/PostgreSQL

**Title:** A foreign key on a new table broke deletes in the old app during a staged migration. How do you handle this?

I am building a research tool that runs staged migrations with old and new app versions connected to one Postgres database. In a recorded Saleor run, a plan moved two customer columns into a profile table with this definition:

```sql
user_id integer PRIMARY KEY REFERENCES account_user (id)
```

The old app did not know about the profile table, so its customer deletes hit the key. In that first attempt, 147 of 3,187 background requests failed and our runner failed the plan. The revised plan removed the key and passed our runner checks, and Saleor's own account tests had no new failures. Postgres no longer prevents orphaned profiles.

Would you use `ON DELETE CASCADE`, a delete trigger, or add the constraint after the old version is gone?

The data is synthetic and the runner checks are mine. Both plans can be replayed: https://github.com/harsha711/MigrationLab

---

## r/LocalLLaMA

**Title:** A 27B model repaired one broken migration and has not solved a merge case

I run model-written Postgres migrations against old and new versions of Saleor on one database. Failed checks go back to the model, and only the runner decides the result.

In one Qwen3.8-27B-FP8 review, the first attempt added a foreign key that broke the old app's deletes and failed our runner. The second removed it and passed our project-authored checks, and Saleor's own account tests had no new failures. The database no longer blocks orphaned profiles. In separate trials on merging duplicate customers, our runner passed 0/25 counted reviews. Saleor tests weren't run. On two easier cases, one agent and a six-planner swarm each passed 5 of 5 per case. The swarm used about 7 times the tokens.

These samples are small, settings differ between trials, and there is no strong-model baseline.

Replay without a GPU: https://github.com/harsha711/MigrationLab

Which comparison would you run first on the merge case? [Research hypotheses](https://github.com/harsha711/MigrationLab/blob/main/docs/guides/contributing.md#research-hypotheses)

---

## X

**1**

> Attempt 1 added a foreign key that broke old Saleor's customer deletes and failed. Attempt 2 removed it, passing our runner checks and Saleor's account tests with no new failures. The database no longer blocks orphaned profiles.

**2**

> Merging duplicate customers is harder. In those trials, our runner passed 0/25 counted reviews. Saleor tests weren't run.

**3**

> One agent and a swarm each passed 5 of 5 per easy case. No advantage shown, and no strong-model baseline.

**4**

> Replay the failure and repair without a GPU, or pick a contributor task: https://github.com/harsha711/MigrationLab

---

## LinkedIn

A database migration can break the version of your app that is already running. In one recorded run, a model's first plan broke customer deletes in the old version of Saleor, an open-source shop, and our runner failed it. The revised plan removed a foreign key. It passed our project-authored runner checks, and Saleor's own account tests had no new failures. The database no longer blocks orphaned profiles.

Harder work remains. In trials on merging duplicate customers, our runner passed 0/25 counted reviews. Saleor tests weren't run.

MigrationLab is a research tool for PostgreSQL and two Django apps. You can replay the recorded runs without a GPU, and contributions on testing, accessibility and database support are welcome: https://github.com/harsha711/MigrationLab
