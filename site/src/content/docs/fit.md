---
title: "Is it for you?"
description: "Who sdlc-foundry fits, who it does not fit, what you need first, its honest limits and how mature it is."
---

This page helps you decide whether sdlc-foundry suits your team before you spend an hour on it. It names the teams it fits, the teams it does not, what has to exist first, where it stops, and how mature the project is.

## Who it fits

- A small team or a founder that wants services, databases and deploys without building a platform team first.
- Teams that already work with GitHub, containers and [Kubernetes](https://kubernetes.io/), or want to start that way.
- Teams that want every change to a service, a [system](/sdlc-foundry/reference/glossary/#system) or an [environment](/sdlc-foundry/reference/glossary/#environment) to arrive as a reviewable pull request.
- Teams that use Claude Code and want agents to do the routine work while a person approves the decisions.
- Teams that need to show a reviewer what is guarded and how: see [Security and trust](/sdlc-foundry/trust/).

## Who it does not fit

- Teams that host their code outside GitHub and do not plan to move. Other Git hosts need work.
- Teams that need a certified or vendor-supported tool with a service-level agreement.
- Teams that want a hosted platform to log in to. There is nothing to sign up for: it is a repository, a command-line tool and plugins that you run yourself.
- Teams that want to run deploys by hand, outside GitOps, and keep it that way.
- Anyone who only changes code in one existing repository. Claude Code on its own did that equally well in our tests, for about a quarter of the cost: see [Foundry or plain Claude](/sdlc-foundry/reference/foundry-vs-plain/).

## What you need

- A Claude Code account and a GitHub account or organisation.
- A container registry you name (GHCR by default).
- [Devbox](https://www.jetify.com/devbox) on the machine that runs the commands.
- A local k3d [cluster](/sdlc-foundry/reference/glossary/#cluster) to try it; a real cluster is bootstrapped once by a person.
- For unattended runs, one GitHub App and a machine that stays on. [Unattended delivery](/sdlc-foundry/guides/unattended-delivery/) lists the rest.

The [quickstart](/sdlc-foundry/get-started/) walks through the first steps.

## Honest limits

- **Claude Code and GitHub are assumed.** The commands are Claude Code plugins. The templates target GitHub Actions and a container registry you name (GHCR by default), on github.com or a GitHub Enterprise host. Other Git hosts need work.
- **Slash commands are prompts around scripts.** The scripts are tested. The prompts that call them are not deterministic. They ask before outward actions that neither your command nor an approved [spec](/sdlc-foundry/reference/glossary/#spec) covers.
- **Cross-repository work is planned centrally and built per repository.** `/system:spec` and `/system:plan` produce a [system spec](/sdlc-foundry/reference/glossary/#system-spec) and a validated plan that assigns every criterion to a repository. Each repository builds its part from its own spec, and its pull request merges on green checks once you approved the system spec.
- **The cluster is yours.** The platform installs operators and ArgoCD on a local k3d cluster. A person bootstraps a real cluster once with `devbox run bootstrap`, and the operators (External Secrets, CloudNativePG, Kyverno) must exist there if you use their features. Credentials for ArgoCD and the registry stay outside the platform.
- **[Resources](/sdlc-foundry/reference/glossary/#resource) are deliberately small.** The Postgres resource has no connection pooling. Scheduled backups to a bucket resource and point-in-time restore are there (`/resource:backup`, `/resource:restore`). Alert rules are declared in `system.yaml`, with a built-in `ServiceDown` rule, and there are no ready-made rule packs per framework. Go services expose Prometheus metrics but no OpenTelemetry traces yet.
- **Guard rails cover what the platform renders.** Policies check Deployments. Pods created by operators are out of scope.
- **Skeleton updates overwrite customised skeleton files by design.** The review branch is where you keep or restore your changes.

## Maturity

sdlc-foundry is a single-maintainer project. It is non-commercial, open source under Apache-2.0, and support is best-effort: an issue gets an answer when the maintainer has time, not within a promised time. There is no paid tier.

What backs it up is in the open. The command-line tool is covered by automated tests, every release is described in the [changelog](/sdlc-foundry/reference/changelog/), and the recorded end-to-end runs are on [Proof: measured runs](/sdlc-foundry/proof/). Where to ask for help is on [Getting help](/sdlc-foundry/community/support/).
