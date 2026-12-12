---
spec_id: 250-prod-resources-exist-before-their-users
title: Prod resources exist before their users arrive
status: draft
priority: P1
shape: platform
---

# 250 — Prod resources exist before their users arrive

## Problem

The gitops-app renders a resource instance in an environment only where a running component uses it (`addons_in` and `uses_in` in `templates/gitops-app/scripts/render.py`): a component runs in an environment once that environment is listed under its `instances`. A database backup's bucket follows the database (spec 139). So the first PR that lists a component in an environment also creates every resource the component needs there. For prod that is the promotion PR, and the person waits for the database to come up, and for the whole backup chain before it, in the prod rollout.

Journey 41 (platform 5.39.0), sentences 10 and 11. The backup PR #18 (`cplat resource backup postgres --env prod --to backups`) set `resources.postgres.instances.prod.backup` and declared the `backups` bucket in `system.yaml`, but rendered only two operators (`cert-manager`, `plugin-barman-cloud`), and its wait ended `READY: 0 app(s) in prod`. The prod promotion PR #19 then rendered `addons/prod/backups` (SeaweedFS bucket, credentials job) and `addons/prod/postgres` (bucket-wait job, plugin-wait job, CNPG cluster with archiving) next to the two component overlays, and `system wait --env prod` took **4.7 min** (journey 40: 4.6). The staging promote, which also created its Postgres but without a backup, took **64 s** including the smokes. The extra 3–4 min in prod is the database and its backup chain coming up in the person's foreground wait.

The same pattern costs 1–2 min in the system ship's dev land (sentence 7, `system land` 6.5 min). The gitops entry adds the resource and the `uses`, and in a joint run (spec 144, ADR-083) that entry PR stays open as the spec's one dev PR, so the new dev Postgres and its operators (`appship.install_operators`) start only after the dev PR merges, at the end of a 30-minute build. The plan's `order: before-merge` for the gitops entry does not merge anything early in a joint run: it orders the entry's operations before the component pins on the same PR.

The saving is uncertain (3–5 min per journey in the analysis), because the Argo CD wait does not record when each app turned healthy.

## Stories

As someone taking a system to prod, I want the prod database and its backups to exist once I have configured them, so that the promotion waits only for my components.

As the platform maintainer, I want the wait to say how long each app took to turn healthy, so that I can tell what a rollout waited on and measure this change.

## Acceptance criteria

The criteria describe option A, the recommended answer to the open question. Option B adds criteria for the system ship before approval; option C rewrites AC-250.1 to AC-250.4.

- **AC-250.1** Given a database whose instance in an environment has a `backup` and no component that uses it runs in that environment, when the gitops-app renders, then it renders the database instance, its backup bucket and the backup chain (`addons/<env>/<db>/` and `addons/<env>/<bucket>/`) in that environment, as it would with a running consumer. The app credentials of the database are not wired to any component overlay until a component that uses it runs there.
- **AC-250.2** Given journey 41's system after sentence 9, when `cplat resource backup postgres --env prod --to backups` opens its PR and that PR merges, then `cplat system wait --env prod --refresh` waits for the new addon apps and ends `READY:` with them healthy, instead of `READY: 0 app(s) in prod`.
- **AC-250.3** Given the prod database and its backup chain are already healthy, when the promotion PR to prod merges, then the PR changes no file under `addons/prod/` that the backup PR rendered, and `system wait --env prod` waits only for the component apps. In a recorded journey without network retries this wait is at most 90 s (journey 41: 4.7 min).
- **AC-250.4** Given a database instance that exists only because of its backup (no running consumer), when `cplat resource backup <db> --env <env> --off` runs, then it is refused with a line that names the instance and says that turning the backup off would leave an unmanaged database (stateful addons are never pruned); `cplat resource remove` keeps its current rules. (guard)
- **AC-250.5** Given an environment's components and resources, when `cplat system wait` ends `READY:`, `RED:` or `TIMEOUT:`, then its output names each app it waited for with the seconds from the wait's start until that app was healthy, and the run record of a ship or journey keeps them.
- **AC-250.6** Given a database instance without a `backup` and without a running consumer, when the gitops-app renders, then nothing is rendered for it, as today. (guard)

## Non-goals

- Provisioning every declared resource in every environment ahead of its users: an idle database per environment costs cluster memory, and a local cluster is already near its limit in a journey.
- Changing spec 144's rule that a system spec changes dev in one PR (unless option B is chosen).
- Changing what the backup chain is made of, or the restore and discard flows.
- `kubectl apply` of anything outside git.

## Assumptions

- **A1** The trigger for an instance without a consumer is its `backup` (a backup is a statement that the data matters there), not a new key (other option: a `provision: ahead` key on the instance; affects AC-250.1 and AC-250.6).
- **A2** `resource backup --off` on such an instance is refused rather than pruning the database (other option: allow it and print the manual clean-up; affects AC-250.4).
- **A3** The 90 s bound in AC-250.3 is measured from the run record in one journey without network retries, as in specs 244 and 186 (other option: no bound, only "no file under `addons/prod/` changes"; affects AC-250.3).

## Open questions

- **Which resources should exist before their users arrive?**
  - **A, a database with a backup.** Render rule AC-250.1: `resource backup --env prod` (sentence 10) creates the prod database and its backup chain; the promotion finds them healthy. Touches `render.py` (`addons_in`, `backup_buckets`, `resource_instances`), `dbbackupset.py` (the `--off` guard) and the wait's per-app times. Saving: about 3 min in prod. Ship untouched.
  - **B, A plus an early provision PR in the system ship.** At `cplat system ship start`, when the plan's gitops entry adds a resource (`{resource: X}`) or operators, cplat opens and merges a separate gitops PR with only those operations, rendered without a consumer (needs a marker such as `provision: ahead`, since a `resource add` alone renders nothing and adding the `uses` changes the running dev deployment of the old build), and runs `install_operators` then. The dev database comes up during the build. Extra saving: 1–2 min in dev. Cost: two dev PRs per system spec, which amends spec 144 and ADR-083; a failed build leaves a database without a consumer in dev; touches `appship_joint.py`, `appship.py`, `plugins/system/references/ship-entry.md` and the planner.
  - **C, B only** (the ship part, no render rule for backups): the dev saving without the prod one.
  - **Recommendation: A.** It carries the larger and better-evidenced saving (4.7 min against 64 s), keeps spec 144's one dev PR, and its per-app times (AC-250.5) measure whether B's 1–2 min in dev are real before the ship is changed.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-12 created
- 2026-12-12 priority P1 given by you
