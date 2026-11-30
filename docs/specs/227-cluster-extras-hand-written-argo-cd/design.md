# Design — 227 Cluster extras (hand-written Argo CD applications) in a cluster repo

## Decisions

- **Extras are carried by a post-render step, not by `render_cluster`.** `render.py` renders each cluster's tree as today (current release: `render_cluster`; behind cluster: the kept renderer through `--render-cluster` version 1, unchanged), then one function `with_extras()` adds that cluster's extras to the result. The kept-renderer protocol stays version 1, a behind cluster gets its extras from the current release (note "A cluster behind the first ..."), and a frozen cluster's tree is the same whether the current or the kept renderer drew it, so `/platform:update`'s release-again comparison (design 6 of spec 201) still works (AC-227.2).
- **One extras root per cluster, `platform-extras`, lives in `<tree>/operators/platform-extras.yaml`.** `platform-operators`, which every bootstrapped cluster already runs, syncs that folder, so an existing cluster picks the root up from git without a new bootstrap (AC-227.2). It syncs `<tree>/extras` with `prune: true, selfHeal: true, allowEmpty: true` and carries no finalizer. Extras may not carry the resources finalizer either (AC-227.3), so a pruned extra loses only its `Application` object (AC-227.5).
- **The root is sticky.** `platform-extras` is rendered for a cluster when its extras directory exists **or** its rendered tree already holds `operators/platform-extras.yaml`. Removing the last extra (git then drops the empty directory) keeps the root with an empty `extras/` (`.gitkeep`), so the root prunes the last `Application` and is not pruned itself. If the root were pruned, its children would stay and keep syncing, unmanaged (option A5 rejected). A repo that never had extras gets no root and no new file.
- **Only the files directly in an extras directory are copied**, byte for byte, to `<tree>/extras/<file>`. Subfolders stay where they are. An extra that takes manifests or values from the repo points at their hand-edited path (`clusters/<c>/extras/<sub>` or `extras/<sub>`). So Argo CD syncs the one copy the person edits, and render never doubles files (A2: subfolders are carried as they are, and only their YAML is checked).
- **Extras problems are collected, not first-fail.** `cluster.yaml` problems stay one `ClusterError` line, as today. Extras are checked only when `cluster.yaml` is valid. The check reports every problem of every cluster, one line each, and render writes nothing (AC-227.3).
- **`EXTRAS:` lines appear only in a repo that has extras.** A repo where no cluster has an extras directory or a rendered extras root prints nothing new. That keeps "renders as before" true for a repo without extras, and leaves the output of `check` and `render` that spec 125/201 tests read unchanged. In a repo with extras, every cluster gets a line, `none` where it has no Application (AC-227.7).
- **The generated tree moves to `rendered/` with one re-bootstrap per cluster**, the precedent of spec 201, not a self-managing root. After the merge each cluster's `platform-operators`/`platform-systems` point at a path that no longer exists on `main`. Argo CD then reports `ComparisonError: app path does not exist`, generates no manifests and prunes nothing, until `devbox run bootstrap <cluster>` applies the roots with the new path. The child applications keep their names and content, so nothing is reinstalled (AC-227.9). A self-managing root was rejected: it needs its own path in the tree and a two-step move across releases.
- **"Renders byte for byte as before" (AC-227.2) is read as: identical apart from the tree's new name.** The paths `cluster/` → `rendered/` and the `path:` value of the two root applications change (AC-227.9 requires it), and nothing else does: no new file and no other changed byte. Acceptance tests compare with that substitution.
- **A repo with `clusters` that has a top-level `extras/` fails the render**, so that extras placed for the one-cluster layout are never silently ignored.
- **Promotion stages only `clusters/<c>/release.yaml`, the cluster's tree and `.platform/`.** Extras do not depend on the release, so promoting renders `<tree>/extras` and `platform-extras` unchanged. Nothing compares extras across clusters (AC-227.6).
- **Doctor reads the expected extras from the rendered tree** (`<tree>/extras/*.y*ml`), not from the renderer. That works for every release's repo without loading `render.py`. A second manager is found from the cluster: any other `Application` whose `status.resources` lists the extra (A8).
- ADR: created by plan task t4 with `cplat adr add cluster-repo-extras-and-the-rendered-tree` (decision line in t4). It records extras per cluster, that promotion leaves them alone, the `rendered/` name and the bootstrap step after the move (AC-227.8).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/cluster-gitops/scripts/render.py` | tree root `rendered/`; removes `cluster/`; `read_extras()`, `with_extras()`, UNMANAGED and EXTRAS lines | changed |
| `templates/cluster-gitops/scripts/check.py` | extras problems and EXTRAS lines in `devbox run check` | changed |
| `templates/cluster-gitops/scripts/bootstrap.sh` | identity guard knows `rendered/` and `cluster/` paths | changed |
| `templates/cluster-gitops/rendered/**` | the template's starter tree (was `cluster/**`) | moved |
| `templates/cluster-gitops/copier.yml`, `devbox.json` | `_skip_if_exists` gains `rendered/**`, `extras/**`; validate hint names `rendered/` | changed |
| `templates/{cluster-gitops,gitops-app}/scripts/local-cluster.sh` | the CloudNativePG pre-pull also looks under `rendered/` | changed |
| `scripts/detect-shape.sh`, `shapes.yml` | sniff accepts `rendered/operators-root.yaml` and `rendered/*/operators-root.yaml` | changed |
| `scripts/cplat/update.py` | snapshots `cluster/` and `rendered/`; one line naming the move; later-cluster trees `rendered/<c>` | changed |
| `scripts/cplat/clusterpromote.py`, `clusterrepo.py` | stage `rendered/` (or a legacy `cluster/`); texts | changed |
| `scripts/cplat/doctor.py` | accepts `rendered/` trees; extras rows per cluster | changed |
| `docs/CLUSTERS.md`, ADR, changelog fragment, `plugins/cluster` | guide section "Extras", decision record, release note | changed / new |

## Contract

### Layout

| Repo | Hand-edited extras directory | Rendered tree | Rendered extras |
|---|---|---|---|
| without `clusters` | `extras/` | `rendered/` | `rendered/extras/<file>`, root `rendered/operators/platform-extras.yaml` |
| with `clusters` | `clusters/<c>/extras/` | `rendered/<c>/` | `rendered/<c>/extras/<file>`, root `rendered/<c>/operators/platform-extras.yaml` |

With the root rendered, `<tree>/kustomization.yaml` lists `operators/platform-extras.yaml` and every `extras/<file>`, in file-name order after the existing entries. An extras root with no Application file gets `<tree>/extras/.gitkeep`, which is not listed. Adding `platform-extras.yaml` to `operators/` removes an `operators/.gitkeep`.

The extras root, rendered with `system_render.dump`:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: platform-extras
  namespace: argocd
  annotations:
    argocd.argoproj.io/sync-wave: "2"     # after the secret store (wave 1): an extra's ExternalSecret finds its store
spec:
  project: default
  source: {repoURL: <repo_url>, targetRevision: main, path: <tree>/extras}
  destination: {server: <the cluster's effective server>, namespace: argocd}
  syncPolicy:
    automated: {prune: true, selfHeal: true, allowEmpty: true}
```

