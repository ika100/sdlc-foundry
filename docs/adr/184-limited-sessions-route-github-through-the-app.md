# ADR-184: Limited sessions route github through the app

**Status:** Proposed (2026-12-30)

## Context

An interactive Claude Code session uses the person's `gh` login, which reaches every repo of that person. Dispatched units
already use the owner's GitHub App with a token limited to their repos (ADR-156, spec 242), through a `gh` shim and a git
credential helper. Interactive sessions need the same limit per system, without new commands for the person or Claude, and
the commands Claude types run in the Bash tool, whose environment only a `SessionStart` hook can set (`CLAUDE_ENV_FILE`).
Some platform steps cannot work with an installation token at all (`/user`, creating repos, the private run store, the
platform repo). The full design is in the [spec](../specs/293-interactive-sessions-can-use-the-owner-s/design.md).

## Decision

A limited interactive session sends every gh and git call to GitHub through the owner's App, set up by a SessionStart hook; cplat uses the person's login only for a fixed list of named steps

## Consequences

- Easier: one per-machine setting (`cplat system github-access limited|full`) limits every session in a system's repos and
  every run they start (headless ship sessions inherit the environment); the shim and the credential helper of spec 242 are
  reused with a second purpose, `session`.
- Easier: SSH remotes to github.com are rewritten to HTTPS inside the session, so the person's SSH key cannot pass the limit.
- Harder: it is a guardrail, not a boundary: the real `gh` by its path, or `CPLAT_GH_LOGIN=1`, still reaches everything.
- Harder: a Claude Code without `CLAUDE_ENV_FILE` cannot be limited; the hook then says so at the start instead of pretending.
- A later change must keep that a failed mint never falls back to the person's login (ADR-156), that the full login is used
  only through `ghaccess.full_login(step)` for a step on the list, and that each use prints `using your full GitHub login:
  <step>` in a limited session.
