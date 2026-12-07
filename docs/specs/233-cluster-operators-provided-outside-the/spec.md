---
spec_id: 233-cluster-operators-provided-outside-the
title: Cluster operators provided outside the cluster repo
status: done
priority: P1
shape: platform
---

# 233 — Cluster operators provided outside the cluster repo

## Problem

A cluster repo knows two states for an operator: it renders an Argo CD application `operator-<op>` for it, or the cluster does not have it. `devbox run check` counts an operator as present only when the repo renders it, and the secret store exists only when the repo renders external-secrets. A real home cluster (k3s) already runs cloudnative-pg 0.29.1 and external-secrets 2.12.0 as k3s HelmCharts that were installed outside the repo, plus a working ClusterSecretStore `platform-secrets`. Rendering Argo CD applications for them would compete with the k3s helm-controller. Handing a HelmChart over deletes it, which runs `helm uninstall`, removes the cloudnative-pg CRDs and with them every database cluster and its volumes (prod data). The owner decided on 2026-12-06 that they stay HelmCharts for now. Rendering the home cluster with both operators switched off makes check fail ("todo (prod): needs cloudnative-pg, which cluster home does not install") and drops the secret store, so prod cannot be placed on home. This spec lets a cluster state that an operator, or the secret store, is provided outside the repo. Render then writes nothing for it, check counts it as present, and bootstrap never touches it.

## Stories

- As a cluster owner whose cluster already runs an operator installed outside the repo, I want to declare it as provided outside, at the version it runs, so that check accepts the systems that need it and nothing in the repo competes with or uninstalls it.
- As a cluster owner, I want to declare that a ClusterSecretStore already exists outside the repo, so that systems on that cluster read their secrets from it and render writes no second store.
- As a cluster owner with a local and a home cluster, I want to declare this only for home, as a per-cluster exception, so that local keeps its rendered operators.
- As a cluster owner, I want check to compare the stated version with the version the platform pins, so that an outside operator that falls behind is visible like a rendered one would be.
- As a cluster owner, I want bootstrap, promotion and platform updates never to install, change or remove an operator I declared as provided outside, so that prod data stays safe.
- As the owner of an existing cluster repo, I want my repo to render and check exactly as before when I declare nothing outside, so that the release costs me nothing.

## Acceptance criteria

- **AC-233.1** Given `cluster.yaml` whose `operators` list holds an entry `{<op>: {external: "<x.y.z>"}}`, or a cluster's exception file whose `operators` maps `<op>` to `{external: "<x.y.z>"}`, when `devbox run render` runs, then that cluster's rendered tree holds no `operator-<op>` application and no file for `<op>`, every other cluster's tree is unchanged, and render and check print one exception line per such entry, `cluster <name>: operators.<op>: external <x.y.z> (shared: <shared value>)` for an exception. Render exits non-zero, writes no file and prints one line naming the file and the entry when: `<op>` is not an operator of the platform's versions table; the version is not three dot-separated numbers (a bare YAML number included); the mapping holds a key other than `external`; the same operator appears twice; or an exception repeats the shared declaration exactly.
- **AC-233.2** Given a system environment that needs `<op>` and runs on a cluster that declares `<op>` external, when `devbox run check` runs, then it reports no "does not install" error for it. When the stated version equals the version the cluster would render for `<op>` (its pin in the versions table of the release that cluster runs), it prints nothing about it; when only the patch number differs, it prints `WARNING: cluster <name>: operator <op> runs <stated> outside this repo, the platform pins <pin>` and exits 0; when the major or minor number differs, it prints the same text as an `ERROR:` line and exits 1.
- **AC-233.3** Given a cluster with external-secrets present (rendered or declared external) and a secret store `{name: <store>, external: true}` in `cluster.yaml` or in that cluster's exception file, when `devbox run render` runs, then that cluster's tree holds no ClusterSecretStore and no file for it, and `devbox run check` accepts every system on that cluster that reads its secrets from the secret store, naming `<store>` as the store they read from. Given external-secrets declared external and a secret store not declared external, then render writes the ClusterSecretStore as it does today with a rendered external-secrets. Render fails with one line naming the file when an external secret store also has a `provider`, when its `name` is not a lowercase DNS name, or when the cluster has external-secrets neither rendered nor declared external.
- **AC-233.4** Given a cluster that declares operators and a secret store external, when a person runs `KUBE_CONTEXT=<ctx> devbox run bootstrap [<cluster>]`, then bootstrap creates, changes and deletes no resource of an external operator or the external secret store (no HelmChart, chart release, namespace, CRD or store is applied, patched or deleted). For each external operator it checks once, without waiting, that its CRD exists. When the CRD is missing, bootstrap stops before applying the systems root, with one line naming the operator, the CRD and that the operator is installed outside this repo. The rendered operators are applied and waited for as in AC-201.6.
- **AC-233.5** Given an operator that runs on a cluster through its rendered `operator-<op>` application, when a merged PR declares it external for that cluster, then that cluster's Argo CD deletes only the `operator-<op>` application object. Every resource, namespace, CRD and volume it created stays in the cluster, and render prints `UNMANAGED: <cluster> operator-<op>: its resources stay in the cluster, now provided outside this repo`. Given an operator declared external, when a PR declares it rendered again, then render prints `WARNING: <cluster>: operator-<op> will be installed by Argo CD; remove the installation outside this repo first (see the cluster guide)` and exits 0.
- **AC-233.6** Given a later cluster that declares operators or a secret store external, when a person runs `/cluster:promote <cluster>` or `/platform:update` updates the repo, then the external declarations in that cluster's exception file stay as they are. The promoted or behind cluster's tree holds no application for an external operator and no external secret store. Promotion's health gate (AC-227.6) counts only rendered operators. When the first cluster runs an operator that a later cluster declares external, the cluster counts as promoted once everything else matches.
- **AC-233.7** Given a cluster repo that declares no operator and no secret store external, when it takes this release with `/platform:update` and runs `devbox run render`, then no rendered file changes, and `devbox run check`, `devbox run bootstrap` and `/cluster:promote` print and do exactly what they did before.
- **AC-233.8** Given this release, when it is published, then the cluster guide has a section on operators and secret stores provided outside the repo. The section says how to declare each one, shared or per cluster, what check does with the version, that bootstrap and promotion never touch them, and why deleting a k3s HelmChart to hand it over removes the operator's CRDs and data. The comment on `operators` and `secretStore` in the `cluster.yaml` the template ships names the external form. `docs/CHANGELOG.md` lists the change in a minor section not marked BREAKING, and every changed plugin is versioned in its manifest and the marketplace.

