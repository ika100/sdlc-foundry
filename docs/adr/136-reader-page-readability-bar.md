# ADR-136: Reader page readability bar

**Status:** Proposed (2026-11-28)

## Context

The reader pages grew long sentences, walls of text and drifting terms. A readability goal that CI cannot check decays, and readability formulas give scores that are hard to fix against.

## Decision

`check-docs.py` holds every reader page to: a lead of at most 2 sentences and 50 words before the first heading, at most 35 words per prose sentence, a mean of at most 20 per page, at most 100 words per paragraph, no term the style guide (`docs/STYLE-GUIDE.md`) lists as replaced, and a link to `docs/GLOSSARY.md` at the first use of each glossary term. Code, tables and headings are not prose.

## Consequences

Writers get a deterministic file:line failure with the fix. The numbers change only with this ADR. The glossary lists only domain nouns that are not everyday words (Run, Plan, Release, Issue, Owner are left out), so the link rule stays quiet on ordinary verbs.
