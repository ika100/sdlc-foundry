# ADR-157: Spec land overlaps the ship

**Status:** Proposed (2026-12-15)

## Context

"Approve and ship" waited for the spec PR to land before the ship could plan, so the person waited for CI twice in a row. The land only needs the remote (CI, merge), while the ship works in the checkout. Builds on ADR-100.

## Decision

A spec PR lands in the background in land mode REMOTE, which never touches the checkout; the ship joins it before its first push.

## Consequences

The ship plans while CI runs on the spec PR. Before its first push the ship joins the land and merges `origin/main` into its branch. A failed land or a spec moved away from approved (`draft`, `superseded`) stops the ship with one `cplat next` item. A later change must keep REMOTE mode free of checkout access.
