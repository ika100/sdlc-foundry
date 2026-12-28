# Design — 249 The cluster repo declares gateway, secret store, pull secret

## Decisions

- **`gateway` and `pullSecret` are shared settings like `secretStore`** (A1, AC-249.1). They sit in `cluster.yaml` next to `secretStore`, and a cluster's exception file may replace them (never remove them), as it may replace the store (AC-201.2). Without the keys, the effective values are today's defaults: gateway `kube-system/traefik-gateway`, no pull secret (A2).
- **The gateway renders nothing Argo CD applies.** The cluster does not own the Gateway, which is a cluster prerequisite outside the repo. A declared gateway (shared or exception) is recorded in `<tree>/external.yaml` as `gateway: <ns>/<name>`. That is the spec 233 record of "what this cluster gets from outside this repo", so it appears the same in each cluster's tree (AC-249.1). With no `gateway` key nothing is written, so AC-249.8 holds byte for byte. The record's header comment stays as it is, because changing it would change existing `external.yaml` files.
- **System namespaces are selected by a label the system render sets** (spec notes 1 and 2). Every Argo CD Application the gitops-app render writes with `CreateNamespace=true` for an environment namespace now carries `syncPolicy.managedNamespaceMetadata.labels: {app.kubernetes.io/managed-by: gitops-app}`. These are the component, addons, addons-config and policies ApplicationSet templates, and the helm external `application.yaml`. The backup (velero) and engine (ai-ops) sets are left out, because those namespaces are not an environment's. The label is the existing `managed-by` convention. `part-of` is left out, because two systems may share an external namespace and their labels would fight. To cover kustomize external components whose namespace comes from `external.envNamespace`/`external.namespace`, the component ApplicationSet's list elements become `{name, namespace}` and the template's destination becomes `"{{namespace}}"`. The namespace is the resolved external namespace for such a component and `<system>-<env>` for every other one. The cluster render still never reads a system repo. ADR: ADR-158 (`docs/adr/158-pull-secrets-follow-a-namespace-label.md`).
- **The pull secret is one `ClusterExternalSecret` per cluster, plus a small reconciler** (AC-249.5). External Secrets writes the Secret into every labelled namespace. It cannot attach the Secret to pods, though, and today's pods use the namespace's `default` ServiceAccount, which `cluster-up` patches by hand. So the cluster tree also runs a stdlib-Python reconciler on the image the platform already pins (`CREDENTIALS_IMAGE`): a Sync hook Job and a CronJob that runs every minute. Each run does three things:
  1. It adds `<name>` to `imagePullSecrets` of `default` in each labelled namespace that holds the platform's Secret.
  2. It deletes the pods there that wait in `ErrImagePull`/`ImagePullBackOff` for an image on `<registry>`, lack `<name>` and have a controller owner. Their controller re-creates them with the secret, which closes the race between namespace creation and the first pod.
  3. It marks conflicts (next decision).

  Removing `pullSecret` removes the whole file. Argo CD then prunes the `ClusterExternalSecret`, its ExternalSecrets and their owned Secrets through owner references. A leftover `imagePullSecrets` entry naming a missing Secret is harmless, and no pod is touched.
