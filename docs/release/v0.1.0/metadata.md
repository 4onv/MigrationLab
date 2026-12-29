# v0.1.0 repository metadata

Status: draft, updated 2026-12-28. The repository is public at https://github.com/harsha711/MigrationLab. This draft changes no GitHub setting. On 2026-12-28 GitHub had a different, more general description and no topics.

## About

**Description** (matches the current [README](../../../README.md))

> Research tool that runs staged Django/PostgreSQL migrations with old and new app versions sharing one test database, and shows what breaks.

**Website:** leave empty. A hosted replay with only the earlier Nemotron runs would not match the README.

**Topics**

`postgresql` `database-migrations` `schema-migrations` `django` `expand-contract` `rolling-deployment` `compatibility-testing` `llm-agents` `llm-evaluation` `python`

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

## Demo GIF

[`docs/demo/migrationlab-demo.gif`](../../demo/migrationlab-demo.gif) is the full 3-minute demo video as a GIF, 1280 × 720 px, 5 frames per second and about 3.3 MB. The README shows it and links it to the video. Its sources are in the [demo notes](../../demo/README.md#where-the-facts-come-from).

**Alt text:** Three-minute captioned demo. A renamed column breaks the old app. In a second scenario, the old app cannot delete a user, so attempt 1 fails. The agent removes a foreign key, and attempt 2 passes.
