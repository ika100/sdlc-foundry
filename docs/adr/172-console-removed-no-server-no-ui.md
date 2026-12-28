# ADR-172: sdlc-foundry ships no server and no UI

**Status:** Accepted (2026-12-23)
**Supersedes:** [ADR-055](055-local-console-over-cplat-json.md)

## Context

The local console (`cplat ui`, `/platform:ui`) is a local HTTP server that starts `cplat headless`. It is unused and was never
reviewed in use, and it has been frozen since 2026-11-14, when the UI work was handed to a separate effort. It still costs
maintenance: a server, a rendered page set, its tests and its prompts, in a repository whose job is agents, commands and templates.

## Decision

sdlc-foundry ships no server and no UI: the local console is removed in 6.0, the notifier is `cplat notify`, and a UI belongs to a
separate project over the public JSON outputs (spec 263).

## Consequences

- `cplat notify` replaces `cplat ui notify`, with the same options and state; see `docs/notifications.md`.
- `cplat next` and `cplat needs` show what waits.
- The JSON outputs of `cplat` stay unchanged, so a separate UI can build on them.
- `/platform:ui`, `cplat ui` and `cplat platform ui` are gone; the `platform` plugin takes a new major version.
- A later change must not add a server or a UI to this repository.
