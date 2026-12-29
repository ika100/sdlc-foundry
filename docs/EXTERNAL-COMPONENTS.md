# External components per environment

An external [component](GLOSSARY.md#component) ([ADR-029](adr/029-external-services.md)) is a kustomize package or a Helm chart that you write by hand and register in `system.yaml`. This guide is for owners of a [system](GLOSSARY.md#system) whose [environments](GLOSSARY.md#environment) run on different [clusters](GLOSSARY.md#cluster) or share one.

It covers the namespace per environment, the chart's CRDs, a shared namespace, and moving a running environment.

## The keys

<!-- sample: illustration -->
```yaml
environments:
  dev: {cluster: local}
  staging: {cluster: local}
  prod: {cluster: home}
components:
  ai-ops:
    type: service
    lang: unknown
    repo: org/ai-ops
    image: ghcr.io/org/ai-ops
    external:
      helm: {repoURL: https://github.com/org/ai-ops, path: charts/ai-ops, revision: main, imageTag: image.tag,
             skipCrds: {staging: true}}
      namespace: ai-ops
      envNamespace: {dev: ai-ops-dev, staging: ai-ops-staging}
    instances: {dev: {}, staging: {}, prod: {}}
```

- `external.envNamespace` maps an environment to its namespace. An environment missing from it uses `external.namespace`, and without that `<system>-<env>`. Above, dev deploys into `ai-ops-dev`, staging into `ai-ops-staging` and prod keeps `ai-ops`, where its release and data live.
- `external.helm.skipCrds` is `true` (skip the chart's `crds/` folder in every environment), or a map of environments to `true`/`false`. Only the `crds/` folder is skipped; CRDs in `templates/` stay. A kustomize component has no `skipCrds`: leave the CRDs out of one environment's package with `{env}` in its path.
- A kustomize package that is deployed into a namespace set this way includes a `Namespace` object (the overlay's `namespace:` renames it). Argo CD creates only the Application's own destination namespace. A namespace set by `envNamespace` or `namespace` therefore does not exist unless the package declares it. A helm release gets its namespace created.
- A key for an environment the component does not run in fails the render, so a typo never passes silently. The environments a component runs in are the keys of `instances`.
- To promote a component into a second environment, add `instances.<env>` and `envNamespace.<env>` in one edit; the namespace key alone fails until the environment exists.

`cplat` commands (`system status`, `system wait --env`, `instance verify`) use each environment's resolved namespace.

## Which environment keeps the CRDs

Two releases of one chart on one cluster both install the chart's CRDs, and their Argo CD applications then fight over them. Let one environment on the cluster keep the CRDs: the first environment on that cluster in promotion order (dev, then staging, then prod). Its CRD version is the one the others then use. Set `skipCrds` for every later environment on the same cluster. An environment alone on its cluster (prod on `home` above) keeps its CRDs.

## A shared namespace

Two environments on the same cluster (environments with no `cluster` count as one cluster) that resolve to the same namespace are refused or flagged:

- a helm component fails the render, because two Applications would own one Helm release: give one environment its own namespace with `envNamespace`;
- a kustomize component renders and prints one `WARNING` line, because its package may name objects per environment. `devbox run check` prints the warning too.

An existing repo whose helm component runs in two environments of one cluster under one global `namespace` now fails until it sets `envNamespace`.

## Turn on skipCrds for an environment that installed the CRDs

Turning `skipCrds` on for an environment whose Application installed the CRDs would make automated prune delete them, and with them every custom [resource](GLOSSARY.md#resource) on the cluster. Run these steps in this order:

1. Protect each CRD of the chart from pruning: `kubectl annotate crd <each chart CRD> argocd.argoproj.io/sync-options=Prune=false --overwrite`.
2. Merge the `skipCrds` change for the environment and let it sync. Pruning of the CRDs is skipped.
3. Hand the CRDs to the environment that keeps them: sync that environment, and it takes them over. When no environment keeps them, release the old owner with `kubectl annotate crd <name> argocd.argoproj.io/tracking-id-`.
4. Check that the Application is `Synced Healthy`, and that `kubectl get crd` and the custom resources are unchanged.

## Changing a running environment's namespace

Changing a running environment's namespace is not a data move. Nothing is copied and nothing is pruned: the component starts fresh in the new namespace, and everything in the old one stays (a database and its volumes included). Render prints one line per such environment and exits 0:

```
UNMANAGED: <component> <env>: <old namespace> -> <new namespace>: its resources in <old namespace> stay; delete them by hand
```

- **helm:** the chart Application gets a new name, `<component>-<env>-<namespace>-chart`. The old Application is removed without cascade, so its release stays in the old namespace, no longer tracked. Delete it by hand when you no longer need it.
- **kustomize:** the old copy stays declared in `overlays/<env>/<component>/retained-<old namespace>/`, annotated `Prune=false`, so it stays managed and unpruned. To let it go, delete that `retained-<namespace>/` directory, render, merge and wait for `Synced`; Argo CD then skips the old objects, and you delete them by hand.

Moving back to a namespace that still holds a retained copy makes the current copy take those objects over in place.

Two cautions:

- Before you delete a moved helm overlay, or remove and later re-add the environment, delete the old release's resources (or strip their `argocd.argoproj.io/tracking-id` annotation). The plain name `<component>-<env>-chart` would otherwise claim the orphans again.
- A kustomize package with cluster-scoped objects cannot be declared twice, so the move fails in `kustomize build` before it merges. Give such a package a namespace move by hand, outside the platform.
