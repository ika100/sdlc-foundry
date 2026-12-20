# cluster plugin

A **cluster repo** (shape `cluster-gitops`) owns what a cluster shares between systems: the operators it installs (Kyverno, External Secrets, LGTM, ...), the secret store, and the list of systems that run on it (`cluster.yaml`). Argo CD syncs the rendered manifests; each listed system's own gitops repo then delivers that system. See [docs/CLUSTERS.md](../../docs/CLUSTERS.md).

## Commands

| Command | Purpose |
|---|---|
| `/cluster:new <name> [--org <owner>] [--public] [--gateway <ns/name>] [--secret-store <name>] [--pull-secret <key>] [--pull-registry <host>]` | Create the cluster repo from the `cluster-gitops` template, with no systems yet; the flags set `gateway`, `secretStore` and `pullSecret` in `cluster.yaml` |
| `/cluster:add <owner>/<repo> [--name <system>]` | Register a system's gitops repo in `cluster.yaml`, render, and open one PR |
| `/cluster:remove <system>` | Remove the entry and its rendered application in one PR; nothing is deleted in the cluster |

| `/cluster:promote <cluster> [--component-dir NAME=DIR]...` | Open one PR that moves a later cluster to the platform release the cluster before it runs, once that cluster is ready; a person's decision |

All four run `cplat cluster <verb>`, preview with `--dry-run` first, and change nothing when they fail.

## Extras

A cluster repo also keeps hand-written Argo CD applications per cluster (extras) in `extras/` or `clusters/<name>/extras/`. Render checks and copies them into the generated tree `rendered/`, `/platform:doctor` shows their state, and `/cluster:promote` leaves them alone. See [docs/CLUSTERS.md](../../docs/CLUSTERS.md), "Extras".

## Operators provided outside the repo

An operator or the secret store you run yourself can be declared `external` in `cluster.yaml`; render writes nothing for it and no command touches it. See [docs/CLUSTERS.md](../../docs/CLUSTERS.md), "Operators and secret stores provided outside the repo".

## Several clusters

A cluster repo may list several clusters (`clusters` in `cluster.yaml`); an environment runs on the cluster its system assigns it to. `/cluster:add` then waits on each cluster that runs the system, and `/cluster:promote` moves a later cluster up. See [docs/CLUSTERS.md](../../docs/CLUSTERS.md), "Several clusters".
