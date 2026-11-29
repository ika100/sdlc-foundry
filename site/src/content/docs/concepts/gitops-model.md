---
title: "The GitOps model"
description: "One file in, every manifest out; components ship only an image."
sidebar:
  order: 3
---

A [system](/sdlc-foundry/reference/glossary/#system) has one **GitOps repository** ([shape](/sdlc-foundry/reference/glossary/#shape) `gitops-app`). It contains, per system, one file, `applications/<system>/system.yaml`, which holds:

- the [environments](/sdlc-foundry/reference/glossary/#environment) (host, policy, observability, promotion),
- the [components](/sdlc-foundry/reference/glossary/#component) and how each runs (image, port, probes, env, secrets, `uses`, `instances`),
- the [APIs](/sdlc-foundry/reference/glossary/#api),
- the [resources](/sdlc-foundry/reference/glossary/#resource).

`scripts/render.py` derives everything else (`devbox run render`). Per environment and component it writes a Deployment, a Service, an optional `HTTPRoute`, `ExternalSecret`s and a `kustomization.yaml` that pins the image tag. It also writes the ArgoCD ApplicationSets and a root Application. `devbox run validate` fails if the tree differs from what would be rendered, so generated files cannot be edited by hand.

```mermaid
flowchart LR
  A[system.yaml] -->|render.py| B[overlays/ env / component]
  B -->|pull request| C[main]
  C -->|ArgoCD syncs| D[Kubernetes]
  E[component repos: code + Dockerfile] -->|CI publishes| F[(GHCR images)]
  F -.->|pinned by tag| B
```

**Components ship only an image.** A component repository has no Kubernetes files, so Kubernetes defects cannot hide in many repositories, and nothing in CI or ArgoCD needs credentials to read other repositories ([ADR-017](/sdlc-foundry/reference/adr/017/)).

ArgoCD owns reconciliation. Agents and scripts never `kubectl apply`; real [clusters](/sdlc-foundry/reference/glossary/#cluster) are bootstrapped once by a human.
