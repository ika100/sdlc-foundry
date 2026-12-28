# Design — 228 External components set namespace and CRDs per environment

## Decisions

- **One resolver, three readers.** The namespace of an external component in an environment is
  `external.envNamespace[env]`, else `external.namespace`, else `<system>-<env>` (AC-228.1). `render.py` (`external_namespace(app, svc, env)`),
  its model port (`model_document`) and `scripts/cplat/model.py` (`External.namespace_in(env)`) all use this rule. `system_render.py` stays a byte copy of
  `render.py`. The cluster repo's own renderer and the kept renderers of earlier releases do not place external components, so they need no change.
- **AC-228.4 applies to existing repos too, and AC-228.6 only covers repos that pass it.** Today a helm component with a global
  `external.namespace` that runs in two environments of one cluster renders without error, but its two Applications fight over one Helm release.
  AC-228.4 makes that a render error whether or not `envNamespace` is used. So a repo in that state, which AC-228.6 would otherwise
  leave unchanged, now fails until it sets `envNamespace`. The existing test `test_pin_and_promote_move_external_services` is such a case. Its fixture
  drops the global namespace (t1). The error tells the person what to set.
- **A namespace move never prunes (AC-228.9, A7), and render alone does it in one commit.** Render reads the old namespace from the overlay already
  on disk, as `newTag` pins are read today and as the cluster renderer reads its `MOVED` placements. Argo CD prunes automatically and
  tracks resources by Application name, so each kind of component gets its own mechanism:
  - **helm: a new child Application name.** When the overlay's `application.yaml` points at another namespace, the chart Application gets the name
    `<component>-<env>-<namespace>-chart`. If that is longer than 63 characters, the namespace part becomes the first 8 hex characters of its sha256.
    The parent app prunes the old Application object. Render never gives a chart Application the `resources-finalizer`, so deleting it does not
    cascade, and its release in the old namespace stays, tracked by a name that no longer exists. Once moved, the name is kept: render reuses the
    existing file's name while its namespace matches.
  - **kustomize: a retained, prune-protected copy.** The old resources belong to the parent app `<component>-<env>`, which the ApplicationSet
    generates with `prune: true` for the whole environment. Changing that policy in the same commit races the overlay change, and a lost race deletes
    a database. So the move commit keeps the old copy declared, in a sub-kustomization annotated `Prune=false`. The one sync that applies the
    move therefore cannot prune it. The copy stays declared until the person deletes its directory. After that, Argo CD skips pruning the old
    objects, so the person deletes them by hand.
- **Departs from note "With automated prune on, an Application that stops rendering the CRDs would prune them … (for example a `Prune=false` sync option on the CRDs before the switch)"**: the design follows the suggestion, but as a guide step done by hand, not as a render feature. The CRDs are chart content that render cannot annotate, and A5 chose guide steps.
- **Departs from note "The design has to keep the old resources, e.g. a new Application name per namespace … or the old resources orphaned before the change"**:
  helm follows the first suggestion. Kustomize uses a retained copy instead, because its owner is the ApplicationSet-generated app, whose name and
  prune policy cannot change in the same sync as its manifests. Until the person releases the copy, the old kustomize copy is still managed.
  Its `UNMANAGED` line is the one the spec fixes, and the guide spells out the extra step.
- **No new ADR.** The per-environment namespace, the CRD option and the no-prune move rule go into ADR-029 as an amendment note (AC-228.8).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` | validation, resolver, `skipCrds`, collision check, warnings, moves, model namespace, format comment | changed |
| `templates/cluster-gitops/scripts/system_render.py` | byte copy of `render.py` (`scripts/sync-template-copies.py`) | changed |
| `templates/cluster-gitops/scripts/check.py` | prints the system's warnings | changed |
| `scripts/cplat/model.py` | `External.env_namespace`, `namespace_in(env)`, instance namespace | changed |
| `scripts/cplat/status.py`, `scripts/cplat/ship.py` | read the instance's namespace instead of `<system>-<env>` | changed |
| `docs/EXTERNAL-COMPONENTS.md` | the external-components guide | new |

## Contract

### system.yaml keys

```yaml
components:
  ai-ops:
    type: service
    lang: unknown
    repo: org/ai-ops
    image: ghcr.io/org/ai-ops
    external:
      helm: {repoURL: https://github.com/org/ai-ops, path: charts/ai-ops, revision: main, imageTag: image.tag,
             skipCrds: {staging: true}}          # true | false | {<env>: true|false}; helm only
      namespace: ai-ops                          # global fallback (unchanged)
      envNamespace: {dev: ai-ops-dev, staging: ai-ops-staging}   # per environment; missing env -> namespace -> <system>-<env>
    instances: {dev: {}, staging: {}, prod: {}}
```

The environments a component runs in are the keys of `instances` (none means `dev`), as today.

### Rendered output (AC-228.1, AC-228.2)

- kustomize: when the resolved namespace comes from `envNamespace` or `namespace`, the overlay's `kustomization.yaml` sets `namespace: <resolved>`. When
  it falls back to `<system>-<env>`, the overlay sets no `namespace`, as today. Normal layout: `{apiVersion, kind, resources: ["../../../<package>"], namespace?, images}`.
- helm: `application.yaml` `spec.destination.namespace: <resolved>`. With `skipCrds` true for the environment, `spec.source.helm.skipCrds: true` is
  written right after `releaseName`. With false or no key, the field is absent, so the file is byte for byte as today.

### Errors (AC-228.3, AC-228.4)

Render prints `ERROR: <text>` on stderr and exits 1. `devbox run check` (the cluster repo) prints
`ERROR: <system>: <repo> does not render with this cluster's platform release <r>: <text>`, as for any render error. Render checks in this order and stops
at the first error:

