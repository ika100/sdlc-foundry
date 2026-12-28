---
title: "Security and trust"
description: "What needs a person's approval, what the platform never does, and the guard rails a reviewer asks about, each with the page that shows it."
---

This page is for a reviewer who decides whether to let this platform near a real [cluster](/sdlc-foundry/reference/glossary/#cluster). It says what a person approves, what the platform never does, and where each guard rail is shown; it supports an audit but is not a certification.

## What needs your approval

- **A [spec](/sdlc-foundry/reference/glossary/#spec).** Nothing is built until a person approves it. See [Reviewing a spec](/sdlc-foundry/guides/reviewing-a-spec/).
- **A change to an [environment](/sdlc-foundry/reference/glossary/#environment).** Promotion and composition arrive as pull requests with the generated diff. How much a person must approve per environment is set in [Autonomy per environment](/sdlc-foundry/guides/autonomy/).
- **An outward action that neither your command nor an approved spec covers.** The commands show a draft and ask first, for example before `/issue:report` files an issue. The exception is an [automatic report of a platform fault](/sdlc-foundry/reference/run-records/#auto-filed-platform-issues), which you can switch off.
- **A merge, where you have not allowed it.** Merging on its own is opt-in and is explained in [Merging on its own](/sdlc-foundry/guides/auto-merge/).

## What the platform never does

- It never applies to a cluster outside GitOps. Every change to a cluster goes through a pull request that ArgoCD syncs. The pin of a new build in dev merges on green checks, and a person merges every pull request for prod ([ADR-017](/sdlc-foundry/reference/adr/017/)).
- It never stores a secret in git. Secrets are created in the cluster by the External Secrets Operator ([ADR-018](/sdlc-foundry/reference/adr/018/)).
- It never sends telemetry on its own. The plugins and the `cplat` CLI send no usage data. The optional OpenTelemetry export of a generated application goes only to the endpoint you configure ([ADR-021](/sdlc-foundry/reference/adr/021/)).

## Guard rails a reviewer asks about

- **Locked tests.** The acceptance tests of an approved spec are frozen. A build may change one only where a fixed rule or an independent review accepts it. A correction of what a test checks waits for your approval before the merge ([ADR-101](/sdlc-foundry/reference/adr/101/)).
- **Budgets.** One budget caps every run, so a loop cannot spend without limit ([ADR-043](/sdlc-foundry/reference/adr/043/)).
- **Digest-pinned production images.** An image is tagged only after every gate passed, and production runs the pinned build ([ADR-105](/sdlc-foundry/reference/adr/105/)).
- **Pinned Actions.** CI actions are pinned by commit SHA and tokens carry least privilege ([ADR-019](/sdlc-foundry/reference/adr/019/)).
- **Image scans.** A scan blocks a release build with a known serious vulnerability, and accepted findings expire ([ADR-109](/sdlc-foundry/reference/adr/109/)).
- **SBOMs.** Every generated image ships a software bill of materials per architecture ([ADR-019](/sdlc-foundry/reference/adr/019/)).
- **Scrubbed issue reports.** A report has tokens, e-mail addresses and home-directory names removed. `/issue:report` files only after you read the draft. A recorded run that stops on a platform fault, or in which `cplat` crashes, files its report in the public platform repository without asking. `CPLAT_AUTO_ISSUES=off` prevents that ([ADR-033](/sdlc-foundry/reference/adr/033/)).
- **Cluster policy.** Kyverno policies run offline in your pull request and are enforced in the cluster ([Guard rails](/sdlc-foundry/concepts/guard-rails/)).

## Who stands behind it

The project is run by one maintainer, without a commercial offer. [Is it for you?](/sdlc-foundry/fit/#maturity) says what that means for support. To report a weakness, follow the [security policy](/sdlc-foundry/community/security/).
