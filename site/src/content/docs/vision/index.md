---
title: "Vision"
description: "Where sdlc-foundry is going and the principles that decide what it will and will not do."
---

This page is for anyone judging where sdlc-foundry is going. Its thesis: a small team should run a [system](/sdlc-foundry/reference/glossary/#system) the way a platform team would, without hiring one, and the principles below follow from it.

## North star

You describe a [system](/sdlc-foundry/reference/glossary/#system) in a few sentences and a handful of declarations. The platform creates the repositories, builds and scans the images, renders every Kubernetes manifest, keeps secrets out of git, wires databases and telemetry, checks its own conventions, and moves releases through [environments](/sdlc-foundry/reference/glossary/#environment) by pull request. People review and approve; machines do the repetitive work, and every step is reproducible by a script, not just by a prompt.

## Principles

1. **Declare once, derive the rest.** The GitOps repository owns every manifest and generates them from one `system.yaml`. A [component](/sdlc-foundry/reference/glossary/#component) repository ships only an image. Anything you can derive you should not hand-write ([ADR-017](/sdlc-foundry/reference/adr/017/)).
2. **Scripts do the work, agents orchestrate.** Everything that can be code is a tested script (`cplat`) with a preview and a machine-readable result. Agents decide *what* to do. Outward-facing actions need your permission. Approving a [spec](/sdlc-foundry/reference/glossary/#spec) is that permission for its whole delivery (push, pull request, merge on green CI, deploy to dev). Everything else asks first (repository creation, promotion to prod, anything a spec does not cover) ([ADR-012](/sdlc-foundry/reference/adr/012/), [ADR-028](/sdlc-foundry/reference/adr/028/)).
3. **Secure by default, checked before merge.** Non-root numeric users, read-only filesystems, dropped capabilities, SHA-pinned CI actions, scanned images with an SBOM, secrets created in the [cluster](/sdlc-foundry/reference/glossary/#cluster), policies evaluated in your pull request ([ADR-018](/sdlc-foundry/reference/adr/018/), [019](/sdlc-foundry/reference/adr/019/), [022](/sdlc-foundry/reference/adr/022/)).
4. **Vendor-neutral where it counts.** OpenTelemetry for telemetry, [Gateway API](https://gateway-api.sigs.k8s.io/) for ingress, standard Kubernetes for everything, a contract in front of every [resource](/sdlc-foundry/reference/glossary/#resource) so the implementation can change without touching your services ([ADR-020](/sdlc-foundry/reference/adr/020/), [021](/sdlc-foundry/reference/adr/021/)).
5. **Honest about limits.** The platform states what it does not do (see [client value](/sdlc-foundry/value/#honest-limits)) and measures what it claims.
6. **One path for humans, CI and agents.** `devbox run <recipe>` is the only way anything runs, so the three behave identically.

## What it is not

- Not a developer portal or service catalog (revisit past roughly 15 to 20 services).
- Not a cloud abstraction layer: the output is plain Kubernetes, Kustomize and ArgoCD.
- Not an agent framework: it extends the Claude Code plugin model rather than replacing it.
- Not a managed service: you run the [clusters](/sdlc-foundry/reference/glossary/#cluster), the platform removes the toil of describing what runs on them.

## Roadmap

| Status | Item |
|---|---|
| Done (v1, May 2026) | Shape registry, Python, Java, Go and Next.js templates, per-shape agents, GitOps repo with ApplicationSets and promotion |
| Done (v2, October 2026) | GitOps repo owns all manifests, Gateway API exposure, tested `cplat` CLI, native multi-arch builds, end-to-end test in CI, `doctor` and `status` |
| Done (v2.1 to 4.x, October 2026) | External Secrets, supply-chain hardening, Postgres and OpenTelemetry resources, Kyverno guard rails, report-issue feedback loop, designed web starter UI, open source, fleet updates, one spec shipped across several repositories |
| Done (5.x, October to December 2026) | the domain model of systems and components with `/system:ship`, the local console, backups and point-in-time restore, cache, broker and bucket resources, a cluster repository for shared operators, per-environment autonomy with an always-on engine, platform releases, the dispatcher that starts runs from a policy file, TypeScript, Java library and .NET shapes, GitHub Enterprise hosts, a roadmap view per repository |
| Next | OpenTelemetry SDK for Go services, more shapes through the documented extension contract |
| Later, if asked | Pooling for the Postgres resource, per-framework alert rules, additional UI stacks for observability |

The table reflects release 5.42.1 of 2026-12-18. The roadmap is a direction, not a promise; priorities follow what real users report through [issues](https://github.com/ika100/sdlc-foundry/issues).

## Where this came from

The decisions that shaped the platform are the [ADRs](/sdlc-foundry/reference/adr/). The original product requirements and the first end-to-end scenario, both from before 5.0, stay in the repository as history ([docs/requirements](https://github.com/ika100/sdlc-foundry/tree/main/docs/requirements)).
