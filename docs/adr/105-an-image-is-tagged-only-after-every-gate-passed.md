# ADR-105: An image is tagged only after every gate passed

**Status:** Proposed (2026-11-12)

## Context

Component CI built the image only after quality and test had passed, so every build on `main` ran about 4 minutes in series
that could have run in parallel. An image must still never become deployable before every gate is green.
The full design is in the [spec](../specs/186-the-journey-waits-less/design.md).

## Decision

Component CI builds and pushes images by digest alongside the gates; tags and the dev pin follow only after every gate passed

## Consequences

- Easier: the image build no longer adds its time to the gates.
- Harder: an image of a commit whose gates failed can lie in the registry as an untagged digest. No pin can name it.
- A later change must keep tagging as the gate: `docker-publish` needs `quality`, `test`, `security`, `ci-extra` and `docker`, and
  `pin-dev` needs `docker-publish`. A new gate joins that list.