### `render.py` functions (used by `check.py`)

```python
def read_extras(c: dict, eff: dict) -> dict:
    """{"clusters": {<cluster>: {"dir": "clusters/<c>/extras" | "extras", "exists": bool,
                                  "files": {<file name>: <text>},       # the files directly in the directory, .yaml/.yml only
                                  "names": [<Application name>, ...]}}, # sorted
        "problems": ["cluster <c>: <path>[ (document <n>)]: <reason>", ...]}   # sorted: cluster order, path, document, rule order
    Reads only; never writes."""

def with_extras(files: dict[str, str], cl: dict, extras: dict, repo_url: str, rooted: bool) -> dict[str, str]:
    """`files` (one cluster's tree) plus platform-extras, the copied extras and the kustomization entries;
    `rooted`: the extras directory exists or <tree>/operators/platform-extras.yaml is on disk. Unchanged when not rooted."""
```

`render_files()` calls `with_extras` after `render_cluster` and after `run_kept`. `--render-cluster` (version 1) does not change.

### Problems (AC-227.3)

Line format, on stderr for `render.py` and `render.py --check` and on stdout for `check.py`:
`ERROR: cluster <c>: <path>[ (document <n>)]: <reason>`

- `<c>` is the cluster's name (`cluster` of `cluster.yaml` in a repo without `clusters`).
- `<path>` is relative to the repo root.
- ` (document <n>)` (1-based, counting every document of `yaml.safe_load_all`) is shown for document-level problems in a file that holds more than one document.
- Empty documents (`null`) are skipped.
- A document can give several lines.

