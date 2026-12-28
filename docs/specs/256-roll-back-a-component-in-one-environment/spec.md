---
spec_id: 256-roll-back-a-component-in-one-environment
title: Roll back a component in one environment
status: done
priority: P1
shape: platform
---

# 256 — Roll back a component in one environment

## Problem

When a new version misbehaves in staging or prod, the person has to find the PR that pinned it and revert it by hand. The guides say so ("to roll back, revert it"), and nothing checks that the revert touches only that component's pin or that the version it goes back to still exists. Reverting a promotion PR that pinned several components rolls all of them back. Promoting the old version instead does not work for prod: the promotion refuses because staging now runs a newer build whose image differs from the old release. Only dev has a rollback today, as a special form of promote for one component. A rollback is the first thing a person reaches for in an incident, so it should be one command with the same gates as a promotion.

## Stories

- As the owner of a system, I want to roll one component of one environment back to the version it ran before with one command, so that an incident ends without editing pins by hand.
- As a reviewer of a prod change, I want a rollback to go through the same CI and the same explicit confirmation as a promotion, so that it is no back door into prod.
- As the owner of a component with a database, I want to be warned that schema changes are not undone, so that I check the old version against the current schema before I merge.

## Acceptance criteria

### Finding the version to go back to

- **AC-256.1** Given component `<c>` with an instance in environment `<e>` whose pin was changed at least once, when `cplat instance rollback <c> --env <e> --dry-run` runs, then it changes nothing and prints the current version, the version it would go back to, and the merged PR that set the current version. The version it goes back to is the pin value before the change that set the current one, skipping every version a rollback moved away from, so that two rollbacks in a row step back two versions and never return to the version that was rolled back. `--to <version>` picks an older version instead, which must be one `<e>` ran before according to the pin's history.
- **AC-256.2** Given the same, when the command runs without `--dry-run`, then it opens one PR on branch `rollback/<c>-<e>` titled `chore(rollback): <c> <e> <current> → <previous>` that changes only `<c>`'s pin in `<e>` and the manifests rendered from it. The body names the PR it undoes and the reason given with `--reason "<text>"` (required for staging and prod, at least three words). The PR runs the same CI as any pin PR. Given several components (`cplat instance rollback <a> <b> --env <e>`), it opens one PR that moves each to its own previous version; when any of them is refused (AC-256.4), nothing is written for any.

### Gates

- **AC-256.3** Given `--env prod`, when the command runs, then without `--confirm prod` it stops after the preview with exit 1 and the line `ABOUT TO ROLL BACK PRODUCTION: <c> <current> → <previous>; re-run with --confirm prod`. With it, it opens the PR and never merges it; the PR waits for review like a prod promotion. The release-to-staging digest comparison does not apply, because the target ran in prod before; the output and PR body say `digest check not applied: <previous> ran in prod from <date> to <date>`. `/instance:rollback` shows the preview, asks for the person's explicit yes before `--confirm prod`, and after the merge waits for the environment like `/instance:promote` does. An unattended run never rolls back prod, whatever the autonomy level; in dev and staging it may roll back only where the environment's autonomy level allows it to act.
- **AC-256.4** Given any of these, when the command runs, then it exits 1 with one line naming the problem and changes nothing: `<c>` has no instance in `<e>`; `<e>` never ran another version of `<c>`; the image of the target version is no longer in the registry (naming the image and tag); an open promotion, pin or rollback PR for `<c>` in `<e>` exists (naming its URL); `--to` names a version `<e>` never ran.
- **AC-256.5** Given `--env dev`, when the rollback PR is merged, then the output has said `dev follows main: the next merge to main pins dev again`, and the existing dev form `cplat instance promote <c> --to dev --version <tag>` keeps working as before. (guard)

### Databases

- **AC-256.6** Given `<c>` uses a database resource, or declares a migration step (spec 259), when the rollback is previewed or opened, then the output and the PR body carry `WARNING: <c> uses <db>: schema changes made since <previous> are not undone; check that <previous> runs on the current schema`. The platform never runs a downgrade migration.

### Compatibility and docs

