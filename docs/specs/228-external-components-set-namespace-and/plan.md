---
spec_id: 228-external-components-set-namespace-and
shape: platform
spec_hash: 0856d6e51095
summary: "External components resolve their namespace per environment (envNamespace), helm charts skip CRDs per environment (skipCrds), a shared namespace on one cluster fails (helm) or warns (kustomize), cplat reads the resolved namespace, and a namespace move keeps the old resources"
tasks:
  - id: t1
    title: "render.py: envNamespace resolver, skipCrds, validation, collision check and warnings, model namespace, format comment"
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_gitops.py]
    covers: [AC-228.1, AC-228.2, AC-228.3, AC-228.4, AC-228.5, AC-228.6, AC-228.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "cplat model resolves an external instance's namespace per environment; status and ship read it"
    files: [scripts/cplat/model.py, scripts/cplat/status.py, scripts/cplat/ship.py]
    covers: [AC-228.5, AC-228.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: "render.py: namespace moves keep the old resources (helm renamed Application, kustomize retained copy) and print UNMANAGED"
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py]
    covers: [AC-228.9, AC-228.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: "Cluster check prints the system's namespace warnings"
    files: [templates/cluster-gitops/scripts/check.py]
    covers: [AC-228.4]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "External-components guide, agent guide, ADR-029 amendment, changelog fragment"
    files: [docs/EXTERNAL-COMPONENTS.md, templates/gitops-app/CLAUDE.md.jinja, docs/adr/029-external-services.md, docs/CLUSTERS.md, docs/changelog.d/228-external-namespace-per-environment.added.md]
    covers: [AC-228.7, AC-228.8, AC-228.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: "tests/e2e kind sync: no CRD deleted on skipCrds, old namespace stays after a helm and a kustomize move"
    files: [tests/e2e/external-namespace.sh, devbox.json]
    covers: [AC-228.7, AC-228.9]
    parallel_safe: true
    depends_on: [t3, t5]
    done: false
---

# Plan — 228 External components set namespace and CRDs per environment

The contract (keys, rendered fields, error, warning and `UNMANAGED` lines, the retained layout, cplat fields) is in [design.md](design.md).
In each task that changes `templates/gitops-app/scripts/render.py`, run `uv run scripts/sync-template-copies.py` to copy it byte for byte to
`templates/cluster-gitops/scripts/system_render.py`, because `sync-template-copies.py --check` and the byte-equality tests fail otherwise.
No plugin changes, so no plugin version is bumped.

## t1 — render.py: envNamespace resolver, skipCrds, validation, collision check and warnings, model namespace, format comment

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_gitops.py
**Covers:** AC-228.1, AC-228.2, AC-228.3, AC-228.4, AC-228.5, AC-228.6, AC-228.8
**Goal:** `system.yaml` can set the namespace per environment and skip a chart's CRDs per environment. Render refuses malformed keys and a helm release shared on one cluster, and warns for a shared kustomize namespace.
A repo without the new keys renders byte for byte as before.

**Implementation notes:**
- `external_namespace(app, svc, env) -> str` (resolver, design.md) and `external_namespace_set(svc, env) -> bool` (the value came from `envNamespace` or `namespace`, so a kustomize overlay sets `namespace`).
  `external_files` uses both. The helm `destination.namespace` = the resolver.
- `skip_crds(ext, env) -> bool`. With true, `external_files` puts `skipCrds: True` after `releaseName` in `source.helm`, and never writes the key otherwise.
- `validate_external` checks the keys in the order of the error table, with the exact texts. It gets the environments from `s["environments"]`.
- `namespace_collisions(app, services, cfg) -> list[tuple[c, kind, e1, e2, ns, cluster]]` groups environments by `cfg["cluster"].get(env)` (absent: one group, shown as `(unnamed)`).
  A helm collision calls `fail()` with the first pair. A kustomize collision becomes a warning in `system["warnings"]` (set in `load_system`).
- `main` prints `WARNING: <text>` for each system's warnings on stdout before the notes, in both modes.
- `model_document`: `instances[].namespace` uses the resolver on the raw entry. `_m_external` output stays `{kind, namespace}`.
- Format comment (module docstring, External component section): document `envNamespace` and `external.helm.skipCrds`, with the dev and staging on `local`, prod on `home` example (`ai-ops-dev`, `ai-ops-staging`, prod `ai-ops`, `skipCrds: {staging: true}`).
- `tests/cplat/test_gitops.py::test_pin_and_promote_move_external_services`: promote takes ai-ops into a second environment on one cluster, which is now a collision.
  Give that test an AIOPS copy without `namespace`, and keep the other AIOPS tests unchanged.
- Sync `system_render.py`.

**Done when:** the acceptance tests for AC-228.1–AC-228.4 and AC-228.6 pass for render and `model_document`. AC-228.8's format-comment part is checked here. The existing suite is green (`devbox run test-fast`, then `devbox run test`), and `uv run scripts/sync-template-copies.py --check` passes.

## t2 — cplat model resolves an external instance's namespace per environment; status and ship read it

**Files:** scripts/cplat/model.py, scripts/cplat/status.py, scripts/cplat/ship.py
**Covers:** AC-228.5, AC-228.6
**Goal:** every cplat command that reads an instance's namespace (`system status`, `system wait --env`, `instance verify`, ship's digest check) gets the resolved namespace of that environment.

**Implementation notes:**
- `External.env_namespace: tuple[tuple[str, str], ...] = ()` and `namespace_in(env, system)`. `_external` reads `envNamespace` leniently: only a mapping with string values counts.
- `build`: `Instance.namespace = ext.namespace_in(env, system) if ext else f"{system}-{env}"`. `to_dict` keeps `components[].external` as `{kind, namespace}`.
- `status._replicas_of(...)` takes the instance's namespace instead of building `<system>-<env>`.
- `ship.dev_namespace`: return the `namespace` of the matching component's dev instance from `model.build(...)`, with the same fallbacks.

**Done when:** the acceptance tests for AC-228.5 and the JSON half of AC-228.6 pass, and so do the spec 226 equality tests (`render.model_document` against `model.to_dict`; their fixtures have no `envNamespace`).

## t3 — render.py: namespace moves keep the old resources and print UNMANAGED

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py
**Covers:** AC-228.9, AC-228.6
**Goal:** when a merged change moves a running environment of an external component to another namespace, render prints the `UNMANAGED` line and exits 0. After the sync, nothing in the old namespace is pruned.

**Implementation notes:**
- `existing_namespace(app_dir, app, svc, env) -> tuple[str | None, str | None]` returns (old namespace, existing chart Application name), read as in design.md, "Namespace moves".
- helm: `chart_app_name(c, env, ns, existing)`: keep the existing name when its namespace equals the new one. On a move, use `<c>-<env>-<ns>-chart` (sha256[:8] for the namespace part above 63 characters). With no overlay, use `<c>-<env>-chart`. Never add `finalizers`.
- kustomize: retained layout per design.md (`current/`, `retained-<ns>/` with the two annotations, the sorted resources, `images` at the top). Create `retained-<old>/` on a move and re-render the existing ones. Drop the one equal to the new namespace, and fall back to the normal layout when none is left.
- `stale_paths`: a `current/` or `retained-*/` subdirectory of an overlay that is not rendered is stale.
- `namespace_moves(app_dir) -> list[str]` returns the `UNMANAGED:` lines. `main` computes them before it writes anything (like `render_notes`) and prints them in both modes.
- Sync `system_render.py`.

**Done when:** the acceptance tests for AC-228.9 pass (helm: a new name and the old Application gone from the overlay; kustomize: a retained copy with `Prune=false`; the exact line; exit 0). A repo without the keys still renders with no changes and no line (AC-228.6). The suite is green.

## t4 — Cluster check prints the system's namespace warnings

**Files:** templates/cluster-gitops/scripts/check.py
**Covers:** AC-228.4
**Goal:** `devbox run check` in a cluster repo prints the kustomize collision warning of a registered system and still exits 0. A helm collision already fails there, through the existing "does not render" line.

**Implementation notes:**
- In `check_system`, after `sr.load_system(d)`, add `f"WARNING: {name}: {w}"` to `lines` for each `system["warnings"]`. They are not errors, so `problems` does not grow.

**Done when:** the acceptance test for AC-228.4's check half passes, and the existing check tests stay green.

## t5 — External-components guide, agent guide, ADR-029 amendment, changelog fragment

**Files:** docs/EXTERNAL-COMPONENTS.md, templates/gitops-app/CLAUDE.md.jinja, docs/adr/029-external-services.md, docs/CLUSTERS.md, docs/changelog.d/228-external-namespace-per-environment.added.md
**Covers:** AC-228.7, AC-228.8, AC-228.9
**Goal:** a person can set namespaces and CRD handling per environment, turn `skipCrds` on for an environment that installed the CRDs without losing a CRD or custom resource, and knows what a namespace move leaves behind.

**Implementation notes:**
- `docs/EXTERNAL-COMPONENTS.md` (new guide). It covers:
  - the keys and the dev/staging on `local`, prod on `home` example;
  - which environment keeps the CRDs: the first environment on the cluster in promotion order, whose CRD version the others use;
  - the shared-namespace error and warning;
  - how to add `instances.<env>` and `envNamespace.<env>` in one edit.
- Steps for AC-228.7, in order:
  1. `kubectl annotate crd <each chart CRD> argocd.argoproj.io/sync-options=Prune=false --overwrite`.
  2. Merge `skipCrds` for the environment and let it sync. Pruning is skipped.
  3. Sync the environment that keeps the CRDs (it takes them over), or, when none does, `kubectl annotate crd <name> argocd.argoproj.io/tracking-id-`.
  4. Check the Application is `Synced Healthy` and that `kubectl get crd` and the custom resources are unchanged.
- Namespace moves: changing a running environment's namespace is not a data move.
  - helm: the old release stays untracked; delete it by hand.
  - kustomize: the copy stays managed; delete `overlays/<env>/<c>/retained-<ns>/`, render, merge, wait for `Synced`, then delete the old objects by hand.
  - The risks from design.md: re-adding a moved environment while orphans exist, and cluster-scoped objects in a kustomize package.
- `templates/gitops-app/CLAUDE.md.jinja`: the external bullet names `envNamespace` and `external.helm.skipCrds`, with a short example, and links the guide's rules (shared namespace, move).
- ADR-029: an amendment note (spec 228) covering the per-environment namespace, `skipCrds`, the collision rule and the no-prune move rule.
- `docs/CLUSTERS.md`: one line linking the guide where environments of one system share a cluster.
- Fragment (`added`, not BREAKING): bold summary `(#228).`, what is new, and `**Action:**` for a repo whose helm component shares a namespace on one cluster (set `envNamespace`).

**Done when:** the acceptance tests for AC-228.8 and AC-228.7's guide steps pass, and `uv run scripts/check-docs.py`, the Markdown link check and `cplat platform pr-check` pass.

## t6 — kind e2e for AC-228.7 and AC-228.9

**Files:** tests/e2e/external-namespace.sh, devbox.json
**Covers:** AC-228.7, AC-228.9
**Goal:** a repeatable e2e on a k3d cluster (model it on `tests/e2e/clusters.sh`: same helpers, local git server, own kubeconfig, clean under `scripts/check-e2e-probes.py`) replaces a recorded manual run.
- Helm: render a system with one local-chart external helm component that ships a CRD and a custom resource, sync it, then merge `skipCrds` for the environment (the guide's steps in `docs/EXTERNAL-COMPONENTS.md`): no CRD or custom resource is deleted and the Application ends `Synced Healthy` (AC-228.7).
- Helm move and kustomize move: change the namespace of a running environment, render (the `UNMANAGED` line, exit 0), sync: every resource and PVC in the old namespace is still there and the component runs in the new one (AC-228.9).
- Add a `devbox.json` script `e2e-external-namespace`; it is not wired into the PR e2e jobs.

**Done when:** the script passes `bash -n`, `devbox run quality` and `check-e2e-probes.py`; it is run on kind if docker and k3d are available, and the report says whether it was.
