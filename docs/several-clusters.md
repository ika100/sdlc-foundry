# Several clusters

This page is for people who run one [cluster](GLOSSARY.md#cluster) repo over more than one cluster. The rest of the cluster repo is in [Clusters](CLUSTERS.md).

One cluster repo can manage several clusters, for example a local one for dev and staging and a home one for prod ([ADR-114](adr/114-one-cluster-repo-places-environments-on-several-clusters.md)). Each cluster keeps its own Argo CD that pulls from the repo. A repo without `clusters` and a [system repo](GLOSSARY.md#system-repo) without `cluster` keys render as before.

## Add a second cluster

1. In `cluster.yaml`, add `clusters: [local, home]`. The order is the upgrade order: the first cluster takes each `/platform:update` directly, a later one follows through `/cluster:promote`.
2. Create `clusters/<name>/cluster.yaml` for every listed cluster. It holds only the exceptions to the shared settings (`operators: {<operator>: true|false}`, `secretStore`, `server`) and may be empty or only comments, because git cannot hold an empty directory. Any other directory under `clusters/` fails the render.
3. Run `devbox run render`. It writes one tree per cluster under `rendered/<name>/` and prints every exception (`EXCEPTION:` lines), every cluster that runs an older platform release than the first (`BEHIND:`) and every [environment](GLOSSARY.md#environment) that moved (`MOVED:`). Commit the result.
4. Bootstrap each cluster by its name: `KUBE_CONTEXT=<ctx> REPO_TOKEN=<read-only token> devbox run bootstrap <name>`.
5. Run bootstrap again for the existing cluster right after the merge. Its roots move to `rendered/<first>/`; nothing is reinstalled.
6. Record the context names once per machine in `~/.config/sdlc-foundry/settings.yml`: `kube_contexts: {local: <ctx>, home: <ctx>}`. Names only; credentials stay in the kubeconfig.

## Assign environments

A [system](GLOSSARY.md#system)'s [environments](GLOSSARY.md#environment) run on the cluster it assigns them to. Do it in this order and merge after each step:

1. In the system repo, run `/platform:update`, set `environments.<env>.cluster` for all three environments of `system.yaml` (for example `dev: local`, `staging: local`, `prod: home`), render and merge. The render then writes one `ApplicationSet` per environment and `bootstrap/environments/<system>-<env>.yaml`, so a cluster can pick the environments it runs.
2. In the cluster repo, set `systems.<s>.environments` (`{dev: local, staging: local, prod: home}`), render and merge. Each cluster then runs only the applications of the environments assigned to it.

The order matters. A cluster that lists environments the system repo does not yet offer would select nothing.

- `devbox run check` in the cluster repo fails with a message when the two repos disagree.
- The system repo's render fails when only some environments carry a `cluster` key.

A system without `environments` stays on the first cluster as before.

When environments of one system share a cluster, external [components](GLOSSARY.md#component) need their own namespace per environment and may need to skip the chart's CRDs: see [External components per environment](EXTERNAL-COMPONENTS.md).

## Promote an upgrade

![A platform update reaches the first cluster; a later cluster stays behind until /cluster:promote, gated on healthy operators and green smoke tests on the cluster before it](img/promotion-clusters.svg)

This promotion moves the platform release (operator pins and the rendered cluster infrastructure) from one cluster to the next. [Component](GLOSSARY.md#component) versions move through environments separately, with `/instance:promote` ([How it works](HOW-IT-WORKS.md#4-promote--instancepromote)).

The first cluster takes every `/platform:update`. A later cluster stays on the platform release it had, and `devbox run render` prints `BEHIND: cluster <c> runs platform <x>, cluster <first> runs <y>; promote it with /cluster:promote <c>`.

Run `/cluster:promote <name>` when the cluster before it has proven the release. It checks that every operator application of that cluster is `Synced Healthy` and that the smoke tests of every component in its environments pass (`--component-dir <component>=<dir>` names the checkouts). If a gate fails it prints `NOT PROMOTED:` and the reasons, and opens nothing. Otherwise it opens a pull request that pins the later cluster to the same release; `--dry-run` shows the result without opening it. After you merge, Argo CD on that cluster runs what the earlier one runs.

## Move an environment

Change the assignment in both repos: `environments.<env>.cluster` in `system.yaml` and `systems.<s>.environments` in the cluster repo, in the order of "Assign environments".

- The old cluster stops managing the environment and deletes nothing.
- The new cluster starts it empty. Nothing is copied.
- `devbox run render` prints `MOVED: <s> <env>: cluster <old> -> <new>; ...`.
- The old namespace and its data stay on the old cluster until a person deletes them: `kubectl --context <old> delete namespace <s>-<env>`.

Moving the data between clusters is not covered.

## Compare the clusters

`/platform:doctor` in the cluster repo reads each cluster through its context from `kube_contexts` (or `--context <name>=<ctx>`). It reports the Kubernetes, Argo CD and Gateway versions, the operators and the systems of every cluster, and warns with `clusters differ: ...` where the clusters do not match. These are cluster prerequisites; upgrade them outside the platform.

