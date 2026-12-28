# Design — 246 The cluster repo installs LGTM and checks who needs it

## Decisions

- **`lgtm` is one more name in the cluster repo's `operators`, not an entry of the versions table `OPERATORS`.** `OPERATORS` describes Helm charts (`repo_url`, `chart`, `chart_version`, `crds`), and the versions table, `check-pins.py`, doctor's system rows and the upgrade code all read those keys. LGTM is plain manifests around one pinned image (`LGTM_IMAGE`). The cluster renderer therefore allows `sorted([*OPERATORS, "lgtm"])` and builds `lgtm` with the system renderer's existing `lgtm_application` / `lgtm_manifests` (ADR-060 decision 5) (AC-246.1, A1, A7).
- **One rule for "needs LGTM":** `needs_lgtm(cfg, env)` in the system renderer (`templates/gitops-app/scripts/render.py`, copied to `system_render.py`). `property_operators` calls it behind its existing "a component runs there" gate, so a system's tree does not change (AC-246.6); the cluster check calls it bare, because AC-246.4 makes `ui: lgtm` alone the need (A5).
- **The manifests live under `<tree>/operators/lgtm/`, the Application in `<tree>/operators/lgtm.yaml`.** The operators root (`platform-operators`, a non-recursive directory source of `<tree>/operators`) applies only the Application; the Application syncs the subfolder. A folder under `operators/` cannot collide with a cluster's tree `rendered/<name>/`, which `rendered/lgtm/` could.
- **Names equal the system render's** (`operator-lgtm` in `argocd`; Deployment and Service `lgtm`, HTTPRoute `grafana`, namespace `observability`; no finalizer), so a cluster where a system installed LGTM converges in place (ADR-060 decision 6, A2). Only `repoURL` and `path` of the Application differ, which Argo CD updates on the next sync of `platform-operators`.
- **No CRD for lgtm:** `render.py --crds` never prints `lgtm`, rendered or external, so bootstrap neither waits for nor checks one (AC-246.2, AC-246.5). This is the existing rule for a `crd: None` operator (metrics-server), applied as `OPERATORS.get(op, {}).get("crd")`.
- **External version** is compared with the tag of the cluster release's `LGTM_IMAGE` (today `0.35.0`), with the patch/minor rule `check.py` already applies to charts (AC-246.5, A6).
- **A cluster on an older kept renderer** that lists `lgtm` fails the render with one clear line instead of the kept renderer's `KeyError` (spec note on ADR-114 decision 3).
- **`/cluster:add` adds `lgtm` by itself** when it is the only operator a new system lacks: its preflight already turns every "needs `<op>`, which cluster.yaml does not list in operators" line into an operator added in the same PR (#1180), and the PR body names it. Accepted: a person reviews that PR, and the guide says when to declare LGTM external instead.
- **`/cluster:new --operators` and `/platform:doctor` accept `lgtm`** too, so the commands do not refuse or misreport what the render accepts.
- No ADR: this applies ADR-060 (listed operators, one builder, takeover by name) and ADR-140 (external form) to one more name, and a CRD-less operator already exists.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` (+ copy `templates/cluster-gitops/scripts/system_render.py`) | `needs_lgtm`, `lgtm_version`, `lgtm_application(repo, server, path="operators/lgtm")`; `property_operators` uses `needs_lgtm` | changed, output identical |
| `templates/cluster-gitops/scripts/render.py` | allowed names incl. `lgtm`; renders `operator-lgtm` and its manifests; `--crds` skips it; kept-renderer error | changed |
| `templates/cluster-gitops/scripts/check.py` | `needs()` adds `lgtm`; external `lgtm` version line | changed |
| `scripts/cplat/doctor.py` | cluster operator rows for `lgtm` (image of Deployment `app=lgtm`) | changed |
| `scripts/cplat/clusterrepo.py` | `--operators` accepts `lgtm` | changed |
| `templates/cluster-gitops/cluster.yaml.jinja`, `docs/CLUSTERS.md`, `docs/UPGRADES.md` | allowed names, guide | changed |

## Contract

### System renderer (shared functions)

```python
def needs_lgtm(cfg: dict, env: str) -> bool:
    """True when environments.<env>.observability.ui is lgtm (cfg = load_system(...)["cfg"])."""
    return (cfg["observability"].get(env) or {}).get("ui") == "lgtm"

def lgtm_version() -> str:          # tag of LGTM_IMAGE, today "0.35.0"
def lgtm_application(repo: str, server: str, path: str = "operators/lgtm") -> dict   # spec.source.path = path; all else unchanged
```

### `cluster.yaml` and the exception file

```yaml
# cluster.yaml, rendered:
operators: [cloudnative-pg, lgtm]
# cluster.yaml, external:
operators:
  - cloudnative-pg
  - lgtm: {external: "0.35.0"}
# clusters/<name>/cluster.yaml:
operators: {lgtm: true}          # or false, or {external: "0.35.0"}
```

Unknown name (AC-246.1):
`ERROR: cluster.yaml: operators: '<x>' is not an operator (allowed: cert-manager, cloudnative-pg, external-secrets, keda, kyverno, lgtm, metrics-server, nack, plugin-barman-cloud, seaweedfs, velero)`, and `operators.<x>: '<x>' is not an operator (allowed: ...)` for `clusters/<name>/cluster.yaml`. The list is `sorted([*OPERATORS, "lgtm"])`.

### Rendered tree of a cluster that lists `lgtm` (AC-246.1)

`<tree>` is `rendered` or `rendered/<name>`.

| Path | Content |
|---|---|
| `<tree>/operators/lgtm.yaml` | `lgtm_application(repo_url, server, "<tree>/operators/lgtm")`: Application `operator-lgtm`, namespace `argocd`, no `finalizers`, `source: {repoURL: https://github.com/<org>/<cluster-repo>, targetRevision: main, path: <tree>/operators/lgtm}`, destination namespace `observability`, `CreateNamespace=true`, `ServerSideApply=true` |
| `<tree>/operators/lgtm/deployment.yaml` | Deployment `lgtm` in `observability`, image `LGTM_IMAGE`, 1 replica |
| `<tree>/operators/lgtm/service.yaml` | Service `lgtm` in `observability`, ports grafana 3000, otlp-grpc 4317, otlp-http 4318, prometheus 9090 |
| `<tree>/operators/lgtm/route.yaml` | HTTPRoute `grafana` in `observability`, host `grafana.localhost`, parent the shared Gateway (`DEFAULT_GATEWAY`) |
| `<tree>/operators/lgtm/kustomization.yaml` | `resources: [deployment.yaml, route.yaml, service.yaml]` |
| `<tree>/kustomization.yaml` | `operators/lgtm.yaml` at the operator's position in the list; the subfolder is not listed |

Each file's text is `system_render.dump(...)` of the documents `lgtm_application` / `lgtm_manifests` return, as the system render writes them. Without `lgtm`, or with it external, none of these paths exists. An external `lgtm` appears in `<tree>/external.yaml` (`operators: {lgtm: "<x.y.z>"}`), and the existing `UNMANAGED:` / `WARNING:` switch lines and the extras name rule (`operator-lgtm` is taken) apply to it unchanged.

Kept renderer (a cluster with `clusters/<name>/release.yaml`) whose run fails while `lgtm` is among its operators:
`ERROR: clusters/<name>/release.yaml: cluster <name> (platform <x>) does not know the operator lgtm; promote it first (/cluster:promote <name>) or leave lgtm out of its operators`

### `render.py --crds [<cluster>]` (AC-246.2, AC-246.5)

Unchanged format (`<op> <crd>` / `<op> <crd> external`); `lgtm` never appears. `bootstrap.sh` and `cluster-up.sh` do not change: `cluster-up` keeps `WITH_LGTM=0`, and the stack arrives through `platform-operators` → `operator-lgtm`.

### `devbox run check` (AC-246.3 to AC-246.5)

- `needs(system)[env]` contains `lgtm` exactly when `needs_lgtm(cfg, env)`.
- Missing on the environment's cluster: one line per environment, existing formats, exit 1:
  `ERROR: <system> (<env>): needs lgtm, which cluster.yaml does not list in operators` (no `clusters`)
  `ERROR: <system> (<env>): needs lgtm, which cluster <cluster> does not install` (with `clusters`)
- An external `lgtm` counts as provided. OK line: `OK: <system> <repo> needs: <sorted operators incl. lgtm>`.
- External version against the cluster release's `LGTM_IMAGE` tag (the current module, or the kept `.platform/releases/<x>/system_render.py`; a kept module without `LGTM_IMAGE` gives the pin `none`):
  `WARNING: cluster <c>: operator lgtm runs <stated> outside this repo, the platform pins <pin>` (same major.minor; exit unaffected)
  `ERROR: cluster <c>: operator lgtm runs <stated> outside this repo, the platform pins <pin>` (major or minor differ; exit 1)

### cplat

- `/platform:doctor` in a cluster repo: a rendered `lgtm` gets the row `operator lgtm[ (<cluster>)]: installed <tag>, expected <pin> (cluster.yaml)` from the image of the Deployment labelled `app=lgtm`, with the same states as other operators, and never the "versions unreadable" row.
- `cplat cluster new --operators lgtm` is accepted; the hint for an unknown name lists `lgtm`.
