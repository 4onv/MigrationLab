# v0.1.0 repository metadata

Status: draft, 2026-12-27. No GitHub setting has been changed, and no image or GIF has been made.

## About

**Description**

> Run staged PostgreSQL migrations with old and new app versions sharing one test database. Records what breaks, with replayable evidence. Research tool for Django: Saleor plus a small Tickets example.

**Website:** leave empty. The hosted replay has only the earlier Nemotron runs, so it does not match the README.

**Topics**

`postgresql` `database-migrations` `schema-migrations` `django` `saleor` `expand-contract` `rolling-deployment` `compatibility-testing` `llm-agents` `llm-evaluation` `python`

Leave out `zero-downtime`, `production-ready`, `mysql` and `multi-database`. The project does not support those claims.

## Social preview

1280 × 640 px PNG, with important content at least 80 px from every edge.

| Area | Content |
|---|---|
| Top left | MigrationLab |
| Headline | Two app versions. One database. What breaks? |
| Center | "Old app" and "New app" boxes, both connected to one "PostgreSQL" cylinder. The old app's line is broken and marked "delete failed" |
| Footer | Staged migration tests with recorded evidence |

Use no benchmark numbers, because they need context that does not fit. Use no Saleor, PostgreSQL, NVIDIA or Qwen logos.

**Alt text:** An old app and a new app share one PostgreSQL database. The old app's delete request fails.

## 20-second GIF

**Source:** the committed example `agent-repair-move-columns`, a recorded Qwen3.8-27B-FP8 review of Saleor, not Tickets. Record it with `scripts/replay_examples.sh`, so no private runs appear.

Keep the label **"Recorded replay"** on screen throughout. The original review took 922 seconds, so the GIF must not look like a live run.

| Time | Screen | Caption |
|---|---|---|
| 0–3 s | Run overview | Two app versions share one database during a deploy |
| 3–7 s | Attempt 1, FAIL | Attempt 1: the old app cannot delete a customer |
| 7–10 s | Failed check with its database error | A foreign key on the new table blocks the delete |
| 10–13 s | Refused contract stage | The runner refuses to drop the old columns |
| 13–16 s | Plan change | The agent removes the foreign key, giving up that database check |
| 16–20 s | Attempt 2, PASS | Attempt 2: all 65 project checks pass. One recorded review, not a pass rate |

**Before publishing**

- Check every caption against the replay screen.
- Show no home paths, usernames, browser tabs, bookmarks or notifications.
- Keep captions readable at 800 px wide. Aim for under 10 MB.
- Save it as `docs/images/replay-20s.gif` and uncomment the placeholder in the README.

**Alt text:** Recorded replay. The first plan stops the old app deleting a customer. The revised plan passes all 65 project checks.
