---
title: "Security and trust"
description: "What needs a person's approval, what the platform never does, and the guard rails a reviewer asks about, each with the page that shows it."
---

This page is for a reviewer who decides whether to let this platform near a real [cluster](/sdlc-foundry/reference/glossary/#cluster). It says what a person approves, what the platform never does, and where each guard rail is shown; it supports an audit but is not a certification.

## What needs your approval

- **A [spec](/sdlc-foundry/reference/glossary/#spec).** Nothing is built until a person approves it. See [Reviewing a spec](/sdlc-foundry/guides/reviewing-a-spec/).
- **A change to an [environment](/sdlc-foundry/reference/glossary/#environment).** Promotion and composition arrive as pull requests with the generated diff. How much a person must approve per environment is set in [Autonomy per environment](/sdlc-foundry/guides/autonomy/).
- **Anything that leaves your machine.** The commands show a draft and ask first, for example before an issue is filed.
- **A merge, where you have not allowed it.** Merging on its own is opt-in and is explained in [Merging on its own](/sdlc-foundry/guides/auto-merge/).

## What the platform never does

- It never applies to a cluster outside GitOps. Every change to a cluster goes through a reviewed pull request that ArgoCD syncs ([ADR-017](/sdlc-foundry/reference/adr/017/)).
- It never stores a secret in git. Secrets are created in the cluster by the External Secrets Operator ([ADR-018](/sdlc-foundry/reference/adr/018/)).
- It never sends telemetry on its own. The plugins and the `cplat` CLI send nothing anywhere. The optional OpenTelemetry export of a generated application goes only to the endpoint you configure ([ADR-021](/sdlc-foundry/reference/adr/021/)).

## Guard rails a reviewer asks about

- **Locked tests.** The acceptance tests of an approved spec are frozen, and a changed test is a changed spec that a person approves ([ADR-101](/sdlc-foundry/reference/adr/101/)).
- **Budgets.** One budget caps every run, so a loop cannot spend without limit ([ADR-043](/sdlc-foundry/reference/adr/043/)).
- **Digest-pinned production images.** An image is tagged only after every gate passed, and production runs the pinned build ([ADR-105](/sdlc-foundry/reference/adr/105/)).
- **Pinned Actions.** CI actions are pinned by commit SHA and tokens carry least privilege ([ADR-019](/sdlc-foundry/reference/adr/019/)).
- **Image scans.** A scan blocks a release build with a known serious vulnerability, and accepted findings expire ([ADR-109](/sdlc-foundry/reference/adr/109/)).
- **SBOMs.** Every generated image ships a software bill of materials per architecture ([ADR-019](/sdlc-foundry/reference/adr/019/)).
- **Scrubbed issue reports.** A report has tokens, e-mail addresses and home-directory names removed, and is filed only after you read it ([ADR-033](/sdlc-foundry/reference/adr/033/)).
- **Cluster policy.** Kyverno policies run offline in your pull request and are enforced in the cluster ([Guard rails](/sdlc-foundry/concepts/guard-rails/)).

## Who stands behind it

The project is run by one maintainer, without a commercial offer. [Is it for you?](/sdlc-foundry/fit/#maturity) says what that means for support. To report a weakness, follow the [security policy](/sdlc-foundry/community/security/).
