# How it works

This page is for anyone who uses the platform and wants to know what a command really does; read it when a command surprises you.

- For the guided tour see [USER-JOURNEY](USER-JOURNEY.md).
- For the nouns ([system](GLOSSARY.md#system), [component](GLOSSARY.md#component), [environment](GLOSSARY.md#environment), [instance](GLOSSARY.md#instance), [spec](GLOSSARY.md#spec), run) see the [domain model](DOMAIN-MODEL.md).
- For decisions see the ADRs.

## The map

![Swimlane map of the delivery flow and its feedback loops](img/sdlc-map.svg)

[Open the map full size](img/sdlc-map.svg)

You decide at three points: route an issue, approve its spec, promote to prod. `/component:ship` runs everything in the green band. Agents do the judgement work (spec, design, code, review). `cplat` does every step that can be code (checks, pushes, waits, merges, pins, smoke tests).

When something goes red, the run sends it back:

- Inside the build, a red gate (lint, types, tests, `devbox run ci`) goes back to the coder of the task.
- Every criterion the reviewer marks NOT MET goes back to the coder whose task covers it. The tests and the review then run again, at most twice before the run escalates with `verification.md`.
- After the PR, red CI goes back to the coder that owns the files, and a merge conflict goes back to the architect.
- After three red rounds, or on a decision the spec does not answer, the run escalates to you. You see it in the console Inbox and through the notifications you chose ([console](console.md)).

`/system:ship` does the same for a system, repo by repo in plan order. A dispatcher, `cplat dispatch`, starts the fix run of a triaged issue and the ship run of an approved spec in parallel slots, so you no longer start each run yourself ([dispatcher](dispatch.md)). A spec is approved as a pull request: `/component:spec` publishes it as a draft, and approving merges it.

Optionally, an autonomy engine per environment turns signals into issues and fix pull requests within the limits you declare. It never promotes forward ([autonomy](autonomy.md)).

## Feedback loops

What happens in runs and in running systems comes back as data or as a deduplicated issue. The loops file and propose; you route issues in `/issue:triage` and approve specs. Setup for each: [unattended delivery](unattended-delivery.md).

| Loop | Signal | Lands in |
|---|---|---|
| [Run records](unattended-delivery.md#run-records) | phases, CI rounds, escalations, tokens and cost of every run | the private run store, `cplat platform runs report` |
| [Agent quality](unattended-delivery.md#agent-metrics) | fix rounds, red CI, review findings, re-plans per agent, shape and model | the run store, `cplat platform runs report --agents` |
| [Weekly retro](unattended-delivery.md#weekly-retro) | the last complete week against the one before | a `Weekly retro` issue with evidence-checked spec proposals |
| [Platform failures](unattended-delivery.md#auto-filed-platform-issues) | an escalation with cause `platform`, a `cplat` crash | one issue per signature in `ika100/sdlc-foundry` |
| [Smoke in dev](unattended-delivery.md#smoke-in-dev) | the spec's `(smoke)` criteria against the deployed service | a `smoke-failure` issue in the service repo |
| [Firing alerts](adr/038-alert-poll-on-the-gitops-runner.md) | alert rules of the `observability` setting of an environment and `ServiceDown` | an issue with an `env:` label in the owning repo |
| `/issue:report` | anything a person or agent hits, secrets removed | an issue, filed after your OK |

## The moving parts

```mermaid
flowchart LR
  subgraph Claude["Claude Code (your machine)"]
    C["slash commands<br/>/system /component /instance /resource /platform"]
    A["agents<br/>coder, tester, …"]
  end
  S["scripts/cplat (tested Python)<br/>component new · platform update · component add · instance promote · system status · platform doctor"]
  P[("sdlc-foundry repo<br/>templates · shapes.yml · scripts")]
  subgraph GH["GitHub"]
    SR["service repos<br/>(code + Dockerfile + CI)"]
    GR["system repo<br/>(system.yaml → manifests)"]
    REG[("GHCR images")]
  end
  K["Kubernetes + ArgoCD + Gateway"]
  C --> S --> P
  C --> A
  S --> SR & GR
  SR -- "CI builds, pushes" --> REG
  GR -- "Argo reads only this repo" --> K
  REG --> K
```

Commands are thin: they run `cplat` with `--dry-run`, show you the plan, run it, and relay the report. Anything that can be code is code (and has tests); agents do the creative work (design, implement, review).

## 1. Create a repo — `/component:new`

```mermaid
sequenceDiagram
  participant U as You
  participant C as /component:new
  participant S as cplat
  participant G as GitHub
  U->>C: name + description (+ --type / --lang …)
  C->>S: component new --dry-run
  S-->>U: what I will do (outward steps marked)
  C->>S: component new
  S->>S: render templates/<shape> with copier, bootstrap commit
  S->>S: stamp .platform-version, stable _src_path
  S->>G: create PRIVATE repo, push, topic deployable-service
  S->>G: protect main: the shape's CI checks must pass
  S-->>U: what happened / next / how to undo
```

The [shape](GLOSSARY.md#shape) (`service-python`, `web-nextjs`, `system`, …) is looked up in `shapes.yml`. It decides:

- the template;
- the plugin whose agents work on the repo;
- whether the repo is deployable;
- which CI checks (`ci_checks`) must pass before anything merges into `main`.

The repo is created with that branch protection and no review requirement. Where your GitHub plan cannot protect private repos, the command warns and prints the manual step.

## 2. Build a feature — `/component:spec`, `/component:plan`, `/component:build`

`cplat shape` detects the shape (from `.copier-answers.yml`) and prints which agent to use for each role. A feature is a folder `docs/specs/<NNN>-<slug>/` ([ADR-026](adr/026-feature-specs.md)); [the documents behind a spec](spec-documents.md) shows each file and who writes it:

- `/component:spec` has the product-manager write `spec.md`: acceptance criteria `AC-<NNN>.<n>`, open questions that you answer, then your approval.
- `/component:plan` has the architect write `design.md` and `plan.md`, with tasks that `cover` criteria.
- `/component:build` then does five things:
  - It writes failing acceptance tests named after the criteria.
  - It runs coders in parallel git worktrees until they pass.
  - It runs quality ‖ tester ‖ security.
  - A reviewer checks every criterion (`verification.md`).
  - It checks the container image and opens a PR.

Every check on a spec — ids, coverage, drift between spec and plan, test trace, status — is `cplat spec`, not prose. Every generated repo also runs it in CI. The warn-only `specs` workflow (`devbox run spec-check` locally) validates all specs and, once strict, fails when a criterion of a spec being built has no test.

Acceptance tests may be reformatted by `lint-fix` but never weakened. The build compares them with the red commit (`cplat spec test-diff`) and stops on anything but formatting, comments, docstrings and static imports. Red tests must fail for the missing behaviour before they freeze (`cplat quiet test-fast --red`). An interrupted build resumes where it stopped: run `/component:build <id>` again.

CI re-runs the same `devbox run` recipes. On merge to `main`, it builds the image natively for amd64 and arm64 and publishes `latest` and `sha-<7>`.

`cplat spec trace <id> --chain [--json]` shows, per criterion, the whole chain from the tracked issue to the running environment. The links are spec, criterion, tests, reviewer verdict, merged PR, release and the tag pinned in dev, staging and prod. The tags are read from the linked [system repo](GLOSSARY.md#system-repo), never from the [cluster](GLOSSARY.md#cluster).

Each link is one of:

- `ok`.
- `missing`.
- `stale`: the criteria changed after they were verified.
- `unknown`: it could not be read, so it is never guessed.
- `n/a`: a draft spec, a library without environments, or an unlinked repo.

The command only reads and always exits 0, so it is a report, not a gate. Offline, or without `gh`, it makes one attempt of at most 10 s. It marks the links that need GitHub `unknown` and ends with a note naming what was not reached. `spec ci` also warns, never fails, about a test that names a withdrawn or unknown criterion.

## 3. Declare how it runs — `/component:add`

Services ship only an image. The **system repo owns every Kubernetes manifest** (ADR-017):

```mermaid
flowchart TD
  CMD["/component:add api web --expose<br/>/component:set web --env API_URL=…"] --> E["system.yaml entry per service<br/>port · probes · user · volumes · env · replicas · resources · expose · environments"]
  E --> R["scripts/render.py"]
  R --> M["overlays/&lt;env&gt;/&lt;service&gt;/<br/>deployment · service · httproute · kustomization (image tag)"]
  R --> AS["applicationset.yaml + bootstrap root app"]
  M --> V["devbox run validate<br/>(offline: labels, kustomize build, kubeconform)"]
```

Defaults come from `shapes.yml → runtime` and are written *into* the entry, so what you review in the PR is exactly what runs. Wiring between services (`env: {API_URL: http://api}`), the postgres [resource](GLOSSARY.md#resource) (`uses: [postgres]`), exposure, replicas and resources are system configuration and live here; `/component:set <component>` changes them on a component that is already added. New services start in `dev` only.

A feature built across the system with `/system:ship` carries this wiring as data. The system plan's system repo entry lists `gitops:` operations (adding the postgres resource, `uses`, `expose`, `env` on a component). `/system:ship` runs them with `cplat resource add` and `cplat component set` in this repo. Its PR is marked **merge first**, because the services rely on it.

## 4. Promote — `/instance:promote`

![A version moves right through the environments: into dev on every merge, into staging after a green dev smoke, into prod only through a reviewed promotion; the database has one instance per environment and is not promoted](img/promotion-environments.svg)

Each row is a part of the system, each column an environment, each cell an instance. In the example, dev and staging run on one cluster and prod on another ([several clusters](CLUSTERS.md#several-clusters)). Promotion works the same either way, because prod pins the release image only when its digest matches the image staging tested.

**Dev.** `dev` follows `main`. After each merge the service's CI asks the system repo to pin `dev` to the new `sha-<40>` (the full commit sha, ADR-030). The system repo's `pin-dev` workflow opens that pin PR and merges it once CI passes ([ADR-027](adr/027-dev-follows-main-through-pin-prs.md)). The one manual step per service is the `GITOPS_TOKEN` secret that `/component:new` names. Without it `dev` stays on its last pin.

**Staging and prod.**

- `promote … --to staging` adds a `staging` instance to the component and pins `sha-<40>` of a build of the service's `main`.
- `promote … --to prod` pins the release image `X.Y.Z` (the `vX.Y.Z` git tag without the `v`).
- Before opening the PR the script checks that the tag exists in GHCR, so a promotion can never point at an image CI has not finished.
- It opens one PR per invocation. To roll back, use `/instance:rollback` (below).

**Staging follows a green dev smoke** ([ADR-041](adr/041-staging-follows-green-dev-smoke.md)). It does when `promote: after-dev-smoke` is set on the `staging` environment in `system.yaml` (new system repos have it). Then `cplat component ship deploy` dispatches the system repo's `pin-staging` workflow. That workflow opens a self-merging PR that runs CI and pins staging, then smokes staging. Switch it off with `promote: manual` on the `staging` environment in `system.yaml`, or per component on its `staging` instance.

**Prod is never automatic.** `promote … --to prod` prints an evidence summary first, and its PR is reviewed.

**Rolling back.** `/instance:rollback <component...> --env <env> --reason "<text>"` (`cplat instance rollback`) pins a component back to a version that environment ran before, in one PR.

- **Which version.** The command reads the environment's pin history in git. It takes the version before the current one and skips every version a rollback moved away from, so two rollbacks in a row do not bounce between the same two versions. When every earlier version was rolled back from, it says so and lists the history. `--to <version>` picks one the environment ran before.
- **Prod.** The command prints a preview, then asks for an explicit yes. Only `--confirm prod` opens the PR, and the PR is reviewed and never merged by the command. It runs no digest check, because the version already ran in prod. It refuses to run unattended.
- **Databases.** A rollback moves the image and nothing else. The database is not downgraded, so the command warns when the component uses one and the schema may be newer than the old version expects. Use `/resource:restore` to bring data back.
- **Dev.** `dev` follows `main`, so a rolled-back dev pin moves forward again at the next merge.

## 5. Run it and reach it

```mermaid
flowchart LR
  B["Browser<br/>todo-web.todo-dev.localhost:8088"] --> LB["k3d load balancer :8088<br/>(or the next free port)"]
  LB --> GW["Traefik Gateway (Gateway API)"]
  GW -- "HTTPRoute (from system.yaml expose)" --> W["web Service :80"]
  W --> WP["web pods"]
  WP -- "API_URL=http://api (cluster DNS)" --> AP["api pods"]
  AR["ArgoCD (root app → ApplicationSets)"] -. "syncs manifests from the gitops repo" .-> W & AP
```

`devbox run cluster-up` builds this locally. It uses port 8088, or the next free port when 8088 is taken, and prints the URL. It sets up:

- k3d;
- ArgoCD;
- Traefik's Gateway provider;
- your `gh` token as repo credential and GHCR pull secret;
- the root Application.

`*.localhost` hostnames resolve to 127.0.0.1 with no DNS setup. On a real cluster a human runs `KUBE_CONTEXT=<ctx> devbox run bootstrap` once. From then on every change arrives through merged PRs, and agents never run `kubectl apply`.

### Secrets

Git holds only references. `system.yaml` `secrets:` becomes Secrets:

- `generate: [DB_PASSWORD]` makes the platform's credentials Job create a random value in the cluster once per environment. An existing Secret is kept. Deleting it makes a new value on the next sync.
- `remote:` secrets become `ExternalSecret`s.
- `remote: {keys: [STRIPE_KEY]}` reads the value from the secret store. Locally that is the `secrets-store` namespace: `/instance:secret set <service> <secret> <KEY>`. On real clusters it is Vault, AWS or GCP via the store named in `system.yaml`.

Pods see them as environment variables. Details: ADR-018.

### Resources (Postgres)

`/resource:add postgres` declares a database for the application; a service opts in with `uses: [postgres]` (`/component:add <svc> --uses postgres`). The platform renders a CloudNativePG `Cluster` for each environment where a service uses it and injects `DATABASE_URL` and `PG*` from the operator's Secret. The same command declares a `bucket`, `cache` or `broker` (`--type`). Removing the resource never deletes the data; connection pooling is not provided. Database and environment backups, with restore to a point in time, are in [BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md). Details: ADR-020.

### Observability (OpenTelemetry)

Setting `observability` on an environment in `system.yaml` (`environments.<env>.observability`) puts an OpenTelemetry Collector next to your services in that environment and points them at it with the standard `OTEL_*` variables. The collector receives OTLP and scrapes each service's Prometheus endpoint. Where the data goes is your choice: `exportTo: <OTLP/HTTP endpoint>` for your own backend, or `ui: lgtm` for a local Grafana dev stack (`http://grafana.localhost:8088 (or the port cluster-up prints)`, installed by `cluster-up`).

The collector's pod also carries a `log-tailer` container. It reads every pod's stdout in the namespace by asking Kubernetes for the pod logs. Its namespaced Role can read pods and pod logs only, with no cluster role and no node access. It sends the logs to the collector with the labels `service_name`, `k8s_namespace_name`, `k8s_pod_name` and `deployment_environment`, and the trace link (`trace_id`, `span_id`). Details: ADR-021, [ADR-098](adr/098-pod-logs-are-read-through-the-kubernetes-api-next-to-the-collector.md).

### Guard rails (Kyverno)

Set `policy: audit` (or `enforce`) on an environment in `system.yaml`. The platform then renders Kyverno policies for it that encode its own conventions: non-root, read-only filesystem, limits, allowed registries, no `:latest` outside dev. `devbox run validate` checks the rendered manifests against them before merge. In the cluster they run in the mode the environment's `policy` names (`audit` or `enforce`; `off` renders none). Details: ADR-022.

## 6. Keep it current

- Agents/commands: `claude plugin marketplace update sdlc-foundry && claude plugin update <name>@sdlc-foundry`, then **restart Claude Code** (a running session keeps the old prompts). `/platform:doctor` tells you when that is needed.
- Skeleton (CI, Dockerfile, devbox recipes, CLAUDE.md): `/platform:update` re-applies the template on a review branch; project-owned files are never touched.
- Platform tokens: every repo that holds a fine-grained platform token (`GITOPS_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, `SYSTEMS_TOKEN`, `RETRO_GH_TOKEN`) runs `cplat tokens check` daily at 05:00 UTC. A token that GitHub rejects, or that expires within 14 days, gets one `platform-token` issue in that repo. The issue names the secret and the `gh secret set` command that renews it. The check closes the issue once the new token is accepted. The run also prints `<NAME>: delivered` or `<NAME>: not delivered` per needed name, never a value. The doctor reads it for 7 days.
- Overview: `/system:status --context <kube-context>`; setup check: `/platform:doctor`.

## What protects you (and where it is tested)

| Risk | Guard |
|---|---|
| A template regresses | `shapes.py check` (contract), `actionlint`, smoke jobs that build and start every image read-only, `tests/cplat` (unit/integration), `tests/e2e` (real cluster) |
| A promotion points at a missing image | `promote` verifies the tag in GHCR |
| Invalid Kubernetes YAML | offline `validate` in every gitops repo + server-side dry-run in the e2e test |
| A command's behaviour drifts from its docs | the command *is* the tested script; prompts only wrap it |
