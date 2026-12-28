# v0.1.0 repository metadata

Status: draft, updated 2026-12-28. The repository is public at https://github.com/harsha711/MigrationLab. This draft changes no GitHub setting, and the current settings have not been checked for it.

## About

**Description** (matches the current [README](../../../README.md))

> Research tool that runs staged Django/PostgreSQL migrations with old and new app versions sharing one test database, and shows what breaks.

**Website:** leave empty. A hosted replay with only the earlier Nemotron runs would not match the README.

**Topics**

`postgresql` `database-migrations` `schema-migrations` `django` `saleor` `expand-contract` `rolling-deployment` `compatibility-testing` `llm-agents` `llm-evaluation` `python`

Leave out `zero-downtime`, `production-ready`, `mysql` and `multi-database`. The project does not support those claims.

## Social preview

[`docs/images/social.png`](../../images/social.png) is 1280 × 640 px.

| Area | Content |
|---|---|
| Top left | MigrationLab |
| Headline | Two app versions. One database. What breaks? |
| Center | Old app and New app beside one PostgreSQL cylinder. The old app's link is crossed out and labelled "delete failed" |
| Footer | Staged migration tests with recorded evidence |

**Alt text:** MigrationLab. Two app versions. One database. What breaks? The old app's delete failed. The old and new apps sit beside one PostgreSQL database.

## 20-second GIF

[`docs/images/replay-20s.gif`](../../images/replay-20s.gif) is 800 × 450 px and 111,926 bytes. The README shows it and links it to the 3-minute demo.

Its six original diagrams summarize the committed recorded example [`agent-repair-move-columns`](../../../examples/agent-repair-move-columns) and the [walkthrough](../../guides/walkthrough.md). They change at 0, 3, 7, 10, 13 and 16 seconds. None is a live capture or UI screenshot.

The artwork was created with SVG, Lato, Fira Mono, headless Chrome and ffmpeg. It uses no third-party logos. The team checked the frames by eye and against the source. This record makes no claim of rights approval.

**Alt text:** Diagrams of a recorded review. First, the old app cannot delete a customer. The fix removes a foreign key, so the database no longer prevents a profile row without a customer. The revised plan passes the project's checks.
