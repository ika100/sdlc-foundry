# ADR-139: Cluster repo extras and the rendered tree

**Status:** Proposed (2026-11-30)

## Context

A cluster repo ([ADR-060](060-a-cluster-repo-owns-shared-services.md)) generated every Argo CD application of its cluster. A cluster owner also runs hand-written applications, for example the Actions Runner Controller and an LGTM stack. Today these sit in a system's gitops repo, where a second cluster cannot reuse them and a cluster-level tool cannot see them. The cluster repo also holds several clusters ([ADR-114](114-one-cluster-repo-places-environments-on-several-clusters.md)), each with its own Argo CD, and a later cluster runs an older platform release through its kept renderer. The generated tree was called `cluster/`, which sat next to `clusters/` and confused readers.

## Decision

1. **Extras per cluster.** A cluster repo holds hand-written Argo CD applications (extras) for each cluster: `extras/` in a repo without `clusters`, `clusters/<name>/extras/` in one with. Render checks them (valid YAML, `Application` documents, names, no finalizer, no plain `Secret`; secrets come through `ExternalSecret`), copies them byte for byte into the cluster's tree, and prints `EXTRAS:` lines. A behind cluster gets its extras from the current release, so the kept-renderer protocol stays version 1.
2. **Root, prune and no finalizer.** One root application, `platform-extras`, syncs the copies with prune, self-heal and no finalizer. It is sticky: once rendered it stays, with an empty `extras/`, so the root prunes the last application and is not pruned itself. An extra with a resources finalizer fails the render, so removing an extra deletes only its `Application` object and prints `UNMANAGED:`.
3. **Promotion leaves extras alone.** In promotion, `/cluster:promote` stages only the release file, the cluster's tree and `.platform/`. An extra is upgraded on the first cluster by editing that cluster's extras, then on the next in its own PR.
4. **The generated tree is `rendered/`.** `rendered/` (`rendered/<c>/` with `clusters`) replaces `cluster/`; hand-edited cluster directories stay `clusters/<name>/`. `/platform:update` moves the tree in one commit, and each bootstrapped cluster runs `devbox run bootstrap <cluster>` once after the merge, because its roots point at the removed path. Argo CD prunes nothing in between, and the child applications keep their names. A self-managing root was rejected: it needs its own path in the tree and a two-step move across releases.

## Consequences

- Promotion leaves extras alone, so a cluster's extras are versioned by their own content.
- A cluster owner moves hand-written applications into the cluster repo and adopts running ones in place, following the order in [the guide](../CLUSTERS.md).
- Extras are not compared across clusters and not checked beyond their shape; what they install is the owner's.
- Every cluster bootstrapped before this release needs one more bootstrap after the move. A later change to the tree's location needs the same step, or a root that manages itself.
- Doctor reads the expected extras from the rendered tree and the state from the cluster, so it works for every release's repo.
