# ADR-137: Themed diagrams inlined at build

**Status:** Proposed (2026-11-28)

## Context

The site must read in light and dark mode and load nothing from third-party hosts (AC-032.3). An SVG loaded through `<img>` cannot read the page's CSS variables, and Mermaid renders with a script at view time.

## Decision

Diagrams are committed SVGs under `docs/img/diagrams/` whose colours are `var(--…, #fallback)`. The site's rehype plugin `site/src/plugins/rehype-inline-diagrams.mjs` inlines each one at build time with `role="img"`, `aria-label` from the alt text and a `<title>`. No diagram renderer runs in the browser.

## Consequences

Diagrams follow the theme and need no script. On GitHub they show through `<img>` with the fallback colours. A new diagram is drawn as SVG by hand or exported, not written as Mermaid; a build test fails on any external script, style, font or image URL.
