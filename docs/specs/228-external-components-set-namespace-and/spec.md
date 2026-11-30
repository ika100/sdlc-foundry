---
spec_id: 228-external-components-set-namespace-and
title: External components set namespace and CRDs per environment
status: done
priority: P1
shape: platform
---

# 228 — External components set namespace and CRDs per environment

## Problem

An external component of a gitops-app system (ADR-029, spec 069) takes one `external.namespace` for every environment; without it each environment deploys into `<system>-<env>`. Since spec 201 a system can place dev and staging on one cluster and prod on another, and that one namespace no longer fits. The first real migration needs ai-ops dev and staging on the cluster `local` in their own namespaces (`ai-ops-dev`, `ai-ops-staging`). Prod on the cluster `home` must keep the namespace `ai-ops`, where its running release, its CloudNativePG audit database and its runtime custom resources live, so that prod is adopted in place and no data is copied. A second problem follows: two Helm releases of the same chart on one cluster both install the chart's CRDs from its `crds/` folder, and their two Argo CD applications fight over them. Today neither can be expressed in `system.yaml`, so the migration cannot go through the platform.

## Stories

- As a system owner, I want to name an external component's namespace per environment, so that dev and staging can share a cluster in separate namespaces while prod keeps the namespace its data lives in.
- As a system owner, I want one environment of an external Helm chart to skip the chart's CRDs, so that two releases of the chart on one cluster do not fight over them.
- As a system owner, I want render to stop me before two environments on the same cluster deploy one chart into the same namespace, so that a mistake never reaches a cluster.
- As the owner of an existing system repo, I want my repo to render exactly as before after the platform update, so that I adopt the new keys only when I choose to.

## Acceptance criteria

- **AC-228.1** Given an external component (kustomize or helm) with `external.namespace: ai-ops` and `external.envNamespace: {dev: ai-ops-dev, staging: ai-ops-staging}`, when render runs, then the dev overlay deploys into `ai-ops-dev`, the staging overlay into `ai-ops-staging` and the prod overlay into `ai-ops`, unchanged from today: a kustomize overlay sets that `namespace`, and a helm overlay's Argo CD Application `<component>-<env>-chart` has that destination namespace. An environment missing from `envNamespace` falls back to `external.namespace`, and without that to `<system>-<env>`, as today.
- **AC-228.2** Given an external helm component with `external.helm.skipCrds: {staging: true}`, when render runs, then the staging Application `<component>-staging-chart` sets Argo CD's Helm option to skip the chart's CRDs, and the dev and prod Applications carry no such option. `skipCrds: true` (a plain boolean) skips the CRDs in every environment, and `false` or a missing key changes nothing.
- **AC-228.3** Given an external component, when render or `devbox run check` runs, then it fails with one line naming the component and the problem for: an `envNamespace` that is not a map; a namespace in it that is not a lowercase DNS label; an `envNamespace` or `skipCrds` key that is not an environment the component runs in; a `skipCrds` value that is neither a boolean nor a map of environments to booleans; and `skipCrds` on a kustomize component.
- **AC-228.4** Given an external helm component whose resolved namespace (AC-228.1) is the same in two environments assigned to the same cluster (`environments.<env>.cluster`, or no cluster named for either), when render or `devbox run check` runs, then it fails with one line naming the component, both environments, the cluster and the namespace. For an external kustomize component in the same situation, render and check exit 0 and print one warning line naming the same four items.
- **AC-228.5** Given a system with an external component whose namespace differs per environment, when `cplat system status`, `cplat system wait --env`, `cplat instance verify` or another `cplat` command that reads an instance's namespace runs for an environment, then it uses that environment's resolved namespace (AC-228.1), and the JSON output's `namespace` of each instance is that value.
- **AC-228.6** Given a system repo whose `system.yaml` uses neither `envNamespace` nor `skipCrds`, when it takes this platform release with `/platform:update` and renders, then no rendered file changes, `devbox run check` gives the same result as before, and the `cplat` JSON output for its instances is unchanged.
- **AC-228.7** Given an environment whose helm Application installed the chart's CRDs and custom resources of those CRDs exist on its cluster, when `skipCrds` is turned on for that environment and the steps of the external-components guide run in their order, then no CRD and no custom resource on that cluster is deleted, and the Application is `Synced Healthy` afterwards.
- **AC-228.8** Given this release, when it is published, then the `system.yaml` reference of the gitops-app (the comment block of the system file format and the gitops-app guide for agents) documents `envNamespace` and `skipCrds` with an example of dev and staging on one cluster and prod on another. The guide says which environment should keep the CRDs (the first environment on the cluster in promotion order, whose CRD version the others then use), gives the steps of AC-228.7, and says that changing a running environment's namespace is not a data move. ADR-029 records the per-environment namespace and CRD option in an amendment note. `docs/CHANGELOG.md` lists the change in a minor section not marked BREAKING, and every changed plugin is versioned in its manifest and the marketplace.
- **AC-228.9** Given an external component running in an environment, when a merged change gives that environment a different resolved namespace (AC-228.1) and render runs, then render prints one line per such environment, `UNMANAGED: <component> <env>: <old namespace> -> <new namespace>: its resources in <old namespace> stay; delete them by hand`, and exits 0. After the sync, every resource, persistent volume claim and piece of data of the component in the old namespace (a database and its volumes included) stays on the cluster until a person deletes it, and the component runs in the new namespace without data copied.

