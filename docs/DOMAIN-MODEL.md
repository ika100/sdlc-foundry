# Domain model

This page is for anyone who needs the platform's nouns: what a [system](GLOSSARY.md#system) is made of, where it runs, and how it changes. The model takes [Backstage's system model](https://backstage.io/docs/features/software-catalog/system-model) for the first part and adds [environments](GLOSSARY.md#environment) and the delivery process.

It is a model only: the platform does not use or need Backstage. Decisions and the migration path are in [ADR-053](adr/053-domain-model.md). A Domain above the System (a GitHub organization with teams as owners) is decided but not built until it is needed ([ADR-150](adr/150-domains-are-github-orgs-built-when-needed.md)).

**Status:** 6.0. The model is current since 5.0, and 6.0 completes it. System, [Component](GLOSSARY.md#component), [API](GLOSSARY.md#api), [Resource](GLOSSARY.md#resource) and [Cluster](GLOSSARY.md#cluster) are built. `system.yaml` and the noun-based commands described below are what the platform runs ([ADR-054](adr/054-five-zero-interface-and-proved-migration.md)); `cplat model show` prints a system in these nouns (JSON `schema: 2`). A repo from 4.x moves over with `cplat platform update --migrate` ([Migrating from 4.x to 5.0](migrating-from-4x.md)).

The Domain is decided, and it is built when one of [ADR-150](adr/150-domains-are-github-orgs-built-when-needed.md)'s three triggers holds:

- a second team or an organization with its own owners uses the platform;
- an adoption on GitHub Enterprise;
- the maintainer's organizations move to a paid plan.

Every component belongs to one system, a library too, through `.platform-app.yml`. A repo holds one system ([ADR-160](adr/160-every-component-belongs-to-one-system.md)).

`system.yaml` and the noun-based commands described below are what the platform runs ([ADR-054](adr/054-five-zero-interface-and-proved-migration.md)); `cplat model show` prints a system in these nouns (JSON `schema: 2`). A repo from 4.x moves over with `cplat platform update --migrate` ([Migrating from 4.x to 5.0](migrating-from-4x.md)). What the 4.7 names were and where each feature moved is part of the migration guide ([What moved where](migrating-from-4x.md#what-moved-where)).

## Three questions

| You ask | The model answers with |
|---|---|
| What is my product made of? | the **System** and its parts: **Components**, **APIs**, **Resources**, and its **Owner** |
| Where does it run, at which version? | **Environments** × parts: each cell is an **Instance** (or a **Resource instance**); the environments run on a **Cluster** that several systems share |
| How does it change? | an **Issue** becomes a **Spec**; a **Run** ships it; a **Release** goes to prod |

## The system model

![System model: what it is, where it runs, how it changes](img/model-system.svg)

Three layers:

- **What it is** is Backstage's system model, reduced to the kinds a user needs. An Owner owns a System; [Components](GLOSSARY.md#component), [APIs](GLOSSARY.md#api) and [Resources](GLOSSARY.md#resource) are part of it. A Component provides or consumes APIs, uses Resources, and may use a library (another Component).
- **Where it runs** adds environments and the [cluster](GLOSSARY.md#cluster). Every Component and Resource exists once per Environment as an [Instance](GLOSSARY.md#instance) ([Resource instance](GLOSSARY.md#resource-instance)). Environments are ordered (`promotes to`), so each Instance knows the Instance its version was promoted from. Every Environment runs on a Cluster. The Cluster hosts the System and runs the shared operators that manage its Resource instances (see [Cluster](#cluster)).
- **Work** connects changes to the model: a [Spec](GLOSSARY.md#spec) changes the System or one Component, and the Run that ships it updates Instances, starting in dev.

A library has no Instances; other Components use it.

## An example: the todo system

![The todo system: parts on the left, one instance per environment on the right](img/model-example.svg)

Read the left column as "what the system is" and the grid as "where each part runs right now". A row is one part across environments; promoting moves a version one cell to the right. Versions and states in the picture are example values. The platform writes versions when it pins and promotes; health and smoke results are looked up when you ask (`/system:status`), never stored.

## The delivery model

![Delivery model: issue, spec, criterion, test, plan, verification, run, pull request, image, release, attached to the core model](img/model-delivery.svg)

The documented SDLC (specs per [ADR-026](adr/026-feature-specs.md), [unattended delivery](unattended-delivery.md), the deploy gate, the feedback loops) attaches to the core model:

- Specs have the model's two levels. A [system spec](GLOSSARY.md#system-spec) (`/system:spec`) is split by a **Plan** into **component specs** (`/component:spec`), and the plan is where an API contract is set.
- A **Criterion** (`AC-<NNN>.<n>`) is traced by a **Test** in the component's repo and judged in the **Verification**. A `(smoke)` criterion is checked on an Instance in an Environment, not in a repo.
- A Run starts when you run `/component:ship` or `/component:fix`, or when the **dispatcher** (`cplat dispatch`) picks an approved spec or a triaged issue from the backlog and starts its run in a free slot ([dispatcher](dispatch.md)).
- A **Run** ships a spec. It opens a **Pull request**, and CI builds an **Image** (`sha-<40>` and its digest). The image is pinned in dev and promoted as an Instance. A **Release** tag goes to prod with the digest staging verified.
- Every feedback loop ends as an **Issue** about a model object: a firing alert or a smoke failure is about an Instance; a platform failure or a retro proposal is about the platform.

Following the arrows from Issue to Instance is the evidence chain: every requirement traces to the test, review and deployment that prove it.

## Lifecycles

![Lifecycles of a spec, a run and a version](img/model-lifecycles.svg)

Thick borders are where you decide: approving a spec, an escalation, promoting to prod. Everything else runs unattended.

The run's `deploy` phase takes a version from "dev pinned" to "dev verified". Then, where the environment allows it, the phase promotes it to staging and smokes it there. Staging is a step of `deploy`, not a phase of its own. A smoke that did not run is `NOT VERIFIED` and promotes nothing.

## The nouns

| Noun | What it means | Example | Today |
|---|---|---|---|
| System | A product: everything below, delivered together | todo | product, app, system repo |
| Component | Something you build, in its own repo: a service, a website or a library | todo-api | service, shape |
| API | What a component offers others, and who uses it | todo-api REST | plan `## Contract` (prose) |
| Resource | Something you use but don't build; named and typed, run by the platform or external | users-db (database) | addon |
| Cluster | The place systems run, with its shared operators, External Secrets with the secret store, the Kyverno engine and the list of its systems | home | cluster repo, `operators/` |
| Owner | Who is responsible for the system and its parts | team-todo | not modelled |
| Environment | A stage the system passes through, with its own rules for getting in | staging | env key in several files |
| Instance | One component running in one environment, at one version | todo-api in staging | pin, overlay, Argo app |
| Resource instance | One resource in one environment | the staging database | `addons/<env>/<addon>/` |
| Issue | Something to look at: a request, a failure, an alert, a proposal | alert in todo-api/prod | GitHub issue |
| Spec | What should change in a system or a component, with numbered criteria | `001-tasks` | product spec, spec |
| Plan | How a system spec is split across its components, with the contract between them | `docs/plan/110.md` | plan, design |
| Run | An agent shipping a spec or a fix, within a budget | ship of `001-tasks` | run, ship |
| Release | A tagged version of a component that may go to prod | todo-api 1.4.0 | release, tag |

Test, Verification, Pull request and Image are evidence you can look at; they need no commands of their own.

Three placements are decided ([ADR-053](adr/053-domain-model.md)):

- **Observability** (the OpenTelemetry collector, alert rules, the UI) is a property of an Environment, not a Resource: every component in the environment gets it.
- **Secrets** are declared on the Component (generated or read from the store) and can be overridden per Instance; their values are set per Instance.
- **Names in the cluster do not change**: the namespace `<system>-<env>`, the Argo application `<component>-<env>`, every resource's Secret `<system>-<name>-app` (so `<system>-postgres-app` for a resource called `postgres`). The model maps onto them.

### Cluster

A Cluster is the place systems run. Its own repo (`cluster.yaml`, [shape](GLOSSARY.md#shape) `cluster-gitops`) owns what several systems share: the operators (for example CloudNativePG), External Secrets with the secret store, and the Kyverno engine. The decision is [ADR-060](adr/060-a-cluster-repo-owns-shared-services.md); the steps are in [CLUSTERS.md](CLUSTERS.md).

Its relations to the rest of the model:

- **A Cluster hosts Systems.** `cluster.yaml` lists each system by its gitops repo, and the cluster repo renders one Argo application `system-<name>` per system (`/cluster:add`, `/cluster:remove`). A System is hosted by one Cluster repo.
- **An Environment runs on the Cluster its System assigns it to.** A cluster repo may manage several clusters ([ADR-114](adr/114-one-cluster-repo-places-environments-on-several-clusters.md)). The assignment is `systems.<s>.environments` in the cluster repo and `environments.<env>.cluster` in `system.yaml`; without it, all environments run on the first cluster, each in its namespace `<system>-<env>`. A later cluster takes a platform release through `/cluster:promote` ([Several clusters](several-clusters.md)). One environment never spreads over two clusters.
- **A Resource instance is managed by the Cluster's operators.** An in-cluster database instance is run by CloudNativePG, a bucket instance by the SeaweedFS operator, and an external resource's Secret is filled by External Secrets through the cluster's secret store. The cluster repo's check fails when a hosted system needs an operator that `cluster.yaml` does not list.
- **A System hands its operators to the Cluster** by setting `operators: owner` in every environment; it then no longer renders `operators/`. Kyverno policies stay with each System; only the engine is the Cluster's.
- **Components and their Instances do not know the Cluster.** Names in the cluster stay the same, so a system renders the same manifests whether it shares a cluster or has its own.

## One file per system

`system.yaml` is the only file you edit by hand in a system's GitOps repo (`applications/<system>/system.yaml`). Each environment's rules live in one place. Versions are never in the file: the platform writes them when it pins and promotes. `render.py` checks the file and refuses unknown keys with a message that names the key.

<!-- sample: illustration -->
```yaml
system: todo
owner: team-todo

environments:                  # exactly dev, staging, prod, in promotion order
  dev:     {host: "{component}.todo-dev.localhost", policy: audit, observability: {ui: lgtm}}
  staging: {promote: after-dev-smoke, policy: audit}
  prod:    {promote: manual, policy: enforce}

components:
  todo-api:
    type: service
    lang: python
    repo: team-todo/todo-api
    provides: [todo-api-rest]
    uses: [postgres]
    secrets: [{name: api-keys, remote: {keys: [STRIPE_KEY]}}]
    instances:                 # the environments it runs in
      dev: {}
      staging: {}
      prod: {replicas: 2}
  todo-web:
    type: website
    lang: typescript
    repo: team-todo/todo-web
    consumes: [todo-api-rest]
    expose: true
    instances: {dev: {}, staging: {}, prod: {}}
  todo-lib: {type: library, lang: python, repo: team-todo/todo-lib}

apis:
  todo-api-rest: {type: openapi}

resources:
  postgres:
    type: database
    version: 17
    replicas: 1
    storage: 1Gi
    instances: {prod: {replicas: 3, storage: 20Gi}}
  users-db:
    type: database
    external: true            # the database lives outside the cluster
    remote: {path: "{system}-{env}-{resource}"}
```

### Keys

| Where | Allowed keys |
|---|---|
| top level | `system`, `owner` (required, non-empty), `environments`, `components`, `apis`, `resources`, `gateway`, `secretStore`, `registries`, `autonomy` (only `paused`) |
| `environments.<env>` | `host`, `url`, `policy`, `promote`, `observability`, `operators`, `backup`, `autonomy`, `cluster` |
| `environments.<env>.observability` | `ui`, `exportTo`, `headersSecret`, `alerts`, `rules`, `queryURL`, `querySecret`, `alertmanagerURL`, `notify` |
| `environments.<env>.observability.notify[]` | `to` (`slack`, `teams`, `email` or `webhook`), `secret` (a name `ALERTS_NOTIFY_*`), `severity`, `address` (email only) |
| service or website component | `type`, `lang`, `repo`, `image`, `port`, `probes`, `user`, `volumes`, `env`, `secretRefs`, `secrets`, `replicas`, `resources`, `expose`, `metrics`, `provides`, `consumes`, `uses`, `instances`, `scale`, `schedule`, `command` |
| external component | `type`, `lang`, `repo`, `image`, `external`, `provides`, `consumes`, `instances` (an instance sets only `promote` and `autonomy`) |
| library component | `type`, `lang`, `repo`, `provides`, `consumes` |
| `components.<c>.instances.<env>` | `replicas`, `resources`, `env`, `promote`, `secrets`, `autonomy` (only `max`), `scale`, `schedule`, `suspend` |
| `apis.<api>` | `type`: `openapi`, `grpc`, `graphql` or `events`; an events API also takes `broker` (`apis.<api>.broker`, the name of a broker resource) |
| `resources.<name>` | `type`, `external`, `remote`, `version`, `replicas`, `storage`, `resources`, `instances` |
| `resources.<name>.remote` | `path`, `refreshInterval`; on a bucket also `s3` (`endpoint`, `bucket`, `region`, `forcePathStyle`) |
| database `resources.<name>.instances.<env>` | `external`, `remote`, `replicas`, `storage`, `resources`, `backup`, `version` |
| `backup` (environment or database instance) | `to`, `schedule`, `retention` |
| bucket `resources.<name>` (`type: bucket`) | `type`, `external`, `remote`, `storage`, `versioning`, `instances` |
| bucket `resources.<name>.instances.<env>` | `external`, `remote`, `storage`, `versioning` |
| cache `resources.<name>` (`type: cache`) | `type`, `external`, `remote`, `version`, `memory`, `maxmemoryPolicy`, `persistence`, `storage`, `instances` |
| cache `resources.<name>.instances.<env>` | `external`, `remote`, `memory`, `maxmemoryPolicy`, `persistence`, `storage`, `version` |
| broker `resources.<name>` (`type: broker`) | `type`, `external`, `remote`, `version`, `replicas`, `storage`, `resources`, `instances` |
| broker `resources.<name>.instances.<env>` | `external`, `remote`, `replicas`, `storage`, `resources`, `version` |

Valid `type`/`lang` pairs: `service/python`, `service/java`, `service/go`, `website/typescript`, `library/python`, and `service/unknown` for a migrated component without a known shape.

### Semantics

- A component runs in exactly the environments that are keys of its `instances`; without `instances` it runs in dev only; a library has none. Instance `env` is merged over the component's (the instance wins); `replicas` and `resources` replace; instance `secrets` override the fields of the same-named declared secret in that environment only.
- `host` placeholders: `{component}`, `{system}`, `{env}`. `url` placeholders: `{host}`, `{component}`, `{system}`, `{env}`; a `url` is read by `instance verify` and ignored by the renderer.
- `policy` is `audit`, `enforce` or `off` (default `audit` in dev and staging, `enforce` in prod).
- `observability` on an environment gives that environment the collector and gives every instance there the `OTEL_*` variables.
- `backup` on an environment backs up its persistent volumes and objects (Velero). On a database instance it backs up that database. That includes continuous archiving and point-in-time restore. `to` is a bucket resource with an instance in that environment. `schedule` is a five-field UTC cron (default `0 3 * * *`), and `retention` is `<n>d` or `<n>w` (default `30d`). An external bucket as target declares `remote.s3`. Databases are restored only with `/resource:restore`. See [BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md).
- `promote`: `after-dev-smoke` or `manual` on staging (default `manual`), only `manual` on prod, none on dev. An instance value wins over the environment's.
- `resources.<name>` declares any number of named, typed resources. `type` is required in `system.yaml`, `postgres` included. The types are `database`, `bucket`, `cache` and `broker`. Their keys, defaults, the variables a component gets and the external form are in [Resources, scaling and upgrades](RESOURCES.md#resource-types).
- `operators: owner` on an environment (the only value) says the cluster owner installs the operators there. Otherwise the platform installs them from the repo's `operators/` folder (`operators/root.yaml`, applied once per cluster with `devbox run bootstrap`; `cluster-up` does it locally).
- `autonomy` is optional and off by default: every environment is at `observe`. It says what an engine may do on its own in an Environment: `level` (`observe`, `advise`, `propose`, `act`, `improve`; prod at most `act`), `engine`, `autoMerge`, `riskGate`, `budget`, `window` and `undoWindow`. On an Instance, `autonomy: {max: <level>}` can only lower it; the top-level `autonomy: {paused: true}` pauses every environment. A system that declares any of it also gets `applications/<system>/autonomy.json`, which an engine reads. `/system:autonomy` shows and changes it; every key and default is in [autonomy.md](autonomy.md).
- Every name in `uses` is a resource or a library of the system; an API has exactly one provider.


### Scaling an instance and upgrading a resource

An instance can scale between a minimum and a maximum number of replicas with `scale` instead of a fixed `replicas`; the two exclude each other. The triggers, the timings and the limits are in [Scaling an instance](RESOURCES.md#scaling-an-instance). A database, cache or broker has a `version` that `/resource:upgrade` moves one environment at a time: [Upgrading a resource](RESOURCES.md#upgrading-a-resource).

### Running on a schedule

A service component with `schedule` runs to completion on a cron schedule instead of running all the time. Its workload kind follows from its keys: with `schedule` it renders one CronJob per instance and no Deployment, Service, route, autoscaler or disruption budget; without it, a Deployment as before. There is no `type` for it. The pod gets what the component's Deployment would get, without ports or probes. That is the pinned image, `env`, secrets, `resources` and `volumes`, the variables of the resources it `uses` and the events APIs it `consumes`, observability variables and security settings.

<!-- sample: illustration -->
```yaml
components:
  nightly-report:
    repo: org/nightly-report
    image: ghcr.io/org/nightly-report
    schedule: "0 3 * * *"                  # five cron fields, UTC
    command: [python, -m, report, --all]   # optional: a list of arguments that replaces the image's entrypoint
    instances:
      dev: {}
      prod:
        schedule: "0 2 * * 1"              # this environment uses its own time
        suspend: true                      # no new run starts; finished runs are kept
```

- UTC only. There is no time zone key.
- Fixed run policy: `concurrencyPolicy: Forbid` (runs never overlap), three successful and three failed runs kept, a starting deadline of 300 seconds, one retry per run and `restartPolicy: Never`.
- `command` is a list of arguments, never a shell string. `component add --command` splits its text with shell quoting rules into that list.
- Render refuses `schedule` together with `port`, `probes`, `expose`, `replicas`, `scale`, `metrics` or a provided API. It also refuses `command` or `suspend` without a schedule, and a schedule that is not five cron fields. Each refusal is one line naming the component and the key.
- `instances.<env>.schedule` replaces the component's time in that environment only; it is refused on a component without `schedule`, so a promotion always moves the same kind of workload. `instances.<env>.suspend: true` suspends that environment's job. Removing `suspend` resumes it.
- `/system:status` shows the last finished run, its result (`succeeded`, `failed` or `never ran`) and whether the job is suspended. A run that is still going leaves the previous result in place.
- A scheduled component has no URL, so smoke prints `<component>: no URL (scheduled), smoke skipped`. The skip counts as not run and is never evidence, but nothing failed, so `cplat instance verify` exits 0.
- A deploy is judged by the pin in the CronJob's pod template, not by the last run: a failing or suspended job does not keep the application red.
- A one-off run of a scheduled component is not offered.

## Commands follow the nouns

Every command names the thing it acts on. The same verbs work for a system and for a component. The command `/component:fix` is the quick-task pipeline: it ships a small change or a bug fix without a spec. The command `/component:check` is the read-only quality and security check.

| Noun | Verbs |
|---|---|
| `system` | `new` · `set` · `status` · `explore` · `spec` · `plan` · `ship` · `restore` · `autonomy` |
| `component` | `new` · `add` · `set` · `remove` (`add` and `set` take `--provides` and `--consumes`) · `explore` · `spec` · `plan` · `build` · `verify` · `check` · `ship` · `fix` · `release` |
| `api` | `list` |
| `resource` | `add` · `remove` · `backup` · `restore` · `query` · `upgrade` |
| `cluster` | `new` · `add` · `remove` · `promote` (`/cluster:new`, `/cluster:add`, `/cluster:remove`, `/cluster:promote <name>`) |
| `instance` | `promote <component> --to <env>` · `secret set <component>/<env>` · `verify` |
| `issue` | `triage` · `report` |
| `platform` | `doctor` · `next` · `update` · `fleet` · `runs` · `retro` · `ui` · `release` |

The contract check of an API is not built yet.
