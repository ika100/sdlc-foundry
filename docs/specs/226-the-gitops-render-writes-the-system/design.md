# Design — 226 The gitops render writes the system model into the cluster for the ai-ops engine

## Decisions

- **`render.py` builds the schema 2 document itself, and a test holds it equal to `cplat model show --json` (AC-226.2).** This follows the note "one of the two produces the document the other prints". The gitops repo runs `render.py` alone (pin-dev and pin-staging have only `uv` and the checkout, no `cplat`), so the renderer cannot call `cplat`, and `model.py` cannot be shipped next to it: it imports `core`, `localport` and the shape registry. `render.py` gets `model_document(...)`, a port of `model.build` plus `Model.to_dict` that reads the raw `system.yaml` after validation. It reuses the autonomy objects `autonomy_json` already computes. `scripts/cplat/model.py` stays the definition. The acceptance tests render rich fixtures and compare `model.json` with `cplat model show --json` as parsed JSON. This is the same pattern as AC-124.9 (`autonomy.json`) and `check_promote`. The port stays inside `render.py` and not in a sibling module, because `system_render.py` (cluster repo) and the release copies of `update.py` copy `render.py` alone. ADR: to be created as `rendered-model-configmap` (see the report). It extends ADR-063 decision 2: the engine may read the model from the cluster as well as `autonomy.json` from git.
- **Two values that `cplat` reads from the machine are fixed in the rendered model.** A rendered file must be the same on every machine, or `render.py --check` would fail on some of them. (1) `instances[].url` of a `.localhost` host without an `environments.<env>.url` template uses port `8088` (`DEFAULT_LOCAL_PORT`), never `LOCAL_HTTP_PORT` or the port docker reports. (2) `components[].shape` comes from a table `SHAPE_OF` in `render.py` that maps (type, lang) to a shape id, and a test keeps that table equal to `model.shape_for` over the registry. The equality of AC-226.2 is therefore defined for `cplat model show --json` run with `LOCAL_HTTP_PORT` unset and no local cluster. That is how the test suite already runs it (`conftest.no_real_docker_port`).
- **The ConfigMap has its own ApplicationSet per owning environment, `<system>-engine-<env>`, with destination namespace `ai-ops` (AC-226.1, note 2).** No existing application of an environment always exists (policies need running components and a policy other than `off`), and a component's overlay is the wrong owner for a system-wide object. `CreateNamespace=true` lets the model sync before the engine is installed.
- **Removing `engine` really deletes the ConfigMap (AC-226.3).** The generated Application carries `resources-finalizer.argocd.argoproj.io`, so when the render drops the ApplicationSet, Argo CD deletes the ConfigMap with it. In the split form (spec 201) the engine ApplicationSet is the one document of `applicationset-<env>.yaml` that does **not** get `preserveResourcesOnDeletion`. A model left behind in the cluster would keep steering the engine with a policy that git no longer holds (story 3). Deleting a ConfigMap destroys no data.
- **The owner of a shared cluster is the first environment in promotion order (AC-226.8).** Group the environments that have `engine` by `environments.<env>.cluster` (absent means one shared group). The first of each group in `dev, staging, prod` order gets the ConfigMap.
- **`model.json` is written as a YAML literal block with the existing `Literal` type.** Its header line then carries `# pragma: allowlist secret`, because detect-secrets would otherwise flag the `"secret": "<name>"` reference keys (ADR-072 pattern, values never present). The JSON has sorted keys and a 2-space indent, so each instance's `tag` sits on its own line far from the others. Two pin PRs of different components then change lines that are far apart, and git merges them without a conflict.
- **Pins re-render the model.** `pin.py` (pin-dev, pin-staging, system ship) writes the changed files under `engine/` after the pin. `cplat instance promote --to dev --version` (rollback) renders again after its pin, as the forward promotion already does. `/system:autonomy` and the `system.yaml` commands already run `render.py` (AC-226.4).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` | `SHAPE_OF`, `model_document()`, `model_json()`, engine ConfigMap, kustomization and ApplicationSet, size limit, stale `engine/` dirs, check lines naming the environment | changed |
| `templates/cluster-gitops/scripts/system_render.py` | byte copy of `render.py` (`scripts/sync-template-copies.py`) | changed |
| `templates/gitops-app/scripts/pin.py` | write the re-rendered `engine/` files after a pin; restore the overlay when the render fails | changed |
| `scripts/cplat/promote.py` | dev rollback renders after the pin and discards on failure | changed |
| `scripts/cplat/appship_joint.py` | `GENERATED` includes `applications/<s>/engine/` (conflicts there are re-rendered) | changed |
| `templates/gitops-app/devbox.json` | `validate` builds `applications/*/engine/*/` and kubeconforms its `configmap.yaml` | changed |
| `docs/autonomy.md` | how an engine reads the model from the cluster | changed |

## Contract

### Files the render writes (only for an owning environment, AC-226.1, AC-226.8)

`applications/<system>/engine/<env>/configmap.yaml`:

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: ai-ops-model
  namespace: ai-ops
  labels:
    app.kubernetes.io/part-of: <system>
    app.kubernetes.io/managed-by: gitops-app
data:
  model.json: |  # pragma: allowlist secret
    {
      "apis": [],
      ...
    }
```

