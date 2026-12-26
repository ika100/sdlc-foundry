# ADR-174: Readme docs blocks written by a conditional step

**Status:** Proposed (2026-12-20)

## Context

Spec 261 gives generated service repos user docs (features, usage, API reference). A repo's README is project-owned
text, so a writer that rewrites it whole would destroy it. Many specs change no user-visible behaviour, so an
always-on docs agent would add tokens and time to every build for nothing.

## Decision

Generated repos' README holds delimited blocks that only cplat (system table) or the docs-writer step (features, usage) rewrite; a shape opts in with docs_writer and cplat spec docs decides per spec

## Consequences

- Easier: the text outside the blocks stays the project's, and `cplat component build docs --check` can refuse any
  change outside them; only specs that need docs pay for the step.
- Easier: a new shape opts in with `docs_writer` in `shapes.yml` and a `docs-writer` agent in its plugin.
- Harder: a spec's `docs:` field and the detector can disagree; `cplat spec check` warns, and the field wins.
- A later change must keep the markers (`<!-- docs:features -->`, `<!-- docs:usage -->`, `<!-- system:overview -->`)
  and the rule that only their writer rewrites a block.
