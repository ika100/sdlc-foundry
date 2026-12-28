# ADR-143: Audit reads only the lock

**Status:** Proposed (2026-12-06)

## Context

The dependency audit recipes scanned the working tree. An untracked venv, `node_modules` or `site-packages` could add findings for packages the repo does not ship, so the audit blocked ships for code outside the lock. A stale lock exported without complaint, too (spec 229).

## Decision

A dependency audit reads only the git-tracked lock files; cplat rejects a finding outside them.

- Recipes scan the exported lock (Python) or a staging directory of git-tracked dependency files (Java, .NET), never `.`.
- A lock that cannot be read or is out of date fails the recipe with one error line; there is no fallback to another source.
- `cplat deps findings` and `cplat deps patch` fail (exit 1, no escalation) on a finding whose package the lock does not hold.

## Consequences

- Findings come only from what the repo ships, so a stray environment cannot block a ship.
- Java's lock is `pom.xml` (Maven has no lock file), so it has no "out of date" case.
- Go and TypeScript audits already read only the lock or module graph and are not checked.
- A later change to an audit recipe must keep scanning tracked lock files only. Downstream repos get the recipes through `/platform:update`.