- The only `data` key is `model.json`. There is no `binaryData` and no other key. The kind is always `ConfigMap` (AC-226.6).
- `model.json` is `json.dumps(model_document(...), indent=2, sort_keys=True) + "\n"` (ASCII, `ensure_ascii` default). Every owning environment gets the same text (A3).

`applications/<system>/engine/<env>/kustomization.yaml`: `{apiVersion: kustomize.config.k8s.io/v1beta1, kind: Kustomization, resources: [configmap.yaml]}`.

One more document in `applications/<system>/applicationset.yaml` per owning environment, after the backup ApplicationSets and in `ENVS` order (in the split form it also goes into `applicationset-<env>.yaml`, without `preserveResourcesOnDeletion`):

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata: {name: <system>-engine-<env>, namespace: argocd}
spec:
  generators: [{list: {elements: [{name: model}]}}]
  template:
    metadata:
      name: <system>-engine-<env>
      finalizers: [resources-finalizer.argocd.argoproj.io]
    spec:
      project: default
      source: {repoURL: <gitops repo>, targetRevision: main, path: applications/<system>/engine/<env>}
      destination: {server: <cluster_server>, namespace: ai-ops}
      syncPolicy: {automated: {prune: true, selfHeal: true}, syncOptions: [CreateNamespace=true]}
```

Owning environments: the environments whose `environments.<env>.autonomy.engine` is set. Within each group of equal `environments.<env>.cluster` (absent counts as one group), only the first in `dev, staging, prod` order owns it. A system without `engine` anywhere gets none of the above, and every other file stays byte for byte the same (AC-226.3).

### `model.json` (AC-226.2, AC-226.6)

It parses to the value of `cplat model show --json` for the same checkout after the render (schema 2, `Model.to_dict`), with the two fixed values above. Pins come from what this render writes: an instance's `tag` is the `newTag` of the overlay kustomization it writes (an existing pin, else `latest`), and a resource instance's `pinned` is the image in the addon file it writes (`cluster.yaml` or the active `cluster-g<n>.yaml`, `statefulset.yaml`, `server.yaml`, `seaweed.yaml`, read as `model._rendered_image` reads it). Secrets appear only as `name`, `kind`, `keys`, `store_key`, `overridden`, `headersSecret`, `querySecret` and resource `secret` names. No value is ever present, because `system.yaml` holds none (the renderer refuses literal secret values).

### Errors and check mode (AC-226.5, AC-226.7)

- Size: when `len(model_json.encode()) > 1000000`, `render_app` raises before anything is written. The output is the stderr line `ERROR: ai-ops-model: model.json is <n> bytes, at most 1000000 fit into a ConfigMap`, exit 1. Exactly 1,000,000 bytes is allowed.
- `--check` drift lines for the engine tree carry the environment:
  - a missing or different file: `  applications/<system>/engine/<env>/<file> (ai-ops-model of <env>)`
  - a directory that is not wanted (no `engine` there, not the owner, or a hand-made one): `  applications/<system>/engine/<env> (stale, ai-ops-model of <env>)`

  Each follows the existing header `ERROR: rendered files are out of date — run \`devbox run render\`:`, and the exit code is 1. `stale_paths` reports `engine/` per environment directory and never as the whole tree. A write-mode render removes those directories and then an empty `engine/`.

### Writers (AC-226.4)

- `pin.py <env> <component> <tag>`: after it writes `newTag`, it writes each path of `render.render_app(app_dir, render.answers())` under `app_dir/engine/` (and, as before, under the external component's overlay) whose content differs. On a `RenderError` it restores the overlay kustomization's previous text and exits 1 with `ERROR: <message>`.
- `cplat instance promote <c> --to dev --version <tag>`: `gitops.render(repo)` after `model.write_pin`. On a `PlatformError` it runs `gitops.discard_changes(repo)` and raises.

## Risks

- **Two systems with an `engine` in one cluster** (one cluster repo installing both) both render `ai-ops/ai-ops-model`, and two Argo CD applications then own one object. One ai-ops cannot serve two models through one fixed name anyway. Telling them apart belongs to #265/#268 (non-goal). It is named in `docs/autonomy.md`.
- **The port can drift from `model.py`.** Every change to `Model.to_dict` or `model.build` must change `model_document` too. The equality tests over rich fixtures (every resource type, broker, external and library components, backups, scaling, instance secrets, observability) fail on any difference. The comment at `Model.to_dict` points to `render.py`.
- **Gitops repos need the new `render.py`.** Until `/platform:update` runs there, an `engine` renders no ConfigMap and ai-ops falls back to its `AutonomyPolicy` (AC-013.2), as today.
