# ADR-156: Pull secrets follow a namespace label

**Status:** Proposed (2026-12-12)

## Context

<!-- why a decision is needed: the forces and constraints -->

## Decision

System namespaces carry app.kubernetes.io/managed-by=gitops-app; the cluster repo syncs its pull secret there with one ClusterExternalSecret and a reconciler that attaches it to default ServiceAccounts and never touches hand-made Secrets

## Consequences

<!-- what becomes easier or harder, what a later change must keep -->