- **AC-256.7** Given a system repo that never runs the new command, when it takes this release, then nothing in it changes and it needs no `/platform:update`: no template file, rendered file, pin or workflow changes, and `/instance:promote` behaves as before. (guard)
- **AC-256.8** Given the release that ships this, when it is published, then the promotion command and the delivery guide name `/instance:rollback` instead of "revert the PR", the guide describes how the previous version is found, the prod gate and the database warning, and a changelog fragment lists the new command.

## Non-goals

- Automatic rollback on a red smoke or a firing alert: the autonomy rules (spec 124) decide that; this spec gives them the command.
- Downgrade migrations or restoring a database to the state before the release: `/resource:restore` exists for data.
- Rolling back a whole environment (`--all`) or a resource version (`/resource:upgrade` owns those).
- Rolling back an external component's package (only its pinned image is rolled back).

## Assumptions

- **A1** "Previous" is the pin value before the change that set the current one, skipping versions a rollback moved away from; `--to` picks an older one from the environment's own history (other option: the newest release tag below the current one; affects AC-256.1) (decided by the user on 2026-12-19).
- **A2** Several components may be rolled back in one PR, all or nothing (other option: one component per call; affects AC-256.2) (decided by the user on 2026-12-19).
- **A3** The rollback writes the old pin value rather than running `git revert` on the old PR, so a promotion PR that pinned several components rolls back only the named one and later unrelated changes stay (other option: a literal revert; affects AC-256.2) (decided by the user on 2026-12-19).
- **A4** `--reason` is required for staging and prod and optional for dev (other option: always optional; affects AC-256.2) (decided by the user on 2026-12-19).
- **A5** The prod confirmation is the same as for promotion: preview, the person's explicit yes, review of the PR (other option: a rollback merges on green CI; affects AC-256.3) (decided by the user on 2026-12-19).
- **A6** A prod rollback always needs the person: an unattended run (autonomy level `act`) never rolls back prod; dev and staging follow the autonomy level (affects AC-256.3) (decided by the user on 2026-12-19).
- **A7** After migrations, the rollback warns and never runs a downgrade; it does not refuse (affects AC-256.6) (decided by the user on 2026-12-19).

## Notes for the architect

- Evidence: the promotion command's step 4 says "Rollback = revert the merged PR" (`plugins/instance/commands/promote.md:22`); the delivery guide says "To roll back, revert it" (`docs/HOW-IT-WORKS.md:157`). Promoting an older release to prod fails the digest comparison of the staging build and the release image (`scripts/cplat/promote.py:208-229`, `_check_digests`). The only rollback today is dev, one component, a tag from dev's pin history (`scripts/cplat/promote.py:246-283`, AC-124.15). Spec 093 lists automatic staging rollback as a non-goal, rollback being "a revert of the promotion PR".
- `_dev_pins_before` (`scripts/cplat/promote.py:234-243`) already reads a pin's history from git; generalise it per environment.
- Touches: `plugins/instance` (new command `rollback.md`, minor version bump, marketplace entry), `scripts/cplat` (the rollback command, sharing promote's pin and PR code), the delivery guide. No template change, no `/platform:update`.
- AC-124.15 (an engine rolls back at level `act`) could call this command later; not changed here.

## Open questions

- ~~May an unattended run (autonomy level `act`) roll back prod by itself? (suggested: no; prod rollback always needs the person's yes and a review, staging and dev follow the autonomy level; affects AC-256.3)~~ Answered 2026-12-19: no; folded into AC-256.3 and A6.
- ~~When the component ran migrations since the previous version, should the rollback refuse instead of warn? (suggested: warn and never downgrade, because a refusal blocks the fastest way out of an incident and most migrations are additive; affects AC-256.6)~~ Answered 2026-12-19: warn, never downgrade; A7.

## Changelog

- 2026-12-19 created
- 2026-12-19 priority P1 proposed: P1: normal bug or feature
- 2026-12-19 amended: open questions answered by the user (prod rollback always needs the person; warn, never downgrade); A6, A7, AC-256.3
- 2026-12-19 amended: proposed assumptions A1–A5 accepted by the user as written
- 2026-12-19 approved
- 2026-12-19 building
- 2026-12-19 done
