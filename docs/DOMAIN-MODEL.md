# Domain model

This page is for anyone who needs the platform's nouns: what a [system](GLOSSARY.md#system) is made of, where it runs, and how it changes. The model takes [Backstage's system model](https://backstage.io/docs/features/software-catalog/system-model) for the first part and adds [environments](GLOSSARY.md#environment) and the delivery process.

It is a model only: the platform does not use or need Backstage. Decisions and the migration path are in [ADR-053](adr/053-domain-model.md). A Domain above the System (a GitHub organization with teams as owners) is decided but not built until it is needed ([ADR-150](adr/150-domains-are-github-orgs-built-when-needed.md)).

**Status:** the model is current since 5.0 and holds for every 5.x release. `system.yaml` and the noun-based commands described below are what the platform runs ([ADR-054](adr/054-five-zero-interface-and-proved-migration.md)); `cplat model show` prints a system in these nouns (JSON `schema: 2`). A repo from 4.x moves over with `cplat platform update --migrate` ([Migrating from 4.x to 5.0](ADOPTING.md#migrating-from-4x-to-50)). What the 4.7 names were and where each feature moved is part of the migration guide ([What moved where](ADOPTING.md#what-moved-where)).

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
| System | A product: everything below, delivered together | todo | product, app, gitops-app repo |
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

- **A Cluster hosts Systems.** `cluster.yaml` lists each system by its gitops repo, and the cluster repo renders one Argo application `system-<name>` per system (`/cluster:add`, `/cluster:remove`). A System is hosted by one Cluster repo; a cluster without a cluster repo hosts just the one system that installs its own operators.
- **An Environment runs on the Cluster its System assigns it to.** A cluster repo may manage several clusters ([ADR-114](adr/114-one-cluster-repo-places-environments-on-several-clusters.md)). The assignment is `systems.<s>.environments` in the cluster repo and `environments.<env>.cluster` in `system.yaml`; without it, all environments run on the first cluster, each in its namespace `<system>-<env>`. A later cluster takes a platform release through `/cluster:promote` ([CLUSTERS.md](CLUSTERS.md#several-clusters)). One environment never spreads over two clusters.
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
| service or website component | `type`, `lang`, `repo`, `image`, `port` (a number or `none`), `probes` (`liveness` and `readiness`, or `exec`), `migrate`, `user`, `volumes`, `env`, `secretRefs`, `secrets`, `replicas`, `resources`, `expose`, `metrics`, `provides`, `consumes`, `uses`, `instances`, `scale`, `schedule`, `command` |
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
- `resources.<name>` declares any number of named, typed resources. `type` is required in `system.yaml`, `postgres` included (`/resource:add postgres` fills in `type: database` when `--type` is left out). The types are `database`, `bucket`, `cache` and `broker` (all rendered). A resource is rendered in every environment where a running component uses it. Database instances take `replicas` (default 1), `storage` (default `1Gi`) and `version` (default 17; the supported majors are 15, 16, 17 and 18), with per-environment overrides under `instances.<env>`. The Argo application is `addon-<name>-<env>` and the Secret is `<system>-<name>-app`.
- `type: bucket` is an S3-compatible object store for files and backups.
  - Keys and defaults: `storage` (default `10Gi`) and `versioning` (default `false`). `true` keeps earlier versions of an overwritten object, and `false` renders the S3 state `Suspended`. Set them at the resource level or per instance under `instances.<env>`.
  - For an in-cluster bucket the name `<system>-<name>` is the bucket name and may be at most 45 characters. Each bucket instance runs its own SeaweedFS, managed by the SeaweedFS operator that the platform installs from `operators/`.
  - The component gets eight variables from the Secret `<system>-<name>-app` (keys `endpoint`, `bucket`, `region`, `forcePathStyle`, `accessKeyId`, `secretAccessKey`): `S3_ENDPOINT`, `S3_BUCKET`, `S3_REGION`, `S3_FORCE_PATH_STYLE` (`true` in-cluster), `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` and `AWS_ENDPOINT_URL_S3`. With two or more buckets the prefix rule applies, for example `UPLOADS_S3_BUCKET`, and no bare `S3_*` or `AWS_*` variable is set.
  - An `external: true` bucket renders no store. Its secret store entry (default path `{system}-{env}-{resource}`) has the same keys as the Secret: `endpoint`, `bucket`, `region`, `forcePathStyle`, `accessKeyId` and `secretAccessKey`. `storage` and `versioning` are refused there. An external bucket is sized and configured at its provider.
  - Removing a bucket resource keeps the in-cluster bucket and its data until a human deletes them.
- `type: cache` is an in-memory cache that speaks the Redis protocol. It runs Valkey, not Redis: Valkey has a BSD licence, while Redis 8 is licensed only under AGPLv3, RSAL or SSPL. The type is called `cache`, not `redis`; `type: redis` and `type: valkey` fail the render with a message that names `cache`.
  - Keys and defaults, at the resource level or per instance under `instances.<env>`:
    - `version`: Valkey major 8 or 9, default 9.
    - `memory`: default `256Mi`, at least `64Mi`; the container's request and limit.
    - `maxmemoryPolicy`: default `allkeys-lru`.
    - `persistence`: default `false`.
    - `storage`: default `1Gi`, only with `persistence: true`.
  - The server gets `maxmemory` of 80 % of `memory`, which leaves room for its own overhead. With `persistence: true` the data is written to an append-only file on a volume of `storage` size. With `false` there is no volume.
  - Each in-cluster instance is one StatefulSet that the renderer writes itself, with a ClusterIP Service on port 6379 and no route. It needs no operator, so `operators: owner` changes nothing for it and `/platform:doctor` has no row for it.
  - The component gets four variables from the Secret `<system>-<name>-app`: `REDIS_URL`, `REDIS_HOST`, `REDIS_PORT` and `REDIS_PASSWORD`. Its keys `url`, `host`, `port` and `password` are the contract that other features, such as the autoscaler, rely on.
  - All of them use database `0`, which every component that uses the cache shares. They use one password that the platform's credentials Job creates once in the cluster (an existing Secret is kept; deleting it makes a new password on the next sync). With two or more caches the prefix rule applies, for example `SESSIONS_REDIS_URL`.
  - An `external: true` cache renders no server. Its secret store entry (default path `{system}-{env}-{resource}`) carries the keys `url`, `host`, `port` and `password`. `memory`, `maxmemoryPolicy`, `persistence` and `storage` are refused there, since an external cache is sized and configured at its provider.
  - Cache data is not backed up, with or without `persistence`: the environment backup leaves caches out by name (see [BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md)).
  - Three limits to know:
    - A write-heavy persistent cache near `maxmemory` can need more than the 20 % headroom while the append-only file is rewritten, so give persistent caches more `memory`.
    - `/resource:upgrade` refuses to go down a major. If `version` is lowered by hand (`9` to `8`) with `persistence: true`, the pod crash-loops until its volume is deleted, because version 8 may not read version 9's file.
    - `persistence` or `storage` cannot change on a running cache in place. Delete its StatefulSet with `kubectl delete statefulsets.apps <system>-<name> -n <system>-<env> --cascade=orphan`, then sync. The pod restarts, an existing volume is reused, and a larger `storage` does not resize it.
- `type: broker` is a message broker for events APIs. It runs NATS with JetStream, the persistent messaging layer of NATS.
  - Keys and defaults, at the resource level or per instance under `instances.<env>`:
    - `version`: `"2.14"` or `"2.15"`, the NATS server minor line, default `"2.15"`. Per instance it is the rollout state of `/resource:upgrade`.
    - `replicas`: 1 or 3, default 1.
    - `storage`: default `1Gi`, JetStream file storage per replica.
    - `resources`: requests 100m CPU and 256Mi memory, memory limit 512Mi.
  - Each in-cluster instance is the official `nats` Helm chart, installed as an Argo CD application that the broker's `addon-<name>-<env>` directory renders.
  - NACK, the NATS JetStream controller, is a platform operator. It creates the streams and consumers that git declares. So `operators/apps/nack.yaml` appears when an environment runs an in-cluster broker. `operators: owner` leaves it to the cluster owner. `/platform:doctor` has a row `operator nack` and one `broker <name> (<env>)` row per in-cluster broker.
  - Binding. A broker carries an events API when the API names it with `apis.<api>.broker: <name>`, or, without that key, when the system has exactly one broker. With two or more brokers an events API must choose one. `broker` on an API that is not an events API, or naming something that is not a broker, fails the render.
  - Unbound APIs. An events API in a system with no broker stays unbound: the render prints a note that names the API and `/resource:add <name> --type broker` and gives the components nothing. An API name must be a lowercase DNS label to be bound, because it names the stream.
  - Implicit use. The provider and the consumers of a bound events API use its broker without listing it in `uses`; listing it changes nothing. Listing a broker that carries none of the component's events APIs fails the render, and a component's `env` may not set a variable the broker gives it.
  - Names. For the events API `<api>` of system `<system>`, the stream is `<system>-<api>` with the subjects `<system>.<api>.>`. Each consuming component has a durable pull consumer named after the component. The stream keeps messages for 7 days (file storage, oldest first when the volume is full). A consumer must acknowledge a message within 30 s, otherwise it is delivered again, without a limit on redeliveries.
  - Environment contract. A component that provides or consumes a bound events API gets `NATS_URL`, `NATS_USER` and `NATS_PASSWORD` from its own Secret `<system>-<name>-<component>-app` (keys `url`, `user`, `password`), not from a shared one. The autoscaler relies on this Secret as its contract. With two brokers the prefix rule applies (`BUS_NATS_URL`). For every events API it provides or consumes it also gets `EVENTS_<API>_STREAM` (`<system>-<api>`) and `EVENTS_<API>_SUBJECT_PREFIX` (`<system>.<api>`). It gets `EVENTS_<API>_CONSUMER` (the component name) when it consumes the API. `<API>` is the API name in upper case with `-` becoming `_`. Last, `NATS_INBOX_PREFIX` is `_INBOX.<component>`.
  - Rights. Every component has its own user, with a password that the platform's credentials Job creates once in the cluster (an existing Secret is kept; deleting it makes a new password on the next sync). The provider of an API may publish under `<system>.<api>.>`. A consumer may only fetch from and acknowledge on its own consumer. Every user may subscribe only to its own inbox prefix `_INBOX.<component>.>`. The default inbox `_INBOX.>` would let one component read what another fetches, so a client must pass `NATS_INBOX_PREFIX` as its inbox prefix; the example below does.
  - Monitoring. The server's monitoring endpoint, `http://<system>-<name>.<system>-<env>.svc:8222/jsz?accounts=true&streams=true&consumers=true`, lists per stream the stored messages and per consumer `num_pending` (not yet delivered) and `num_ack_pending` (delivered, not yet acknowledged). It needs no login and is reachable only inside the cluster.
  - Example. A provider and a consumer each use half of this Python code (`nats-py`). No template ships publisher or subscriber code.

```python
import asyncio, os
import nats

async def main():
    nc = await nats.connect(os.environ["NATS_URL"], user=os.environ["NATS_USER"], password=os.environ["NATS_PASSWORD"],
                            inbox_prefix=os.environ["NATS_INBOX_PREFIX"])
    js = nc.jetstream()
    # provider of the events API `orders`: publish under its subject prefix
    await js.publish(os.environ["EVENTS_ORDERS_SUBJECT_PREFIX"] + ".created", b'{"id": 42}')
    # consumer: read through the component's own durable consumer, acknowledge within 30 s
    sub = await js.pull_subscribe_bind(durable=os.environ["EVENTS_ORDERS_CONSUMER"], stream=os.environ["EVENTS_ORDERS_STREAM"])
    for msg in await sub.fetch(10, timeout=5):
        print(msg.subject, msg.data)
        await msg.ack()
    await nc.close()

asyncio.run(main())
```

  - Removal. Streams and consumers hold messages, so nothing deletes them: not a render, not an Argo CD sync, not `/resource:remove`. `/resource:remove` is refused while an events API is bound to the broker. When you remove an events API or a consumer, the render prints a note such as `stream <system>-<api> is no longer declared; it and its messages stay on the broker until you delete them`. The stream or consumer stays until a person deletes it.
  - Deleting by hand. Use the `nats` command line against the broker (`nats stream rm <system>-<api>`, `nats consumer rm <system>-<api> <component>`). Or `kubectl delete stream.jetstream.nats.io` and `consumer.jetstream.nats.io` objects for the ones that NACK still holds. That removes only the declaration (`preventDelete`): the stream and its messages stay on the server until `nats stream rm` / `nats consumer rm`. Removing the broker resource itself leaves its server, its volumes and its data in the cluster in the same way.
  - External broker. With `external: true` the platform renders no server and creates nothing on the broker. The owner creates the streams and consumers. The render prints each name to create. The stream is `<system>-<api>` with its subjects, file storage and a maximum age of 7 days. The consumers are durable, pull with explicit acknowledgement and an ack wait of 30 s.
  - External broker secrets. Each component with an events API reads its own entry from the secret store, by default under `{system}-{env}-{resource}-{component}` (`remote.path` also accepts `{component}`), with the keys `url`, `user` and `password`. Use any NATS service with JetStream, such as Synadia Cloud or your own cluster. A path without `{component}` makes every component read the same entry, so they share one user and the rights are the broker owner's business. `replicas`, `storage` and `resources` are refused on an external broker.
  - Limits. Broker data is part of the environment backup (see [BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md)), with nothing to configure. A new component user restarts the broker pods. With one replica that is a short outage that clients ride out by reconnecting, and the messages stay on the volume. Changing `replicas` from 1 to 3 turns a single server into a cluster, so start production with 3 rather than switching later.
  - Changes in place. `storage` cannot change on a running broker in place. Delete its StatefulSet with `kubectl delete statefulsets.apps <system>-<name> -n <system>-<env> --cascade=orphan`, then sync. An existing volume is reused, and a larger `storage` does not resize it. `/resource:upgrade` refuses to go down a version line. Lowered by hand (`2.15` to `2.14`), a server may not read the files of a newer one.
  - Consistency. NACK reconciles on change, not continuously: a stream deleted by hand on the server is recreated only when its object changes or NACK restarts. The environment backup copies the broker volume while the server runs, so it may catch a block mid-write. NATS truncates a torn tail block on start.
- `external: true` means the resource lives outside the cluster. The platform renders no database, only an External Secrets `ExternalSecret`. It fills `<system>-<name>-app` from the secret store, so components see the same contract.
  - `remote` says where in the store: `path` and `refreshInterval`. The default path is `{system}-{env}-{resource}`, and `remote` needs `external: true`.
  - `instances.<env>` may override `external` and `remote`, for example an in-cluster database in dev and an external one in prod.
- Prefix rule: a component that uses exactly one resource of a type gets the bare variables (`DATABASE_URL`, `PGHOST`, ...). With two or more resources of that type, every variable is prefixed with the upper-cased resource name, `-` becoming `_`: `uses: [orders-db, users-db]` yields `ORDERS_DB_DATABASE_URL`, `USERS_DB_PGHOST` and so on, and no bare `DATABASE_URL`. The variables are the same in every environment, in-cluster or external.
- `operators: owner` on an environment (the only value) says the cluster owner installs the operators there. Otherwise the platform installs them from the repo's `operators/` folder (`operators/root.yaml`, applied once per cluster with `devbox run bootstrap`; `cluster-up` does it locally).
- `autonomy` is optional and off by default: every environment is at `observe`. It says what an engine may do on its own in an Environment: `level` (`observe`, `advise`, `propose`, `act`, `improve`; prod at most `act`), `engine`, `autoMerge`, `riskGate`, `budget`, `window` and `undoWindow`. On an Instance, `autonomy: {max: <level>}` can only lower it; the top-level `autonomy: {paused: true}` pauses every environment. A system that declares any of it also gets `applications/<system>/autonomy.json`, which an engine reads. `/system:autonomy` shows and changes it; every key and default is in [autonomy.md](autonomy.md).
- Every name in `uses` is a resource or a library of the system; an API has exactly one provider.

### Scaling an instance

An instance can scale between a minimum and a maximum number of replicas instead of running a fixed count. `scale` is an Instance property.

- Written on `components.<c>`, it is the default of every instance of that component that has neither `scale` nor `replicas`.
- An instance `scale` replaces the component's as a whole. Nothing is merged key by key.
- `scale` and `replicas` exclude each other on one level. The render refuses both: `replicas` is a fixed number, and `scale` lets the autoscaler choose.
- `component set --replicas` is refused on a scaled instance.
- An external component takes no `scale`.

`scale` has `min` (0 to `max`, default 1), `max` (1 to 20, required) and `on` (required, exactly one trigger). The four trigger forms (`on` is written in quotes in the examples so that YAML 1.1 readers do not turn it into `true`; the renderer accepts it either way):

<!-- sample: illustration -->
```yaml
components:
  web:
    instances:
      prod:
        scale: {min: 2, max: 10, "on": {cpu: 70}}       # average CPU use, in percent of the CPU request
```

<!-- sample: illustration -->
```yaml
components:
  report:
    instances:
      prod:
        scale: {max: 6, "on": {memory: 80}}             # average memory use, in percent of the memory request
```

<!-- sample: illustration -->
```yaml
components:
  worker:
    consumes: [jobs]
    instances:
      dev:
        scale: {min: 0, max: 5, "on": {consumes: jobs, lag: 10}}   # one replica per 10 pending messages of the events API jobs
```

<!-- sample: illustration -->
```yaml
components:
  mailer:
    uses: [sessions]
    scale: {min: 1, max: 4, "on": {cache: sessions, list: jobs, length: 10}}   # one replica per 10 entries of the cache list jobs
```

- Resource triggers. `cpu` and `memory` render a plain HorizontalPodAutoscaler; the instance needs the matching resource request. They need a metrics source: the gitops repo declares it in `.copier-answers.yml` with `resource_metrics: provided | install` (default `provided`, the cluster already serves resource metrics; `install` adds the pinned metrics-server as an operator, `/platform:doctor` checks it).
- Queue triggers. `consumes` and `cache` render a KEDA `ScaledObject`, and a `TriggerAuthentication` for a cache.
  - `consumes`: the lag is the pending plus the unacknowledged messages of the consumer, read from the broker's monitoring endpoint, which needs no credentials.
  - `cache`: the length of a list, read with the cache's own credentials.
  - KEDA is a platform operator, pinned and installed per cluster like NACK. `operators/apps/keda.yaml` appears when an instance has a queue trigger. `operators: owner` leaves it to the cluster owner, and `/platform:doctor` has a row `operator keda`.
  - An external broker has no monitoring endpoint in its contract, so a `consumes` trigger on one is refused.
- Scale to zero. `min: 0` is allowed for queue triggers only, since a CPU trigger has nothing to measure at zero replicas. It is refused for a component that is exposed or provides a request API (openapi, grpc or graphql), because a request would find no pod. Zero replicas are woken within a minute of the first message.
- Timings. The queue is polled every 15 seconds. Scaling up follows the load at once. Scaling down waits. A queue-scaled instance goes to zero 300 to 330 seconds after the queue empties. It goes to its minimum up to about 360 seconds after, which is about 6 minutes: the cool-down of 5 minutes starts when the queue is empty.
- `autoscaling`. The environment property `autoscaling` is derived: it is `keda` for an environment with a queue-triggered instance and null otherwise. It is exposed in `cplat model show`, and `/system:status` shows the replica count and bounds of a scaled instance (not `autoscaling` itself). Setting `environments.<env>.autoscaling` yourself fails with an unknown key.
- Limits. The cache trigger connects without TLS, so an external cache that needs `rediss://` is not supported. KEDA's generated HPA copies the `ScaledObject`'s labels, so Argo CD's label-based resource tracking would treat it as extraneous; annotation tracking (the default since Argo CD 3.0) does not.
- Argo CD. A scaled Deployment renders `replicas: <min>`, and the environment's ApplicationSet carries an `ignoreDifferences` entry for `/spec/replicas` of each scaled Deployment, so Argo CD does not undo the autoscaler and the application stays Synced. A render that drops `scale` removes the autoscaler object and the entry (ADR-066, ADR-067).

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

### Workers without HTTP

A service component with `port: none` is a worker: it consumes a queue, polls or runs a loop, and serves no HTTP. It stays a Deployment (one workload kind, as before) and only leaves out what HTTP needs: the `PORT` variable, the container port, the HTTP probes, the Service and the route. Everything else is as for any component. That is the pinned image, `env`, secrets, `resources`, `volumes`, the variables of the resources it `uses`, the events APIs it `consumes`, `replicas` and `scale`. `port` stays required, so a forgotten port is still an error.

<!-- sample: illustration -->
```yaml
components:
  order-worker:
    repo: org/order-worker
    image: ghcr.io/org/order-worker
    port: none                                   # a worker: no HTTP
    probes: {exec: [python, -m, worker.alive]}   # optional: a command that exits 0 while the worker is healthy
    migrate: [alembic, upgrade, head]            # optional: runs before each rollout (see below)
    uses: [orders-db]
    consumes: [order-events]
```

- `probes.exec` is a list of arguments, never a shell string. It becomes the liveness, readiness and startup probe of the container. Without `probes`, a worker has no probes and Kubernetes restarts it only when the process exits.
- Render refuses `port: none` together with a `website` type, `expose`, `metrics`, `probes.liveness` or `probes.readiness`. It also refuses a provided `openapi`, `grpc` or `graphql` API; a worker may provide an events API. `probes.exec` needs `port: none`: with a port, use `liveness` and `readiness`. Each refusal is one line naming the component and the key.
- A worker has no URL, so smoke prints `<component>: no URL (worker), smoke skipped`. The skip counts as not run and is never evidence, but nothing failed, so `cplat instance verify` exits 0.
- `/system:status` shows a worker like any other component, with its replicas.

### Migrations before rollout

A service component with `migrate: [<arg>, ...]` runs that command to completion before each new version starts, usually the database migration. It renders one Job per instance, `<component>-migrate`, as an Argo CD Sync hook in wave 1; the component's Deployment moves to wave 2. Argo CD applies the wave 0 objects (secrets, Service, route, autoscaler), runs the Job and waits for it, and only then applies the Deployment.

- The Job runs the component's image with its `env`, secrets and the variables of the resources it `uses`, such as `DATABASE_URL`. It has no ports or probes. `migrate` is a list of arguments that replaces the image's entrypoint, never a shell string. It does not retry (`backoffLimit: 0`) and is stopped after 600 seconds.
- A failed migration fails the sync before the Deployment is touched, so the old version keeps running. The failed Job and its pod stay until the next sync, so `kubectl logs job/<component>-migrate -n <namespace>` shows why. A ship or promotion wait ends red at the first failed migration and prints that command, and `/system:status` shows `migration failed (<component>-migrate)`.
- It runs on every sync of the component in every environment, production included. The pull request that promotes to production names the command (`<component> runs <command> before its new version starts (migration)`).
- `migrate` needs a database resource in `uses`; render refuses it without one, on a `schedule`, an external or a library component, and with a value that is not a non-empty list of strings.
- Three rules for the migrations themselves, because the platform does not guard against a half-applied one:
  - A migration runs in a transaction or is safe to run again. The Job runs again on the next sync, and Argo CD may repeat it.
  - A migration stays compatible with the version before, because the old version keeps running while it runs and after a failure.
  - A rollback does not undo a migration. `/instance:rollback` pins the previous image and never downgrades the schema, so the previous version must work with the newer schema.
- The Python template, with `needs_migrations`, puts `migrations/` and `alembic.ini` in the image. Its CI runs `alembic upgrade head` against PostgreSQL on every build. `/component:add` writes `migrate: [alembic, upgrade, head]` when the component uses a database. `/component:set --migrate "<arg> …"` sets the command for any component and `--migrate off` removes it.

### Upgrading a resource

A database, cache or broker has a `version`. An instance may carry its own under `instances.<env>.version`. `/resource:upgrade <name> --to <major> [--env <env>]` changes it for one environment as one pull request: dev first, staging after dev is verified, prod by hand.

A database major step needs a backup from the last 60 minutes and upgrades in place. Each step is verified before the next environment follows. While a rollout is under way the per-environment `version` shows where it stands, and the step on the last environment folds the entries back into the resource's `version`. A bucket has no `version`. Staging and prod keep the engine image they run when the platform updates (a held pin) until their step. See [UPGRADES.md](UPGRADES.md) for the procedure, the refusals and the way back.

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
