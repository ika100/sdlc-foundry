---
title: "Environments and promotion"
description: "dev, staging and production, opt-in per service, moved by pull request."
sidebar:
  order: 4
---

Each [system](/sdlc-foundry/reference/glossary/#system) has three environments, each in its own namespace `<system>-<env>`. A [component](/sdlc-foundry/reference/glossary/#component) is rendered only for the environments that are keys of its `instances` (default dev only), so a new component never reaches production by accident.

![The dev, staging and prod environments with their settings and how each is promoted to the next](/sdlc-foundry/img/diagrams/environments.svg)

| Environment | Pinned image tag | Moves when |
|---|---|---|
| `dev` | `latest` (tracks the service's `main`) | the service's CI publishes |
| `staging` | `sha-<commit>` (the full 40-character commit SHA of a main build) | `/instance:promote <component> --to staging` |
| `prod` | `X.Y.Z` (the component's release tag without `v`) | `/instance:promote <component> --to prod` |

`/instance:promote` verifies in GHCR that the tag exists, adds the environment to the component's `instances`, renders the overlay, pins the tag and opens one pull request. It only moves forward. Rollback is reverting the merged pull request.

**Staging follows dev automatically.** This happens with `promote: after-dev-smoke` on the staging environment in `system.yaml` (the default in new systems).

- A green dev smoke in `/component:ship` opens a self-merging pin-staging pull request and runs the smoke tests against staging.
- A red one files a `smoke-failure` issue and does not roll back.

**A deploy counts only after its checks pass.**

- The dev smoke records the image digest the [cluster](/sdlc-foundry/reference/glossary/#cluster) runs.
- A failure is classed as environment or application.
- An unreadable digest gives NOT VERIFIED.
- Staging is pinned only while the registry digest still matches.

**Production stays manual.** Its promotion first prints the evidence from earlier runs ([ADR-041](/sdlc-foundry/reference/adr/041/)). It runs the exact image staging tested:

- `cplat instance promote` compares the registry digests of the staging `sha-` tag and the release tag. It refuses on a mismatch.
- `--accept-digest-mismatch "<reason>"` accepts a mismatch with a stated reason.
- Release CI re-tags that image as `X.Y.Z` instead of rebuilding it.

Details and a walk-through: [Promote to production safely](/sdlc-foundry/scenarios/promote-safely/).
