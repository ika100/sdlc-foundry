# Resources, scaling and upgrades

This page is for people who declare [resources](GLOSSARY.md#resource) in `system.yaml`: the types and their keys, the variables a [component](GLOSSARY.md#component) gets, how an [instance](GLOSSARY.md#instance) scales, and how a resource moves to a new version. The nouns and the other keys are in [the domain model](DOMAIN-MODEL.md#semantics).

## Resource types

- `resources.<name>` declares any number of named, typed resources. `type` is required in `system.yaml`, `postgres` included (`/resource:add postgres` fills in `type: database` when `--type` is left out). The types are `database`, `bucket`, `cache` and `broker` (all rendered). A resource is rendered in every [environment](GLOSSARY.md#environment) where a running component uses it. Database instances take `replicas` (default 1), `storage` (default `1Gi`) and `version` (default 17; the supported majors are 15, 16, 17 and 18), with per-environment overrides under `instances.<env>`. The Argo application is `addon-<name>-<env>` and the Secret is `<system>-<name>-app`.
- `type: bucket` is an S3-compatible object store for files and backups.
  - Keys and defaults: `storage` (default `10Gi`) and `versioning` (default `false`). `true` keeps earlier versions of an overwritten object, and `false` renders the S3 state `Suspended`. Set them at the resource level or per instance under `instances.<env>`.
  - For a bucket in the [cluster](GLOSSARY.md#cluster) the name `<system>-<name>` is the bucket name and may be at most 45 characters. Each bucket instance runs its own SeaweedFS, managed by the SeaweedFS operator that the platform installs from `operators/`.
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
  - The server gets `maxmemory` of 80 % of `memory`. With `persistence: true` the data is written to an append-only file on a volume of `storage` size; with `false` there is no volume.
  - Each in-cluster instance is one StatefulSet that the renderer writes itself, with a ClusterIP Service on port 6379 and no route. It needs no operator, so `operators: owner` changes nothing for it and `/platform:doctor` has no row for it.
  - The component gets four variables from the Secret `<system>-<name>-app`: `REDIS_URL`, `REDIS_HOST`, `REDIS_PORT` and `REDIS_PASSWORD`. Its keys `url`, `host`, `port` and `password` are the contract that other features, such as the autoscaler, rely on.
  - All of them use database `0`, which every component that uses the cache shares. They use one password that the platform's credentials Job creates once in the cluster (an existing Secret is kept; deleting it makes a new password on the next sync). With two or more caches the prefix rule applies, for example `SESSIONS_REDIS_URL`.
  - An `external: true` cache renders no server. Its secret store entry (default path `{system}-{env}-{resource}`) carries the keys `url`, `host`, `port` and `password`. `memory`, `maxmemoryPolicy`, `persistence` and `storage` are refused there, since an external cache is sized and configured at its provider.
  - Cache data is not backed up, with or without `persistence`: the environment backup leaves caches out by name (see [BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md)).
  - Two limits to know:
    - `/resource:upgrade` refuses to go down a major. If `version` is lowered by hand (`9` to `8`) with `persistence: true`, the pod crash-loops until its volume is deleted, because version 8 may not read version 9's file.
    - `persistence` or `storage` cannot change on a running cache in place. Delete its StatefulSet with `kubectl delete statefulsets.apps <system>-<name> -n <system>-<env> --cascade=orphan`, then sync. The pod restarts, an existing volume is reused, and a larger `storage` does not resize it.
- `type: broker` is a message broker for events [APIs](GLOSSARY.md#api). It runs NATS with JetStream, the persistent messaging layer of NATS.
  - Keys and defaults, at the resource level or per instance under `instances.<env>`:
    - `version`: `"2.14"` or `"2.15"`, the NATS server minor line, default `"2.15"`. Per instance it is the rollout state of `/resource:upgrade`.
    - `replicas`: 1 or 3, default 1.
    - `storage`: default `1Gi`, JetStream file storage per replica.
    - `resources`: requests 100m CPU and 256Mi memory, memory limit 512Mi.
  - Each in-cluster instance is the official `nats` Helm chart, installed as an Argo CD application that the broker's `addon-<name>-<env>` directory renders.
  - NACK, the NATS JetStream controller, is a platform operator. It creates the streams and consumers that git declares. So `operators/apps/nack.yaml` appears when an environment runs an in-cluster broker. `operators: owner` leaves it to the cluster owner. `/platform:doctor` has a row `operator nack` and one `broker <name> (<env>)` row per in-cluster broker.
  - Binding. A broker carries an events API when the API names it with `apis.<api>.broker: <name>`, or, without that key, when the [system](GLOSSARY.md#system) has exactly one broker. With two or more brokers an events API must choose one. `broker` on an API that is not an events API, or naming something that is not a broker, fails the render.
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
  - Consistency. NACK reconciles on change, not continuously, so a stream deleted by hand is recreated only when its object changes or NACK restarts.
- `external: true` means the resource lives outside the cluster. The platform renders no database, only an External Secrets `ExternalSecret`. It fills `<system>-<name>-app` from the secret store, so components see the same contract.
  - `remote` says where in the store: `path` and `refreshInterval`. The default path is `{system}-{env}-{resource}`, and `remote` needs `external: true`.
  - `instances.<env>` may override `external` and `remote`, for example an in-cluster database in dev and an external one in prod.
- Prefix rule: a component that uses exactly one resource of a type gets the bare variables (`DATABASE_URL`, `PGHOST`, ...). With two or more resources of that type, every variable is prefixed with the upper-cased resource name, `-` becoming `_`: `uses: [orders-db, users-db]` yields `ORDERS_DB_DATABASE_URL`, `USERS_DB_PGHOST` and so on, and no bare `DATABASE_URL`. The variables are the same in every environment, in-cluster or external.

## Scaling an instance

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
- Argo CD. A scaled Deployment renders `replicas: <min>`, and the environment's ApplicationSet carries an `ignoreDifferences` entry for `/spec/replicas` of each scaled Deployment, so Argo CD does not undo the autoscaler and the application stays Synced (ADR-066, ADR-067).

## Upgrading a resource

A database, cache or broker has a `version`. An instance may carry its own under `instances.<env>.version`. `/resource:upgrade <name> --to <major> [--env <env>]` changes it for one environment as one pull request: dev first, staging after dev is verified, prod by hand.

A database major step needs a backup from the last 60 minutes and upgrades in place. Each step is verified before the next environment follows. While a rollout is under way the per-environment `version` shows where it stands, and the step on the last environment folds the entries back into the resource's `version`. A bucket has no `version`. Staging and prod keep the engine image they run when the platform updates (a held pin) until their step. See [UPGRADES.md](UPGRADES.md) for the procedure, the refusals and the way back.
