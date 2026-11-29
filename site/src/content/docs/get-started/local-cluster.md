---
title: "Run it on your laptop"
description: "devbox run cluster-up creates a local k3d cluster with ArgoCD, the Gateway API and your application."
---

For developers who want the platform running on their own machine: one command creates a local Kubernetes [cluster](/sdlc-foundry/reference/glossary/#cluster) with Argo CD, the [Gateway API](https://gateway-api.sigs.k8s.io/) and your application. This page shows the commands and what each one does.

## Install the plugins

In Claude Code, once per machine, then restart it:

```text
/plugin marketplace add ika100/sdlc-foundry
/plugin install starter@sdlc-foundry
```

`starter` installs <!-- generated: starter -->`shared`, `system`, `component` and `platform`<!-- /generated: starter -->; each plugin can be installed alone (for example `component`, which brings `shared`); plugins bring their dependencies from Claude Code 2.1.311 (`claude update`).

## In the GitOps repository


<!-- sample: manual: starts, opens and removes a k3d cluster in Docker with your GitHub login -->
```bash
devbox run cluster-up      # about 2 minutes the first time
devbox run cluster-ui      # opens k9s on the cluster (namespace <app>-dev)
devbox run cluster-down    # removes the cluster and its registry
```

## What `cluster-up` does

`<app>` is the [system](/sdlc-foundry/reference/glossary/#system)'s name (the folder under `applications/`).

1. Creates (or reuses) a k3d cluster named `<app>-local` on a pinned k3s image. It maps port `8088` to the Gateway. When 8088 is taken, it picks the next free port and says which. `LOCAL_HTTP_PORT=<port>` forces one. cplat finds the port the cluster got, so the smoke and Grafana links follow it without `LOCAL_HTTP_PORT`.
2. Enables the [Gateway API](https://gateway-api.sigs.k8s.io/) on k3s' built-in Traefik, so `HTTPRoute`s work and `*.localhost` host names resolve without any DNS setup.
3. Installs ArgoCD, hands it read access to your private GitOps repository, pre-creates the `<app>-dev`, `<app>-staging` and `<app>-prod` namespaces with an image pull secret (`ghcr-pull`) for GHCR, and applies the root Application.
4. Installs the operators your declarations need:
   - External Secrets Operator: always (`WITH_ESO=0` skips it).
   - Kyverno: unless every [environment](/sdlc-foundry/reference/glossary/#environment) has `policy: off`. An environment without a `policy` gets audit, audit and enforce.
   - CloudNativePG: if the system declares the postgres [resource](/sdlc-foundry/reference/glossary/#resource).
   - A Grafana dev stack: if an environment sets `observability: {ui: lgtm}`.
   - When their resources are declared: the SeaweedFS operator, the Barman Cloud plugin with cert-manager, Velero, NACK, KEDA and the pinned metrics-server.
5. Prints the URLs of exposed [components](/sdlc-foundry/reference/glossary/#component) and of Grafana.

Then watch it converge:

<!-- sample: illustration -->
```bash
kubectl --context k3d-<app>-local -n argocd get applications
kubectl --context k3d-<app>-local -n <app>-dev get pods
```

or use `/system:status` for one table.

## Credentials

By default `cluster-up` uses your `gh` login for ArgoCD and for the image pull secret and says so. For least privilege set `REPO_TOKEN` (a fine-grained token with contents:read on the GitOps repo) and `PULL_TOKEN` (read:packages only).

## Options

All environment variables (versions, `WITH_*` switches, ports, registry) are listed in the [configuration reference](/sdlc-foundry/reference/configuration/#devbox-run-cluster-up-local-clustersh). Examples:

<!-- sample: manual: creates a k3d cluster in Docker with your GitHub login -->
```bash
LOCAL_HTTP_PORT=9090 devbox run cluster-up   # different host port
WITH_KYVERNO=0 devbox run cluster-up         # skip an operator
```

## Real clusters

The platform never applies manifests to a real cluster by itself. A human bootstraps it once with `KUBE_CONTEXT=<context> devbox run bootstrap`; from then on every change arrives through merged pull requests and ArgoCD. Operators for the features you use (External Secrets, CloudNativePG, Kyverno) must be installed there by the cluster's owner.
