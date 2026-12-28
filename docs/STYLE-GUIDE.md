# Writing the docs

This guide is for people who write or change a reader page. It lists the rules that `scripts/check-docs.py` checks, so a page that follows them passes.

## Who the pages are for

A reader page is `README.md`, a guide in `docs/`, or a page of the site. Each one says up front who it is for and what the reader gets. Write plain words, and keep a sentence to one idea.

## Rules

1. **Lead.** Start with a lead paragraph before the first `##` heading, of at most 2 sentences and 50 words. It names the reader and the outcome.
2. **Sentence.** Keep each sentence to at most 35 words. Split a longer one in two.
3. **Mean.** Keep the mean sentence length of a page to at most 20 words.
4. **Paragraph.** Keep each paragraph to at most 100 words. Each list item counts as its own paragraph.
5. **Replaced terms.** Never use a term from the table under Terms in prose. Use the term in its second column. Code, shape ids, command names and file names keep their old spelling.
6. **Page length.** Keep a page to at most 2,500 words of prose. Split a longer page, or link to the page that already says it. The landing page, `site/src/content/docs/index.mdx`, holds at most 600 words: the hero title and tagline plus the visible body text, and the `title` and `description` of cards. Generated Reference pages and the records (`docs/PERFORMANCE.md`, `docs/BASELINES.md`) are not counted.
7. **Glossary.** Link the first use of each term listed under Glossary terms below to its entry in the glossary.

Code, tables and headings are not prose, so the rules skip them. Inline code counts as one word, and a link counts by its text.

## Terms

| Replaced | Use instead |
|---|---|
| addon, add-on | resource |
| product spec | system spec |

## Glossary terms

- System
- Component
- API
- Resource
- Resource instance
- Cluster
- Environment
- Instance
- Spec
- System spec
- System repo
- Shape

Run, Plan, Release, Issue and Owner are domain terms too. They are left out because they are everyday verbs, and a link on each use would be noise.

The glossary also explains process terms, such as dispatcher, escalation or run record. They are not in this list, so their first use needs no link.

## Linking a term

On a page in `docs/`, link the first use to `GLOSSARY.md#<anchor>`. On `README.md`, link to `docs/GLOSSARY.md#<anchor>`. On a site page, link to `/sdlc-foundry/reference/glossary/#<anchor>`. The anchor is the entry heading in lowercase with dashes for spaces. The page that defines a term needs no link for it.

## Samples and decisions

Every code block on a reader page carries a sample marker, a comment line such as `<!-- sample: illustration -->` before the block. [ADR-135](adr/135-doc-sample-markers.md) lists the markers and how each one is checked. [ADR-136](adr/136-reader-page-readability-bar.md) sets the numbers above.

Name decisions by their ADR, never by a spec number. A spec number means nothing to a reader of the published site.
