---
title: "Worked example: a project management app"
description: "A Spring Boot API, a Next.js UI and PostgreSQL, built and run on a laptop with the platform's own commands."
---

**Situation.** You want a small [system](/sdlc-foundry/reference/glossary/#system) with a web UI, a backend and PostgreSQL on your laptop, through the production GitOps flow; the demo repositories are gone, so the steps show how to build your own.

## 1. Create the repositories

```text
/system:new pm.yml --public
```

`pm.yml` names the system `pm-gitops` and lists its [components](/sdlc-foundry/reference/glossary/#component):

- `pm-backend` (`type: service`, `lang: java`, `data: {needs_database: true}`)
- `pm-web-ui` (`type: website`, `lang: typescript`)

`--public` is explicit because repositories are private by default. `needs_database` adds JPA, Flyway, the PostgreSQL driver and Testcontainers tests. They are already wired to the variables the Postgres [resource](/sdlc-foundry/reference/glossary/#resource) provides.

## 2. Build the two services

The backend offers `/api/projects` (list with search, status filter, paging and sorting; create; update; delete), validates input, answers errors as RFC 7807 problems, rejects stale edits with `409` through optimistic locking, and requires an `X-API-Key`. The UI lists, searches, creates, edits and deletes, and calls the backend only from its own server side, so the key never reaches the browser. Both ship through the generated pipelines: tests with coverage gates, dependency and secret scans, multi-architecture images on GHCR.

## 3. Declare the system

In `pm-gitops`, one command per decision:

```text
/resource:add postgres
/component:add pm-backend --uses postgres --generate pm-backend-auth=API_KEY
/component:add pm-web-ui --expose --env API_URL=http://pm-backend --secret-ref pm-backend-auth
```

The [API](/sdlc-foundry/reference/glossary/#api) key is generated inside the [cluster](/sdlc-foundry/reference/glossary/#cluster) by External Secrets; `--secret-ref` lets the UI read the Secret generated for the backend. Observability is `environments.dev.observability: {ui: lgtm}` in `system.yaml`. Setting `policy: enforce` on an [environment](/sdlc-foundry/reference/glossary/#environment) there switches on the Kyverno guard rails, and `devbox run validate` checks the rendered workloads against them offline.

## 4. Install it on your laptop

```text
LOCAL_HTTP_PORT=auto devbox run cluster-up
```

`auto` picks a free port when the default is taken. After a few minutes ArgoCD has synced everything, and the script prints the URLs: the UI at `http://pm-web-ui.pm-dev.localhost:<port>/` and Grafana at `http://grafana.localhost:<port>/`.

## What was verified

- Create, edit, search and delete in a real browser; a second edit with an outdated version is refused with `409`, a duplicate name too.
- The rows are in PostgreSQL, the schema comes from Flyway migration `V1`, and the data survives a restart of the backend.
- Traces of the backend arrive in Tempo; Kyverno reports every workload as passing.

## What building it improved in the platform

Building this sample found and fixed these gaps:

- Private-only repository creation (now `--public`).
- No way to pass template options (now `--data`).
- No Java database support.
- No way to reference another component's generated Secret (now `--secret-ref`).
- A silent clash when the default local port is busy.
- Hard-coded ports in the docs.
- Pull-request titles that could not be re-checked after a fix.

See the [changelog](../../reference/changelog/).

## Honest limits

The sample has no user accounts: anyone who can reach the UI can use it, which is fine on a laptop and not for a shared environment. Tasks, milestones and multi-tenancy are out of scope.
