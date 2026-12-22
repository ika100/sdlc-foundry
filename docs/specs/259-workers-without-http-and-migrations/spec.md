---
spec_id: 259-workers-without-http-and-migrations
title: Workers without HTTP and migrations before rollout
status: done
priority: P1
shape: platform
---

# 259 — Workers without HTTP and migrations before rollout

## Problem

Two gaps meet when a service grows a queue and a database. First, a queue consumer serves no HTTP, yet every component must declare a port and HTTP liveness and readiness paths, so a worker that the platform scales on queue depth has to run a web server only to answer `/health`. Second, nothing runs database migrations when a new version rolls out. The Python template scaffolds Alembic, but its image does not even contain the migration files, so teams run migrations by hand or at application start, where several replicas race and a failed migration leaves a half-started version. A worker should declare that it has no HTTP, and a component should declare a migration command that runs once before its new version starts and stops the rollout when it fails.

## Stories

- As a developer of a queue consumer, I want to declare that it serves no HTTP, so that I need no fake health endpoint.
- As a developer of a service with a database, I want my migration command to run before the new version starts, so that the code never runs against an old schema.
- As an operator, I want a failed migration to stop the rollout and keep the old version running, so that a bad migration is no outage.

## Acceptance criteria

### Workers

- **AC-259.1** Given a service component with `port: none` and without `probes` and `expose`, when `devbox run render` runs, then its Deployment has no container port, no `PORT` variable and no probes, and no Service or HTTPRoute is rendered for it. Replicas, `resources`, secrets, the resources it `uses`, the events APIs it `consumes` and its queue or cache autoscaling (`scale` with `min: 0`) render as for any component.
- **AC-259.2** Given `port: none` with `probes: {exec: [<arg>, …]}`, when render runs, then the container gets startup, liveness and readiness probes that run that command, with the periods and thresholds HTTP probes use today.
- **AC-259.3** Given `port: none` together with `expose`, `metrics`, HTTP probe paths, or a provided API of type `openapi`, `grpc` or `graphql`, or `probes: {exec: …}` with a port, when render runs, then it fails with one line naming the component, the key and why. A component without `port` still fails as today. (guard for the last sentence)
- **AC-259.4** Given a component with `port: none` in a ship run or `/instance:verify`, when the smoke step comes, then it is skipped with `<component>: no URL (worker), smoke skipped`, and `/system:status` shows its ready replicas as for any component.

### Migrations before rollout

- **AC-259.5** Given a component with `migrate: [<arg>, …]` that uses a database resource, when render runs, then each of its instances also renders a Job `<component>-migrate` that Argo CD runs before the component's new version rolls out. The Job uses the same pinned image, `env`, secrets, database variables, volumes and security settings as the component, runs the command with no retry, `restartPolicy: Never` and a 600-second limit, and is removed by Argo CD before its next run.
- **AC-259.6** Given a new pin of that component, when Argo CD syncs, then the migration Job of the new image completes before any pod of the new version starts. When the command exits non-zero or hits the limit, then the sync fails, the pods of the old version keep running, `/system:status` shows `migration failed` with the Job's name, and a ship or promotion wait ends red naming the migration and the command to read its log.
- **AC-259.7** Given `migrate` on a component that uses no database resource, or on a scheduled or external component, or as a string instead of a list, when render runs, then it fails with one line naming the component and why.
- **AC-259.8** Given a Python service created with migrations (`needs_migrations`), when its image is built, then it contains the migration files and the configuration, so that `migrate: [alembic, upgrade, head]` runs in the cluster against `DATABASE_URL`, and the repo's CI starts the image once with that command against a test database. `/component:add` for such a component writes that `migrate` value; `/component:set <c> --migrate "<arg> …"` and `--migrate off` change it.

### Compatibility and docs

- **AC-259.9** Given a `system.yaml` without `port: none`, exec probes or `migrate`, when it takes this release and renders, then no rendered file changes. A component repo needs `/platform:update` only for the image change of AC-259.8, and only when it uses migrations. (guard)
- **AC-259.10** Given the release that ships this, when it is published, then the domain model describes `port: none`, exec probes and `migrate`, the guide explains that migrations must run in a transaction or be safe to run again, and stay compatible with the version before (a rollback does not undo them), and a changelog fragment lists the change.

## Non-goals

- Downgrade migrations, automatically or on rollback (spec 256 warns instead).
- Migrations for Java, Go, TypeScript or .NET templates: the `migrate` key works for any image; only the Python template is changed here.
- Migrations that run longer than ten minutes or that need a maintenance window.
- One-off jobs and scheduled jobs (spec 258).

## Assumptions

