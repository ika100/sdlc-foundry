# Design — 258 A component runs on a schedule as a CronJob

## Decisions

- **The workload kind follows from the keys.** A service component with `schedule` renders a CronJob. Without `schedule` it renders a Deployment, as today. There is no `type` (A1). The kind is the same in every environment: `instances.<env>.schedule` only changes the time, and it is refused on a component without `schedule`. A promotion therefore always moves the same kind of workload from one environment to the next (AC-258.2, AC-258.3).
- **One pod builder for both kinds.** `deployment()` and the new `cronjob()` both call `workload_pod(..., http: bool)`. That function builds the container in today's key order and adds `PORT`, `ports` and the three probes only when `http` is true. The Deployment YAML stays byte-identical (AC-258.8). The CronJob gets exactly what the Deployment would get, minus HTTP (AC-258.1).
- **The CronJob always says `timeZone: Etc/UTC`** (A3). Without it, the controller's local time would apply.
- **It always writes `suspend: true|false`.** Without the key, Argo CD would leave a value that someone set by hand, so removing `suspend` would not resume the job (AC-258.2).
- **The guard rails cover CronJobs only where a scheduled component runs.** The Kyverno policy of an environment that has a scheduled instance also matches `batch/v1 cronjobs` and reads the pod template from `spec.jobTemplate.spec.template.spec`. The policy of every other environment stays byte-identical (AC-258.8). Without this, a scheduled component would lose the security guard rails that the problem statement names.
- **A scheduled component's application is judged by the pin, not by the last run.** Argo CD's CronJob health reports `Suspended` for a suspended job and `Degraded` after a failed run. If the waits used that health, a deploy that fixes a failing job would stay red until the next run, and a suspended prod job could never be promoted. So for an application that manages a CronJob, `envwait` and `ship.argo_health` take the health of its other resources and ignore the CronJob's own health. They then wait for the pinned tag in the CronJob's pod template, just as they wait for it in a Deployment's pods. The last run's result is shown by `/system:status` (AC-258.4).
- **One no-URL rule for smoke, shared with spec 259.** `model.Model.no_url_reason(component)` returns `"scheduled"` here; spec 259 adds `"worker"`. Every smoke caller asks it before looking for a URL and prints `smoke.skip_line()`. A skip counts as `not-run` for the record, so it never becomes evidence, but `cplat instance verify` exits 0, because nothing failed. That way `promote --smoke` and a ship run carry on (AC-258.5).
- **The domain model's JSON (`model.to_dict`, render's `model_document`) does not change here.** The new fields live on the dataclasses only. Adding them to the JSON would change `model.json` for every system with an engine (AC-258.8) and would break the spec 226 parity. A later spec can add them on purpose.
- **Status reads the last finished run.** It takes the newest Job labelled `app.kubernetes.io/name=<component>` that has a `Complete` or `Failed` condition. A run that is still going leaves the previous result in place, and no finished Job means `never ran`. `suspended` comes from `system.yaml`, which is what the owner declared.
- ADR: none created. **Needed, follow-up:** `cplat adr add workload-kind-from-keys --decision "A component's workload kind follows from its keys (schedule makes a CronJob), never from a type"`. Spec 259 (`port: none`) builds on the same rule. This session had no shell to run `cplat adr add`.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` (+ the copy `templates/cluster-gitops/scripts/system_render.py`) | keys, validation, `workload_pod`, `cronjob`, the overlay loop, the policy, `MANAGED_FILES`, the reference docstring | changed |
| `scripts/cplat/model.py` | `Component.schedule`, `Instance.schedule`, `Instance.suspended`, `Model.no_url_reason` | changed |
| `scripts/cplat/envwait.py`, `scripts/cplat/ship.py` | `effective_health`, `cronjob_images`, and their use in `judge` and `argo_health` | changed |
| `scripts/cplat/smoke.py`, `ship.py`, `appship_joint.py`, `staging_deploy.py` | the smoke skip | changed |
| `scripts/cplat/status.py` | the `job` cell | changed |
| `scripts/cplat/compose.py` | `--schedule`, `--command`, `--suspend`, `--resume` | changed |
| `plugins/component/commands/add.md`, `set.md` | the flags | changed |

## Contract

### system.yaml keys

```yaml
components:
  nightly-report:
    type: service
    lang: python
    repo: org/nightly-report
    image: ghcr.io/org/nightly-report
    schedule: "0 3 * * *"                 # five-field cron, UTC (check_cron, spec 117)
    command: [python, -m, report, --all]  # optional: a list of arguments; replaces the image's entrypoint
    user: 65532
    resources: {requests: {cpu: 50m, memory: 128Mi}, limits: {memory: 256Mi}}
    uses: [orders-db]
    instances:
      dev: {}
      staging: {schedule: "0 * * * *"}    # this environment's time instead of the component's
      prod: {suspend: true}               # no new run starts; finished runs are kept
