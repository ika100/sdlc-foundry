# ADR-162: Cluster repo owns operators

**Status:** Accepted (2026-12-20); for 6.0 it supersedes decisions 2, 3 and 5 of [ADR-058](058-pinned-versions-and-platform-installed-operators.md) and the consequence of [ADR-060](060-a-cluster-repo-owns-shared-services.md) "a system that does not use a cluster repo keeps ADR-058 unchanged"
**Builds on:** [ADR-058](058-pinned-versions-and-platform-installed-operators.md), [ADR-060](060-a-cluster-repo-owns-shared-services.md), spec 247

## Context

ADR-058 lets each system's gitops repo render and apply its own `operators/`, and ADR-060 added the cluster repo as an owner for clusters that several systems share. Two paths to the same operators remained: a system repo with `operators/` and `operators: owner`, `property_operators` and `resource_metrics` as switches between them, and a cluster repo. Every system that did not use a cluster repo carried both, and two owners on one cluster collided on the same Argo CD application names. The quickstart system had no cluster repo at all, so the common first experience was the path that does not scale.

## Decision

From 6.0 the cluster repo is the single owner of a cluster's operators; a system repo installs none

- Decisions 2, 3 and 5 of ADR-058 no longer hold for 6.0. A system repo renders no `operators/` (decision 2), has no `operators: owner` opt-out (decision 3) and applies no `operators/root.yaml` (decision 5). The cluster repo applies its operators root once per cluster.
- The consequence of ADR-060 that "a system that does not use a cluster repo keeps ADR-058 unchanged" is replaced: every system that deploys is listed by a cluster repo. `/system:new` creates or joins one (`--cluster <name>` chooses), and a system that deploys to no cluster is registered on none.
- `property_operators` and `resource_metrics` are gone. The cluster repo lists what the systems need (`metrics-server`, `lgtm`, `nack`, `keda` and the others), and its check, doctor and `/system:ship` name a missing operator.
- A 5.x system moves with `/platform:update --migrate` (reviewed PRs in the cluster repo and the system repo, a byte-identical proof of the render, no operator reinstalled). A plain update refuses such a repo, and a fleet update skips it and opens no migration PR.
- Decisions 1 and 4 of ADR-058 (the pinned versions table, no finalizer on operator applications) and ADR-060's takeover that keeps names stay.

## Consequences

- Easier: one owner per operator and one place to upgrade it; the quickstart runs `cluster-up` in the cluster repo; no switch is left to set wrongly.
- Harder: a system needs a cluster repo before it deploys. Every 5.x system that installed its own operators must migrate to take 6.0, which is a breaking change recorded in the changelog.
- A later change must keep the migration's proof (byte-identical render) and must not add an operator path to a system repo.