- **A1** A worker says `port: none`; a missing `port` stays an error, so a typo cannot silently drop a service's HTTP (other option: a `kind: worker` key, or `port` optional; affects AC-259.1, AC-259.3) (decided by the user on 2026-12-19).
- **A2** A worker without `probes` gets no probes; Kubernetes restarts it only when the process exits (other option: require an exec probe; affects AC-259.1, AC-259.2) (decided by the user on 2026-12-19).
- **A3** `migrate` is a list of arguments, run before every rollout of the component; the command must be safe to run again (other option: run only when the pin changes; affects AC-259.5, AC-259.6) (decided by the user on 2026-12-19).
- **A4** A migration runs in every environment, prod included, as part of the rollout the reviewed promotion PR starts; the prod PR body names the command (other option: prod migrations need a separate confirmation; affects AC-259.6) (decided by the user on 2026-12-19).
- **A5** The migration Job has no retry and a 600-second limit (other option: configurable; affects AC-259.5) (decided by the user on 2026-12-19).
- **A6** One spec with two parts, workers (AC-259.1–4) and migrations (AC-259.5–8), each with its own criteria (affects all criteria) (decided by the user on 2026-12-19).
- **A7** The platform does not guard against a half-applied migration; the guide requires migrations that run in a transaction or can be repeated (affects AC-259.6, AC-259.10) (decided by the user on 2026-12-19).
- Decided by the user (2026-12-20, stop of spec-259.1): Fix the acceptance tests to assert the secret via envFrom secretRef (name worker-pay / orders-pay) instead of PAY_KEY in env, lines 87 and 227? Answer: "yes: approved by the person 2026-12-20; assert the secret via envFrom secretRef at lines 87 and 227; record the test change with the person's approval"
- Decided by the user (2026-12-20, stop of spec-259.1): Or change the renderer to also emit remote secret keys as env secretKeyRef entries? Answer: "no: keep the renderer as is"
- Decided by the user (2026-12-21, stop of spec-259.2): t3 blocked: needs a verified sha256 digest of an official postgres image for the migrate-image CI service; docker buildx imagetools inspect and registry access are denied in this session, and no pinned postgres digest exists in the repo. t1 and t2 are done and committed. Answer: "Digest resolved by the person's session (docker buildx imagetools inspect, 2026-12-21): postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325 (the repo uses postgres:17 elsewhere; if you need the non-alpine tag, say so). Use it for the migrate-image service and continue t3."
- Decided by the user (2026-12-21, stop of spec-259.3): Fix test_259_render.py:228: enable observability for dev in migdoc(), or drop the OTEL_SERVICE_NAME assertion? Answer: "Change tests/cplat/test_259_render.py: in test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5 drop OTEL_SERVICE_NAME from the env assertion (keep DATABASE_URL). AC-259.5 does not require observability, and the equality with the Deployment container already covers the env. No other assertion in that file changes."
- Decided by the user (2026-12-21, stop of spec-259.4): Apply the proposed change to tests/cplat/test_259_render.py: drop OTEL_SERVICE_NAME from the env assertion in test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5; AC-259.5 does not require observability; +1/-1 lines Answer: "Yes, approve and apply the change to tests/cplat/test_259_render.py: drop OTEL_SERVICE_NAME from the env assertion in test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5 and keep DATABASE_URL. Approved by the user on 2026-12-21; record it as a deferred approval."
- Decided by the user (2026-12-21, stop of spec-259.5): stale empty index.lock (16:26) in /Users/eike/Dev/sdlc-foundry/.git/worktrees/sdlc-foundry-spec-259 blocks every git write; remove it, then commit the uncommitted t5 work (task-done t5, test_259_render.py approved change, scale_120 key-list pins) as "chore(plan): 259 t5 done". Open t3 defect: templates/service-python ci.yml has column-0 Jinja that breaks ~40 yaml-loading tests; fix as a plan task before phase pr Answer: "Yes, go ahead: the stale index.lock is removed (no git process held it). Commit the uncommitted t5 work as 'chore(plan): 259 t5 done' (plan.md task-done t5, the approved change to tests/cplat/test_259_render.py, the scale_120 key-list pins in tests/cplat/test_scale_120.py and tests/cplat/scale_fixtures.py). Then fix the t3 defect as a plan task before phase pr: the column-0 Jinja in templates/service-python ci.yml that breaks the yaml-loading tests. Continue the build."
- Decided by the user (2026-12-22, stop of spec-259.6): t10 unfinished: its coder's Bash is refused in worktree /Users/eike/Dev/sdlc-foundry/.claude/worktrees/agent-a94b3b5f69bd7ecb8 (edit to tests/e2e/run.sh uncommitted, unchecked); t8 merged and done (639fa400). Allow Bash there or rerun unit batch:t8,t10 for t10 only Answer: "Yes, go ahead: rerun t10 only, in a fresh unit (batch t8 is done, 639fa400). Discard the uncommitted, unchecked tests/e2e/run.sh edit in the old agent worktree and redo it inside the unit's own worktree, then continue the build."

