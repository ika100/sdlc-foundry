---
spec_id: 258-a-component-runs-on-a-schedule-as-a
title: A component runs on a schedule as a CronJob
status: done
priority: P1
shape: platform
---

# 258 — A component runs on a schedule as a CronJob

## Problem

Nightly reports, clean-ups and syncs run on a schedule and then exit. The platform renders every running component as a long-lived Deployment with a port, HTTP probes and a Service, and refuses a component without them. Today a scheduled task has to be an external component whose Kubernetes package the team writes and keeps by hand, losing the platform's secrets, resource wiring, policy defaults and security settings. A `schedule` on a component should render a CronJob from the same pod definition, and pins, promotion and status should work for it as for any component.

## Stories

- As a developer, I want to declare that my component runs every night at 03:00, so that I get a scheduled job without writing Kubernetes manifests.
- As a system owner, I want to change or pause the schedule per environment, so that staging runs it hourly and prod stays paused until I release.
- As an operator, I want a run to never overlap the previous one and old runs to be cleaned up, so that a slow job does not pile up.

## Acceptance criteria

### Rendering

- **AC-258.1** Given a service component with `schedule: "<five-field cron>"`, optionally `command: [<arg>, …]`, and no `port`, `probes` or `expose`, when `devbox run render` runs, then each of its instances renders one CronJob `<component>` and no Deployment, Service, HTTPRoute, autoscaler or disruption budget. The CronJob has the schedule in UTC, `concurrencyPolicy: Forbid`, three successful and three failed jobs kept, a 300-second starting deadline, one retry per run and `restartPolicy: Never`. Its pod gets what the component's Deployment would get (the pinned image, `env`, secrets, the variables of the resources it `uses` and the events APIs it `consumes`, `resources`, `volumes`, the observability variables and the security settings), without ports or probes; `command`, when given, replaces the image's entrypoint.
- **AC-258.2** Given `instances.<env>.schedule`, when render runs, then that environment uses it instead of the component's. Given `instances.<env>.suspend: true`, then that environment's CronJob is suspended: no new run starts and finished runs are kept. Removing `suspend` resumes it.
- **AC-258.3** Given `schedule` together with `port`, `probes`, `expose`, `replicas`, `scale`, `metrics` or a provided API, or a schedule that is not five cron fields, or `command` or `suspend` without a schedule, when render runs, then it fails with one line naming the component, the key and why.

### Delivery

- **AC-258.4** Given a scheduled component, when dev is pinned to a new build, a promotion pins staging or prod, or `/system:status` runs, then the CronJob's image follows the pin exactly as a Deployment's does. Status shows per environment the pinned version, the last run's start time and result (`succeeded`, `failed` or `never ran`) and `suspended` when it is, instead of ready replicas.
- **AC-258.5** Given a scheduled component in a ship run or `/instance:verify`, when the smoke step comes, then it is skipped with the line `<component>: no URL (scheduled), smoke skipped` and the run continues.
- **AC-258.6** Given `/component:add <c> --schedule "<cron>" [--command "<arg> …"]`, or `/component:set <c> --schedule "<cron>"`, `--instance <env> --suspend` or `--instance <env> --resume`, when it runs, then one PR writes those keys and none of `port`, `probes` or `expose`.
- **AC-258.7** Given the platform's end-to-end test with a scheduled component on `*/1 * * * *` in dev, when Argo CD has synced, then a run completes within three minutes and `/system:status` shows it as `succeeded`; with `suspend: true` no new run starts.

### Compatibility and docs

- **AC-258.8** Given a `system.yaml` without `schedule`, `command` or `suspend`, when it takes this release and renders, then no rendered file changes, and the repo needs no `/platform:update` until it uses the keys. (guard)
- **AC-258.9** Given the release that ships this, when it is published, then the domain model lists `schedule`, `command` and `suspend` with an example, the `system.yaml` reference comment shows them, the external-component note no longer names CronJobs as a reason, and a changelog fragment lists the change.

## Non-goals

- Running a job once by hand (`cplat instance run-job`): a later spec.
- A component type or template for jobs: a service repo whose image can run a command and exit is enough.
- Time zones other than UTC, and schedules in seconds.
- Alerting on failed runs: status shows them; an alert rule can be added with the existing `rules`.

## Assumptions

- **A1** `schedule` on a service component is what makes it a scheduled job; no new `type` (other option: `type: job`; affects AC-258.1, AC-258.3) (decided by the user on 2026-12-19).
- **A2** Runs never overlap (`Forbid`), keep three successful and three failed jobs, start up to 300 seconds late, retry once (other option: configurable per component; affects AC-258.1) (decided by the user on 2026-12-19).
- **A3** The schedule is UTC only, like database backups (other option: a `timeZone` key; affects AC-258.1) (decided by the user on 2026-12-19).
- **A4** `command` is a list of arguments, never a shell string (other option: a string run by a shell; affects AC-258.1) (decided by the user on 2026-12-19).
- **A5** A suspended CronJob keeps its finished runs (other option: delete them; affects AC-258.2) (decided by the user on 2026-12-19).
- **A6** No one-off run of a scheduled component in this spec; `cplat instance run-job` stays a non-goal for a later spec (affects AC-258.1) (decided by the user on 2026-12-19).

## Notes for the architect

- Evidence: the external-component note names CronJobs as something the generator cannot express (`templates/gitops-app/scripts/render.py:142`). A service component must have `image`, `port` and `probes` with liveness and readiness (`render.py:1180-1184`). `deployment()` builds the pod (env, secrets, resources, volumes, security context) and adds ports and HTTP probes (`render.py:2241-2272`); its pod part can be shared with the CronJob. The allowed component keys are `SERVICE_KEYS` (`render.py:201`) and the domain model's key table (`docs/DOMAIN-MODEL.md:153`).
- The backup schedules already validate a five-field UTC cron (`check_cron`, `render.py:1769-1784`, spec 117); reuse that check.
- Spec 259 also lets a component run without HTTP; the smoke skip (AC-258.5) should be one rule for both.
- Touches: `templates/gitops-app` (render, `system.yaml` comment), `scripts/cplat` (status, smoke skip, `component add`/`set`, the model), `plugins/component` (`add.md`, `set.md` flags, minor bump), docs. Needs a template change; `/platform:update` only for repos that use the keys.

## Open questions

- ~~Should this spec also run a scheduled component once by hand (`cplat instance run-job <component> --env <env>`)? (suggested: no, a later spec; it needs its own access rule for prod and is listed as a non-goal here; affects AC-258.1)~~ Answered 2026-12-19: no, a non-goal; A6.

## Changelog

- 2026-12-19 created
- 2026-12-19 priority P1 proposed: P1: normal bug or feature
- 2026-12-19 amended: open question answered by the user (no one-off run, stays a non-goal); A6
- 2026-12-19 amended: proposed assumptions A1–A5 accepted by the user as written
- 2026-12-19 approved
- 2026-12-19 building
- 2026-12-20 done
