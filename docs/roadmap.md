# Roadmap

## Next: support databases other than PostgreSQL

Standing goal set by Harsha on 2026-12-28. The aim is a runner that does not depend on one database vendor, built with outside contributors. Only checked items are done. Work in this order, because contributors need a stable interface and a clear test for "done".

- [ ] **Choose the license** before accepting outside code. Settle [`pglast`](release/v0.1.0/licensing-options.md) as part of it: it parses only PostgreSQL, so SQL parsing must become replaceable anyway.
- [x] **State the goal in the README** and ask for help with it.
- [ ] **Widen the [database interface](../migproto/databases/base.py)**, with PostgreSQL still passing every test. Cover creating and dropping run databases, seeding, column details, connection errors, SQL parsing and the safety guards.
- [ ] **Let each database declare what it supports**, such as undoing schema changes in a transaction. Report anything unsupported as "not checked", never as a pass.
- [ ] **Write one shared test suite** that every database adapter must pass, including known-good and known-bad plans.
- [ ] **Prove it with MySQL on the Tickets app.** Most MySQL schema changes cannot be rolled back in a transaction, so it tests the interface properly.
- [ ] **Open one contributor issue per further database**, such as MariaDB, SQL Server and Oracle, each with the shared suite as its acceptance test.

Saleor, the strict checks, the dry run and the agents stay on PostgreSQL until this works. Changes to `migproto/**/*.py` alter the Phase 9 code digest, so repeat its offline check afterwards.

## Alongside it: the research question

Can agents use execution results to repair migrations reliably on a small inference budget? The [research tracker](../research/decisions/adaptive-migration-review.md) records what is built, what was tested and what comes next.