- **A hand-made Secret is never selected, so it can never be adopted** (A7, AC-249.6). Before the `ClusterExternalSecret` applies (wave 3), the reconciler runs as a Sync hook Job (wave 2). It labels each namespace that holds a Secret `<name>` without the platform's marker label `cluster-gitops/pull-secret=conflict`, and annotates it with the reason. The `ClusterExternalSecret` selects `managed-by=gitops-app` together with `cluster-gitops/pull-secret DoesNotExist`. This holds whatever External Secrets does with an existing Secret. Once the person deletes the hand-made Secret, the next run removes the label, and the platform's Secret follows within about two minutes.
- **"The sync status names the namespace and the conflict" is the namespace's conflict annotation plus the reconciler's `CONFLICT:` log line.** Both read `Secret <name> in <ns> was not made by the platform; delete it so that the platform's Secret takes its place`. `/platform:doctor` does not rely on them. It compares Secrets with their marker label itself, reading only metadata.
- **The `.dockerconfigjson` carries only `auths.<registry>.auth`** (base64 of `username:token`, built by the External Secrets template) and no `password` field. A docker config with `auth` alone is valid, and it keeps detect-secrets' keyword rule quiet in every cluster repo's `secrets-scan`. The store entry holds `username` and `token` (A4).
- **The pull-secret manifests live in a new module, `templates/cluster-gitops/scripts/pull_secret.py`, and `render_files` adds them after the tree is rendered**, as `with_extras` does. Kept renderers (spec 201) therefore stay on the `--render-cluster` v1 interface, and a later cluster on an earlier release still gets the pull secret. `render.py` imports the module only inside `render_files`, never at module level. `/platform:update` copies only `render.py` and `system_render.py` into `.platform/releases/<x>/`, so this release's `render.py`, once it is kept, must still run `--render-cluster` without the module.
- **`pullSecret` without External Secrets fails in `validate`** (AC-249.4), as `secretStore` without it does today. `devbox run check` validates first, so it prints the one line and exits 1. The render fails the same way, which keeps a broken tree from ever being written.
- **The check compares only what an environment uses** (A5, A6, A10). The gateway is compared for an environment where a non-external component renders an HTTPRoute (`system_render.httproute(...)` is truthy). The store is compared for an environment that needs `external-secrets` (`check.needs`) when the system's store kind is `ClusterSecretStore`. The system's value is its key, or `DEFAULT_GATEWAY`/`DEFAULT_STORE` when the key is absent.
- **`cluster-up` writes the pull token only into the default local store** (A9, AC-249.7). That is the Kubernetes provider over `secrets-store`, the store the render writes when `secretStore` has no `provider` and is not `external` (AC-125.4, spec note 5). It no longer creates namespaces or `ghcr-pull`, and no longer patches ServiceAccounts. The token reaches `kubectl` through a process substitution (`--from-file=token=<(...)`), so it never appears in an argument list or in the output.
- **`/cluster:new` always writes `gateway`** (from `--gateway`, default `kube-system/traefik-gateway`) and writes `pullSecret: {key, registry}` only with `--pull-secret` (A8). It leaves out `name`, so the default `ghcr-pull` applies, and a comment names that default. `--pull-registry` without `--pull-secret` fails too, because a registry with no secret would be dropped silently.
- **BREAKING is a fragment kind.** The release tooling knows only `added|changed|fixed`, and `docs/CHANGELOG.md` is never edited by hand (ADR-078). So `<id>-<slug>.breaking.md` becomes a fourth kind that the release assembles as `### BREAKING`, placed before Added. Spec 247 (approved, not built) needs the same thing for AC-247.11. Whichever spec builds first adds it, and the other reuses it.
- **Spec 247 hand-offs (spec note 3), recorded here for its build, not edited:** the cluster repo that `/system:new` creates should pass `--pull-secret <key>` with `external-secrets`, and the migration's guide text should point to the AC-249.6 replacement of hand-made pull secrets (docs/CLUSTERS.md, "Replace a hand-made pull secret").

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/cluster-gitops/scripts/pull_secret.py` | the pull-secret manifests and the reconciler script | new (t1) |
| `templates/gitops-app/scripts/render.py` (+ the byte-identical copy `templates/cluster-gitops/scripts/system_render.py`) | namespace label through `managedNamespaceMetadata`; `{name, namespace}` elements | changed (t2) |
| `templates/cluster-gitops/scripts/render.py` | `gateway`, `pullSecret` (shared and exception), validation, effective data, EXCEPTION lines, `external.yaml` gateway, pull-secret files | changed (t3) |
| `templates/cluster-gitops/scripts/check.py` | gateway and store comparison per environment | changed (t4) |
| `templates/cluster-gitops/scripts/cluster-up.sh` | no hand-made pull secret; local store entry | changed (t5) |
| `scripts/cplat/clusterrepo.py`, `templates/cluster-gitops/{copier.yml,cluster.yaml.jinja,CLAUDE.md.jinja,README.md.jinja}`, `plugins/cluster/**` | `--gateway`, `--pull-secret`, `--pull-registry` | changed (t6) |
| `scripts/cplat/doctor.py` | pull-secret rows per cluster | changed (t7) |
| `tests/e2e/clusters.sh` | the pull secret on real clusters with Argo CD | changed (t8) |
| `scripts/cplat/platrelease_changelog.py`, `scripts/cplat/house_rules.py`, `docs/changelog.d/README.md` | `breaking` fragment kind | changed (t9) |
| `docs/CLUSTERS.md`, changelog fragment | guide, release note | changed / new (t10) |

## Contract

### 1. `cluster.yaml` and exception files (AC-249.1, AC-249.4, AC-249.8)

```yaml
cluster: home
owner: acme
server: https://kubernetes.default.svc
org: acme
operators: [external-secrets]
secretStore: {name: platform-secrets}
gateway: {name: traefik-gateway, namespace: kube-system}      # optional; default as shown
pullSecret: {key: ghcr-read, registry: ghcr.io, name: ghcr-pull}   # optional; key required, registry default ghcr.io, name default ghcr-pull
clusters: [local, home]
systems: {}
```

`clusters/<c>/cluster.yaml` may also hold `gateway` and `pullSecret`, in the same shape. `null` means no exception.

Order of `KEYS`: `cluster, owner, server, org, operators, secretStore, gateway, pullSecret, clusters, systems`. Order of `EXCEPTION_KEYS`: `operators, secretStore, server, gateway, pullSecret`.

Validation (`ERROR: <file>: <message>`, exit 1, nothing written). Each check runs right after `secretStore` is validated, in this order:

| Case | `<message>` |
|---|---|
| unknown top-level key | `unknown key '<k>' (allowed: cluster, owner, server, org, operators, secretStore, gateway, pullSecret, clusters, systems)` |
| `gateway` not a mapping | `gateway must be a mapping {name, namespace}` |
| other sub-key | `gateway: unknown key '<k>' (allowed: name, namespace)` |
| `gateway.name` not a string of at most 253 characters matching `SUBDOMAIN` | `gateway.name: '<v>' must be a lowercase DNS name` |
| `gateway.namespace` not at most 63 characters matching `LABEL` | `gateway.namespace: '<v>' must be a lowercase DNS label of at most 63 characters` |
| `pullSecret` not a mapping | `pullSecret must be a mapping {key, registry, name}` |
| other sub-key | `pullSecret: unknown key '<k>' (allowed: key, registry, name)` |
| no `key` | `pullSecret.key is required: the secret store entry that holds username and token` |
| `key` not a non-empty string | `pullSecret.key must be a non-empty string` |
| `registry` not `SUBDOMAIN` with an optional `:<port>` | `pullSecret.registry: '<v>' must be a registry host, e.g. ghcr.io` |
| `name` not a `SUBDOMAIN` of at most 253 characters | `pullSecret.name: '<v>' must be a lowercase DNS name` |
| shared `pullSecret`, `external-secrets` neither listed nor external | `pullSecret needs external-secrets on cluster <cluster>: list it in operators (or as {external: "<x.y.z>"})` |
| exception file: a key outside the list | `'<k>' is not a shared setting a cluster can override (allowed: operators, secretStore, server, gateway, pullSecret)` |
| exception file: `gateway`/`pullSecret` bad | the messages above, with file `clusters/<c>/cluster.yaml` |
| effective `pullSecret` on a cluster where `external-secrets` is not effective | `pullSecret needs external-secrets installed on cluster <c>: list it in operators (or as {external: "<x.y.z>"})`, file `clusters/<c>/cluster.yaml` |

`validate()` returns `c["gateway"]` (`{"name", "namespace", "declared": bool}`) and `c["pull"]` (`{"key","registry","name"}` or `None`). The exception dict gains `"gateway"` and `"pull"`, both `None` when absent.

### 2. Effective data and lines (AC-249.1)

`effective()` adds two fields to each cluster: `"gateway": {"name", "namespace"}` (the exception, else the shared value, else the default) and `"pull": {"entry", "registry", "name"} | null` (renamed from `pull_secret`/`key` so no printed field carries a sensitive name; CodeQL clear-text-logging alerts) (the exception, else the shared value). After the existing EXCEPTION lines of a cluster, in this order:

- `cluster <c>: gateway: <ns>/<name> (shared: <ns>/<name>)`
- `cluster <c>: pullSecret: key <k>, registry <r>, name <n> (shared: key <k>, registry <r>, name <n> | none)`

`<tree>/external.yaml` gains `gateway: <ns>/<name>` (after `operators`, before `secretStore`) when the cluster's gateway was declared, in `cluster.yaml` or in its exception file. `external_record` writes the file when any of the three keys is present. Its header comment is unchanged.

No new flag: `cluster-up.sh` reads the pull secret from `render.py --effective` with `jq`: `.clusters[] | select(.name==$c) | .pull.entry`, `.pull.name` and `.store.provider` (`kubernetes` for the default local store, `null` for an external one, else the provider's key). A cluster name that is not listed fails with `unknown cluster` and exit 2. (A `--pull-secret <cluster>` flag was dropped: CodeQL flagged its output as clear-text logging.)

### 3. Rendered pull-secret files (AC-249.5, AC-249.6)

With an effective `pull_secret`, the tree gains `<tree>/operators/pull-secret.yaml`. `<tree>/kustomization.yaml` lists `operators/pull-secret.yaml` right after the last `operators/` entry, and `<tree>/operators/.gitkeep` is dropped. Without `pull_secret`, nothing changes.

`pull_secret.py`:

```python
NAMESPACE = "platform-pull-secret"
SELECT = {"app.kubernetes.io/managed-by": "gitops-app"}           # the label of system namespaces
MARKER = {"app.kubernetes.io/managed-by": "cluster-gitops", "app.kubernetes.io/component": "pull-secret"}   # on the platform's Secret
CONFLICT_LABEL = "cluster-gitops/pull-secret"                      # value "conflict"
CONFLICT_ANNOTATION = "cluster-gitops/pull-secret-conflict"
SCRIPT: str                                                        # reconcile.py, stdlib only
def manifests(pull: dict, store: str, image: str) -> list[dict]   # pull = {key, registry, name}; store = the ClusterSecretStore name
```

`manifests()` returns these documents, in order. Each carries `argocd.argoproj.io/sync-wave`, shown as w1, w2 and w3.

1. `Namespace platform-pull-secret` (w1).
2. `ServiceAccount pull-secret` (w1).
3. `ClusterRole pull-secret` (w1), with these rules: `namespaces` get, list, patch; `serviceaccounts` get, patch; `secrets` get, list; `pods` list, delete. All in the core group.
4. `ClusterRoleBinding pull-secret` (w1).
5. `ConfigMap pull-secret` (w1), with data `reconcile.py: <SCRIPT>`, `NAME: <name>` and `REGISTRY: <registry>`.
6. `Job pull-secret-sync` (w2), annotated `argocd.argoproj.io/hook: Sync` and `argocd.argoproj.io/hook-delete-policy: BeforeHookCreation,HookSucceeded`. Its pod spec is the shared pod spec below.
7. `ClusterExternalSecret platform-pull-secret` (`external-secrets.io/v1`, w3, also `argocd.argoproj.io/sync-options: SkipDryRunOnMissingResource=true`):

```yaml
spec:
  externalSecretName: <name>
  refreshTime: 1m
  namespaceSelectors:
    - matchLabels: {app.kubernetes.io/managed-by: gitops-app}
      matchExpressions: [{key: cluster-gitops/pull-secret, operator: DoesNotExist}]
  externalSecretSpec:
    refreshInterval: 1h
    secretStoreRef: {kind: ClusterSecretStore, name: <store>}
    target:
      name: <name>
      creationPolicy: Owner
      deletionPolicy: Delete
      template:
        type: kubernetes.io/dockerconfigjson
        metadata: {labels: {app.kubernetes.io/managed-by: cluster-gitops, app.kubernetes.io/component: pull-secret}}
        data:
          .dockerconfigjson: '{"auths":{"<registry>":{"auth":"{{ printf "%s:%s" .username .token | b64enc }}"}}}'
    data:
      - {secretKey: username, remoteRef: {key: <key>, property: username}}
      - {secretKey: token, remoteRef: {key: <key>, property: token}}
```

8. `CronJob pull-secret` (w3): `schedule: "* * * * *"`, `concurrencyPolicy: Forbid`, `successfulJobsHistoryLimit: 1`, `failedJobsHistoryLimit: 1`, and the shared pod spec.

The shared pod spec: `serviceAccountName: pull-secret`, `restartPolicy: Never`, `backoffLimit: 1`, and one container `reconcile` with `image: <CREDENTIALS_IMAGE>` and `command: [python3, /reconcile/reconcile.py]`. It reads `NAME` and `REGISTRY` from the ConfigMap, mounts the ConfigMap read-only at `/reconcile`, and uses the security context of the credentials Job (non-root 65534, read-only root filesystem, all capabilities dropped, RuntimeDefault seccomp). Its resources are requests `10m`/`32Mi` and limit `64Mi`.

`SCRIPT` exposes `reconcile(api, name: str, registry: str) -> list[str]` (the lines it prints), and `main()` builds `api` from the in-cluster ServiceAccount token over `urllib`. `api` offers `list(path, selector=None)`, `get(path)` (None on 404), `patch(path, body, merge=True)` and `delete(path)`. Secrets are read as metadata only: a list asks `Accept: application/json;as=PartialObjectMetadataList;g=meta.k8s.io;v=v1`, a single Secret `as=PartialObjectMetadata;g=meta.k8s.io;v=v1` (the API server answers 406 to a List type on a single read). The script never reads or prints a Secret's data. For each namespace matching `SELECT`, in name order:

```
s = secret <name> in ns (metadata)
ours = s is not None and s.labels ⊇ MARKER
if s and not ours:  ensure label CONFLICT_LABEL=conflict and annotation CONFLICT_ANNOTATION=<reason>;  print "CONFLICT: <ns>: <reason>"; continue
if not s and ns has CONFLICT_LABEL:  remove the label and the annotation;  print "CLEARED: <ns>"
if ours:
    sa default: if <name> not in imagePullSecrets -> strategic merge patch adding {name: <name>} (keep the others);  print "ATTACHED: <ns>"
    for pod in pods(ns): waiting reason in {ErrImagePull, ImagePullBackOff} on a container whose image starts with "<registry>/",
        <name> not in pod.spec.imagePullSecrets, an ownerReference with controller: true -> delete;  print "RECREATED: <ns>/<pod>"
```

`<reason>` = `Secret <name> in <ns> was not made by the platform; delete it so that the platform's Secret takes its place`. An API error on one namespace prints `ERROR: <ns>: <status> <reason>` and the run goes on with the next one. The exit code is 1 when any error occurred. The script prints no other output.

### 4. `devbox run check` (AC-249.3, AC-249.4, AC-249.8)

`check_system` adds these lines, per system and environment `<env>` (ENVS order) that runs on cluster `<c>`, right after that environment's operator lines:

- When a non-external component that runs in `<env>` renders an HTTPRoute, and the system's gateway (`cfg["gateway"] or DEFAULT_GATEWAY`) differs from `<c>`'s effective gateway: `ERROR: <system> (<env>): gateway <ns>/<name>, cluster <c> declares <ns>/<name>; set gateway: {name: <name>, namespace: <ns>} in <repo>`. The values are the system's first, then the cluster's, and the fix names the cluster's.
- When `external-secrets` is in `needs(system)[<env>]`, the system's store kind (`secretStore.kind`, default `ClusterSecretStore`) is `ClusterSecretStore`, the cluster has a store, and the names differ: `ERROR: <system> (<env>): secretStore <name>, cluster <c> declares <name>; set secretStore: {name: <name>, kind: ClusterSecretStore} in <repo>`.

Each line counts as one problem. `<c>` is the assigned cluster, else the first listed one, else `cluster`. AC-249.4 is the `validate` error of §1, which `check.py` prints as `ERROR: cluster.yaml: pullSecret needs external-secrets on cluster <c>: ...` and then exits 1.

### 5. `devbox run cluster-up` (AC-249.7)

`devbox run cluster-up` keeps its steps from spec 201 §5, with these changes:

- The namespace, `ghcr-pull` and ServiceAccount loop is removed.
- After `local-cluster.sh up` and before the bootstrap, it reads the entry, Secret name and store provider from `render.py --effective` with `jq` (`.clusters[] | select(.name==$c) | .pull.entry`, `.pull.name` and `.store.provider`). Then:
  - No pull secret: it prints `No pull secret: private images need pullSecret in cluster.yaml (pullSecret: {key: <store entry>}); see docs/CLUSTERS.md`.
  - `store = kubernetes`: it runs `k create namespace secrets-store --dry-run=client -o yaml | k apply -f -`, then `k -n secrets-store create secret generic "$key" --from-literal=username="$org" --from-file=token=<(printf %s "$pull_token") --dry-run=client -o yaml | k apply -f - >/dev/null`, then prints `Pull secret: wrote your token (PULL_TOKEN, default gh auth token) into the local secret store entry $key; Argo CD syncs $pname into every system namespace`.
  - Any other store: it prints `Pull secret: store a read:packages token in the secret store under $key (username, token); cluster-up writes only the default local store`.

### 6. `/cluster:new` (AC-249.2)

`cplat cluster new <name> [--gateway NS/NAME] [--pull-secret KEY] [--pull-registry HOST] ...`. All errors are `PlatformError` raised in `_properties`, before any repo exists:

- `--gateway '<v>' must be <namespace>/<name> with lowercase DNS names` (the namespace must match `LABEL` with at most 63 characters, the name `STORE_RE` with at most 253);
- `--pull-secret needs external-secrets in --operators`;
- `--pull-secret '<v>' must be a non-empty store entry name` (empty or whitespace);
- `--pull-registry '<v>' must be a registry host, e.g. ghcr.io`;
- `--pull-registry needs --pull-secret`.

Copier answers: `gateway` (str, default `kube-system/traefik-gateway`), `pull_secret` (str, default empty) and `pull_registry` (str, default `ghcr.io`). `cplat` always passes `gateway=<value>`, and passes `pull_secret`/`pull_registry` only with `--pull-secret`. `cluster.yaml.jinja` writes:

```yaml
# The Gateway the systems' routes attach to (a cluster prerequisite; devbox run check compares every system with it).
gateway: {name: traefik-gateway, namespace: kube-system}
# The credential every system namespace gets for pulling private images (needs external-secrets): the secret store entry
# <key> holds username and token (a token with only read:packages). name defaults to ghcr-pull.
pullSecret: {key: ghcr-read, registry: ghcr.io}
```

Without `pull_secret`, the `pullSecret` line is a comment.

### 7. `/platform:doctor` in a cluster repo (AC-249.6)

For each cluster with an effective `pull_secret` (for a repo without `clusters`, read through the repo's `render.py` `effective()`), after its system rows, doctor makes two kubectl calls in the cluster's context:

- `kubectl get namespaces -l app.kubernetes.io/managed-by=gitops-app -o jsonpath={.items[*].metadata.name}`
- `kubectl get secrets -A --field-selector metadata.name=<name> -o jsonpath={range .items[*]}{.metadata.namespace}{" "}{.metadata.labels.app\.kubernetes\.io/managed-by}{"\n"}{end}`

Rows. The ` (<c>)` suffix appears only with `clusters`.

- One WARN row per labelled namespace whose Secret `<name>` is not `managed-by=cluster-gitops`, named `pull secret <ns> (<c>)`, with the text `Secret <name> in <ns> was made by hand, not by the platform; the platform leaves it alone` and the fix `kubectl --context <ctx> -n <ns> delete secret <name> (the platform's Secret replaces it within two minutes; running pods keep running)`.
- Otherwise one OK row, `pull secret (<c>)`, with the text `<name> for <registry> in <n> of <m> system namespace(s)`.

A kubectl failure gives a WARN `pull secret (<c>)` row, `cannot read namespaces or secrets in the context <ctx>`. Doctor reads no Secret data.

### 8. `breaking` fragments (AC-249.9)

`FRAGMENT_NAME` accepts `(breaking|added|changed|fixed)`. `parse_fragment` maps `breaking` to the section title `BREAKING`. `SECTIONS = ("BREAKING", "Added", "Changed", "Fixed")`, and `FORM` reads `<id>-<slug>.<breaking|added|changed|fixed>.md`. The `house_rules` hint and `docs/changelog.d/README.md` name the fourth kind. A `breaking` fragment needs no cause line.

### 9. End-to-end (`tests/e2e/clusters.sh`; AC-249.5, AC-249.6)

The run gains these steps, on cluster `one`:

- Cluster `one` lists `external-secrets`, through its exception file `operators: {external-secrets: true}`, and `clusters/one/cluster.yaml` declares `pullSecret: {key: e2e-pull, registry: ghcr.io}`. `cluster-up one` runs with `PULL_TOKEN=e2e-dummy-token`.
- Before `cluster-up one` bootstraps, the script creates namespace `todo-staging` holding a hand-made `docker-registry` Secret `ghcr-pull`, and records its `resourceVersion`.
- Within 10 minutes:
  - `todo-dev` carries `app.kubernetes.io/managed-by=gitops-app`.
  - It holds `ghcr-pull` of type `kubernetes.io/dockerconfigjson`, with the marker labels and an `auths` key `ghcr.io`. The script decodes it and never prints it.
  - `default` in `todo-dev` lists `ghcr-pull` in `imagePullSecrets`.
  - `todo-staging`'s Secret has the same `resourceVersion` and no marker labels, and the namespace has `cluster-gitops/pull-secret=conflict`.
  - Cluster `two` has no `platform-pull-secret` namespace.
- Removal: the script drops `pullSecret`, renders and pushes. Within 5 minutes `ghcr-pull` is gone from `todo-dev`, while `todo-staging`'s Secret is unchanged and the `api` pod in `todo-dev` keeps its UID.

## Risks

- **`managedNamespaceMetadata` from several Applications on one namespace.** Every writer sets the same single label, so their server-side applies agree. Argo CD applies the metadata to a namespace that already exists (adoption), which covers namespaces made by an earlier `cluster-up`. t8 proves the label on a real cluster.
- **External Secrets with an existing unmanaged Secret.** The design does not depend on what it does: such namespaces are never selected (§3). t8 proves that a hand-made Secret keeps its data and gets the conflict label.
- **Changed system render.** Every system's `applicationset.yaml` changes once, when its repo takes this release: `{name, namespace}` elements and `managedNamespaceMetadata`. t2 regenerates the 228 golden (`tests/cplat/zz_gen228.json`). The upgrade check (`scripts/upgrade-render-check.py`) compares workload objects. If it flags these ApplicationSet fields anyway, t2 accepts them there as an expected 6.0 difference.
- **Private image pull on a real registry** is not run in CI, which has no GHCR token. t8 proves the Secret's type, its `auths.<registry>` key (decoded in the script, never printed) and the ServiceAccount attachment. Pulling with it is the kubelet's documented behaviour.
- **Parallel specs.** Spec 247 will edit `check.py`, `cluster-up.sh`, `clusterrepo.py` and the changelog tooling. Spec 248 renames gitops-app. Keep hunks local.
