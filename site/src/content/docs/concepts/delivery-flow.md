---
title: "The delivery flow"
description: "The way from an approved spec to production, step by step, and the few decisions that stay with you."
sidebar:
  label: "The delivery flow"
  order: 1
---

A feature goes from an approved [spec](/sdlc-foundry/reference/glossary/#spec) to production in ten steps, and you decide only at the start and before prod.

![The ten steps from an approved spec to production: spec, plan, failing tests, code, review, pull request, merge on green checks, dev, staging and prod, with the spec and the prod promotion marked as your decisions](/sdlc-foundry/img/diagrams/delivery-flow.svg)

## What happens at each step

1. **Spec.** An agent drafts the spec with you. You answer the open questions and approve it. Approval is refused while a question is open.
2. **Plan.** The plan splits the work into tasks. Each task names the criteria it covers. A script checks that every criterion is covered.
3. **Failing tests.** The acceptance tests are written before the code and then locked. An agent cannot weaken them to get a green build.
4. **Code.** Agents write the code until the tests pass.
5. **Review.** A reviewer checks each criterion against the code and the tests, and gives a verdict for each.
6. **Pull request.** The work is opened as a pull request.
7. **Merge on green.** The platform merges the pull request when every check is green. No person clicks approve. [Merging on its own](/sdlc-foundry/guides/auto-merge/) lists the gates behind this.
8. **Dev.** The change is deployed through GitOps, and the smoke tests of the spec run against it.
9. **Staging.** After a green dev smoke, the same change is pinned in staging.
10. **Prod.** You promote the exact image that staging tested.

For a small change in one repo you can try `--one-session` as an option: one session writes the code and the tests, and checks, a fault check and an independent review judge them. It stops after 3 rounds and at the open pull request, where a person merges. See [Unattended delivery](/sdlc-foundry/guides/unattended-delivery/).

How the pieces fit is in [How it works](/sdlc-foundry/guides/how-it-works/). The [environments](/sdlc-foundry/reference/glossary/#environment) are described in [Environments and promotion](/sdlc-foundry/concepts/environments/).

## Decisions that stay with you

You decide in these places, and nowhere else by default:

- **The spec.** You approve it before any code is written. This is the one approval that releases a feature to the merge and the dev deploy, so review it with care.
- **Triage.** For a fix that comes from an issue, you label the issue `triaged`. That label is the approval in advance. With the dispatcher policy `gates.approve_specs: self`, triage is the only human step left.
- **Prod.** `/instance:promote` to prod is always your action. No engine promotes.
- **Answers to escalations.** When a run stops, it names the cause and suggests an answer. You pick one.
- **Loosening a limit.** Raising an autonomy level or a guardrail needs a merged pull request. Tightening or pausing acts at once.

Everything else runs without you. A person can still stop it: `/component:ship --no-merge` stops at the pull request, and `cplat dispatch pause` stops the dispatcher. How far an always-on engine may fix a running [system](/sdlc-foundry/reference/glossary/#system) is a policy per environment, described in [Autonomy per environment](/sdlc-foundry/guides/autonomy/). For a rating of each phase next to other tools, see [Autonomy compared](/sdlc-foundry/compare/#autonomy-compared).
