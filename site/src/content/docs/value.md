---
title: "Client value"
description: "What sdlc-foundry gives you, by role, with the measured evidence and the honest limits."
---

This page is for founders, developers, platform engineers, security reviewers and finance leads. By role, it shows what sdlc-foundry gives them: fewer decisions to remember, fewer places for mistakes to hide, and every outward step reviewable.

## By role

### Founder or lead of a small team

- **Time to first deploy:** one slash command creates a repository that already builds, tests, scans and publishes a multi-arch image. The GitOps repository runs it locally in a few minutes. In the platform's own measurement, `devbox run cluster-up` takes about 2.5 minutes from no [cluster](/sdlc-foundry/reference/glossary/#cluster) to every ArgoCD application healthy, Gateway provider included ([baselines](/sdlc-foundry/reference/baselines/)).
- **You do not become a platform team.** Secrets, a database, telemetry and policy are declarations in one file, not projects.
- **Reviewable change:** adding a service or promoting a version is a pull request with the generated diff, not a sequence of commands you hope you remembered.
- **Leave any time:** the output is plain Kubernetes, Kustomize, ArgoCD, [Gateway API](https://gateway-api.sigs.k8s.io/) and OpenTelemetry; the platform is Apache-2.0.

### Developer working on one service

- `/component:spec` → `/component:plan` → `/component:build` ([spec](/sdlc-foundry/reference/glossary/#spec)-driven pipeline) and `/component:fix` (small change) work the same in Python, Java, Go, TypeScript, .NET and Next.js repositories. The right agents are routed automatically.
- You never need to know the manifests. A service repository contains code and a Dockerfile, nothing about Kubernetes.
- `devbox run <recipe>` runs identically on your laptop, in CI and for agents.

### Platform or DevOps engineer

- **Everything that can be code is tested code.** The `cplat` CLI has more than 11,000 automated tests, and an end-to-end test builds three repositories, a cluster and the whole flow in CI.
- **Defaults are policy.** The conventions (non-root, read-only filesystem, limits, allowed registries, no `latest` outside dev) are checked in the pull request and enforced in the cluster.
- **Extensible by contract:** a new language is a new *[shape](/sdlc-foundry/reference/glossary/#shape)* (a registry entry, a template, a plugin) following a documented contract. A new [resource](/sdlc-foundry/reference/glossary/#resource) type implements a stable connection contract, so your services never depend on the implementation.

### Security and compliance

| Control | What the platform does | Evidence |
|---|---|---|
| Secrets | Created in the cluster by External Secrets Operator; never stored in git | [ADR-018](/sdlc-foundry/reference/adr/018/) |
| Supply chain | CI actions pinned by commit SHA, least-privilege tokens, Trivy image scan that blocks release builds, CycloneDX SBOM per architecture | [ADR-019](/sdlc-foundry/reference/adr/019/) |
| Runtime hardening | Numeric non-root user, read-only filesystem, no privilege escalation, capabilities dropped | Generated manifests, [ADR-017](/sdlc-foundry/reference/adr/017/) |
| Guard rails | Kyverno policies evaluated offline in your pull request and enforced in the cluster | [ADR-022](/sdlc-foundry/reference/adr/022/) |
| Change control | Promotion and composition happen through reviewed pull requests; merges that wait for green CI in code, since a free GitHub plan has no branch protection (ADR-028) | [Promote safely](/sdlc-foundry/scenarios/promote-safely/) |
| Licenses | REUSE-compliant repository, third-party notices, SBOMs for generated images | [Third-party notices](/sdlc-foundry/community/third-party-notices/) |

This supports an audit; it is not a certification. You remain responsible for your own controls.

### Finance and operations

- **CI minutes:** pull requests run only what a change needs; documentation-only changes run the cheap validation jobs, superseded runs are cancelled and dependency updates arrive monthly in groups.
- **Agent cost:** the platform's recorded end-to-end run, from an empty folder to two [components](/sdlc-foundry/reference/glossary/#component) in prod with backups, cost USD 12.93 in tokens at list prices (December 2026). Of the 39 agents, 34 run on Sonnet; the spec, design, review and planning agents run on Opus. Scripts replace long prompts, and headless runs start on a Sonnet coordinator. One budget per run (USD 15 per ship by default) caps the worst case.
- **No platform to license or host:** it is a repository, a CLI and plugins.

## Evidence

| Claim | Number | Source |
|---|---|---|
| From an empty folder to an API, Postgres and a web UI in prod | 256 min in the first unattended run, 84 min in December 2026 | [Performance record](/sdlc-foundry/reference/performance/) |
| Tokens for that run | 90.5 M to 22.8 M (−75 %) | [Performance record](/sdlc-foundry/reference/performance/) |
| Token cost of that run | USD 12.93 at list prices | [Performance record](/sdlc-foundry/reference/performance/) |
| A person's time in that run | about 4 min | [Performance record](/sdlc-foundry/reference/performance/) |
| Platform defects found in that run | 15 in the first unattended run, 0 in December 2026 | [Performance record](/sdlc-foundry/reference/performance/) |
| Multi-arch Next.js image build | about 9 min to about 3 min | [Baselines](/sdlc-foundry/reference/baselines/) |
| Multi-arch Java image build | about 3 min to about 2 min | [Baselines](/sdlc-foundry/reference/baselines/) |
| Local cluster from nothing to all applications healthy | about 2.5 min | [Baselines](/sdlc-foundry/reference/baselines/) |

The first five rows come from the same recorded run on a demo [system](/sdlc-foundry/reference/glossary/#system), first in November 2026 and last in December 2026 on 5.42.1. The image build and cluster rows are older measurements on one test application. Your numbers will differ; the method is on each source page.

## Honest limits

- **Claude Code and GitHub are assumed.** The commands are Claude Code plugins. The templates target GitHub Actions and a container registry you name (GHCR by default), on github.com or a GitHub Enterprise host. Other Git hosts need work.
- **Slash commands are prompts around scripts.** The scripts are tested; the prompts that call them are not deterministic and always ask before outward actions.
- **Cross-repository work is planned centrally, built per repository.** `/system:spec` and `/system:plan` produce a [system spec](/sdlc-foundry/reference/glossary/#system-spec) and a validated plan that assigns every criterion to a repository. Each repository builds its part from its own spec, and nothing merges without you.
- **The cluster is yours.** The platform installs operators and ArgoCD on a local k3d cluster; real clusters are bootstrapped by a human once (`devbox run bootstrap`), and operators (External Secrets, CloudNativePG, Kyverno) must exist there if you use their features.
- **Resources are deliberately small.** The Postgres resource has no connection pooling. Scheduled backups to a bucket resource and point-in-time restore are there (`/resource:backup`, `/resource:restore`). Alert rules are declared in `system.yaml`, with a built-in `ServiceDown` rule, and there are no ready-made rule packs per framework. Go services expose Prometheus metrics but no OpenTelemetry traces yet.
- **Guard rails cover what the platform renders.** Policies check Deployments; pods created by operators are out of scope.
- **Single maintainer.** It is an open-source project with best-effort support.

Next: [usage scenarios](/sdlc-foundry/scenarios/) or [get started](/sdlc-foundry/get-started/).
