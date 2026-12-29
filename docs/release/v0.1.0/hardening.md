# v0.1.0 security and GitHub hardening checklist

Status: draft, 2026-12-27, with GitHub observations added 2026-12-28. This file changes no setting and approves no publication. No GitHub setting was inspected when the checklist was written, so items started as **Pending**, meaning "not confirmed", not "known to be off".

## Observed on GitHub, 2026-12-28

These notes record settings, not approval. The states in the tables below are unchanged until Harsha updates them.

| Area | Observed | Still open |
|---|---|---|
| Branches (section 3) | `main` is the default. Rulesets protect `main` and `dev`, with one approval and five required checks. Administrators can bypass the review and test rule | Whether to accept that bypass. No recorded test that a failing check blocks a merge |
| CI (section 4) | All five jobs passed on [`dev` at `752886a`](https://github.com/harsha711/MigrationLab/actions/runs/52391107492) and [`main` at `ccbb9a3`](https://github.com/harsha711/MigrationLab/actions/runs/52374494817) | Actions settings not recorded here |
| Secret scanning (section 5) | Secret scanning and push protection are enabled. The GitHub API showed zero open alerts at review time | Alert delivery not confirmed |
| Private reporting (section 6) | Enabled, checked through the GitHub API | Not tested end to end |
| Dependabot | Vulnerability alerts and automatic security updates are disabled (GitHub API). The version-update config targeting `dev`, like the pull request template, is only on `dev` | Promotion to `main` |

## How to use it

| State | Meaning |
|---|---|
| Drafted | Text exists in this repository. Nothing is in force |
| Pending | Not done, or not confirmed |
| Applied | The owner made the change **and** checked it on GitHub. Record the date and how it was checked |
| N/A | Does not apply. Record why |

Menu names and plan limits change, so follow the linked GitHub page if it disagrees with this file. Keep evidence free of tokens, recovery codes and private URLs.

## 1. Decisions that block publication

| Item | State | Date and evidence |
|---|---|---|
| Choose the license. See [licensing a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) | Done, 2026-12-28 | Apache-2.0 |
| Confirm the rights of past contributors, and how they are credited | Pending | |
| Confirm a private fallback contact for security reports | Pending | |
| Decide whether a personal account or an organization owns the repository | Pending | |
| Approve the exact commit to publish | Pending | |

## 2. Accounts and access

| Item | State | Date and evidence |
|---|---|---|
| Every owner uses [two-factor authentication](https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication), preferably a passkey or security key, with recovery codes stored offline | Pending | |
| If an organization owns it: [require 2FA for everyone](https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-two-factor-authentication-for-your-organization/requiring-two-factor-authentication-in-your-organization). First list members, outside collaborators and bot accounts without 2FA, because enforcement can cost them access. N/A for a personal account | Pending | |
| Review collaborators, deploy keys, webhooks, installed apps and access tokens. Remove what is unused and give the rest the least access needed | Pending | |
| Give outside collaborators access to this repository only, with a reason and a review date. Contributors can work from forks without write access | Pending | |

## 3. Protected `main`

See [about protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches). Availability on private repositories depends on the GitHub plan.

| Item | State | Date and evidence |
|---|---|---|
| Require a pull request before merging | Pending | |
| Require an approving review. **Authors cannot approve their own pull request**, so a sole maintainer needs a second reviewer or a documented bypass. Choose one; do not describe a bypassed review as reviewed | Pending | |
| Require status checks. This needs a CPU CI workflow first, and none exists in the audited baseline. Select a check only after it has run successfully | Pending | |
| Block force pushes and branch deletion | Pending | |
| Decide whether administrators can bypass the rules, and record the choice | Pending | |
| Test with a throwaway pull request that a failing check blocks the merge | Pending | |

## 4. GitHub Actions

See [secure use of Actions](https://docs.github.com/en/actions/reference/security/secure-use) and [repository Actions settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository).

| Item | State | Date and evidence |
|---|---|---|
| Default `GITHUB_TOKEN` to read-only, and grant more only to the job that needs it | Pending | |
| Require approval before workflows run on pull requests from outside contributors | Pending | |
| Never run untrusted pull request code with secrets or write access. In particular, do not check it out in a `pull_request_target` or `workflow_run` job | Pending | |
| Use GitHub-hosted runners only. Attach no laptop, database host or cluster node as a runner | Pending | |
| Keep pull request CI to CPU tests that need no secrets. Never run SQL from a pull request on a privileged machine | Pending | |
| Pin third-party actions to a full commit SHA | Pending | |
| Pass titles, branch names and other untrusted text through environment variables, not directly into shell scripts | Pending | |

## 5. Secret scanning

See [secret scanning](https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning) and [push protection](https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection).

| Item | State | Date and evidence |
|---|---|---|
| Check which features this repository's visibility and plan allow | Pending | |
| Enable secret scanning alerts and repository push protection where available | Pending | |
| Confirm who receives alerts, and that they arrive | Pending | |
| Scan the working files, full Git history, `examples/`, `research/snapshots/dataset/` and the **unpacked** contents of `research/snapshots/demo/runs.tar.xz` before publication. Record the tool, patterns, findings and anything not scanned | Pending | |

**Limits.** Scanning mainly finds known token formats. It can miss passwords, custom keys, encoded values, compressed files, images and personal data. Push protection covers fewer patterns than scanning and can be bypassed. A clean result means "nothing matched", not "no secrets".

## 6. Private vulnerability reporting

See [configuring private reporting](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository) and [adding a security policy](https://docs.github.com/en/code-security/getting-started/adding-a-security-policy-to-your-repository). GitHub offers private reporting for public repositories, so there may be a short gap after the repository becomes public. The fallback contact covers that gap.

| Item | State | Date and evidence |
|---|---|---|
| Write the policy: [SECURITY.md](../../../SECURITY.md) | Done | 2026-12-28, at the repository root |
| Choose a fallback contact | Done | 2026-12-28, Harsha chose GitHub reporting only, with no published email |
| Enable private vulnerability reporting | Pending | |
| From a second account without access, confirm that **Report a vulnerability** appears. Send a harmless test report, confirm the notification arrives, then close it | Pending | |
| Confirm GitHub shows the policy in the Security tab | Pending | |

## 7. Credentials and Git history

**Do not rewrite history as routine release preparation.** It changes commit IDs that recorded evidence refers to, breaks existing clones, and cannot recall copies that already exist.

**A clean scan does not replace rotation.** Rotate or revoke any credential that may have been committed, logged, pasted into a prompt or shared, even if no scan finds it.

If a real secret turns up:

1. Stop publication.
2. Revoke or rotate it at the provider first. Deleting it from Git does not make it safe.
3. Check the provider's logs for misuse.
4. Then decide separately whether to rewrite history, using GitHub's guide to [removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository). This needs the owner's explicit approval and a backup.

| Item | State | Date and evidence |
|---|---|---|
| List credentials ever used with this project by name and provider only, never by value. Rotate any that may have been exposed | Pending | |
| Review personal data in history, including commit names and emails. Rotation cannot fix this, so record whether the owner accepts it | Pending | |

## 8. What the release contains

| Item | State | Date and evidence |
|---|---|---|
| **Distribution review.** Build the source archive and wheel, list their contents and check each file is meant to ship. The wheel is configured to package only `migproto`; the source archive has no include list, so inspect it closely. Also review GitHub's automatic source archives, which contain the tracked files | Pending | |
| **Notices.** Confirm what Saleor, dependencies, container images, recorded model output and media require. Use the output of `scripts/release/inventory.py` as input, not as a legal conclusion | Pending | |
| **Patches.** `research/scenarios/patches/` holds changes derived from Saleor, and all 35 files have a `From:` author header. Confirm attribution, and decide whether those names and emails may be published | Pending | |
| **Historical outputs.** Review `examples/`, `research/snapshots/dataset/`, `research/snapshots/demo/` and recorded results for private data. Keep them labeled as historical, with their failed attempts, and do not alter results to tidy them. Any redaction must be noted | Pending | |
| **Local details.** Remove usernames, home directory paths, hostnames, cluster account details and private endpoints from release files | Pending | |
| **Untracked and ignored files.** Confirm `.env`, `runs/`, `vendor/`, local databases and editor or agent folders are absent. Stage files by name | Pending | |
| **No live infrastructure.** The release includes no hosted service, shared database, runner, model endpoint or cluster access. Examples use `127.0.0.1` | Pending | |
| **Fresh clone.** Install and run the CPU checks from a clean clone of the approved commit | Pending | |

## 9. Final check

- [ ] Every row above is Applied or N/A, with a date and evidence.
- [ ] No release text claims a setting is on unless its row is Applied.
- [ ] The owner has explicitly approved publication.
- [ ] After publication, sections 3 to 6 are checked again, because changing visibility can change which features are available.
