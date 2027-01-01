# ADR-187: Templates ship a devbox lock

**Status:** Proposed (2026-12-29)

## Context

A generated repo installs its tools with `devbox install` on first bootstrap. Without a lock, devbox resolves every package live, so a package that moved or broke upstream fails the first install of every new repo, and nobody sees it until a person generates one. Spec 276 wants every template checked every day and its install reproducible.

## Decision

Every template ships a devbox.lock of its default render; a daily unlocked install check and the weekly pin update keep it moving.

- The lock is a plain file next to `devbox.json[.jinja]`, not a `.jinja`; an answer that renames a package makes devbox resolve only that entry live.
- The daily check installs without the lock (`fresh`); the pull request check installs from it (`locked`). Both run through one script.
- The weekly pin update regenerates every lock; `/platform:update` never takes the template's lock over the repo's.

## Consequences

- A new repo installs the locked commits: reproducible, and faster to resolve.
- A broken package shows up in the daily check as one issue per package name, not as a failed first install in a user's repo.
- A template added later is checked without a workflow change (list read from `shapes.yml`), but needs its `devbox.lock`; the lock check fails the pull request without it.
- A later change must keep `update-service` from overwriting a repo's own lock.