## Non-goals

- Moving data between namespaces or clusters, and any automated namespace rename for a running environment.
- Changing ai-ops itself, its chart or its tests (the chart keeps its CRDs in `crds/`).
- Resolving other cluster-scoped objects of a chart (cluster roles, webhooks) that two releases on one cluster share; only CRDs are covered.
- Per-environment overrides of other external keys (package path stays `{env}`, `values` stay `envValues`, helm `repoURL`/`path`/`revision`/`releaseName` stay global).
- CRD handling for kustomize packages; their author leaves CRDs out of one environment's package with the existing `{env}` path.

## Assumptions

- **A1** The per-environment namespace is a map `external.envNamespace: {<env>: <namespace>}` beside the global `external.namespace`, named after the existing `envValues` (other option: `instances.<env>.namespace`, which widens the instance keys of external components beyond `promote` and `autonomy`; affects AC-228.1, AC-228.3).
- **A2** The CRD option is `external.helm.skipCrds`, either a boolean for every environment or a map of environments to booleans, following the scalar-or-per-environment pattern `system.yaml` already uses (other option: a separate `envSkipCrds` map only; affects AC-228.2, AC-228.3).
- **A3** A shared namespace on one cluster fails the render for a helm component, since two Applications then own the same Helm release, but is only a warning for a kustomize component, whose package may name its objects per environment and which an existing repo may rely on (other option: fail for both, which can break an existing repo; affects AC-228.4, AC-228.6).
- **A4** Environments with no `cluster` named count as one shared cluster for the check of AC-228.4, as spec 201 places them on the one cluster (other option: check only when clusters are named; affects AC-228.4).
- **A5** Turning `skipCrds` on for an environment that installed the CRDs keeps them through ordered guide steps, as spec 227 adopts applications in place (other option: render refuses `skipCrds` on an environment whose Application already runs; affects AC-228.7, AC-228.8).
- **A6** A key naming an environment the component does not run in fails rather than being ignored, so a typo never passes silently (other option: ignore with a warning; affects AC-228.3).
- **A7** When a running environment's external namespace changes, nothing in the old namespace is pruned: render prints one line per changed environment and the old resources, a database and its volumes included, stay until a person deletes them, as spec 201 does for a moved environment (decided by the user 2026-11-30; affects AC-228.9, AC-228.8).

## Notes for the architect

- Argo CD's `spec.source.helm.skipCrds` skips only the chart's `crds/` folder; CRDs in `templates/` are unaffected.
- With automated prune on, an Application that stops rendering the CRDs would prune them, and with them every custom resource of the cluster; AC-228.7 depends on preventing that (for example a `Prune=false` sync option on the CRDs before the switch).
- `cplat`'s model reads `external.namespace` for an instance's namespace; it, the gitops-app renderer, the cluster repo's system renderer and any kept renderer of an earlier release that reads `external` must agree.
- The ApplicationSet app of an external component still creates `<system>-<env>` (ADR-029 consequence); unchanged here.
- AC-228.9 / A7: the helm Application keeps its name when its destination namespace changes, and Argo CD prunes automatically today, so a plain re-render would delete the release in the old namespace (database and volumes included). The design has to keep the old resources, e.g. a new Application name per namespace with the old one removed without cascade, or the old resources orphaned before the change.

## Open questions

None open.

- ~~When a running environment's external namespace changes (for example ai-ops dev moving from `ai-ops` to `ai-ops-dev` on the same cluster), may Argo CD prune what ran in the old namespace, including a database and its volumes? (suggested: no: render prints one line per environment whose namespace changes, naming the component, environment and both namespaces, and the old namespace's resources stay until a person deletes them, as spec 201 does for a moved environment; affects new criterion, AC-228.8)~~ Answered 2026-11-30: no; nothing in the old namespace is pruned, render prints one line per changed environment (AC-228.9, A7).

## Changelog

- 2026-11-30 created
- 2026-11-30 priority P1 proposed: P1: normal bug or feature
- 2026-11-30 open question on namespace changes answered (nothing in the old namespace is pruned); AC-228.9 and A7 added
- 2026-11-30 approved
- 2026-11-30 building
- 2026-11-30 done
