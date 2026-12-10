---
spec_id: 227-cluster-extras-hand-written-argo-cd
title: Cluster extras (hand-written Argo CD applications) in a cluster repo
status: done
priority: P1
shape: platform
---

# 227 — Cluster extras (hand-written Argo CD applications) in a cluster repo

## Problem

A cluster repo (ADR-060, ADR-114) owns only the platform's fixed operator list, the secret store and the systems it runs. Everything under `cluster/` is rendered from `cluster.yaml` and overwritten on the next `devbox run render`. A real home cluster also runs cluster-wide things the platform has no operator for: the GitHub Actions Runner Controller (a controller chart plus several runner scale sets with their secrets) and an LGTM observability stack. Today these live as hand-written Argo CD applications in one system's gitops repo, so the cluster's shared setup has two owners, and a system that leaves the cluster takes cluster infrastructure with it. The cluster owner wants the cluster repo to be the one owner of a cluster's shared setup. This spec lets a cluster repo hold hand-written Argo CD applications per cluster, its extras. Render carries them into that cluster's tree, and that cluster's Argo CD syncs them. Running applications move into the cluster repo in place, and removing an extra deletes nothing.

## Stories

- As a cluster owner, I want to keep hand-written Argo CD applications for one cluster in my cluster repo, beside the rendered operators and systems, so that the cluster repo owns everything the cluster shares.
- As a cluster owner with a local and a home cluster, I want each cluster to have its own extras, so that I can run the runner controller only at home and try a new LGTM version on local first.
- As a cluster owner, I want render and check to reject broken or colliding extras before they reach a cluster, and never to overwrite what I wrote, so that a render is always safe to run.
- As a cluster owner, I want to move applications that already run (today in a system's gitops repo) into the cluster repo without a reinstall, a restart or lost data, so that the move costs no downtime.
- As a cluster owner, I want removing an extra to leave its workloads and data in the cluster until I delete them, so that a deleted file never deletes data, as with `/cluster:remove`.
- As a cluster owner, I want doctor and check to list each cluster's extras and their state, so that I see what runs beyond the platform's operators.
- As a cluster owner, I want the generated tree to have a name that does not look like the hand-edited `clusters/`, so that I see at a glance which folder I edit and which one render writes.

## Acceptance criteria

### Extras per cluster

- ~~**AC-227.1**~~ superseded by AC-249.1 on 2026-12-11: Given `cluster.yaml` with the keys of spec 125 (`cluster` and `owner` required, `server`, `org`, `operators`, `secretStore`, `systems`) and an optional list `clusters` of cluster names, each with its own directory in the repo for what is specific to that cluster, when `devbox run render` runs, then each listed cluster gets its own rendered tree for its own Argo CD. Every operator, the secret store and every other setting defined once in `cluster.yaml` appears the same in each cluster's tree. Any other key, a missing required key, a value of the wrong type, a cluster name that is not lowercase DNS-style (at most 40 characters) or is listed twice, a listed cluster without its directory, or a cluster directory whose cluster is not listed fails with one line naming it. `cluster.yaml`, the cluster directories and each cluster's extras directory (in a repo without `clusters`, the repo's one extras directory) are the only files edited by hand. Render never writes, changes or deletes a file in an extras directory, and `devbox run render` with unchanged input changes no file. (replaces AC-201.1)
- **AC-227.2** Given Argo CD `Application` documents in a cluster's extras directory, when `devbox run render` runs and its PR merges, then that cluster's rendered tree holds each of them with the same name, namespace and spec. That cluster's Argo CD creates and syncs them beside its operators and systems, without bootstrap being run again, and no other cluster's tree changes. This holds for every listed cluster of a repo with `clusters`, including a cluster that is behind the first on an earlier platform release, and for the one cluster of a repo without `clusters`. A repo without extras renders byte for byte as before this release.
- **AC-227.3** Given an extras directory, when `devbox run render` or `devbox run check` runs, then it exits non-zero, prints one line per problem naming the cluster, the file (and the document's position in a multi-document file) and the reason, and render writes no file. The problems are:
  - a `.yaml` or `.yml` file anywhere in the directory that is not valid YAML;
  - a file directly in the directory that is not `.yaml` or `.yml`;
  - a document directly in the directory that is not an Argo CD `Application`;
  - an `Application` without a name, or in a namespace other than `argocd`;
  - an `Application` with the name of another extra of the same cluster, or of an application the render writes into that cluster's Argo CD (`platform-operators`, `platform-systems`, `operator-<op>`, `system-<s>`, or the application that syncs the extras);
  - an `Application` that carries an Argo CD resources finalizer (`resources-finalizer.argocd.argoproj.io`, with or without a suffix);
  - a `Secret` document with `data` or `stringData` anywhere in the directory, subfolders included (secrets come from the cluster's secret store through `ExternalSecret`, A11).

### Adopting and removing

- **AC-227.4** Given an `Application` that runs in a cluster without a resources finalizer, applied by hand or managed by another Argo CD application (for example a system repo's root), when the same document goes into that cluster's extras with the same name and namespace and the steps of the cluster guide run in their order, including taking it out of the old owner's repo, then at no step is a workload reinstalled or restarted (the pod UIDs and restart counts of its resources stay the same), and no resource, namespace or persistent volume claim it manages is deleted. Afterwards the cluster repo's Argo CD alone manages it and it is `Synced Healthy`.
- **AC-227.5** Given an extra that runs in a cluster, when a merged PR removes its document from that cluster's extras directory, then that cluster's Argo CD deletes only the extra's `Application` object. Every resource, namespace, persistent volume claim and piece of data that application created stays in the cluster, unmanaged, until a person deletes it, and no other cluster changes. `devbox run render` prints one line per removed extra: `UNMANAGED: <cluster> <application>: its resources stay in the cluster; delete them by hand`.

### Upgrades and promotion

- **AC-227.6** Given `home` behind `local`, when a person runs `/cluster:promote home`, then it opens one PR that moves `home`'s platform release, operators and systems to exactly what `local` runs and changes nothing else. It copies none of `local`'s extras to `home` and changes none of `home`'s extras. No PR is opened, with a message naming what is missing, when `local`'s operators are not healthy or the smoke tests of a component instance on `local` are not green (AC-121.20). When `home` already runs `local`'s platform release, operators and systems, no PR is opened and the command says so, whatever the extras of the two clusters hold. A cluster is promoted only to what the cluster listed before it runs, and no ship, update or autonomy engine opens this PR. `/platform:update` changes no file in any extras directory. (replaces AC-201.8)

### Seeing the extras

- **AC-227.7** Given a cluster repo with valid extras, when `devbox run render` or `devbox run check` runs, then it prints one line per cluster, `EXTRAS: <cluster>: <application>, ...` with the names in alphabetical order (or `none`), and exits 0. When `/platform:doctor` runs with a kube context for each cluster, then for each cluster it lists every extra with its sync and health state. It warns once per case, naming the cluster and the application: an extra missing from the cluster, an extra not `Synced Healthy`, and an extra that another Argo CD application also manages. A cluster it cannot reach is one warning, as in AC-201.10.

### The generated tree's name

- **AC-227.9** Given a cluster repo, when `devbox run render` runs on this release, then the generated tree is written to `rendered/` (with `clusters`: `rendered/<cluster>/`) instead of `cluster/`, the old `cluster/` directory is removed by the render, and the root applications point at the new paths. `/platform:update` of a repo from an earlier release does this move in its one commit and prints one line naming it. A cluster bootstrapped before the move keeps every operator, system and extra running without a reinstall, a restart or a deleted resource, given the guide's step after the merge (running `devbox run bootstrap <cluster>` again, as in spec 201). A behind cluster's kept renderer writes its tree to `rendered/<cluster>/` as well. `devbox run render-check` fails while a `cluster/` directory exists beside `rendered/`.

### Delivery

- **AC-227.8** Given this release, when it is published, then the cluster guide has a section on extras. It covers where they live per cluster and in a one-cluster repo, what fails the render, and how to adopt a running application in place, with the steps in order (removing a resources finalizer first and taking the application out of its old owner's repo). It says that removing an extra deletes nothing and how to delete what stays by hand. It also says that promotion does not carry extras, so an extra is upgraded on the first cluster by editing that cluster's extras first. The guide's sentence "a cluster repo never installs `lgtm`" changes to say that a cluster repo never installs `lgtm` as a platform operator. An ADR records that a cluster repo holds hand-written extras per cluster beside its rendered tree, and that promotion leaves them alone. It also describes the generated tree's new name `rendered/` and the bootstrap step after the move (AC-227.9). `docs/CHANGELOG.md` lists the change in a minor section not marked BREAKING, and every changed plugin is versioned in its manifest and the marketplace.

## Non-goals

- New platform-managed operators for the Actions Runner Controller, LGTM or anything else that lives in extras.
- Moving data, and moving the stock-manager applications themselves; the cluster owner does that with the guide (AC-227.8).
- Secrets management beyond what External Secrets and the cluster's secret store already give.
- Extras shared by all clusters of a repo, with per-cluster overrides: each cluster has its own copy (A1).
- Extras in system gitops repos: they keep what they have today.
- Checking what an extra installs (chart values, image versions, health of the workloads beyond Argo CD's state).
- Upgrading extras through `/platform:update` or `/cluster:promote`.

## Assumptions

- **A1** Extras belong to one cluster; nothing is shared between clusters, and the same application on two clusters is two files (other option: a shared extras directory with per-cluster overrides; affects AC-227.1, AC-227.2, AC-227.6).
- **A2** The files directly in an extras directory hold only Argo CD `Application` documents. Subfolders are carried as they are, so that an extra can take its manifests or Helm values from the cluster repo; only their YAML is checked (other option: any Kubernetes kind is synced directly; affects AC-227.2, AC-227.3).
- **A3** Extras live in the `argocd` namespace, where the platform's own applications live (other option: any namespace the cluster's Argo CD watches; affects AC-227.3).
- **A4** An extra with a resources finalizer fails the render and is not changed silently, so that removing it can never cascade into deleting workloads (other option: render strips the finalizer and prints a line; affects AC-227.3, AC-227.4, AC-227.5).
- **A5** Removing an extra deletes its `Application` object and leaves everything it created, as removing a system deletes `system-<s>` and leaves `<system>-root` (other option: the `Application` stays in the cluster and keeps syncing, unmanaged; affects AC-227.5).
- **A6** Promotion does not touch extras; they are versioned by their own content. An extra is upgraded on `local` first by editing `local`'s extras, then on `home` in a separate PR by hand (other option: `/cluster:promote` also copies the extras of the cluster before it; affects AC-227.6, AC-227.8).
- **A7** Render, check and doctor all list the extras. Render and check do it from the repo, doctor from the cluster (other option: doctor only; affects AC-227.7).
- **A8** No check reads other repos to find an application that is also declared elsewhere; doctor's warning on a second manager finds it in the cluster (other option: check reads the registered systems' repos for applications with an extra's name; affects AC-227.7).

- **A9** An extra may take charts and manifests from any source the cluster's Argo CD reaches without new credentials, for example public Helm or OCI registries; the repo credential stays limited to `https://github.com/<org>` (decided by the user 2026-11-30; affects AC-227.2, AC-227.3).
- **A10** An extra may use the Argo CD project `default` or any project that exists, and so install cluster-scoped resources (CRDs, cluster roles) like the platform's operators; whoever can merge to the cluster repo already controls the cluster (decided by the user 2026-11-30; affects AC-227.3).
- **A11** Extras get secrets only through `ExternalSecret` documents in an extras subfolder, read from the cluster's secret store; a `Secret` with `data` or `stringData` anywhere in extras fails the render (decided by the user 2026-11-30; affects AC-227.3, AC-227.8).
- **A12** The generated tree is called `rendered/`; the hand-edited cluster directories stay `clusters/<name>/` (decided by the user 2026-11-30 after finding `cluster/` next to `clusters/` confusing; affects AC-227.9).

## Notes for the architect

- First user: the home cluster's Actions Runner Controller (controller plus runner scale sets) and LGTM stack, today hand-written applications in a system gitops repo (`environments/lan`).
- A cluster behind the first is rendered by its release's kept renderer (ADR-114 decision 3), which knows nothing of extras. The current release has to add them to that tree, or the behind cluster loses them (AC-227.2).
- Existing clusters must pick up the application that syncs the extras without a new bootstrap (AC-227.2). Its prune setting and the no-finalizer rule (AC-227.3) together give AC-227.5.
- Adoption (AC-227.4) depends on how Argo CD tracks ownership and on whether the old owner prunes when the file leaves its repo. The guide's order has to rule out a delete cascade: no finalizer on the application before the old owner lets go of it.
- AC-227.9: the root applications are applied by bootstrap, so moving their paths needs bootstrap run again (the precedent of spec 201's move to `cluster/<first>/`), or a root that manages itself; whichever is chosen, no child application may be pruned in between. The CI workflow, kustomize build, `check.py`, doctor and `/cluster:promote` read `cluster/` today.
- A system with `property_operators: install` renders its own LGTM under `operators/`. An LGTM in extras on the same cluster can only coexist with it under other names and namespaces; the guide should say so.

## Open questions

None open: the three questions of the first draft are answered in A9 to A11.

<!-- answered 2026-11-30:
- May an extra take charts and manifests from sources outside the repo's `org`, for example public Helm or OCI registries such as the runner controller's and Grafana's charts? (suggested: yes, any source the cluster's Argo CD reaches without new credentials; the repo credential stays limited to `https://github.com/<org>`; affects AC-227.2, AC-227.3)
- May an extra use the Argo CD project `default`, and so install cluster-scoped resources (CRDs, cluster roles) like the platform's operators do? (suggested: yes, `default` or any project that exists; whoever can merge to the cluster repo already controls the cluster; affects AC-227.3)
- How do extras get their secrets, for example the runner controller's GitHub App key? (suggested: only through `ExternalSecret` documents in an extras subfolder, read from the cluster's secret store; a `Secret` document with `data` or `stringData` anywhere in extras fails the render naming the file; affects AC-227.3, AC-227.8)
-->

## Changelog

- 2026-11-30 created
- 2026-11-30 open questions answered (A9–A11, secret rule added to AC-227.3); AC-227.9 renames the generated tree to `rendered/` (A12)
- 2026-11-30 approved
- 2026-11-30 building
- 2026-11-30 done
- 2026-12-11 AC-227.1 superseded by AC-249.1 (spec 249): `cluster.yaml` gains the keys `gateway` and `pullSecret`
