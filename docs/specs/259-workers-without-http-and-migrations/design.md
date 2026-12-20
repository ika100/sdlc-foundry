# Design — 259 Workers without HTTP and migrations before rollout

## Decisions

- **A worker is a key value, not a kind** (A1, ADR-161). `port: none` stays a Deployment. It only leaves out what HTTP needs: `PORT`, the container port, the HTTP probes, `service.yaml` and `httproute.yaml`. Everything else renders through the same `workload_pod` as any component (AC-259.1). A missing `port` keeps today's error `components.<c>: missing 'port'`.
- **One pod builder, one more switch.** `workload_pod(..., http: bool, probes: bool = True)`. `http` adds `PORT` and `ports`. `probes` adds the three probes: `httpGet` when `http`, `exec` when the component declares `probes.exec`, otherwise none (A2). `deployment()` passes `http = port != "none"`. `cronjob()` passes `http=False, probes=False`, and so does the migration Job. Every existing Deployment and CronJob stays byte-identical (AC-259.9).
- **The migration is a Sync hook in wave 1, and the Deployment of a migrating component moves to wave 2.** A PreSync hook would run before the component's own ExternalSecrets (`remote:` secrets, Sync phase, wave 0) exist. On a first deploy, or after a new remote secret, its pod would then wait for a Secret that cannot appear before the hook ends, and fail at 600 s. In the Sync phase Argo CD applies wave 0 (ExternalSecrets, Service, HTTPRoute, HPA) and waits for it to be healthy. Then it runs the Job (wave 1) and waits for it. Only after that does it apply the Deployment (wave 2). A failed Job fails the sync before wave 2, so the old ReplicaSet keeps running (AC-259.5, AC-259.6). The generated secrets come from the PreSync credentials Job (waves 0 and 1, spec 128), so they exist before any Sync wave. Only a component with `migrate` gets the wave annotation on its Deployment.
- **Departs from note "Argo CD runs PreSync hooks on every sync of the application. If one application holds several components, …": each component already has its own Argo CD Application (`<component>-<env>`, one ApplicationSet element per component), so a hook in a component's overlay runs only on that component's syncs. No per-component scoping is needed, and the hook is a Sync hook (see above), not PreSync.**
- **Departs from note "`wait_job` … the pattern for the migration Job": it keeps `BeforeHookCreation` but has no `ttlSecondsAfterFinished`. A failed migration Job and its pod stay until the next sync replaces them. That way `/system:status` can name the failure and `kubectl logs job/<c>-migrate` still works (AC-259.6). A finished pod uses no resources.**
- **The Job is the component's pod minus HTTP.** It uses the same image (the kustomize image transformer pins it, as it does the Deployment), `env`, `envFrom` (secretRefs and secrets), database and other resource variables, OTel and events variables, volumes and security contexts. It has no `PORT`, no ports and no probes. `command` is the `migrate` list. It has `backoffLimit: 0`, `activeDeadlineSeconds: 600` and `restartPolicy: Never` (A5). Its labels are `app.kubernetes.io/name: <c>-migrate` plus part-of, managed-by and `app.kubernetes.io/component: migrate`, never `app: <c>`. Otherwise the component's Service would select the migration pod.
- **Argo CD's sync retry is left as it is.** An environment with generated secrets or KEDA scaling sets `retry` on the shared component ApplicationSet (one template for every component of the environment). That retry may re-run a failed migration hook on its backoff. The Job itself never retries, and the waits do not wait for Argo's retries: they end red at the first failed migration hook (see Waits). A3 and A7 already require migrations that can run again. Taking retry away from migrating components would need a second ApplicationSet. Moving a live Application between ApplicationSets is riskier than a repeated, idempotent migration, and the first credentials Job of such a component would lose the retry it needs.
- **The guard-rail policy does not match Jobs.** It would also match the credentials, bucket-wait and plugin-wait Jobs, which run the platform's own image from a registry the system may not allow. The migration Job is built by the same `workload_pod` as the guarded Deployment, so it carries the same security settings.
- **The domain model JSON does not change** (`model.to_dict`, render's `model_document`), as in spec 258. `Component.worker` and `Component.migrate` live on the dataclass only, so `model.json` and the spec 226 parity stay as they are (AC-259.9).
- **`/component:add` writes `migrate` only when it can render.** For a repo whose answers say `needs_migrations: true`, `add` writes `migrate: [alembic, upgrade, head]` when `--uses` names a database resource. Without one, the render would fail (AC-259.7). In that case `add` writes no `migrate` and prints the `component set … --uses <db> --migrate "alembic upgrade head"` step.
- **The CI migration check runs against PostgreSQL**, because the platform's database resource is CloudNativePG. It renders when `needs_migrations` is true and `needs_database` is not `mysql`. For a new repo with `needs_migrations` and `needs_database: none`, `pyproject.toml` gains `psycopg2-binary`, so `alembic upgrade head` has a driver in the image. Existing repos keep their `pyproject.toml` (`_skip_if_exists`).
- **A4: the prod promotion PR names the migration.** `promote` adds one line per promoted component with `migrate` to the PR body.
- ADR: **needed, not created**: `cplat adr add migrations-as-sync-hook --decision "A component's database migration runs as an Argo CD Sync hook Job (wave 1) in its own application, before its Deployment (wave 2); a failed migration fails the sync and keeps the old version"`. This session had no shell to run `cplat adr add` (see plan human_steps).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` (+ copy `templates/cluster-gitops/scripts/system_render.py`) | `port: none`, exec probes, `migrate` validation, `workload_pod` switch, `migrate_job`, Deployment wave, overlay loop, `MANAGED_FILES`, reference docstring | changed |
| `scripts/cplat/model.py` | `Component.worker`, `Component.migrate`, `no_url_reason` → `"worker"`, `migrate_job_name()` | changed |
| `scripts/cplat/envwait.py`, `scripts/cplat/ship.py` | `migration_failure()` and its use in `judge` and `argo_health` | changed |
| `scripts/cplat/promote.py` | the migration line in the promotion PR body | changed |
| `scripts/cplat/status.py` | the `migration` cell | changed |
| `scripts/cplat/compose.py` | `add` writes `migrate`; `set --migrate` | changed |
| `plugins/component/commands/add.md`, `set.md` | the flag and the add behaviour | changed |
| `templates/service-python/` (`Dockerfile`, `.github/workflows/ci.yml`, `pyproject.toml`, `CLAUDE.md`) | migration files in the image, CI check | changed |

## Contract

### system.yaml keys

```yaml
components:
  order-worker:
    type: service
    lang: python
    repo: org/order-worker
    image: ghcr.io/org/order-worker
    port: none                              # a worker: no HTTP (AC-259.1)
    probes: {exec: [python, -m, worker.alive]}   # optional (AC-259.2); without probes there are none
    consumes: [orders]
    uses: [orders-db]
    migrate: [alembic, upgrade, head]       # optional: a list of arguments, needs a database in uses (AC-259.5, AC-259.7)
    scale: {min: 0, max: 8, on: {consumes: orders, lag: 50}}
    instances: {dev: {}}
```

- `SERVICE_KEYS` gains `migrate`. `port` takes an integer (as today) or the string `none`. `probes` takes `{liveness, readiness}` (as today, needs a port) or `{exec: [<arg>, …]}` (needs `port: none`).
- `migrate` is also allowed on a component with a port. It is not allowed on a scheduled, external or library component.

### Render errors (AC-259.3, AC-259.7)

Each is one line, and the render stops at the first one. The checks run in this order. The `port: none` and `migrate` shape checks are in `validate_component`. The `provides` and database checks run once `apis` and `resources` are validated.

| Case | Line |
|---|---|
| `port: none` on `type: website` | `components.<c>: port none needs type service (a website serves HTTP)` |
| `port: none` with `expose` or `metrics` (checked in that order) | `components.<c>: <key> cannot be combined with port none (a worker serves no HTTP: no expose, metrics or HTTP probes)` |
| `port: none` with `probes.liveness` or `probes.readiness` | `components.<c>: probes.<liveness\|readiness> cannot be combined with port none (a worker serves no HTTP: no expose, metrics or HTTP probes)` |
| `port: none` with another `probes` key | `components.<c>.probes: unknown key '<k>' (allowed with port none: exec)` |
| `probes.exec` that is not a non-empty list of strings | `components.<c>.probes.exec must be a non-empty list of strings (arguments, never one shell string)` |
| `probes.exec` with a numeric port | `components.<c>: probes.exec needs port none (a component with a port uses HTTP probes: liveness and readiness)` |
| `port: none` providing an `openapi`, `grpc` or `graphql` API | `components.<c>: provides '<api>' (<type>) cannot be combined with port none (a worker serves no HTTP; it may provide events APIs)` |
| `migrate` that is not a non-empty list of strings (a string included) | `components.<c>.migrate must be a non-empty list of strings (arguments, never one shell string)` |
| `migrate` with `schedule` | `components.<c>: migrate cannot be combined with schedule (a scheduled component has no rollout to run a migration before)` |
| `migrate` without a `database` resource in `uses` | `components.<c>: migrate needs a database resource in uses (the migration runs against DATABASE_URL)` |
| `migrate` on an external component | unchanged: `components.<c> is external: migrate belongs in its package, not in system.yaml` |
| `migrate` on a library | unchanged: `components.<c>: unknown key 'migrate' (allowed: …)` |
| no `port` | unchanged: `components.<c>: missing 'port'` |

A component with a port keeps today's probes check (`probes needs liveness and readiness`). An external database resource counts as a database.

### Rendered files of a worker instance (AC-259.1, AC-259.2)

`overlays/<env>/<c>/` contains `deployment.yaml`, the autoscaler files (`hpa.yaml`, or `scaledobject.yaml` and `triggerauthentication.yaml`) as today, the secret files and `kustomization.yaml`. It has no `service.yaml` and no `httproute.yaml`. The container has no `ports`, no `PORT` in `env`, and:

```yaml
# only with probes.exec; otherwise no probe keys at all
startupProbe:   {exec: {command: [<arg>, ...]}, periodSeconds: 3, failureThreshold: 40}
livenessProbe:  {exec: {command: [<arg>, ...]}, periodSeconds: 10}
readinessProbe: {exec: {command: [<arg>, ...]}, periodSeconds: 5}
```

The key order is today's: `name`, `image`, [`command`], [`ports`], `env`, `envFrom`, `resources`, [probes], `securityContext`, `volumeMounts`.

### Rendered files of a migrating instance (AC-259.5)

`overlays/<env>/<c>/migrate-job.yaml` joins the overlay and its kustomization `resources`. `migrate-job.yaml` joins `MANAGED_FILES`, so removing `migrate` deletes the file on the next render. The Deployment gains `metadata.annotations: {argocd.argoproj.io/sync-wave: "2"}`, and nothing else in it changes.

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: <migrate_job_name(c)>          # "<c>-migrate"; <c> cut to 55 characters (trailing '-' stripped) first
  labels: &l {app.kubernetes.io/name: <c>-migrate, app.kubernetes.io/part-of: <system>,
              app.kubernetes.io/managed-by: gitops-app, app.kubernetes.io/component: migrate}
  annotations:
    argocd.argoproj.io/hook: Sync
    argocd.argoproj.io/sync-wave: "1"
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
spec:
  backoffLimit: 0
  activeDeadlineSeconds: 600
  template:
    metadata: {labels: *l}             # written out, no YAML anchors in the dump
    spec:                              # workload_pod({**svc, "command": migrate}, ..., http=False, probes=False) + restartPolicy
      securityContext: {runAsNonRoot: true, seccompProfile: {type: RuntimeDefault}}
      containers:
        - name: app
          image: <image>               # pinned by the overlay's kustomize images entry
          command: [<migrate arg>, ...]
          env: [...]                   # as the Deployment, without PORT
          envFrom: [...]
          resources: {...}
          securityContext: {...}       # as the Deployment
          volumeMounts: [...]
      volumes: [...]
      restartPolicy: Never
```

Function: `migrate_job(app, svc, env, obs, resources, events) -> dict`. The Python name helper `migrate_job_name(component: str) -> str` exists in both render.py and `model.py` with the same body.

### cplat model (Python API, not JSON)

```python
@dataclass(frozen=True)
class Component: ...; worker: bool = False; migrate: tuple[str, ...] = ()   # port == "none"; the migrate list
class Model:
    def no_url_reason(self, component) -> str | None   # "scheduled" | "worker" | None
def migrate_job_name(component: str) -> str             # f"{component[:55].rstrip('-')}-migrate"
```

The model stays lenient: a malformed `migrate` gives `()`.

### Smoke (AC-259.4)

There is no new code path. `no_url_reason` returns `"worker"` for `port: none`, and every smoke caller of spec 258 prints `<component>: no URL (worker), smoke skipped`, records `not-run`, and `instance verify` exits 0.

### Waits (AC-259.6)

```python
envwait.migration_failure(status: dict) -> tuple[str, str, str] | None
#   (job, namespace, message) when status.operationState.syncResult.resources has an entry with kind Job,
#   a name ending in "-migrate" and hookPhase Failed or Error, and syncResult.revision equals status.sync.revision
#   (a failure of an older revision is ignored); message = the entry's message or "failed"
envwait.migration_line(ctx: str, failure) -> str
#   "migration <job> failed: <message>; read its log: kubectl --context <ctx> -n <namespace> logs job/<job>"
```

- `envwait.judge`: after the revision check (`at(rev)`) and before the `operationState` phase check, a failure gives `("red", line, migration_line(ctx, f))`. This holds while Argo CD is still retrying (`phase: Running`).
- `ship.argo_health`: checked first on each poll, before the image and revision checks, so it does not wait for an image that never rolls out. It returns `migration_line(context, f)`. Ship's existing handling of a non-`Synced/Healthy` result then ends the deploy step red with that line.
- Applications without a failed `-migrate` hook behave exactly as before.

### /system:status (AC-259.4, AC-259.6)

For each instance of a component with `migrate`, the cell in `--json` gains:

```json
"migration": {"job": "orders-api-migrate", "state": "succeeded" | "failed" | "running" | "none" | "unknown"}
```

- Read: `kubectl --context <ctx> -n <namespace> get job <job> -o json`. A condition `Failed`=True gives `failed`. `Complete`=True gives `succeeded`. Otherwise `running`. `NotFound` gives `none`. No context, or output that cannot be read, gives `unknown`. It never raises.
- Text cell: `  migration failed (<job>)` is appended only when the state is `failed`.
- Components without `migrate` get no `migration` key and make no extra kubectl call. A worker's cell is like any other (replicas when scaled, as today).

### cplat component add / set (AC-259.8)

| Flag | Writes |
|---|---|
| `add <c>` for a repo whose `.copier-answers.yml` has `needs_migrations: true`, with `--uses` naming a `database` resource | `migrate: [alembic, upgrade, head]`. Without such a `--uses`: no `migrate`, and the next step `<c> has migrations: once it uses a database run component set <c> --uses <db> --migrate "alembic upgrade head"`. Never together with `--schedule`. |
| `set <c> --migrate "<arg> …"` | `migrate: shlex.split(<text>)` (it replaces the old one). Empty text is refused: `--migrate needs a command, or off`. |
| `set <c> --migrate off` | removes `migrate` |

- `--migrate` applies to `set` only (`--migrate applies to component set only`), and not with `--instance` (it joins the `--instance takes exactly one of …` refusal).
- It joins the "nothing to change" check and its hint.
- `will_do`: `set <c>: migrate "alembic upgrade head"` or `set <c>: migrate off`. For add, the add line gains `, migrate "alembic upgrade head"`.
- When the render fails after `--migrate`, the tree is restored. `unknown key 'migrate'` gets the hint `the repo's render.py predates migrations before rollout: run /platform:update first`.

### Python template (AC-259.8)

- `Dockerfile` runtime stage, only with `needs_migrations`: `COPY --chown=app:app alembic.ini ./` and `COPY --chown=app:app migrations ./migrations`. `WORKDIR /app` makes `alembic upgrade head` find `alembic.ini`. `PYTHONDONTWRITEBYTECODE=1` keeps it working on a read-only root filesystem.
- `.github/workflows/ci.yml`, only with `needs_migrations and needs_database != "mysql"`: the job `migrate-image` (`needs: changes`, same `if` as `docker`). It has a `postgres` service container (a pinned `tag@sha256` image, `POSTGRES_HOST_AUTH_METHOD: trust`, health-checked). It builds the image with `docker/build-push-action` (`load: true`, `push: false`, amd64, the same pinned action), then runs `docker run --rm --read-only --network host -e DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres <image> alembic upgrade head`. It fails on a non-zero exit. `docker-publish` adds `migrate-image` to its `needs`.
- `pyproject.toml` (new repos only): `psycopg2-binary>=2.9` under `needs_migrations and needs_database == "none"`.
