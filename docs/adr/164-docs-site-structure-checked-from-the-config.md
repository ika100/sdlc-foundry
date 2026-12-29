# ADR-164: Docs site structure checked from the config

**Status:** Proposed (2026-12-20)

## Context

A docs audit found pages missing from the sidebar or listed among the wrong readers, and run figures typed by hand: the landing page showed
104 minutes per run while the latest journey took 84. A restructuring of the site would also have broken published links. None
of this showed up in a build.
The full design is in the [spec](../specs/260-client-facing-docs-site-structure/design.md).

## Decision

The docs site's sidebar, redirects and run figures are checked in CI: every page in one sidebar group, every published URL kept or redirected, run figures generated from the performance record

## Consequences

- Easier: a recorded journey updates the landing page and Proof without an edit, and a forgotten page fails the pull request.
- Harder: a new page needs a sidebar entry in `site/astro.config.mjs`, and a moved page needs a line in `site/redirects.mjs`.
- A later change must keep `check-docs.py` and `check-dist.mjs` as the only two checkers, and must keep the table format of
  `docs/PERFORMANCE.md` that the figures are read from.
