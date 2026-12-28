# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`docs/contracts/README.md`**: the shared data contracts and the terms they define.
- **`GLOSSARY.md`** at the repo root, if it exists.
- **`research/decisions/`**: read the decision records that touch the area you're about to work in. This repo uses this folder instead of `docs/adr/`.

If `GLOSSARY.md` doesn't exist, **proceed silently**. Don't flag its absence; don't suggest creating it upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates it lazily when terms actually get resolved.

## File structure

This is a single-context repo:

```
/
├── GLOSSARY.md              ← created when there are terms to record
├── docs/contracts/README.md
├── research/decisions/          ← decision records
└── migproto/
```

When a skill says to write an ADR to `docs/adr/`, write it to `research/decisions/<descriptive-name>.md` instead. Use a descriptive filename like the existing ones (`swarm.md`, `single-history.md`), not a number, and put a `Status:` line under the title. Check the status when reading: some records are proposals that were never implemented.

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in `GLOSSARY.md` or `docs/contracts/README.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in either yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag decision conflicts

If your output contradicts an existing decision record, surface it explicitly rather than silently overriding:

> _Contradicts `research/decisions/single-history.md` (D2), but worth reopening because…_