| Case | `<text>` |
|---|---|
| `envNamespace` not a mapping | `components.<c>: external.envNamespace must be a mapping of environments to namespaces, e.g. {dev: <c>-dev}` |
| key not an environment it runs in | `components.<c>: external.envNamespace.<env>: <c> does not run in <env> (it runs in: <envs>)` |
| value not a DNS label | `components.<c>: external.envNamespace.<env> '<value>' must be a lowercase DNS label` |
| `skipCrds` on kustomize (`external.skipCrds`) | `components.<c>: skipCrds is for a helm chart; a kustomize package leaves CRDs out of an environment's package with {env} in its path` |
| `external.skipCrds` on helm | `components.<c>: skipCrds belongs under external.helm (external.helm.skipCrds)` |
| `skipCrds` neither bool nor mapping | `components.<c>: external.helm.skipCrds must be true, false or a mapping of environments to true/false, got <yaml>` |
| mapping value not a bool | `components.<c>: external.helm.skipCrds.<env> must be true or false, got <yaml>` |
| mapping key not an environment it runs in | `components.<c>: external.helm.skipCrds.<env>: <c> does not run in <env> (it runs in: <envs>)` |
| helm collision (first pair in dev, staging, prod order) | `components.<c>: external helm chart in <e1> and <e2> deploys into namespace <ns> on cluster <cluster>: two Applications would own one Helm release; give one of them its own namespace with external.envNamespace.<e2>` |

`<envs>` is a comma-separated list in ENVS order. `<cluster>` is `environments.<env>.cluster`, or `(unnamed)` when no environment names a cluster. Spec 201
sets cluster names on all three environments or on none.

### Warnings (AC-228.4)

One line per colliding pair of a kustomize component, on stdout, exit 0. Render prints them in both modes, before the other notes. `devbox run check` prints them as
`WARNING: <system>: <text>` and still exits 0:

`WARNING: components.<c>: external kustomize package in <e1> and <e2> deploys into namespace <ns> on cluster <cluster>; name its objects per environment or give one its own namespace with external.envNamespace`

`load_system` returns them as `system["warnings"]: list[str]` (text without the `WARNING: ` prefix).

### Namespace moves (AC-228.9)

`old` is read from the existing overlay `applications/<s>/overlays/<env>/<c>/`:
- helm: `application.yaml` `spec.destination.namespace`.
- kustomize: `current/kustomization.yaml` `namespace` if `current/` exists, else `kustomization.yaml` `namespace`, else `<system>-<env>`.

There is no move when there is no overlay, or when the overlay is of the other kind. When `old != new`, render prints this line on stdout, once per component and
environment, in components then ENVS order, and exits 0:

`UNMANAGED: <component> <env>: <old> -> <new>: its resources in <old> stay; delete them by hand`

Helm overlay after the move: `application.yaml` with `metadata.name` from the name rule above, `destination.namespace: <new>`, and no `finalizers`.

Kustomize overlay while copies are retained (any `retained-<ns>/` directory exists in the overlay, or a move was just detected):

```
overlays/<env>/<c>/kustomization.yaml          {apiVersion, kind, resources: [current, retained-<ns>...(sorted)], images: [{name, newTag}]}
overlays/<env>/<c>/current/kustomization.yaml  {apiVersion, kind, namespace: <new> (absent for <system>-<env>), resources: ["../../../../<package>"]}
overlays/<env>/<c>/retained-<ns>/kustomization.yaml
    {apiVersion, kind, namespace: <ns>, resources: ["../../../../<package>"],
     commonAnnotations: {argocd.argoproj.io/sync-options: Prune=false, argocd.argoproj.io/compare-options: IgnoreExtraneous}}
```

- On a move, render creates `retained-<old>/`. It re-renders every existing `retained-<ns>/` (the namespace comes from the directory name).
- Render drops a `retained-<ns>/` whose `<ns>` equals the new resolved namespace, because the current copy takes those objects over in place. It
  removes `current/` when no retained copy is left, and the overlay returns to the normal layout.
- `stale_paths` removes a `current/` or `retained-*/` that is not rendered. Render prints no line when a person deletes a `retained-<ns>/` directory.
- The `images` pin stays in the top `kustomization.yaml`, so `pin.py`, promote and status read it unchanged.

### cplat (AC-228.5, AC-228.6)

- `model.External` gains `env_namespace: tuple[tuple[str, str], ...] = ()` (a non-mapping or non-string value is ignored, since cplat does not validate)
  and `namespace_in(env, system) -> str`. `Instance.namespace` = `ext.namespace_in(env, system)` for an external component, else `<system>-<env>`.
- `components[].external` in the JSON stays `{"kind", "namespace"}` (the global value). No new key is added, so `model.json` in the `ai-ops-model` ConfigMap and the
  cplat JSON of a repo without the keys stay byte for byte the same. `render.model_document` computes `instances[].namespace` with the same rule.
- `status._replicas_of` takes the instance's namespace. `ship.dev_namespace` returns the dev instance's `namespace` of the matching component.

## Risks

- A person who deletes a moved helm overlay by hand, or removes and later re-adds the environment, while the orphaned old release still exists, gets the plain
  name `<c>-<env>-chart` again. An Application of that name would claim the orphans. The guide says to delete the old resources (or strip their
  `argocd.argoproj.io/tracking-id` annotation) before doing either.
- A kustomize package with cluster-scoped objects cannot be declared twice. `kustomize build` in `devbox run validate` fails the move before it merges,
  and the guide names this case.
- `instances.<env>` and `envNamespace.<env>` must arrive in one edit (A6 rejects a key for an environment the component does not run in yet). The guide
  shows the edit for promoting a helm component into a second environment on one cluster.