| Rule | Where | `<reason>` |
|---|---|---|
| not valid YAML | any `.yaml`/`.yml`, subfolders included | `is not valid YAML (<first line of the parser error>)` |
| wrong file type | files directly in the directory | `is not a .yaml or .yml file; only Application files belong directly in the extras directory (put other files in a subfolder)` |
| not an Application | documents directly in the directory | `is not an Argo CD Application (apiVersion argoproj.io/v1alpha1, kind Application): found <apiVersion or -> <kind or ->` |
| no name | Application | `Application has no metadata.name` |
| wrong namespace | Application with `metadata.namespace` set and not `argocd` (a missing namespace is accepted: Argo CD puts it in `argocd`) | `Application <name> is in namespace <ns>; extras live in argocd` |
| duplicate | Application; reported on the later one in path/document order | `Application <name> is already defined in <path>[ (document <n>)]` |
| render's name | Application named `platform-operators`, `platform-systems`, `platform-extras`, `operator-<op>` (effective operators of that cluster) or `system-<s>` (systems on that cluster) | `Application <name>: the render writes an application of this name (<operators root \| systems root \| extras root \| operator <op> \| system <s>>)` |
| finalizer | Application with a `metadata.finalizers` entry that starts with `resources-finalizer.argocd.argoproj.io` | `Application <name> has the finalizer <entry>; remove it, so that removing the extra deletes nothing` |
| plain secret | any document with `kind: Secret` and a `data` or `stringData` key, subfolders included | `Secret <metadata.name or -> holds data or stringData; extras take secrets from the secret store through an ExternalSecret` |
| misplaced | top-level `extras/` in a repo with `clusters` (path `extras`, no cluster prefix: `ERROR: extras: ...`) | `a repo with clusters keeps extras per cluster in clusters/<name>/extras/` |

With any problem: exit 1, no file written, and no `EXTRAS:` or `UNMANAGED:` line.

### Output lines (success)

`render.py` (plain), after `EXCEPTION:`/`BEHIND:`/`MOVED:` and before `rendered (<n> file(s) changed)`:

- `UNMANAGED: <cluster> <application>: its resources stay in the cluster; delete them by hand`. One line for each Application name in the on-disk `<tree>/extras/*` of a still-listed cluster that the new render no longer holds, in the order of the clusters, then by name. Printed only by the render that removes it (AC-227.5).
- `EXTRAS: <cluster>: <name>, <name>` (alphabetical) or `EXTRAS: <cluster>: none`. One line per cluster, in the listed order, when at least one cluster of the repo is rooted (AC-227.7).

`check.py`: the same `EXTRAS:` lines after the `EXCEPTION:`/`BEHIND:` lines, before the system lines. Extras problems count into `FAILED: <n> problem(s)`, and the exit is 1 also with no systems registered.

`render.py --check` validates extras (exit 1 with the `ERROR:` lines) and prints no `EXTRAS:` line. While a `cluster/` directory exists it fails with `ERROR: cluster/ is the generated tree of an earlier release; run devbox run render (it writes rendered/ and removes cluster/)`, in addition to the stale-file lines.

### The move (AC-227.9)

- `render.py` writes only under `rendered/` and deletes every file under `cluster/` and the emptied directories. The `MOVED:` detection reads `rendered/` and falls back to `cluster/` when `rendered/` does not exist.
- `--trees` prints `rendered` / `rendered/<c>`, and the kept renderer gets `"tree": "rendered/<c>"`.
- `/platform:update` of a repo that had `cluster/` adds one report line: `moved the generated tree cluster/ to rendered/; after the merge run KUBE_CONTEXT=<ctx> REPO_TOKEN=<token> devbox run bootstrap <cluster> once for each cluster (docs/CLUSTERS.md)` (without `<cluster>` in a repo without `clusters`).
- Bootstrap's identity guard maps `cluster/operators` and `rendered/operators` to the first cluster, and `cluster/<x>/operators` and `rendered/<x>/operators` to `<x>`.

### Doctor rows (AC-227.7)

For each reachable cluster with a rendered extras root, after the system rows. `<ctx>` is the cluster's context: from `kube_contexts`/`--context`, or the current context in a repo without `clusters`. One `kubectl --context <ctx> -n argocd get applications -o json` per cluster.

| Case | Status | Name | Detail | Fix |
|---|---|---|---|---|
| no Application file | OK | `extras (<cluster>)` | `none` | — |
| Synced Healthy | OK | `extra <app> (<cluster>)` | `Synced, Healthy` | — |
| missing | WARN | `extra <app> (<cluster>)` | `not in the cluster: no application <app> in the context <ctx>` | `kubectl --context <ctx> -n argocd get application platform-extras -o yaml` |
| other state | WARN | `extra <app> (<cluster>)` | `<sync or ?>, <health or ?>` | `kubectl --context <ctx> -n argocd get application <app> -o yaml` |
| second manager | WARN | `extra <app> (<cluster>)` | `also managed by the Argo CD application <other>[, <other>]` | `take <app> out of the repo the other application syncs (docs/CLUSTERS.md, "Adopt a running application")` |

- "Second manager" means another Application (not `platform-extras`) whose `status.resources` holds `{group: argoproj.io, kind: Application, namespace: argocd, name: <app>}`.
- A missing extra gives only the missing row. The other two cases can both apply.
- An unreachable cluster stays the one warning of AC-201.10, with no extras rows.
- When the applications cannot be read in a repo without `clusters`, doctor gives one warning `extras (<cluster>)`: `cannot read the Argo CD applications in the context <ctx>`.
