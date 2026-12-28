# ADR-158: Pull secrets follow a namespace label

**Status:** Proposed (2026-12-12)

## Context

Images of a system come from a private registry, so every system namespace needs a pull Secret on its default ServiceAccount (spec 249). The cluster render never reads a system repo, so it cannot list the namespaces by name. A hand-made Secret of the same name must survive, and the platform must never read Secret data.

## Decision

System namespaces carry app.kubernetes.io/managed-by=gitops-app; the cluster repo syncs its pull secret there with one ClusterExternalSecret and a reconciler that attaches it to default ServiceAccounts and never touches hand-made Secrets

## Consequences

The system render must keep setting the label on every environment namespace it creates. The reconciler reads Secrets as metadata only (a single Secret as `PartialObjectMetadata`, a list as `PartialObjectMetadataList`; the API server answers 406 when the type and the call do not match). A namespace with a hand-made Secret is marked `cluster-gitops/pull-secret=conflict` and left alone until the user deletes it.
