# ADR-140: Cluster operators provided outside the repo

**Status:** Proposed (2026-12-06)

## Context

A cluster repo renders every shared operator it lists ([ADR-060](060-a-cluster-repo-owns-shared-services.md), [ADR-114](114-one-cluster-repo-places-environments-on-several-clusters.md)). Some clusters already run an operator some other way, for example as a k3s `HelmChart`. Handing such an operator to Argo CD by deleting its `HelmChart` runs `helm uninstall`, which removes the chart's CRDs and with them every custom resource: for cloudnative-pg every `Cluster` and its volumes. The platform needs a way to say "this operator is not yours to manage" without that risk.

## Decision

A cluster repo may declare an operator or its secret store as provided outside the repo; render writes nothing for it, check counts it present at its stated version, and no platform tool installs, changes or removes it.

- An operator has three states per cluster: rendered, absent, or external. External is written `- <op>: {external: "<x.y.z>"}` in the shared list, or `operators.<op>: {external: "<x.y.z>"}` in a cluster's exception file. The secret store is `secretStore: {name, external: true}`.
- Check compares the stated version with the chart version the platform pins for that cluster's release: equal is silent, a patch difference warns, a minor or major difference fails. The stated version is the owner's word; nothing reads the running cluster.
- Render records the external state in `<tree>/external.yaml`, so promotion and `/platform:update` can compare it.
- Bootstrap checks only that the operator's CRD exists.

## Consequences

- Switching a rendered operator to external deletes only its `operator-<op>` application. Velero's `resources-finalizer.argocd.argoproj.io` must be removed first.
- Switching back to rendered needs the outside installation removed first; render warns.
- A later handover of a `HelmChart` to Argo CD stays manual (spec 146's procedure and `scripts/operator-handover.sh`).
- A repo that declares nothing external renders as before.