## Non-goals

- Handing an operator installed outside the repo over to the repo (for example a k3s HelmChart to `operator-<op>`) without losing data; that stays the guide's manual procedure and a later spec.
- Checking the running cluster: neither check nor doctor reads which version an external operator really runs or whether the external store is ready; the stated version is the owner's word.
- Version pins per cluster for rendered operators (spec 201 A3 stays).
- Externally provided operators in system gitops repos (`operators: install`); only cluster repos get the external form.
- Installing an external operator on the local k3d cluster built by `devbox run cluster-up`.

## Assumptions

- **A1** The external form is a value of the existing keys: `{<op>: {external: "<x.y.z>"}}` as an entry of the shared `operators` list or as the value of `operators.<op>` in an exception file, and `external: true` beside `name` in `secretStore`. No new top-level key (other option: a new key `externalOperators` and `externalSecretStore`, shared and per cluster; affects AC-233.1, AC-233.3).
- **A2** An exception may switch an operator between all three states (rendered `true`, absent `false`, external) independently of the shared value, and repeating the shared value fails as it does today (other option: external only as an exception, never shared; affects AC-233.1).
- **A3** The version is compared with the pin the cluster would render: equal is silent, a patch difference is a warning, a major or minor difference fails check (other option: any difference only warns; or any difference fails; affects AC-233.2).
- **A4** With external-secrets declared external and a secret store not declared external, render writes the ClusterSecretStore as today, because the store is a plain resource of the repo (other option: an external external-secrets implies an external store; affects AC-233.3).
- **A5** Bootstrap checks an external operator's CRD once and fails at once when it is missing, instead of waiting 10 minutes and pointing at an `operator-<op>` application that does not exist (other option: bootstrap skips external operators entirely; affects AC-233.4).
- **A6** Declaring a running rendered operator external deletes only its application object, as removing an extra does (AC-227.5); this release changes no operator application's finalizer (other option: render refuses the switch for an operator whose application carries a resources finalizer; affects AC-233.5).
- **A7** A difference between clusters caused by an external declaration does not hold a later cluster behind in promotion (other option: promotion copies the first cluster's operator state and overwrites external declarations; affects AC-233.6).

## Notes for the architect

- First user: the home cluster of the owner's cluster repo, a later cluster with exception `operators: {cloudnative-pg: {external: "0.29.1"}, external-secrets: {external: "2.12.0"}}` and `secretStore: {name: platform-secrets, external: true}`. Both versions equal today's pins.
- A behind cluster is rendered by its release's kept renderer from the `--render-cluster` JSON; leaving external operators out of the list it gets, with no store when external-secrets is not rendered, may already be enough. Check its versions table, not today's, for AC-233.2.
- The CRD list bootstrap reads (`render.py --crds`) has to tell external operators from rendered ones (AC-233.4).
- A rendered operator whose application carries a resources finalizer (velero in the system renderer) would cascade on the AC-233.5 switch; today's cluster operators (cloudnative-pg, external-secrets, kyverno, seaweedfs) carry none.
- Spec 146 and `operator-handover.sh` already describe a HelmChart handover on the local cluster; the guide of AC-233.8 can point to it for the later handover.

## Open questions

None open: every decision has a default under Assumptions.

## Changelog

- 2026-12-06 created
- 2026-12-06 priority P1 proposed: P1: normal bug or feature
- 2026-12-06 approved
- 2026-12-06 building
- 2026-12-06 done