## Notes for the architect

- Evidence: every service component must declare `image`, `port` and `probes` with liveness and readiness (`templates/gitops-app/scripts/render.py:1180-1184`); `deployment()` always sets `PORT`, a container port and HTTP startup, liveness and readiness probes (`render.py:2244-2259`). Queue consumers exist through the broker resource and KEDA scaling (`render.py:95`, `render.py:123`). `wait_job` already renders an Argo CD hook Job with `BeforeHookCreation` and a TTL (`render.py:2685-2705`), the pattern for the migration Job. The Python template asks `needs_migrations` (`templates/service-python/copier.yml:91`) and has `devbox run migrate` (`templates/service-python/devbox.json:35`), but its Dockerfile copies only `src` (`templates/service-python/Dockerfile:12-13,31-32`), so `migrations/` and `alembic.ini` are not in the image.
- Argo CD runs PreSync hooks on every sync of the application. If one application holds several components, a hook per component runs on any of their syncs; the architect decides how to scope it (for example a sync wave per component, or the Job named by image tag).
- Touches: `templates/gitops-app` (render, `system.yaml` comment), `templates/service-python` (Dockerfile, CI), `scripts/cplat` (status, waits, smoke skip, `component add`/`set`), `plugins/component` (`add.md`, `set.md`, minor bump), docs. Needs template changes: `/platform:update` in the system repo to use the keys, and in a Python component repo for migrations.

## Open questions

- ~~One spec or two? (suggested: one spec with the two parts, workers and migrations, each with its own criteria, built and released together because both change how a component's pod is rendered; affects all criteria)~~ Answered 2026-12-19: one spec with two parts; A6.
- ~~Should a failed prod migration be allowed to leave the schema half-migrated, or must the command run in one transaction? (suggested: the platform does not decide; the guide requires migrations that run in a transaction or can be repeated, as Alembic does on PostgreSQL; affects AC-259.6, AC-259.10)~~ Answered 2026-12-19: no platform guard; folded into AC-259.10 and A7.

## Changelog

- 2026-12-19 created
- 2026-12-19 priority P1 proposed: P1: normal bug or feature
- 2026-12-19 amended: open questions answered by the user (one spec, two parts; no platform guard, the guide requires transactional or repeatable migrations); A6, A7, AC-259.10
- 2026-12-19 amended: proposed assumptions A1–A5 accepted by the user as written
- 2026-12-19 approved
- 2026-12-20 building
- 2026-12-20 answer to the stop of spec-259.1 approved by the user: "yes: approved by the person 2026-12-20; assert the secret via envFrom secretRef at lines 87 and 227; record the test change with the person's approval"
- 2026-12-20 answer to the stop of spec-259.1 approved by the user: "no: keep the renderer as is"
- 2026-12-21 answer to the stop of spec-259.2 approved by the user: "Digest resolved by the person's session (docker buildx imagetools inspect, 2026-12-21): postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325 (the repo uses postgres:17 elsewhere; if you need the non-alpine tag, say so). Use it for the migrate-image service and continue t3."
- 2026-12-21 answer to the stop of spec-259.3 approved by the user: "Change tests/cplat/test_259_render.py: in test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5 drop OTEL_SERVICE_NAME from the env assertion (keep DATABASE_URL). AC-259.5 does not require observability, and the equality with the Deployment container already covers the env. No other assertion in that file changes."
- 2026-12-21 answer to the stop of spec-259.4 approved by the user: "Yes, approve and apply the change to tests/cplat/test_259_render.py: drop OTEL_SERVICE_NAME from the env assertion in test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5 and keep DATABASE_URL. Approved by the user on 2026-12-21; record it as a deferred approval."
- 2026-12-21 answer to the stop of spec-259.5 approved by the user: "Yes, go ahead: the stale index.lock is removed (no git process held it). Commit the uncommitted t5 work as 'chore(plan): 259 t5 done' (plan.md task-done t5, the approved change to tests/cplat/test_259_render.py, the scale_120 key-list pins in tests/cplat/test_scale_120.py and tests/cplat/scale_fixtures.py). Then fix the t3 defect as a plan task before phase pr: the column-0 Jinja in templates/service-python ci.yml that breaks the yaml-loading tests. Continue the build."
- 2026-12-22 answer to the stop of spec-259.6 approved by the user: "Yes, go ahead: rerun t10 only, in a fresh unit (batch t8 is done, 639fa400). Discard the uncommitted, unchecked tests/e2e/run.sh edit in the old agent worktree and redo it inside the unit's own worktree, then continue the build."
- 2026-12-22 done
