# ADR-168: Main reuses the pr image

**Status:** Proposed (2026-12-15)

## Context

Main re-runs the whole CI and rebuilds the image for a tree a pull request run already built, tested and scanned. That delays the dev pin well past the 60 s budget of spec 255. Reusing the result needs a rule for when it can be trusted.

## Decision

main publishes the image a same-repo PR run built and tested when the trees match and the PR touched no workflow, Dockerfile or .trivyignore.yaml

## Consequences

Dev is pinned sooner for a same-repository PR whose tree equals main's. A fork, Dependabot, or a PR touching a workflow, Dockerfile or `.trivyignore.yaml` always gets a full run. Digests must verify by attestation where the repository supports it. Spec 186's AC-186.6 (no image on a pull request) is superseded. Later changes to the workflows must keep `scripts/image-reuse.sh` and the job names in step. Details: `docs/specs/255-main-reuses-the-pr-s-ci-when-the-trees/design.md`.

**Amended 2026-12-26 (#1690):** on the reused path one job, `publish-reused`, publishes the manifest and dispatches the dev pin right after `reuse`, without waiting for main's own gate jobs, which only repeat the PR's result. Four jobs in a row took 76 to 128 s.
