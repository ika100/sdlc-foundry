# ADR-135: Doc sample markers

**Status:** Proposed (2026-11-28)

## Context

Reader pages show shell, console and YAML blocks that nothing ran, so wrong samples survived releases (spec 225). Spec 161 checked names and manifests only. A block needs a declared intent before a tool can run it or knowingly skip it.

## Decision

Every fenced shell, console or YAML block on a reader page has a marker comment on the line before it: `<!-- sample: fast|e2e|output|illustration|manual: <reason> -->` (`{/* sample: … */}` in `.mdx`). `fast` blocks run in the fast suite (`scripts/docsamples_run.py`, `tests/cplat/test_doc_samples_pages.py`), `e2e` blocks in the cluster e2e, `output` blocks are compared with the block before after normalising ids, times, hashes and paths, `illustration` blocks must parse or hold a `<placeholder>`, and `manual` blocks show their reason on the site.

## Consequences

A new block cannot land unmarked, because `check-docs.py` fails it. A command change that breaks a `fast` sample breaks the fast suite. An edited `e2e` block is proven by the next code-PR or main e2e (spec 220 unchanged). New rules start advisory and become blocking at the end of each PR of spec 225.
