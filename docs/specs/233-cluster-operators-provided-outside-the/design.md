# Design — 233 Cluster operators provided outside the cluster repo

## Decisions

- **An operator has three states per cluster: rendered, absent, external.** `render.validate()` keeps `c["operators"]` as the list of *rendered* shared operators (strings, as today) and adds `c["external"]: {op: "x.y.z"}`. Per cluster, `effective_operators()` still returns the rendered operators, and a new `effective_external()` returns the external ones. Every existing reader of `operators` (the tree, `--crds`, `--effective`, the extras' reserved names, the promotion health gate, doctor's operator rows) therefore sees only rendered operators without a change. AC-233.6's "health gate counts only rendered operators" and "promoted once everything else matches" then hold with no change in `clusterpromote.py` (A1, A2, A7).
- **The pin an external version is compared with is the operator's `chart_version`**, with a leading `v` removed (cert-manager's is `v1.21.3`). An operator installed outside the repo is a Helm chart installation (k3s HelmChart), and its stated version is the chart's. The first user's versions (cloudnative-pg 0.29.1, external-secrets 2.12.0) are exactly today's `chart_version` values. cloudnative-pg's `operator_version` is 1.30.1. For a behind cluster the table is that of `.platform/releases/<x>/system_render.py`, loaded the way doctor loads it (`_expected_operators`) (AC-233.2, A3).
- **The version check runs for every external declaration of every cluster**, once per cluster and operator, not only when a system needs the operator. A declaration that falls behind is wrong on its own, and one line per cluster is quieter than one per system and environment (AC-233.2, story 4).
- **Secret store rule:** a cluster writes its ClusterSecretStore exactly when external-secrets is rendered or external there **and** its effective store is not `external: true`. With external-secrets external and no store declared, it writes the default store as today with a rendered external-secrets (A4, AC-233.3).
- **`--render-cluster` stays version 1** and gains one optional key, `store_rendered` (default: `"external-secrets" in operators`, today's rule). External operators are left out of `operators`, and an external store is passed as `store: null` (note 2).
- **Departs from note "A behind cluster is rendered by its release's kept renderer from the `--render-cluster` JSON; leaving external operators out of the list it gets, with no store when external-secrets is not rendered, may already be enough":** leaving external operators out is enough for the operator applications. It is not enough for the store, because AC-233.3/A4 want a store with an external external-secrets, and an external store must disappear while external-secrets is rendered. An earlier release's renderer ignores `store_rendered`. So `render.py` fits the store in the kept renderer's output afterwards (`fit_store()`): it adds or removes `<tree>/operators/secret-store.yaml` and its kustomization entry. It adds the current release's store documents, which match the external-secrets the owner runs, not the kept pin. The same post-render pattern carries extras (spec 227).
- **Render remembers the external state in `<tree>/external.yaml`**, a plain record and not a Kubernetes manifest. It lies outside `operators/` and `systems/`, the two folders Argo CD reads, and no kustomization lists it. It is written only when the cluster declares something external, so a repo without external declarations gets no new file (AC-233.7). Render needs it for the AC-233.5 warning, because once an operator is external the tree holds nothing else that says it was. Reading git history instead was rejected: render runs on uncommitted working trees.
- **Bootstrap checks external CRDs before it changes anything.** It checks after the identity guard and before the credential template and the operators root. A missing external CRD then stops bootstrap with "nothing was changed", which satisfies AC-233.4's "stops before applying the systems root" with the least effect (A5).
- **Existing error messages stay word for word**, because acceptance tests of specs 125 and 201 pin them exactly. One message changes: `secretStore: unknown key '<k>' (allowed: name, provider, external)`, which now lists the new key (one assertion of `tests/cplat/test_cluster_125_render.py` moves with it).
- **Switching a rendered store to external is warned about, not refused.** Argo CD prunes `<tree>/operators/secret-store.yaml`, so a store the repo rendered is deleted when the switch merges. Render prints one `WARNING:` line (contract below). No criterion asks for this line. It costs one line and keeps a silent secret outage from happening. The first user never rendered its store, so it does not see the line.
- **velero is the one operator whose application carries `resources-finalizer.argocd.argoproj.io`.** A6 keeps finalizers unchanged and lets render accept the switch. Declaring a rendered velero external would therefore cascade. The guide (t5) tells the owner to remove the finalizer first with `kubectl patch`. Today's cluster operators (note 4) carry none.
- Doctor's one-cluster path reads `cluster.yaml` itself and would treat an external entry as an unreadable file. It reads only the string entries (rendered operators) and shows no row for an external one (non-goal 2: doctor does not read external versions).
- ADR: created by plan task t5 with `cplat adr add cluster-operators-provided-outside-the-repo`. It records the three operator states and that no platform tool installs, changes or removes an external operator or store. The decision outlives this feature, because every later cluster tool has to respect it.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/cluster-gitops/scripts/render.py` | external form in `cluster.yaml` and exception files; effective external state; the tree without external operators/store; `external.yaml`; `--crds` third field; `fit_store()` for kept trees; `UNMANAGED:`/`WARNING:` lines | changed |
| `templates/cluster-gitops/scripts/check.py` | external operators count as present; version vs. pin; the external store named in the `OK:` line | changed |
| `templates/cluster-gitops/scripts/bootstrap.sh` | one CRD check per external operator, before any change | changed |
| `scripts/cplat/doctor.py` | one-cluster path ignores external entries | changed |
| `templates/cluster-gitops/cluster.yaml.jinja` | comments name the external form | changed |
| `docs/CLUSTERS.md`, ADR, changelog fragment, `plugins/cluster` | guide section, decision record, release note, version 1.8.0 | changed / new |

## Contract

### `cluster.yaml` and `clusters/<c>/cluster.yaml`

```yaml
# cluster.yaml (shared)
operators:
  - kyverno                                  # rendered (as today)
  - cloudnative-pg: {external: "0.29.1"}     # external: render writes nothing, check counts it present
secretStore:
  name: platform-secrets
  external: true                             # optional; only `true`; no `provider` beside it

# clusters/home/cluster.yaml (exception)
operators:
  cloudnative-pg: {external: "0.29.1"}       # true | false | {external: "x.y.z"}
  external-secrets: {external: "2.12.0"}
secretStore: {name: platform-secrets, external: true}
```

- A shared entry is a string (rendered) or a mapping with exactly one key, the operator, whose value is a mapping (external form). Any other entry keeps today's message `operators must be a list of operator names`.
- An exception value is `true`, `false` or a mapping (external form). Any other value keeps today's message `operators must map operator names to true or false`.
- The shared state of an operator is `true` (rendered), `false` (absent) or `external <v>`. An exception equal to it fails. An external exception with another version than an external shared entry is allowed.

Render errors: one line `ERROR: <file>: <message>` on stderr, exit 1, no file written. `<file>` is `cluster.yaml` or `clusters/<c>/cluster.yaml`. In a shared entry `<where>` is `operators`; in an exception it is `operators.<op>`.

| Case | Message |
|---|---|
| operator not in the versions table | shared: `operators: '<op>' is not an operator (allowed: <sorted list>)`; exception: `operators.<op>: '<op>' is not an operator (allowed: <sorted list>)` (today's) |
| version not `\d+\.\d+\.\d+` as a YAML string (a bare number included) | `operators.<op>.external: '<value>' must be a version x.y.z in quotes, e.g. "1.2.3"` (`<value>` is `str()` of the YAML value) |
| inner mapping holds another key | `operators.<op>: unknown key '<k>' (allowed: external)` |
| inner mapping without `external` | `operators.<op>: external is required ({external: "<x.y.z>"})` |
| operator twice in the shared list (any form) | `operators: '<op>' is listed twice` (today's) |
| exception repeats an external shared entry | `operators.<op>: external <v> is the shared value (cluster.yaml operators); remove it` |
| exception `true`/`false` repeats the shared state | `operators.<op>: true is the shared value (cluster.yaml operators); remove it` / `... false ...` (today's) |
| `secretStore.external` not `true` | `secretStore.external must be true or left out` |
| external store with `provider` | `secretStore: an external store has no provider (it exists outside this repo); remove provider` |
| store name not a lowercase DNS name | `secretStore.name: '<name>' must be a lowercase DNS name` (today's) |
| store without external-secrets rendered or external | shared: `secretStore needs external-secrets in operators`; exception: `secretStore needs external-secrets installed on cluster <c>` (today's; an external entry counts as present) |
| unknown store key | `secretStore: unknown key '<k>' (allowed: name, provider, external)` (changed) |

Checks run in this order: shape → unknown operator → inner keys → version → twice → repeat. The first problem fails.

### Rendered tree

For a cluster with external operator `<op>`: no `<tree>/operators/<op>.yaml` and no kustomization entry for it. With an external store: no `<tree>/operators/secret-store.yaml`. The secret store's namespace, RBAC and `ClusterSecretStore` documents all live in that one file. A tree with no operator file left gets `<tree>/operators/.gitkeep`, as today.

`<tree>/external.yaml`, only when the cluster has at least one external operator or an external store:

```yaml
# Written by scripts/render.py (spec 233): what this cluster gets from outside this repo. Argo CD does not read this file.
operators:              # left out when no operator is external
  cloudnative-pg: 0.29.1
secretStore: platform-secrets   # left out when the store is not external
```

The file is dumped with `system_render.dump`, and the operators keep the order of the effective list.

### Output lines (stdout)

Render (plain) and check print these `EXCEPTION:` lines in this order: first one per shared external declaration, then each cluster's exceptions as today.

- Shared external operator: `EXCEPTION: operators.<op>: external <v> (cluster.yaml)`
- Shared external store: `EXCEPTION: secretStore: <name>, external (cluster.yaml)`
- Exception external: `EXCEPTION: cluster <c>: operators.<op>: external <v> (shared: <shared>)`. `<shared>` is `true`, `false` or `external <v'>`.
- An exception `true`/`false` keeps today's text. When the shared state is external, the parenthesis reads `(shared: external <v>)`. Example: `cluster <c>: operator <op>: not installed (shared: external <v>)`.
- An exception store keeps today's line. `store_text()` of an external store is `name <name>, external`.

Plain render only, after the `EXCEPTION:`, `BEHIND:` and `MOVED:` lines and before the extras lines. All three are computed before `write()`:

- `UNMANAGED: <c> operator-<op>: its resources stay in the cluster, now provided outside this repo`. Printed when `<tree>/operators/<op>.yaml` is on disk, the new files lack it and `<op>` is external on `<c>` (AC-233.5).
- `WARNING: <c>: operator-<op> will be installed by Argo CD; remove the installation outside this repo first (see the cluster guide)`. Printed when the on-disk `<tree>/external.yaml` lists `<op>` and the new files hold `<tree>/operators/<op>.yaml`. Exit 0 (AC-233.5).
- `WARNING: <c>: secret store <name> was rendered by this repo; Argo CD deletes it when this merges, create the outside store first (see the cluster guide)`. Printed when `<tree>/operators/secret-store.yaml` is on disk and the cluster's store is now external.

Check, after the `EXCEPTION:`/`BEHIND:` lines and the extras lines, once per cluster and external operator in effective order:

- stated == pin: nothing.
- only the patch differs: `WARNING: cluster <c>: operator <op> runs <stated> outside this repo, the platform pins <pin>`. Exit not affected.
- major or minor differs, or the cluster's release has no pin for `<op>` (`<pin>` = `none`): the same text as `ERROR: ...`. It counts as one problem (`FAILED: <n> problem(s)`, exit 1), also in a repo with no systems.
- The cluster's versions table cannot be read (missing or broken `.platform/releases/<x>/system_render.py`): `ERROR: cluster <c>: the versions table of platform <x> is unreadable (.platform/releases/<x>/system_render.py)`. It counts as one problem.

`<c>` is the cluster name: `c["cluster"]` in a repo without `clusters`.

Systems check: an operator external on the cluster that runs an environment counts as present, so no `needs <op>, which cluster <c> does not install` / `... cluster.yaml does not list in operators` error appears. A system with an environment that needs external-secrets on a cluster whose store is external gets a suffix on its `OK:` line, one entry per such cluster in cluster order:
`OK: <system> <repo> needs: <ops>; reads secrets from <store> on <c> (outside this repo)[, <store2> on <c2> (outside this repo)]`.
Without an external store the `OK:` line is unchanged (AC-233.7).

### `render.py --crds [<cluster>]`

Unchanged lines `<op> <crd>` for the rendered operators, in order. Then one line `<op> <crd> external` per external operator with a CRD. An operator whose `crd` is `None` prints nothing, as today.

### `render.py --effective`

Each cluster entry gains `"external": {"<op>": "<v>", ...}` (`{}` when none). `"store"` gains `"external": <bool>`, and an external store has `"provider": null`. `"operators"` stays the list of rendered operators. The top level gains `"external_lines": ["operators.<op>: external <v> (cluster.yaml)", ...]` (`[]` when none). Render and check print these lines with the `EXCEPTION: ` prefix before the per-cluster lines.

### `render.py --render-cluster` (version 1)

Adds the optional key `"store_rendered": bool`, default `"external-secrets" in operators`. `render_cluster` writes `operators/secret-store.yaml` exactly when it is true. `render_files()` sends `operators` = the rendered operators, `store` = the effective store or `null` when it is external, and `store_rendered` = (external-secrets rendered or external) and the store is not external. After `run_kept`, `fit_store(files, tree, store_rendered, store)` makes the kept tree agree with `store_rendered`. Then `external.yaml` is added, then `with_extras` runs.

### `bootstrap.sh`

After the identity guard, and before the credential template and `operators-root.yaml`, bootstrap reads `render.py --crds <cluster>` once. For each line with a third field `external` it runs one `kubectl get crd <crd>`, with no wait:

- found: `Found the CRD <crd> (operator <op>, installed outside this repo)`
- missing: on stderr, `ERROR: operator <op> is installed outside this repo, but its CRD <crd> is missing in <ctx>; install it there (or declare it rendered in cluster.yaml) and run bootstrap again. Nothing was changed.` Exit 1.

The wait loop for rendered operators skips lines with the third field and is otherwise unchanged (AC-201.6). Bootstrap applies, patches and deletes nothing else.

## Data

No new state beyond `<tree>/external.yaml`. The external declarations live only in the hand-edited `cluster.yaml` and `clusters/<c>/cluster.yaml`. `/platform:update` (`_skip_if_exists: clusters/**`, `cluster.yaml`) and `/cluster:promote`, which writes only `clusters/<c>/release.yaml` and renders, never write them (AC-233.6).