```

- `SERVICE_KEYS` gains `schedule` and `command`. `INSTANCE_KEYS` gains `schedule` and `suspend`. A scheduled component needs `image`, but not `port` or `probes`.
- Allowed together with `schedule`: `type` (service only), `lang`, `repo`, `image`, `command`, `user`, `volumes`, `env`, `secretRefs`, `secrets`, `resources`, `consumes`, `uses`, `instances` (`resources`, `env`, `promote`, `secrets`, `autonomy`, `schedule`, `suspend`).

### Render errors (AC-258.3)

Each is one line. The render stops at the first one, and they are checked in this order:

| Case | Line |
|---|---|
| `schedule` on `type: website` | `components.<c>: schedule needs type service (a website serves HTTP)` |
| `schedule` with `port`, `probes`, `expose`, `replicas`, `scale` or `metrics` (checked in that order) | `components.<c>: <key> cannot be combined with schedule (a scheduled component runs to completion: no port, probes, expose, replicas, scale or metrics)` |
| `schedule` with a non-empty `provides` | `components.<c>: provides cannot be combined with schedule (a scheduled component runs to completion and serves no API)` |
| bad cron on the component | `components.<c>.schedule '<value>' is not a five-field cron expression (minute hour day-of-month month day-of-week, in UTC)` |
| bad cron on an instance | `components.<c>.instances.<env>.schedule '<value>' is not a five-field cron expression (minute hour day-of-month month day-of-week, in UTC)` |
| `command` without `schedule` | `components.<c>: command needs schedule (only a scheduled component replaces the image's entrypoint)` |
| `command` that is not a non-empty list of strings | `components.<c>.command must be a non-empty list of strings (arguments, never one shell string)` |
| `instances.<env>.schedule` without the component's `schedule` | `components.<c>.instances.<env>: schedule needs schedule on the component (a component is scheduled in every environment or in none)` |
| `instances.<env>.suspend` without `schedule` | `components.<c>.instances.<env>: suspend needs schedule on the component (only a scheduled component can be suspended)` |
| `suspend` that is not a boolean | `components.<c>.instances.<env>.suspend must be true or false` |
| `instances.<env>.replicas` or `.scale` on a scheduled component | `components.<c>.instances.<env>: <key> cannot be combined with schedule (a scheduled component runs to completion: no port, probes, expose, replicas, scale or metrics)` |

The two cron lines are exactly what `check_cron(where, value)` prints, with `where` set to `components.<c>` and `components.<c>.instances.<env>`. An external component with `schedule` keeps today's error: `components.<c> is external: schedule belongs in its package, not in system.yaml`.

### Rendered files of a scheduled instance (AC-258.1, AC-258.2)

`overlays/<env>/<c>/` contains `cronjob.yaml`, the secret files the component already gets (`externalsecret-*.yaml`, `credentials-*.yaml`), and `kustomization.yaml`. The kustomization keeps `resources: <sorted files>` and `images: [{name: <image>, newTag: <pin>}]`; kustomize's image transformer rewrites the CronJob's pod template. There is no `deployment.yaml`, `service.yaml`, `httproute.yaml`, `hpa.yaml`, `scaledobject.yaml` or `triggerauthentication.yaml`. `cronjob.yaml` joins `MANAGED_FILES`, so a component that changes kind loses its old files on the next render.

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: <c>
  labels: <labels_for(app, svc)>
spec:
  schedule: "<effective schedule>"
  timeZone: Etc/UTC
  concurrencyPolicy: Forbid
  suspend: <true | false>            # instances.<env>.suspend, default false
  startingDeadlineSeconds: 300
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 3
  jobTemplate:
    metadata: {labels: <labels_for(app, svc)>}
    spec:
      backoffLimit: 1                # one retry per run
      template:
        metadata: {labels: <labels_for(app, svc)>}
        spec:                        # workload_pod(..., http=False) plus restartPolicy
          securityContext: {runAsNonRoot: true, seccompProfile: {type: RuntimeDefault}}
          containers:
            - name: app
              image: <image>
              command: [<arg>, ...]  # only when `command` is set
              env: [...]             # obs_env + events_env + env (sorted, no PORT) + addon_env, as in the Deployment
              envFrom: [...]         # secretRefs + secrets, as in the Deployment
              resources: {...}
              securityContext: {runAsNonRoot: true, allowPrivilegeEscalation: false, readOnlyRootFilesystem: true,
                                capabilities: {drop: [ALL]}, runAsUser: <user>}
              volumeMounts: [...]    # when volumes
          volumes: [...]             # when volumes
          restartPolicy: Never
```

The effective schedule is `instances.<env>.schedule`, else the component's `schedule`.

### Guard-rail policy (environments with a scheduled instance only)

- `matchConstraints.resourceRules` gets a second entry: `{apiGroups: [batch], apiVersions: [v1], operations: [CREATE, UPDATE], resources: [cronjobs]}`.
- The `pod` variable expression becomes `object.kind == 'CronJob' ? object.spec.jobTemplate.spec.template.spec : object.spec.template.spec`.
- Signature: `guardrail_policy(app, env, mode, registries, cronjobs: bool = False)`. With `False` the output is unchanged.

### cplat model (Python API, not JSON)

```python
@dataclass(frozen=True)
class Component: ...; schedule: str | None = None          # the component's `schedule`, None = a Deployment
@dataclass
class Instance: ...; schedule: str | None = None; suspended: bool = False   # effective per environment
class Model:
    def no_url_reason(self, component: str) -> str | None   # "scheduled" when the component has a schedule, else None
```

`to_dict()` is unchanged (see Decisions).

### Smoke skip (AC-258.5)

```python
smoke.skip_line(component: str, reason: str) -> str   # f"{component}: no URL ({reason}), smoke skipped"
smoke.is_skip(text: str | None) -> bool               # text is a skip_line
smoke.skipped(env: str, line: str, acs: list[str]) -> SmokeResult   # outcome "not-run", reason=line, skip=True
```

- `SmokeResult` gains `skip: bool = False`. With `skip`, `lines()` is `[line]` and `row()` is `skipped (no URL)`. `section()` keeps `outcome: "not-run"` and sets `reason: <line>`.
- `smoke.dev_url(...)`: when it finds the component and `m.no_url_reason(c.name)` is set, it returns `(None, skip_line(c.name, reason))`.
- `cplat instance verify`: on a skip it prints the line, records nothing, follows no staging promotion, and exits **0**.
- Ship deploy (`ship._smoke_step`): on a skip it appends the bare line to the run's lines, finishes the smoke step as `not-run` with that reason, and continues as for any not-run. The Argo health check has already run before this step.
- System ship (`appship_joint._smoke`) and the staging step (`staging_deploy._smoke`) return `smoke.skipped(...)` for such a component, before any URL or digest lookup.

Example ship lines:

```
nightly-report: no URL (scheduled), smoke skipped
Smoke (dev): skipped (no URL)
```

### Waits (AC-258.4)

```python
ship.cronjob_images(context: str, status: dict) -> list[str]
#   for each status.resources entry with kind CronJob and group batch:
#   kubectl get cronjob <name> -n <ns> -o jsonpath={.spec.jobTemplate.spec.template.spec.containers[*].image}
#   no kubectl call when the application manages no CronJob
envwait.effective_health(status: dict) -> str
#   no CronJob among status.resources: status.health.status (unchanged)
#   else: the worst health of the other resources (Degraded > Missing > Progressing > Unknown > Healthy;
#   a resource without health counts as Healthy); the CronJob's own health is ignored
```

- `ship.argo_health`: `have = <today's have> + cronjob_images(context, s)` when `images` is set. Its state string uses `effective_health(s)` in place of `s.health.status`.
- `envwait.judge`: `images += ship.cronjob_images(ctx, st)` for a component target, and `hstatus = effective_health(st)`.
- A Deployment application behaves exactly as before.

### /system:status (AC-258.4)

For a scheduled instance, the cell in `--json` gains:

```json
"job": {"schedule": "0 3 * * *", "last_run": "2026-12-19T03:00:04Z" | null,
        "result": "succeeded" | "failed" | "never ran" | "unknown", "suspended": false}
```

- `unknown`: there is no context for the environment, or the cluster could not be read. In that case `last_run` is `null`.
- Read: `kubectl --context <ctx> -n <namespace> get jobs -l app.kubernetes.io/name=<c> -o json`. Take the newest Job, by `status.startTime`, that has a condition `Complete` or `Failed` with status `True`. `Complete` gives `succeeded` and `Failed` gives `failed`. If no Job has finished, the result is `never ran`.
- A scheduled cell has no `scale` key.
- Text cell: `<state> <tag> ci <ci> argo <argo>` followed by one of `  last run <last_run> <result>`, `  never ran` or `  last run unknown`, then `  suspended` when it is suspended.

### cplat component add / set (AC-258.6)

| Flag | Writes |
|---|---|
| `add <c> --schedule "<cron>"` | `schedule`. Leaves out `port`, `probes`, `metrics`, `expose` and `replicas`. `--expose`, `--port`, `--replicas` and `--provides` together with `--schedule` are refused before any edit. |
| `add <c> --schedule … --command "<arg> …"` | `command: shlex.split(<text>)`. `--command` without `--schedule` is refused. |
| `set <c> --schedule "<cron>"` | the component's `schedule` (it replaces the old one). |
| `set <c> --instance <env> --suspend` | `instances.<env>.suspend: true` |
| `set <c> --instance <env> --resume` | removes `instances.<env>.suspend` |

- `--instance` now takes `--replicas`, `--suspend` or `--resume`, exactly one of them.
- `--suspend` and `--resume` without `--instance` are refused: `--suspend and --resume change one instance: component set <c> --instance <env> --suspend`.
- An `add` entry with `schedule` is never a half-written entry (today's rule: no `port` and no `probes`).
- When the render fails after a schedule edit, the tree is restored, as it is for `--provides` today. When the failure says `unknown key 'schedule'`, `'command'` or `'suspend'`, the hint is `the repo's render.py predates scheduled components: run /platform:update first`.
- The PR is the one PR of today's flow. Its `will_do` line: `add <c> (<type>/<lang>): schedule "<cron>", image <image>, instances [dev]`.
