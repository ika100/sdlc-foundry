---
spec_id: 243-doctor-reports-secrets-that-are-set-but
title: Doctor reports secrets that are set but never reach CI
status: done
priority: P1
shape: platform
tracks: [1367]
---

# 243 — Doctor reports secrets that are set but never reach CI

## Problem

A platform secret or variable can be set and still never reach a workflow. GitHub Free accepts an organization secret or variable shared with a private repo, lists the repo as selected, and then delivers an empty value to that repo's workflows (test table in ADR-150). `cplat platform doctor` checks only that the name exists in the repo's or the organization's list, so it reports `set` and the first sign of the gap is a later CI run failing with a missing-token error, often during an unattended ship. ADR-150 requires every check to test that a secret is delivered, not only that it exists.

## Stories

As a platform user, I want `cplat platform doctor` to tell me for each secret and variable my repo needs whether CI actually receives it, so that I fix a silently dropped organization secret before a run fails.

As a platform user watching the console, I want the same delivered / not delivered verdict there, so that I see the gap without running the doctor.

## Acceptance criteria

- **AC-243.1** Given a repo whose daily `tokens` workflow runs, when it runs, then its output has one line per secret and variable the platform needs for that repo, `<NAME>: delivered` when the workflow sees a non-empty value and `<NAME>: not delivered` otherwise, and neither the output nor anything the run stores contains the value of any secret or variable (a test secret's value appears nowhere in the run's log or record).
- **AC-243.2** Given a secret the repo needs that the API lists as set (repo, environment or organization) and the last `tokens` run, at most 7 days old, reported `not delivered`, when the user runs `cplat platform doctor`, then its row is FAIL `secret <NAME>: set but not delivered to workflows (checked <date>)` with the fix: set it as a repo secret (`gh secret set <NAME> -R <owner/repo>`) or an environment secret, or move the organization to a paid plan when it is an organization secret on a private repo.
- **AC-243.3** Given the last `tokens` run, at most 7 days old, reported `delivered` for a secret or variable the repo needs, when the user runs `cplat platform doctor`, then its row is OK `<kind> <NAME>: delivered to workflows (checked <date>)`.
- **AC-243.4** Given a secret the repo needs that is set only as an organization secret, the repo is private, the organization's plan reads as free and no `tokens` run result at most 7 days old exists, when the user runs `cplat platform doctor`, then its row is FAIL `secret <NAME>: organization secret on a private repo; GitHub Free does not deliver it` with the fix from AC-243.2, without waiting for a run.
- **AC-243.5** Given a secret or variable the repo needs that is set but has no `tokens` run result at most 7 days old (never run, older, the workflow missing, or the run log unreadable) and AC-243.4 does not apply, when the user runs `cplat platform doctor`, then its row is WARN `<kind> <NAME>: set; delivery not checked since <date | never>` with the fix `gh workflow run tokens -R <owner/repo>` (or `/platform:update` when the repo has no `tokens` workflow), and the doctor itself starts no workflow run.
- ~~**AC-243.6**~~ superseded by AC-273.4 on 2026-12-23: Given a doctor result with a FAIL or WARN delivery row from AC-243.2, AC-243.4 or AC-243.5, when the user opens the console, then its setup banner names each such secret or variable with its verdict and fix, the same text as the doctor row.
- **AC-243.7** Given a secret or variable that is not set at all, or that the repo does not need (for example `ALERTS_TOKEN` in a gitops-app without polled alerts, `CI_RUNNER` on github.com), when the user runs `cplat platform doctor`, then the row is the same as before this spec: the existing `not set` row, or no row. (guard)

## Non-goals

- Checking that a token is valid or unexpired: `cplat tokens check` and its `platform-token` issues do that (ADR-145, spec 235).
- Replacing personal tokens with a GitHub App (spec 242); the delivery check covers whatever secrets the platform then needs.
- Checking org-wide settings beyond delivery (rulesets, code scanning) or a domain model (ADR-150 defers both).
- Setting, copying or moving secrets for the user; the doctor only names the fix.
- Secrets the user's own workflows use that no platform check requires (for example `NVD_API_KEY`).

## Assumptions

- **A1** Delivery is measured by the existing daily `tokens` workflow, extended to report every needed secret and variable, not by a new workflow file or one started on demand: no new file in the repo and no extra scheduled run (other option: a separate tiny `secrets-delivery` workflow, template-shipped or dispatched by the doctor; affects AC-243.1, AC-243.5).
- **A2** "Needed" is exactly what the doctor's existing checks already judge needed for that repo (`GITOPS_TOKEN`, `PACKAGES_READ_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, `SYSTEMS_TOKEN`, `CI_RUNNER` and the run store's retro secrets, each under its existing condition), so a secret only some repos need is reported only there (other option: report every secret any template workflow reads; affects AC-243.1, AC-243.7).
- **A3** A run result older than 7 days counts as no result (the run is daily, so 7 days means several missed runs) (other option: 2 days; affects AC-243.2 to AC-243.5).
- **A4** The doctor never starts a workflow run itself; it prints the `gh workflow run` command, so the doctor costs no Actions minutes (other option: a `--probe` flag that dispatches the run and waits; affects AC-243.5).
- **A5** A not-delivered secret is FAIL, because the CI run that needs it will fail; a set secret with unknown delivery is WARN (other option: WARN for both; affects AC-243.2, AC-243.4, AC-243.5).
- **A6** When the organization's plan cannot be read with the user's `gh` login (it needs organization admin), AC-243.4 does not apply and AC-243.5's WARN row is shown (other option: assume free; affects AC-243.4, AC-243.5).
- **A7** A repo created before this spec gets the extended `tokens` workflow through `/platform:update`; until then AC-243.5 applies (other option: the doctor writes the workflow; affects AC-243.5).

## Notes for the architect

- `tokens.yml` already receives the holder's secrets in its environment and prints a notice for an empty one; the delivery line can come from the same step. Variables need `vars.<NAME>` passed the same way.
- The current name-only check counts organization secrets from `actions/organization-secrets`, which lists exactly the secrets that GitHub Free then drops for a private repo.
- Spec 242 may change which secrets are needed (an App's id and key instead of tokens); keep the needed list in one place so both specs share it.

## Open questions

- ~~In a public repo the `tokens` run log is public: may it show which platform secret and variable names are delivered or not (names and yes/no only, never values)? (suggested: yes, names and verdicts only, as GitHub already lists secret names to collaborators; affects AC-243.1)~~ Answered by the maintainer on 2026-12-09: yes, as suggested.
- ~~The fix for an undelivered organization secret tells the user to copy the token into each private repo as a repo or environment secret, so the same token is stored in more places. Is that acceptable as the first suggested fix? (suggested: yes, repo secret first, environment secret second, paid plan third; affects AC-243.2, AC-243.4)~~ Answered by the maintainer on 2026-12-09: yes, as suggested.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-09 created
- 2026-12-09 priority P1 given by you
- 2026-12-09 open questions answered by the maintainer: all as suggested
- 2026-12-09 approved
- 2026-12-11 building
- 2026-12-11 done
- 2026-12-23 AC-243.6 superseded by AC-273.4 (spec 273): the local web console and its setup banner are removed
- 2026-12-23 approved: striking AC-243.6, decided by the person on 2026-12-23
